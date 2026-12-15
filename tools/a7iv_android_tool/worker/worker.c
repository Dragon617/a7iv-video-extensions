/*
 * A7IV Unified Streaming RPC Camera-Side Worker (Freestanding AArch64 ELF).
 *
 * Security & safety invariants:
 * - Zero libc dependencies; direct Linux AArch64 syscalls only.
 * - Strictly validated per-session 16-byte nonce & monotonic sequence numbers.
 * - Streaming partition readback uses a single 256 KB buffer (< 1 MB tmpfs).
 * - dat4 version updates use VFAT temp file + fsync + atomic rename + readback
 *   (never raw block writes to mounted /dev/nflasha2).
 * - p1 (/dev/cnflasha1) updates verify unmounted state, O_EXCL block open,
 *   full pre-write SHA-256, per-window before/after checks, automatic reverse
 *   rollback on any error, fsync, and full post-write SHA-256 verification.
 */
#include "a64_sys.h"
#include "sha256.h"
#include "rpc_proto.h"

#ifdef A7IV_TEST_MODE
static char g_test_root[128];
static const char *map_path(const char *p, char *buf, u64 cap) {
    if (!g_test_root[0]) return p;
    u64 lr = str_len(g_test_root), lp = str_len(p);
    if (lr + lp + 1 > cap) return p;
    mem_copy(buf, g_test_root, lr);
    mem_copy(buf + lr, p, lp + 1);
    return buf;
}
#define PATH_MAP(p, b) map_path((p), (b), sizeof(b))
#else
#define PATH_MAP(p, b) ((void)(b), (p))
#endif

static char g_job_dir[96];
static u8 g_nonce[16];
static u64 g_loader_pid;
static u64 g_idle_timeout = 600;

/* Large buffers live in .bss (zero bytes in ELF file size). */
static u8 g_chunk_buf[READ_CHUNK_MAX];
static u8 g_io_buf[65536];
static u8 g_text_buf[196608];
static u8 g_mounts_buf[131072];
static struct p1_window_row g_rows[P1_MAX_WINDOWS];
static u32 g_packet_off[P1_MAX_WINDOWS];
static u8 g_stage_buf[P1_MAX_STAGE_BYTES];

static int is_valid_bcd_version(const u8 v[2]) {
    u8 lo0 = v[0] & 0x0f, hi0 = v[0] >> 4;
    u8 lo1 = v[1] & 0x0f, hi1 = v[1] >> 4;
    if (lo0 > 9 || hi0 > 9 || lo1 > 9 || hi1 > 9) return 0;
    if (hi1 != 0) return 0; /* major 0..9 */
    return 1;
}

static int is_allowed_block_name(const char *name) {
    if (!name || !name[0]) return 0;
    u64 n = str_len(name);
    if (n > 16) return 0;
    const char *suffix = 0;
    int allow_boot = 0;
    if (str_starts_with(name, "cnflasha")) suffix = name + 8;
    else if (str_starts_with(name, "nflasha")) { suffix = name + 7; allow_boot = 1; }
    else return 0;
    /* Allow whole disk ("nflasha"), numbered partitions ("nflasha1".."nflasha31"),
     * and eMMC hardware boot partitions ("nflashaB0", "nflashaB1"). */
    u64 sn = str_len(suffix);
    if (allow_boot && sn == 2 && suffix[0] == 'B' && suffix[1] >= '0' && suffix[1] <= '9') {
        return 1;
    }
    if (sn > 2) return 0;
    for (u64 i = 0; i < sn; i++) {
        if (suffix[i] < '0' || suffix[i] > '9') return 0;
    }
    return 1;
}

/* Check /proc/self/mountinfo for major:minor 252:129 (cnflasha1) or 252:1 (nflasha1). */
static i64 check_p1_unmounted(void) {
    char mp_buf[256];
    i64 n = read_file_all(PATH_MAP("/proc/self/mountinfo", mp_buf), g_mounts_buf, sizeof(g_mounts_buf));
    if (n <= 0) return n < 0 ? n : -22;
    if (g_mounts_buf[n - 1] != '\n') return -75;
    u64 at = 0;
    while (at < (u64)n) {
        u64 end = at;
        while (end < (u64)n && g_mounts_buf[end] != '\n') end++;
        u64 a = at;
        for (u32 f = 0; f < 2; f++) {
            while (a < end && g_mounts_buf[a] != ' ') a++;
            if (a == end) return -22;
            a++;
        }
        u64 b = a;
        while (b < end && g_mounts_buf[b] != ' ') b++;
        if (b == end) return -22;
        if ((b - a == 7 && mem_eq(g_mounts_buf + a, "252:129", 7)) ||
            (b - a == 5 && mem_eq(g_mounts_buf + a, "252:1", 5))) {
            return -16; /* EBUSY */
        }
        at = end + 1;
    }
    return 0;
}

/* Check /proc/self/mounts confirms /dev/nflasha2 is mounted rw on /setting. */
static i64 check_setting_mounted_rw(void) {
    char mp_buf[256];
    i64 n = read_file_all(PATH_MAP("/proc/self/mounts", mp_buf), g_mounts_buf, sizeof(g_mounts_buf));
    if (n <= 0) return n < 0 ? n : -22;
    u64 at = 0;
    while (at < (u64)n) {
        u64 end = at;
        while (end < (u64)n && g_mounts_buf[end] != '\n') end++;
        /* Fields: dev mp fstype opts ... */
        u64 p = at;
        u64 f_start[4], f_len[4];
        int ok = 1;
        for (int k = 0; k < 4; k++) {
            while (p < end && g_mounts_buf[p] == ' ') p++;
            f_start[k] = p;
            while (p < end && g_mounts_buf[p] != ' ') p++;
            f_len[k] = p - f_start[k];
            if (f_len[k] == 0) { ok = 0; break; }
        }
        if (ok && f_len[0] == 13 && mem_eq(g_mounts_buf + f_start[0], "/dev/nflasha2", 13) &&
            f_len[1] == 8 && mem_eq(g_mounts_buf + f_start[1], "/setting", 8)) {
            /* Check opts contains "rw" token */
            u64 o = f_start[3], oe = f_start[3] + f_len[3];
            while (o < oe) {
                u64 comma = o;
                while (comma < oe && g_mounts_buf[comma] != ',') comma++;
                if (comma - o == 2 && g_mounts_buf[o] == 'r' && g_mounts_buf[o + 1] == 'w') {
                    return 0;
                }
                o = comma + 1;
            }
            return -30; /* EROFS */
        }
        at = end + 1;
    }
    return -19; /* ENODEV */
}

static i64 get_block_size(i64 fd, u64 *size_out, int require_p1_rdev) {
    struct a64_stat st;
    i64 r = sys_fstat(fd, &st);
    if (r) return r;
#ifdef A7IV_TEST_MODE
    (void)require_p1_rdev;
    if ((st.st_mode & 0170000U) == 0100000U) {
        *size_out = (u64)st.st_size;
        return 0;
    }
#endif
    if ((st.st_mode & 0170000U) != 0060000U) return -22; /* S_IFBLK */
    if (require_p1_rdev && st.st_rdev != 64641UL) return -22; /* 252:129 */
    u64 bytes = 0;
    r = sys_ioctl(fd, BLKGETSIZE64, (u64)&bytes);
    if (r) return r;
    *size_out = bytes;
    return 0;
}

static i64 sha256_fd(i64 fd, u64 total, u8 out[32]) {
    struct sha256_ctx ctx;
    sha256_init(&ctx);
    for (u64 at = 0; at < total; ) {
        u64 n = total - at;
        if (n > sizeof(g_io_buf)) n = sizeof(g_io_buf);
        i64 r = pread_exact(fd, g_io_buf, n, at);
        if (r) return r;
        sha256_update(&ctx, g_io_buf, n);
        at += n;
    }
    sha256_final(&ctx, out);
    return 0;
}

static i64 publish_out(const void *data, u64 len, struct rpc_resp *resp) {
    char tmp[160], dst[160];
    if (join_path(tmp, sizeof(tmp), g_job_dir, "out.tmp") ||
        join_path(dst, sizeof(dst), g_job_dir, "out.bin")) return -36;
    i64 r = write_file_atomic(tmp, dst, data, len, 0600, 0);
    if (r) return r;
    resp->data_len = len;
    sha256_bytes(data, len, resp->sha_a);
    return 0;
}

static void handle_ping(struct rpc_resp *resp) {
    char pbuf[256];
    struct a64_statfs fs;
    if (!sys_statfs(PATH_MAP("/tmp_wbshd", pbuf), &fs)) {
        resp->extra1 = (i64)((u64)fs.f_bsize * (u64)fs.f_bavail);
    }
    u8 d4[4];
    i64 dn = read_file_all(PATH_MAP("/setting/updater/dat4", pbuf), d4, sizeof(d4));
    if (dn == 2 && is_valid_bcd_version(d4)) {
        resp->sha_a[0] = d4[0];
        resp->sha_a[1] = d4[1];
        resp->flags |= 1; /* dat4 valid */
    }
    if (check_p1_unmounted() == 0) resp->flags |= 2; /* p1 unmounted */
    i64 fd = sys_open(PATH_MAP("/dev/cnflasha1", pbuf), A64_OPEN_RO, 0);
    if (fd >= 0) {
        u64 sz = 0;
        if (!get_block_size(fd, &sz, 0)) resp->total_size = sz;
        sys_close(fd);
    }
    resp->extra2 = sys_geteuid();
    resp->error = 0;
}

static void handle_list_partitions(struct rpc_resp *resp) {
    char pbuf[256];
    u64 used = 0;
    const char h1[] = "===PARTITIONS===\n";
    mem_copy(g_text_buf + used, h1, sizeof(h1) - 1);
    used += sizeof(h1) - 1;

    i64 n1 = read_file_all(PATH_MAP("/proc/partitions", pbuf), g_text_buf + used, 65536);
    if (n1 < 0) { resp->error = n1; return; }
    used += (u64)n1;

    const char h2[] = "\n===MOUNTINFO===\n";
    mem_copy(g_text_buf + used, h2, sizeof(h2) - 1);
    used += sizeof(h2) - 1;

    i64 n2 = read_file_all(PATH_MAP("/proc/self/mountinfo", pbuf), g_text_buf + used, sizeof(g_text_buf) - used - 1);
    if (n2 < 0) { resp->error = n2; return; }
    used += (u64)n2;

    resp->total_size = used;
    resp->error = publish_out(g_text_buf, used, resp);
}

static void handle_read_block(const struct rpc_req *req, struct rpc_resp *resp) {
    if (!is_allowed_block_name(req->target)) { resp->error = -13; return; }
    char raw_path[96], pbuf[256];
    if (join_path(raw_path, sizeof(raw_path), "/dev", req->target)) { resp->error = -36; return; }
    i64 fd = sys_open(PATH_MAP(raw_path, pbuf), A64_OPEN_RO, 0);
    if (fd < 0) { resp->error = fd; return; }
    u64 total = 0;
    i64 r = get_block_size(fd, &total, 0);
    if (r) { sys_close(fd); resp->error = r; return; }
    resp->total_size = total;
    if (req->offset >= total) {
        sys_close(fd);
        resp->error = (req->offset == total && req->length == 0) ? 0 : -22;
        return;
    }
    u64 want = req->length;
    if (want == 0 || want > READ_CHUNK_MAX) want = READ_CHUNK_MAX;
    if (want > total - req->offset) want = total - req->offset;
    r = pread_exact(fd, g_chunk_buf, want, req->offset);
    i64 c = sys_close(fd);
    if (r) { resp->error = r; return; }
    if (c) { resp->error = c; return; }
    resp->error = publish_out(g_chunk_buf, want, resp);
}

static void handle_hash_block(const struct rpc_req *req, struct rpc_resp *resp) {
    if (!is_allowed_block_name(req->target)) { resp->error = -13; return; }
    char raw_path[96], pbuf[256];
    if (join_path(raw_path, sizeof(raw_path), "/dev", req->target)) { resp->error = -36; return; }
    i64 fd = sys_open(PATH_MAP(raw_path, pbuf), A64_OPEN_RO, 0);
    if (fd < 0) { resp->error = fd; return; }
    u64 total = 0;
    i64 r = get_block_size(fd, &total, 0);
    if (!r) {
        resp->total_size = total;
        r = sha256_fd(fd, total, resp->sha_a);
    }
    i64 c = sys_close(fd);
    resp->error = r ? r : c;
}

static void handle_write_dat4(const struct rpc_req *req, struct rpc_resp *resp) {
    const u8 expected_old[2] = { req->sha_a[0], req->sha_a[1] };
    const u8 new_val[2]      = { req->sha_a[2], req->sha_a[3] };
    if (!is_valid_bcd_version(expected_old) || !is_valid_bcd_version(new_val)) {
        resp->error = -22;
        return;
    }
    i64 r = check_setting_mounted_rw();
    if (r) { resp->error = r; return; }

    char p_dat4[256], p_new[256], p_dir[256];
    const char *dat4_path = PATH_MAP("/setting/updater/dat4", p_dat4);
    const char *new_path  = PATH_MAP("/setting/updater/dat4.new", p_new);
    const char *dir_path  = PATH_MAP("/setting/updater", p_dir);

    u8 cur[4];
    i64 cn = read_file_all(dat4_path, cur, sizeof(cur));
    if (cn != 2) { resp->error = cn < 0 ? cn : -84; return; }
    if (!mem_eq(cur, expected_old, 2)) {
        resp->sha_a[0] = cur[0];
        resp->sha_a[1] = cur[1];
        resp->error = -84; /* EILSEQ: baseline mismatch */
        return;
    }
    if (mem_eq(cur, new_val, 2)) {
        resp->sha_a[0] = cur[0]; resp->sha_a[1] = cur[1];
        resp->sha_a[2] = cur[0]; resp->sha_a[3] = cur[1];
        resp->extra1 = 2;
        resp->flags = 1; /* no_change */
        resp->error = 0;
        return;
    }

    /* Stage -> fsync -> readback -> atomic rename -> fsync dir -> sync -> final readback */
    sys_unlink(new_path);
    i64 fd = sys_open(new_path, A64_OPEN_TRUNC, 0644);
    if (fd < 0) { resp->error = fd; return; }
    r = write_all_fd(fd, new_val, 2);
    if (!r) r = sys_fsync(fd);
    i64 c = sys_close(fd);
    if (r || c) { sys_unlink(new_path); resp->error = r ? r : c; return; }

    u8 staged[4];
    i64 sn = read_file_all(new_path, staged, sizeof(staged));
    if (sn != 2 || !mem_eq(staged, new_val, 2)) {
        sys_unlink(new_path);
        resp->error = -84;
        return;
    }

    r = sys_rename(new_path, dat4_path);
    if (r) { sys_unlink(new_path); resp->error = r; return; }

    i64 dfd = sys_open(dir_path, A64_OPEN_DIR, 0);
    if (dfd >= 0) { sys_fsync(dfd); sys_close(dfd); }
    sys_sync();

    u8 rb[4];
    i64 rn = read_file_all(dat4_path, rb, sizeof(rb));
    if (rn != 2 || !mem_eq(rb, new_val, 2)) {
        resp->error = rn < 0 ? rn : -84;
        return;
    }
    resp->sha_a[0] = cur[0]; resp->sha_a[1] = cur[1];
    resp->sha_a[2] = rb[0];  resp->sha_a[3] = rb[1];
    resp->extra1 = 2;
    resp->flags = 2; /* verified */
    resp->error = 0;
}

static void fmt_win_name(char *out, u64 cap, u32 idx) {
    char nm[8];
    nm[0] = 'w';
    nm[1] = (char)('0' + (idx / 1000) % 10);
    nm[2] = (char)('0' + (idx / 100) % 10);
    nm[3] = (char)('0' + (idx / 10) % 10);
    nm[4] = (char)('0' + idx % 10);
    nm[5] = 0;
    join_path(out, cap, g_job_dir, nm);
}

static void cleanup_p1_staged(u32 nrows) {
    char p[160];
    if (!join_path(p, sizeof(p), g_job_dir, "p1_table")) sys_unlink(p);
    for (u32 i = 0; i < nrows && i < P1_MAX_WINDOWS; i++) {
        fmt_win_name(p, sizeof(p), i);
        sys_unlink(p);
    }
}

static i64 read_regular_exact(const char *path, u8 *out, u64 expected) {
    i64 fd = sys_open(path, A64_OPEN_RO, 0);
    if (fd < 0) return fd;
    struct a64_stat st;
    i64 r = sys_fstat(fd, &st);
    if (!r && ((st.st_mode & 0170000U) != 0100000U || (u64)st.st_size != expected)) r = -22;
    if (!r) r = pread_exact(fd, out, expected, 0);
    i64 c = sys_close(fd);
    return r ? r : c;
}

static void handle_p1_commit(const struct rpc_req *req, struct rpc_resp *resp) {
    u64 nrows = req->offset;
    u64 stage_bytes = req->length;
    if (nrows == 0 || nrows > P1_MAX_WINDOWS || stage_bytes == 0 || stage_bytes > P1_MAX_STAGE_BYTES) {
        resp->error = -22;
        return;
    }

    /* 1. Read & verify p1_table + all staged wXXXX packets */
    char tpath[160];
    if (join_path(tpath, sizeof(tpath), g_job_dir, "p1_table")) { resp->error = -36; return; }
    i64 r = read_regular_exact(tpath, (u8 *)g_rows, nrows * sizeof(struct p1_window_row));
    if (r) { resp->error = r; return; }

    u8 digest[32];
    sha256_bytes(g_rows, nrows * sizeof(struct p1_window_row), digest);
    if (!mem_eq(digest, req->sha_a, 32)) { resp->error = -84; return; }

    u64 cursor = 0, used = 0;
    for (u32 i = 0; i < (u32)nrows; i++) {
        struct p1_window_row *row = &g_rows[i];
        if (row->offset < cursor || row->length == 0 || row->length > P1_MAX_WINDOW_BYTES ||
            row->offset > P1_PARTITION_BYTES - row->length || used + 2 * row->length > stage_bytes) {
            resp->error = -22;
            return;
        }
        cursor = row->offset + row->length;
        g_packet_off[i] = (u32)used;
        char wp[160];
        fmt_win_name(wp, sizeof(wp), i);
        r = read_regular_exact(wp, g_stage_buf + used, 2 * row->length);
        if (r) { resp->error = r; return; }
        sha256_bytes(g_stage_buf + used, row->length, digest);
        if (!mem_eq(digest, row->before_sha, 32)) { resp->error = -84; return; }
        sha256_bytes(g_stage_buf + used + row->length, row->length, digest);
        if (!mem_eq(digest, row->after_sha, 32)) { resp->error = -84; return; }
        used += 2 * row->length;
    }
    if (used != stage_bytes) { resp->error = -22; return; }
    resp->flags |= 1; /* staged ok */

    /* 2. Verify p1 unmounted & open /dev/cnflasha1 O_RDWR|O_EXCL */
    r = check_p1_unmounted();
    if (r) { resp->error = r; return; }

    char pbuf[256];
    i64 dev = sys_open(PATH_MAP("/dev/cnflasha1", pbuf),
                       A64_O_CLOEXEC | A64_O_NOFOLLOW | A64_O_RDWR | A64_O_EXCL, 0);
    if (dev < 0) { resp->error = dev; return; }
    resp->flags |= 2; /* open exclusive */

    u64 total = 0;
    r = get_block_size(dev, &total, 1);
    if (r || total != P1_PARTITION_BYTES) {
        sys_close(dev);
        resp->error = r ? r : -22;
        return;
    }
    resp->total_size = total;

    /* 3. Verify full pre-write SHA-256 */
    r = sha256_fd(dev, P1_PARTITION_BYTES, resp->sha_a);
    if (r || !mem_eq(resp->sha_a, req->sha_b, 32)) {
        sys_close(dev);
        resp->error = r ? r : -84;
        return;
    }
    resp->flags |= 4; /* pre-hash ok */

    r = check_p1_unmounted();
    if (r) { sys_close(dev); resp->error = r; return; }

    /* 4. Apply diff windows with per-window before/after checks */
    u32 attempted = 0;
    for (u32 i = 0; i < (u32)nrows; i++) {
        struct p1_window_row *row = &g_rows[i];
        const u8 *bef = g_stage_buf + g_packet_off[i];
        const u8 *aft = bef + row->length;
        r = pread_exact(dev, g_io_buf, row->length, row->offset);
        if (r) goto fail_rollback;
        if (!mem_eq(g_io_buf, bef, row->length)) { r = -84; goto fail_rollback; }
        attempted = i + 1;
        r = pwrite_exact(dev, aft, row->length, row->offset, &resp->extra1, &resp->extra2);
        if (r) goto fail_rollback;
        r = pread_exact(dev, g_io_buf, row->length, row->offset);
        if (r) goto fail_rollback;
        if (!mem_eq(g_io_buf, aft, row->length)) { r = -84; goto fail_rollback; }
    }

    r = sys_fsync(dev);
    if (r) goto fail_rollback;
    sys_sync();

    /* 5. Verify full post-write SHA-256 */
    r = sha256_fd(dev, P1_PARTITION_BYTES, resp->sha_b);
    if (r) goto fail_rollback;
    if (!mem_eq(resp->sha_b, req->sha_c, 32)) { r = -84; goto fail_rollback; }
    resp->flags |= 8; /* post-hash verified */

    i64 c = sys_close(dev);
    cleanup_p1_staged((u32)nrows);
    resp->error = c;
    return;

fail_rollback:
    if (attempted) {
        i64 rb_err = 0;
        for (u32 j = attempted; j > 0; j--) {
            u32 idx = j - 1;
            const u8 *bef = g_stage_buf + g_packet_off[idx];
            i64 rr = pwrite_exact(dev, bef, g_rows[idx].length, g_rows[idx].offset, &resp->extra1, &resp->extra2);
            if (rr && !rb_err) rb_err = rr;
        }
        i64 fsr = sys_fsync(dev);
        if (fsr && !rb_err) rb_err = fsr;
        i64 hr = sha256_fd(dev, P1_PARTITION_BYTES, resp->sha_b);
        if (hr && !rb_err) rb_err = hr;
        if (!rb_err && !mem_eq(resp->sha_b, req->sha_b, 32)) rb_err = -84;
        resp->rollback = rb_err ? 2 : 1;
    }
    sys_close(dev);
    cleanup_p1_staged((u32)nrows);
    resp->error = r;
}

static int is_external_card_dev(const char *dev) {
    return str_starts_with(dev, "/dev/mmc") ||
           str_starts_with(dev, "/dev/nvme") ||
           str_starts_with(dev, "/dev/sd");
}

static int is_card_fstype(const char *fs, u64 len) {
    return (len == 4 && mem_eq(fs, "vfat", 4)) ||
           (len == 5 && mem_eq(fs, "exfat", 5)) ||
           (len == 6 && mem_eq(fs, "texfat", 6)) ||
           (len == 5 && mem_eq(fs, "sdfat", 5)) ||
           (len == 5 && mem_eq(fs, "msdos", 5));
}

/* Find already-mounted rw SD/CFexpress card mountpoint from /proc/self/mounts. */
static int find_mounted_sd(char *mp_out, u64 cap) {
    char pbuf[256];
    i64 n = read_file_all(PATH_MAP("/proc/self/mounts", pbuf), g_mounts_buf, sizeof(g_mounts_buf));
    if (n <= 0) return -19;
    u64 at = 0;
    while (at < (u64)n) {
        u64 end = at;
        while (end < (u64)n && g_mounts_buf[end] != '\n') end++;
        u64 p = at, fs[4], fl[4];
        int ok = 1;
        for (int k = 0; k < 4; k++) {
            while (p < end && g_mounts_buf[p] == ' ') p++;
            fs[k] = p;
            while (p < end && g_mounts_buf[p] != ' ') p++;
            fl[k] = p - fs[k];
            if (fl[k] == 0) { ok = 0; break; }
        }
        if (ok && fl[0] < 64 && fl[1] < cap && is_card_fstype((const char *)(g_mounts_buf + fs[2]), fl[2])) {
            char dev[64];
            mem_copy(dev, g_mounts_buf + fs[0], fl[0]);
            dev[fl[0]] = 0;
            if (is_external_card_dev(dev)) {
                /* Check rw option */
                int is_rw = 0;
                u64 o = fs[3], oe = fs[3] + fl[3];
                while (o < oe) {
                    u64 c = o;
                    while (c < oe && g_mounts_buf[c] != ',') c++;
                    if (c - o == 2 && g_mounts_buf[o] == 'r' && g_mounts_buf[o + 1] == 'w') { is_rw = 1; break; }
                    o = c + 1;
                }
                if (is_rw) {
                    mem_copy(mp_out, g_mounts_buf + fs[1], fl[1]);
                    mp_out[fl[1]] = 0;
                    return 0;
                }
            }
        }
        at = end + 1;
    }
    return -19;
}

/* Try mounting first discovered SD/CFexpress partition from /proc/partitions onto sd_mnt. */
static int try_mount_sd_partition(const char *sd_mnt, char *dev_used, u64 dev_cap) {
    static const char *const fs_list[] = { "exfat", "texfat", "sdfat", "vfat" };
    char pbuf[256];
    i64 n = read_file_all(PATH_MAP("/proc/partitions", pbuf), g_mounts_buf, sizeof(g_mounts_buf));
    if (n <= 0) return -19;
    sys_mkdirat(sd_mnt, 0700);

    /* Two passes: pass 0 = numbered partitions (e.g. mmcaa1, nvme0n1p1), pass 1 = whole devices */
    for (int pass = 0; pass < 2; pass++) {
        u64 at = 0;
        while (at < (u64)n) {
            u64 end = at;
            while (end < (u64)n && g_mounts_buf[end] != '\n') end++;
            /* Parse last whitespace-delimited token = device name */
            u64 p = end;
            while (p > at && (g_mounts_buf[p - 1] == ' ' || g_mounts_buf[p - 1] == '\t' || g_mounts_buf[p - 1] == '\r')) p--;
            u64 tok_end = p;
            while (p > at && g_mounts_buf[p - 1] != ' ' && g_mounts_buf[p - 1] != '\t') p--;
            u64 len = tok_end - p;
            if (len > 2 && len < 24) {
                char nm[32];
                mem_copy(nm, g_mounts_buf + p, len);
                nm[len] = 0;
                int is_ext = str_starts_with(nm, "mmc") || str_starts_with(nm, "nvme") || str_starts_with(nm, "sd");
                if (is_ext && !str_starts_with(nm, "nflash") && !str_starts_with(nm, "cnflash")) {
                    int has_part_digit = (nm[len - 1] >= '0' && nm[len - 1] <= '9');
                    if ((pass == 0 && has_part_digit) || (pass == 1 && !has_part_digit)) {
                        char dev_path[64];
                        if (!join_path(dev_path, sizeof(dev_path), "/dev", nm)) {
                            for (u32 f = 0; f < 4; f++) {
                                /* MS_NOATIME (0x400) | MS_NODIRATIME (0x800) */
                                i64 mr = sys_mount(dev_path, sd_mnt, fs_list[f], 0x0c00UL, 0);
                                if (mr == 0) {
                                    u64 dl = str_len(dev_path);
                                    if (dl < dev_cap) mem_copy(dev_used, dev_path, dl + 1);
                                    return 0;
                                }
                            }
                        }
                    }
                }
            }
            at = end + 1;
        }
    }
    sys_rmdir(sd_mnt);
    return -19;
}

static void publish_progress(u32 seq, u32 stage, u64 done, u64 total, i64 err) {
    struct dump_progress pr;
    mem_zero(&pr, sizeof(pr));
    mem_copy(pr.magic, PROG_MAGIC, 8);
    pr.seq = seq;
    pr.stage = stage;
    pr.bytes_done = done;
    pr.total_bytes = total;
    pr.error = err;
    char tmp[160], dst[160];
    if (!join_path(tmp, sizeof(tmp), g_job_dir, "progress.tmp") &&
        !join_path(dst, sizeof(dst), g_job_dir, "progress")) {
        write_file_atomic(tmp, dst, &pr, sizeof(pr), 0600, 0);
    }
}

static void handle_dump_to_sd(const struct rpc_req *req, struct rpc_resp *resp) {
    if (!is_allowed_block_name(req->target)) { resp->error = -13; return; }

    char raw_dev[96], pbuf[256];
    if (join_path(raw_dev, sizeof(raw_dev), "/dev", req->target)) { resp->error = -36; return; }
    i64 src_fd = sys_open(PATH_MAP(raw_dev, pbuf), A64_OPEN_RO, 0);
    if (src_fd < 0) { resp->error = src_fd; return; }

    u64 total = 0;
    i64 r = get_block_size(src_fd, &total, 0);
    if (r || total == 0) { sys_close(src_fd); resp->error = r ? r : -22; return; }
    resp->total_size = total;

    char sd_root[160], sd_dev[64];
    sd_root[0] = 0;
    sd_dev[0] = 0;
    int we_mounted = 0;

    if (find_mounted_sd(sd_root, sizeof(sd_root)) != 0) {
        if (join_path(sd_root, sizeof(sd_root), g_job_dir, "sd_mnt")) {
            sys_close(src_fd); resp->error = -36; return;
        }
        if (try_mount_sd_partition(sd_root, sd_dev, sizeof(sd_dev)) != 0) {
            sys_close(src_fd);
            resp->error = -19; /* ENODEV: no writable SD card found */
            return;
        }
        we_mounted = 1;
    }

    char sd_mapped[256];
    const char *sd_base = we_mounted ? sd_root : PATH_MAP(sd_root, sd_mapped);
    publish_progress(req->seq, 1, 0, total, 0);

    /* Verify free space on SD card >= total + 4 MiB */
    struct a64_statfs sfs;
    if (!sys_statfs(sd_base, &sfs) && sfs.f_bsize > 0) {
        u64 avail = (u64)sfs.f_bsize * (u64)sfs.f_bavail;
        if (avail < total + 4UL * 1024UL * 1024UL) {
            r = -28; /* ENOSPC */
            goto cleanup_sd;
        }
    }

    char backup_dir[256], dst_tmp[300], dst_final[300], sha_path[300], fname[64], fname_tmp[72], fname_sha[72];
    if (join_path(backup_dir, sizeof(backup_dir), sd_base, "A7IV_BACKUP")) { r = -36; goto cleanup_sd; }
    i64 mdr = sys_mkdirat(backup_dir, 0755);
    if (mdr && mdr != -17) { r = mdr; goto cleanup_sd; }

    /* Build filenames: <target>.bin, <target>.bin.tmp, <target>.sha256 */
    u64 tl = str_len(req->target);
    mem_copy(fname, req->target, tl); mem_copy(fname + tl, ".bin", 5);
    mem_copy(fname_tmp, req->target, tl); mem_copy(fname_tmp + tl, ".bin.tmp", 9);
    mem_copy(fname_sha, req->target, tl); mem_copy(fname_sha + tl, ".sha256", 8);

    if (join_path(dst_tmp, sizeof(dst_tmp), backup_dir, fname_tmp) ||
        join_path(dst_final, sizeof(dst_final), backup_dir, fname) ||
        join_path(sha_path, sizeof(sha_path), backup_dir, fname_sha)) {
        r = -36;
        goto cleanup_sd;
    }

    sys_unlink(dst_tmp);
    i64 out_fd = sys_open(dst_tmp, A64_OPEN_TRUNC, 0644);
    if (out_fd < 0) { r = out_fd; goto cleanup_sd; }

    struct sha256_ctx ctx;
    sha256_init(&ctx);
    u64 done = 0;
    u64 last_report = 0;
    while (done < total) {
        u64 n = total - done;
        if (n > READ_CHUNK_MAX) n = READ_CHUNK_MAX;
        r = pread_exact(src_fd, g_chunk_buf, n, done);
        if (r) { sys_close(out_fd); sys_unlink(dst_tmp); goto cleanup_sd; }
        r = write_all_fd(out_fd, g_chunk_buf, n);
        if (r) { sys_close(out_fd); sys_unlink(dst_tmp); goto cleanup_sd; }
        sha256_update(&ctx, g_chunk_buf, n);
        done += n;
        if (done - last_report >= 1024UL * 1024UL || done == total) {
            publish_progress(req->seq, 2, done, total, 0);
            last_report = done;
        }
    }

    publish_progress(req->seq, 3, done, total, 0);
    r = sys_fsync(out_fd);
    i64 oc = sys_close(out_fd);
    if (r || oc) { sys_unlink(dst_tmp); r = r ? r : oc; goto cleanup_sd; }

    r = sys_rename(dst_tmp, dst_final);
    if (r) { sys_unlink(dst_tmp); goto cleanup_sd; }

    sha256_final(&ctx, resp->sha_a);

    /* Write <target>.sha256 sidecar */
    char sha_line[128];
    fmt_hex(sha_line, resp->sha_a, 32);
    sha_line[64] = ' '; sha_line[65] = ' ';
    u64 flen = str_len(fname);
    mem_copy(sha_line + 66, fname, flen);
    sha_line[66 + flen] = '\n';
    i64 sfd = sys_open(sha_path, A64_OPEN_TRUNC, 0644);
    if (sfd >= 0) {
        write_all_fd(sfd, sha_line, 67 + flen);
        sys_fsync(sfd);
        sys_close(sfd);
    }
    sys_sync();

    /* Publish logical SD path in out.bin (without overwriting resp->sha_a) */
    char rel_info[160];
    const char *pfx = "SD:/A7IV_BACKUP/";
    u64 pl = str_len(pfx);
    mem_copy(rel_info, pfx, pl);
    mem_copy(rel_info + pl, fname, flen);
    rel_info[pl + flen] = 0;
    char otmp[160], odst[160];
    if (!join_path(otmp, sizeof(otmp), g_job_dir, "out.tmp") &&
        !join_path(odst, sizeof(odst), g_job_dir, "out.bin")) {
        write_file_atomic(otmp, odst, rel_info, pl + flen, 0600, 0);
        resp->data_len = pl + flen;
    }

    resp->extra1 = (i64)done;
    resp->flags = we_mounted ? 2 : 1;
    publish_progress(req->seq, 4, done, total, 0);
    r = 0;

cleanup_sd:
    sys_close(src_fd);
    if (we_mounted) {
        sys_sync();
        sys_umount2(sd_root, 0);
        sys_rmdir(sd_root);
    }
    if (r) publish_progress(req->seq, 90, 0, total, r);
    resp->error = r;
}

static void cleanup_job_dir(void) {
    static const char *const names[] = {
        "worker", "launch", "ready", "ready.tmp", "exec_failure",
        "req", "resp", "resp.tmp", "out.bin", "out.tmp",
        "progress", "progress.tmp", "p1_table"
    };
    char p[160];
    for (u32 i = 0; i < sizeof(names) / sizeof(names[0]); i++) {
        if (!join_path(p, sizeof(p), g_job_dir, names[i])) sys_unlink(p);
    }
    sys_rmdir(g_job_dir);
}

__attribute__((used))
void worker_main(u64 *sp) {
    u64 argc = sp[0];
    const char **argv = (const char **)(sp + 1);

#ifndef A7IV_TEST_MODE
    for (i64 fd = 0; fd < 4096; fd++) sys_close(fd);
#endif

    if (argc < 5) sys_exit(2);
    if (parse_u64_dec(argv[1], &g_loader_pid)) sys_exit(3);
    u64 dir_len = str_len(argv[2]);
    if (dir_len == 0 || dir_len >= sizeof(g_job_dir)) sys_exit(4);
    mem_copy(g_job_dir, argv[2], dir_len + 1);
    if (parse_hex(argv[3], g_nonce, 16)) sys_exit(5);
    if (parse_u64_dec(argv[4], &g_idle_timeout) || g_idle_timeout == 0 || g_idle_timeout > 3600) {
        g_idle_timeout = 600;
    }
#ifdef A7IV_TEST_MODE
    if (argc >= 6 && str_len(argv[5]) < sizeof(g_test_root)) {
        mem_copy(g_test_root, argv[5], str_len(argv[5]) + 1);
    }
#endif

    /* Wait briefly for double-fork reparenting to PID 1 */
    i64 ppid = sys_getppid();
#ifndef A7IV_TEST_MODE
    for (u32 i = 0; ppid != 1 && i < 100; i++) {
        sys_nanosleep(0, 1000000);
        ppid = sys_getppid();
    }
#endif

    char wp[160];
    if (!join_path(wp, sizeof(wp), g_job_dir, "worker")) sys_unlink(wp);

    struct ready_record ready;
    mem_zero(&ready, sizeof(ready));
    mem_copy(ready.magic, READY_MAGIC, 8);
    mem_copy(ready.nonce, g_nonce, 16);
    ready.version = 1;
    ready.euid = sys_geteuid();
    ready.pid = sys_getpid();
    ready.ppid = ppid;
    ready.loader_pid = (i64)g_loader_pid;

    char pbuf[256];
    struct a64_statfs fs;
    i64 fsr = sys_statfs(PATH_MAP("/tmp_wbshd", pbuf), &fs);
    if (!fsr) ready.fs_avail = (i64)((u64)fs.f_bsize * (u64)fs.f_bavail);

    u8 d4[4];
    i64 dn = read_file_all(PATH_MAP("/setting/updater/dat4", pbuf), d4, sizeof(d4));
    if (dn == 2 && is_valid_bcd_version(d4)) {
        ready.dat4[0] = d4[0];
        ready.dat4[1] = d4[1];
        ready.dat4_ok = 1;
    }
    ready.p1_mounted = (check_p1_unmounted() == 0) ? 0 : 1;
    i64 p1fd = sys_open(PATH_MAP("/dev/cnflasha1", pbuf), A64_OPEN_RO, 0);
    if (p1fd >= 0) {
        get_block_size(p1fd, &ready.p1_bytes, 0);
        sys_close(p1fd);
    }

#ifndef A7IV_TEST_MODE
    if (ready.euid != 0 || ready.ppid != 1) {
        ready.error = -13;
    } else if (fsr || fs.f_type != 0x1021994L) {
        ready.error = fsr ? fsr : -22;
    }
#endif

    char rtmp[160], rdst[160];
    join_path(rtmp, sizeof(rtmp), g_job_dir, "ready.tmp");
    join_path(rdst, sizeof(rdst), g_job_dir, "ready");
    write_file_atomic(rtmp, rdst, &ready, sizeof(ready), 0600, 0);
    if (ready.error) sys_exit(1);

    /* Main RPC loop */
    char req_path[160], resp_tmp[160], resp_dst[160];
    join_path(req_path, sizeof(req_path), g_job_dir, "req");
    join_path(resp_tmp, sizeof(resp_tmp), g_job_dir, "resp.tmp");
    join_path(resp_dst, sizeof(resp_dst), g_job_dir, "resp");

    u32 expected_seq = 1;
    u32 partial_tries = 0;
    i64 last_active = sys_clock_mono_sec();
    for (;;) {
        struct rpc_req req;
        i64 rn = read_file_all(req_path, (u8 *)&req, sizeof(req));
        if (rn == -2) {
            partial_tries = 0;
            i64 now = sys_clock_mono_sec();
            if (now >= 0 && last_active >= 0 && (u64)(now - last_active) >= g_idle_timeout) {
                break;
            }
            /* Fast 2 ms poll right after activity for snappy streaming, 20 ms when idle */
            i64 sleep_ns = (now >= 0 && last_active >= 0 && (now - last_active) <= 2) ? 2000000 : 20000000;
            sys_nanosleep(0, sleep_ns);
            continue;
        }
        /* Jiritsu SET_FILE2 creates/truncates req before writing its 256 bytes (non-atomic).
         * Wait briefly without unlinking until all 256 bytes and end_magic "A7IVEND1" land. */
        if (rn >= 0 && (rn < (i64)sizeof(req) || !mem_eq(req.end_magic, REQ_END_MAGIC, 8))) {
            if (++partial_tries <= 50) {
                sys_nanosleep(0, 2000000); /* 2 ms */
                continue;
            }
        }
        partial_tries = 0;
        /* Unlink req only once complete (or persistently corrupt > 100 ms) */
        sys_unlink(req_path);
        last_active = sys_clock_mono_sec();

        struct rpc_resp resp;
        mem_zero(&resp, sizeof(resp));
        mem_copy(resp.magic, RESP_MAGIC, 8);
        mem_copy(resp.nonce, g_nonce, 16);

        if (rn != (i64)sizeof(req) ||
            !mem_eq(req.magic, REQ_MAGIC, 8) ||
            !mem_eq(req.end_magic, REQ_END_MAGIC, 8) ||
            !mem_eq(req.nonce, g_nonce, 16) ||
            req.seq != expected_seq) {
            resp.seq = (rn == (i64)sizeof(req)) ? req.seq : 0;
            resp.op  = (rn == (i64)sizeof(req)) ? req.op  : 0;
            resp.error = -84;
            write_file_atomic(resp_tmp, resp_dst, &resp, sizeof(resp), 0600, 0);
            continue;
        }

        resp.seq = req.seq;
        resp.op  = req.op;
        expected_seq++;

        /* Ensure target string is NUL-terminated */
        req.target[sizeof(req.target) - 1] = 0;

        int exit_now = 0;
        switch (req.op) {
            case OP_PING:            handle_ping(&resp); break;
            case OP_LIST_PARTITIONS: handle_list_partitions(&resp); break;
            case OP_READ_BLOCK:      handle_read_block(&req, &resp); break;
            case OP_HASH_BLOCK:      handle_hash_block(&req, &resp); break;
            case OP_WRITE_DAT4:      handle_write_dat4(&req, &resp); break;
            case OP_P1_COMMIT:       handle_p1_commit(&req, &resp); break;
            case OP_DUMP_TO_SD:      handle_dump_to_sd(&req, &resp); break;
            case OP_EXIT:            resp.error = 0; exit_now = 1; break;
            default:                 resp.error = -38; break;
        }

        write_file_atomic(resp_tmp, resp_dst, &resp, sizeof(resp), 0600, 0);
        if (exit_now) {
            /* Give host brief time to read final resp before cleanup */
            sys_nanosleep(0, 200000000);
            break;
        }
    }

    cleanup_job_dir();
    sys_exit(0);
}

__asm__(
    ".section .text._start, \"ax\", %progbits\n"
    ".global _start\n"
    ".type _start, %function\n"
    "_start:\n"
    "  mov x0, sp\n"
    "  bl worker_main\n"
    "  mov x0, #127\n"
    "  mov x8, #94\n"
    "  svc #0\n"
    ".size _start, . - _start\n"
);
