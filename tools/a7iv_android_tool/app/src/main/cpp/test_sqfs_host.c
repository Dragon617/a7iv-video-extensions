#include "sqfs_core.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
    if (argc < 4) {
        fprintf(stderr, "Usage: %s <src_initrd> <dst_initrd> <target_rel_path>\n", argv[0]);
        return 2;
    }
    const char *src = argv[1];
    const char *dst = argv[2];
    const char *rel = argv[3];
    char err[512] = {0};

    uint8_t *orig = NULL;
    size_t orig_len = 0;
    if (a7iv_sqfs_read_file(src, rel, &orig, &orig_len, err, sizeof(err)) != 0) {
        fprintf(stderr, "FAIL read %s: %s\n", rel, err);
        return 1;
    }
    printf("[PASS] Read %s (%zu bytes)\n", rel, orig_len);

    /* Modify 4 bytes inside a copy and run full patch + built-in roundtrip check */
    uint8_t *mod = (uint8_t *)malloc(orig_len ? orig_len : 1);
    memcpy(mod, orig, orig_len);
    if (orig_len >= 4) {
        mod[0] ^= 0xFF;
        mod[1] ^= 0x55;
    }

    const char *paths[1] = { rel };
    const uint8_t *datas[1] = { mod };
    const size_t lens[1] = { orig_len };
    if (a7iv_sqfs_patch_initrd(src, dst, paths, datas, lens, 1, err, sizeof(err)) != 0) {
        fprintf(stderr, "FAIL patch+roundtrip: %s\n", err);
        free(orig); free(mod);
        return 1;
    }
    printf("[PASS] Patched & full roundtrip tree/metadata/byte verified -> %s\n", dst);

    uint8_t *rb = NULL;
    size_t rb_len = 0;
    if (a7iv_sqfs_read_file(dst, rel, &rb, &rb_len, err, sizeof(err)) != 0) {
        fprintf(stderr, "FAIL readback: %s\n", err);
        free(orig); free(mod);
        return 1;
    }
    if (rb_len != orig_len || memcmp(rb, mod, orig_len) != 0) {
        fprintf(stderr, "FAIL readback content mismatch\n");
        free(orig); free(mod); free(rb);
        return 1;
    }
    printf("[PASS] Independent readback matches patched bytes (%zu bytes)\n", rb_len);
    free(orig); free(mod); free(rb);
    return 0;
}
