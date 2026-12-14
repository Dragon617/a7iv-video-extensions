#!/usr/bin/env python3
"""Modify ILCE-7M4 report version (/setting/updater/dat4) and updater signing trust (/dev/nflasha1) over SSH.

Features:
  - inspect     : Read-only check of report version (nflasha2/updater/dat4) and updater signature
                  key & verifyKey patch state (nflasha1/boot/initrd.img + p1chksum).
  - set-version : Safely update /setting/updater/dat4 (2-byte BCD, e.g. 6.01 / 6.02 / 0.00).
  - set-sig     : Unlock updater or switch RSA-2048 signing public key on /dev/nflasha1
                  (supports both official->unlocked and unlocked->new-key transitions, as well
                  as --restore-initrd for restoring a verified official initrd.img).
  - apply       : Perform version and/or signature updates in a single SSH session.

Safety boundaries:
  - Never dd-overwrites mounted /dev/nflasha2; updates /setting/updater/dat4 through VFAT + atomic mv.
  - Refuses to touch /dev/nflasha1 if already mounted; mounts temporarily with Sony VFAT options,
    always unmounts in finally.
  - Saves pre-change snapshots and receipts under state/ssh-maintain/<timestamp>/.
  - Verifies SquashFS round-trip (file data + POSIX metadata) before upload, and performs full
    SFTP readback SHA-256 verification after every write.
  - Offline --dry-run / unit tests never connect to a camera.
"""
from __future__ import annotations

import argparse
import base64
import copy
from datetime import datetime
import getpass
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import struct
import sys
import tarfile
import tempfile
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def _discover_erlla_repo() -> Path:
    env_repo = os.environ.get("A7M4_ERLLA_REPO")
    candidates = [
        Path(env_repo) if env_repo else None,
        ROOT / "third_party/sony-a7m4-custom-firmware",
        ROOT / "third_party/sony-a7m4-custom-firmware-build",
        ROOT.parent / "sony-a7m4-custom-firmware",
        ROOT.parent / "third_party/sony-a7m4-custom-firmware-build",
    ]
    for cand in candidates:
        if cand is not None and (cand / "a7m4").is_dir():
            return cand
    return Path(env_repo) if env_repo else (ROOT / "third_party/sony-a7m4-custom-firmware")


VENDOR = _discover_erlla_repo()
for extra in (ROOT / "build/host-deps", ROOT.parent / "build/host-deps", VENDOR):
    if extra.is_dir() and str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

try:
    from a7m4.common import Assets, ToolError, digest, require, run  # noqa: E402
    from a7m4.patching import (  # noqa: E402
        KEY_PATH,
        LIBS,
        STUB,
        elf_function,
        patch_library,
        profiles,
        public_key,
    )
except ModuleNotFoundError as exc:
    raise SystemExit(
        "Missing upstream 'a7m4' helper module. Clone Erlla/sony-a7m4-custom-firmware "
        "(pinned commit 79c3663b1ac4fda98047c2c4f5769b9d60d25920) and set A7M4_ERLLA_REPO "
        "(or PYTHONPATH) to that directory."
    ) from exc

DEFAULT_PUBLIC_KEY = VENDOR / "keys/published/A7M4_updater_public.pem"
PROJECT_PUBLIC_SHA = "eed3fd52e3adc60ef13b584bc0b50345ee96639be81efa02e0031a6eccc65e76"
HOST_KEY_PATH = ROOT / "state/ssh/ssh_host_ecdsa_key.pub"
KNOWN_HOSTS_PATH = ROOT / "state/ssh/known_hosts"
BACKUP_ROOT = ROOT / "state/ssh-maintain"

SETTING_MOUNT = "/setting"
DAT4_PATH = "/setting/updater/dat4"
DAT4_NEW_PATH = "/setting/updater/dat4.new"
P1_DEV = "/dev/nflasha1"
P1_MOUNT = "/tmp_wbshd/.a7m4_p1_mnt"
P1_STAGE = "/tmp_wbshd/.a7m4_p1_stage"
P1_VFAT_OPTS_RO = "ro,nodiratime,noatime,posix_attr,shortname=mixed"
P1_VFAT_OPTS_RW = "rw,nodiratime,noatime,sync,posix_attr,shortname=mixed"


# ---------------------------------------------------------------------------
# Version BCD helpers
# ---------------------------------------------------------------------------

def decode_version_bytes(raw: bytes) -> str:
    require(len(raw) == 2, "VERSION", f"dat4 must be exactly 2 bytes, got {len(raw)}")
    require(
        all((b >> 4) <= 9 and (b & 0x0F) <= 9 for b in raw),
        "VERSION",
        f"dat4 contains invalid BCD bytes: {raw.hex()}",
    )
    minor, major = ((b >> 4) * 10 + (b & 0x0F) for b in raw)
    return f"{major}.{minor:02d}"


def encode_version_bytes(value: str) -> bytes:
    require(
        isinstance(value, str) and bool(re.fullmatch(r"[0-9]\.[0-9]{2}", value)),
        "VERSION",
        "Version must be X.YY with major 0..9 (e.g. 6.01, 6.02, 0.00)",
    )
    major, minor = map(int, value.split("."))
    encoded = bytes([((minor // 10) << 4) | (minor % 10), major])
    require(decode_version_bytes(encoded) == value, "VERSION", "Version round-trip check failed")
    return encoded


# ---------------------------------------------------------------------------
# SquashFS initrd & p1chksum helpers (offline, host-side)
# ---------------------------------------------------------------------------

def _tar_name(name: str) -> str:
    name = name.removeprefix("./")
    require(
        not name.startswith("/") and ".." not in PurePosixPath(name).parts,
        "TAR",
        f"Unsafe archive member path: {name}",
    )
    return name.rstrip("/")


def _initrd_to_tar(initrd_bytes: bytes, temp_dir: str, assets: Assets) -> tuple[int, int]:
    require(
        initrd_bytes[:4] == b"hsqs" and len(initrd_bytes) >= 96,
        "SQUASHFS",
        "Expected SquashFS initrd.img (missing hsqs magic)",
    )
    block = struct.unpack_from("<I", initrd_bytes, 12)[0]
    compression, _, flags, _, major, minor = struct.unpack_from("<6H", initrd_bytes, 20)
    require(
        compression == 1 and (major, minor) == (4, 0) and 4096 <= block <= 1048576 and (block & (block - 1)) == 0,
        "SQUASHFS",
        "Unsupported SquashFS format (requires v4 gzip)",
    )
    require(
        struct.unpack_from("<Q", initrd_bytes, 56)[0] == 0xFFFFFFFFFFFFFFFF,
        "SQUASHFS_XATTR",
        "SquashFS extended attributes require a separately reviewed path",
    )
    Path(temp_dir, "initrd.img").write_bytes(initrd_bytes)
    with Path(temp_dir, "original.tar").open("wb") as stream:
        run([assets.get("squashfs/sqfs2tar.exe"), "initrd.img"], cwd=temp_dir, stdout=stream)
    return block, flags


def _tar_inventory(tar_path: Path) -> dict[str, tuple[Any, ...]]:
    entries: dict[str, tuple[Any, ...]] = {}
    with tarfile.open(tar_path) as tf:
        for m in tf:
            name = _tar_name(m.name)
            require(name not in entries, "TAR", f"Duplicate tar member: {name}")
            content = tf.extractfile(m).read() if m.isfile() else None
            entries[name] = (
                m.mode,
                m.uid,
                m.gid,
                m.mtime,
                m.type,
                m.linkname,
                m.devmajor,
                m.devminor,
                m.pax_headers,
                digest(content) if content is not None else None,
            )
    return entries


def inspect_initrd(initrd_bytes: bytes, assets: Assets | None = None) -> dict[str, Any]:
    assets = assets or Assets()
    prof = profiles()
    with tempfile.TemporaryDirectory(prefix="a7m4-ssh-inspect-") as temp:
        _initrd_to_tar(initrd_bytes, temp, assets)
        with tarfile.open(Path(temp, "original.tar")) as archive:
            members: dict[str, tarfile.TarInfo] = {}
            for m in archive:
                name = _tar_name(m.name)
                require(name not in members, "TAR", f"Duplicate archive member: {name}")
                members[name] = m
            wanted = [KEY_PATH] + ["usr/lib/" + n for n in LIBS]
            data: dict[str, bytes] = {}
            for name in wanted:
                m = members.get(name)
                require(
                    m is not None and m.isfile() and 0 < m.size < 8 * 1024 * 1024,
                    "UPDATER",
                    f"Missing or invalid updater file in initrd: {name}",
                )
                extracted = archive.extractfile(m)
                require(extracted is not None, "UPDATER", f"Failed to read {name}")
                data[name] = extracted.read()

    _, fingerprint = public_key(data[KEY_PATH])
    all_official_libs = True
    all_patched_libs = True
    details: list[dict[str, Any]] = []
    for name in LIBS:
        content = data["usr/lib/" + name]
        off, size = elf_function(content)
        fn_sha = digest(content[off : off + size])
        supported_official = fn_sha in prof["functions"].get(name, [])
        is_patched = content[off : off + 8] == STUB
        all_official_libs &= supported_official
        all_patched_libs &= is_patched
        details.append(
            {
                "library": name,
                "supported_official": supported_official,
                "patched": is_patched,
                "offset": hex(off),
                "size": size,
            }
        )

    is_official_key = fingerprint in prof["official_keys"]
    return {
        "key_fingerprint": fingerprint,
        "is_official_key": is_official_key,
        "is_project_key": fingerprint == PROJECT_PUBLIC_SHA,
        "official": is_official_key and all_official_libs,
        "unlocked": (not is_official_key) and all_patched_libs,
        "all_libs_patched": all_patched_libs,
        "all_libs_official": all_official_libs,
        "libraries": details,
        "initrd_size": len(initrd_bytes),
        "initrd_sha256": digest(initrd_bytes),
        "initrd_md5": hashlib.md5(initrd_bytes).hexdigest(),
    }


def update_p1chksum(p1chksum_bytes: bytes, old_initrd: bytes, new_initrd: bytes) -> bytes:
    old_md5 = hashlib.md5(old_initrd).hexdigest().encode("ascii")
    new_md5 = hashlib.md5(new_initrd).hexdigest().encode("ascii")
    count = p1chksum_bytes.count(old_md5)
    require(
        count == 1,
        "CHECKSUM",
        f"Expected initrd MD5 ({old_md5.decode()}) exactly once in p1chksum, found {count}",
    )
    updated = p1chksum_bytes.replace(old_md5, new_md5, 1)
    require(updated.count(new_md5) == 1, "CHECKSUM", "Updated p1chksum verification failed")
    return updated


def patch_initrd_signing_key(
    initrd_bytes: bytes,
    public_pem: bytes,
    assets: Assets | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Patch initrd.img to trust `public_pem`.

    Supports both:
      - Unmodified official initrd -> patches all 4 verifyKey libraries + replaces key
      - Already-unlocked initrd (4 libs already patched with STUB) -> replaces key only
    """
    assets = assets or Assets()
    normalized, target_fp = public_key(public_pem)
    require(
        target_fp not in profiles()["official_keys"],
        "KEY",
        "Supply a custom RSA-2048 public key; use --restore-initrd to restore official Sony updater",
    )

    before = inspect_initrd(initrd_bytes, assets)
    if before["key_fingerprint"] == target_fp and before["all_libs_patched"]:
        return initrd_bytes, {
            "mode": "no_change",
            "before": before,
            "after": before,
            "public_key_fingerprint": target_fp,
            "libraries": [],
        }

    require(
        before["all_libs_official"] or before["all_libs_patched"],
        "UNSUPPORTED_UPDATER",
        "Current updater libraries are neither verified official nor cleanly patched; refusing to modify",
    )

    evidence: list[dict[str, Any]] = []
    lib_targets = {"usr/lib/" + n: n for n in LIBS}
    with tempfile.TemporaryDirectory(prefix="a7m4-ssh-patch-") as temp:
        block, flags = _initrd_to_tar(initrd_bytes, temp, assets)
        with tarfile.open(Path(temp, "original.tar")) as src, tarfile.open(
            Path(temp, "modified.tar"), "w", format=tarfile.PAX_FORMAT
        ) as dst:
            for item in src:
                name = _tar_name(item.name)
                data = src.extractfile(item).read() if item.isfile() else None
                if name in lib_targets:
                    require(data is not None, "UPDATER", f"Library {name} is not a regular file")
                    lib_name = lib_targets[name]
                    off, size = elf_function(data)
                    if data[off : off + 8] == STUB:
                        evidence.append(
                            {
                                "library": lib_name,
                                "action": "already_patched",
                                "offset": off,
                                "size": size,
                            }
                        )
                    else:
                        data, info = patch_library(data, lib_name)
                        info["action"] = "patched"
                        evidence.append(info)
                elif name == KEY_PATH:
                    data = normalized
                member = copy.copy(item)
                if data is not None:
                    member.size = len(data)
                dst.addfile(member, io.BytesIO(data) if data is not None else None)

        require(len(evidence) == 4, "PATCH", f"Expected 4 updater libraries, processed {len(evidence)}")
        args = [assets.get("squashfs/tar2sqfs.exe"), "-c", "gzip", "-b", str(block)]
        if flags & 0x80:
            args.append("--exportable")
        args.append("new.img")
        with Path(temp, "modified.tar").open("rb") as src_stream:
            run(args, cwd=temp, stdin=src_stream)
        rebuilt = Path(temp, "new.img").read_bytes()

        with Path(temp, "roundtrip.tar").open("wb") as dst_stream:
            run([assets.get("squashfs/sqfs2tar.exe"), "new.img"], cwd=temp, stdout=dst_stream)
        require(
            _tar_inventory(Path(temp, "modified.tar")) == _tar_inventory(Path(temp, "roundtrip.tar")),
            "SQUASHFS_VERIFY",
            "Rebuilt SquashFS changed file data or POSIX metadata",
        )

    after = inspect_initrd(rebuilt, assets)
    require(
        after["key_fingerprint"] == target_fp and after["all_libs_patched"],
        "SQUASHFS_VERIFY",
        "Post-build initrd verification failed",
    )
    return rebuilt, {
        "mode": "key_switch" if before["all_libs_patched"] else "unlock",
        "before": before,
        "after": after,
        "public_key_fingerprint": target_fp,
        "libraries": evidence,
    }


# ---------------------------------------------------------------------------
# SSH / SFTP transport helpers
# ---------------------------------------------------------------------------

def _parse_host_env() -> tuple[str | None, str]:
    raw = os.environ.get("A7M4_SSH_HOST") or os.environ.get("A7M4_SSH") or ""
    raw = raw.strip()
    if not raw:
        return None, "service"
    if "@" in raw:
        user, host = raw.split("@", 1)
        return host.strip() or None, user.strip() or "service"
    return raw, "service"


class _AcceptNewKnownHostsPolicy:
    """Reject changed host keys; accept and persist new keys to known_hosts."""

    def __init__(self, known_hosts_path: Path):
        self.known_hosts_path = known_hosts_path

    def missing_host_key(self, client: Any, hostname: str, key: Any) -> None:
        fp = hashlib.sha256(key.asbytes()).hexdigest()[:16]
        print(f"[SSH] Accepting new host key for {hostname} ({key.get_name()}, sha256={fp}...)")
        self.known_hosts_path.parent.mkdir(parents=True, exist_ok=True)
        client.get_host_keys().add(hostname, key.get_name(), key)
        client.get_host_keys().save(str(self.known_hosts_path))


def open_ssh(
    host: str,
    port: int,
    user: str,
    key_path: Path | None = None,
    host_key_path: Path | None = None,
    timeout: float = 12.0,
):
    import paramiko

    ssh = paramiko.SSHClient()
    known_hosts = Path(os.environ.get("A7M4_KNOWN_HOSTS", str(KNOWN_HOSTS_PATH)))
    if known_hosts.is_file():
        ssh.load_host_keys(str(known_hosts))

    host_label = host if port == 22 else f"[{host}]:{port}"
    pinned_key = host_key_path or (HOST_KEY_PATH if HOST_KEY_PATH.is_file() else None)
    if pinned_key and pinned_key.is_file():
        fields = pinned_key.read_text(encoding="utf-8").strip().split()
        if len(fields) >= 2 and fields[0].startswith("ecdsa-"):
            ssh.get_host_keys().add(host_label, fields[0], paramiko.ECDSAKey(data=base64.b64decode(fields[1])))
        elif len(fields) >= 2 and fields[0] == "ssh-ed25519":
            ssh.get_host_keys().add(host_label, fields[0], paramiko.Ed25519Key(data=base64.b64decode(fields[1])))
        elif len(fields) >= 2 and fields[0] == "ssh-rsa":
            ssh.get_host_keys().add(host_label, fields[0], paramiko.RSAKey(data=base64.b64decode(fields[1])))

    ssh.set_missing_host_key_policy(_AcceptNewKnownHostsPolicy(known_hosts))

    connect_kwargs: dict[str, Any] = {
        "hostname": host,
        "port": port,
        "username": user,
        "timeout": timeout,
        "banner_timeout": timeout,
        "auth_timeout": timeout,
    }
    if key_path is not None:
        connect_kwargs["key_filename"] = str(key_path.expanduser())
        connect_kwargs["allow_agent"] = True
        connect_kwargs["look_for_keys"] = False
    else:
        password = os.environ.get("A7M4_SSH_PASSWORD") or getpass.getpass(
            f"相机 SSH 密码 ({user}@{host}:{port}，不保存)："
        )
        connect_kwargs["password"] = password
        connect_kwargs["allow_agent"] = False
        connect_kwargs["look_for_keys"] = False

    ssh.connect(**connect_kwargs)
    return ssh


def ssh_exec(ssh: Any, cmd: str, timeout: float = 60.0) -> tuple[int, str, str]:
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    rc = stdout.channel.recv_exit_status()
    return rc, out, err


def sftp_read_bytes(sftp: Any, remote_path: str) -> bytes:
    with sftp.file(remote_path, "rb") as f:
        return f.read()


def sftp_write_bytes(sftp: Any, remote_path: str, data: bytes, show_progress: bool = False) -> None:
    total = len(data)
    chunk_size = 65536
    sent = 0
    last_pct = -20
    with sftp.file(remote_path, "wb") as f:
        while sent < total:
            end = min(sent + chunk_size, total)
            f.write(data[sent:end])
            sent = end
            if show_progress and total >= 1024 * 1024:
                pct = int(sent * 100 / total)
                if pct >= last_pct + 20 or sent == total:
                    last_pct = pct
                    print(
                        f"  uploading {PurePosixPath(remote_path).name}: "
                        f"{pct:3d}% ({sent / (1024 * 1024):.1f}/{total / (1024 * 1024):.1f} MiB)",
                        flush=True,
                    )
        f.flush()


def parse_mounts(mounts_text: str) -> list[tuple[str, str, str, list[str]]]:
    rows = []
    for line in mounts_text.splitlines():
        parts = line.split()
        if len(parts) >= 4:
            rows.append((parts[0], parts[1], parts[2], parts[3].split(",")))
    return rows


def require_root_uid(sftp: Any) -> None:
    status_bytes = sftp_read_bytes(sftp, "/proc/self/status")
    require(
        bool(re.search(rb"^Uid:\s+0\s+0\s+0\s+0\s*$", status_bytes, re.M)),
        "AUTH",
        "SSH session must be UID 0 (/proc/self/status Uid is not 0 0 0 0)",
    )


def check_setting_mount(ssh: Any, require_rw: bool) -> dict[str, Any]:
    rc, out, err = ssh_exec(ssh, "cat /proc/mounts", timeout=15)
    require(rc == 0, "MOUNT", f"Failed to read /proc/mounts: {err.strip()}")
    mounts = parse_mounts(out)
    matches = [m for m in mounts if m[1] == SETTING_MOUNT]
    require(len(matches) >= 1, "MOUNT", f"{SETTING_MOUNT} is not mounted")
    dev, mp, fstype, opts = matches[-1]
    require(dev == "/dev/nflasha2", "MOUNT", f"Expected /dev/nflasha2 on {SETTING_MOUNT}, found {dev}")
    if require_rw:
        require("rw" in opts, "MOUNT", f"{SETTING_MOUNT} is not mounted rw (opts={opts})")
    return {"device": dev, "mountpoint": mp, "fstype": fstype, "options": opts}


class P1MountGuard:
    """Temporarily mount /dev/nflasha1 (refusing if already mounted) and always unmount on exit."""

    def __init__(self, ssh: Any, rw: bool = False):
        self.ssh = ssh
        self.rw = rw
        self.mounted = False

    def __enter__(self) -> str:
        rc, out, err = ssh_exec(self.ssh, "cat /proc/mounts", timeout=15)
        require(rc == 0, "MOUNT", f"Failed to read /proc/mounts: {err.strip()}")
        for dev, mp, _, _ in parse_mounts(out):
            require(
                dev != P1_DEV and mp != P1_MOUNT,
                "MOUNT_BUSY",
                f"{P1_DEV} or {P1_MOUNT} is already mounted ({dev} on {mp}); aborting to avoid conflict",
            )
        opts = P1_VFAT_OPTS_RW if self.rw else P1_VFAT_OPTS_RO
        cmd = f"mkdir -p {shlex.quote(P1_MOUNT)} && mount -t vfat -o {opts} {P1_DEV} {shlex.quote(P1_MOUNT)}"
        rc, out, err = ssh_exec(self.ssh, cmd, timeout=30)
        require(rc == 0, "MOUNT", f"Failed to mount {P1_DEV} ({opts}): {out.strip()} {err.strip()}")
        self.mounted = True
        return P1_MOUNT

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self.mounted:
            ssh_exec(
                self.ssh,
                f"sync; umount {shlex.quote(P1_MOUNT)} && rmdir {shlex.quote(P1_MOUNT)} 2>/dev/null || true",
                timeout=30,
            )
            self.mounted = False


def remote_avail_bytes(sftp: Any, path: str) -> int | None:
    """Query free bytes via SFTP statvfs extension (camera BusyBox has no `df`)."""
    statvfs_fn = getattr(sftp, "statvfs", None)
    if statvfs_fn is None:
        return None
    try:
        st = statvfs_fn(path)
        frsize = getattr(st, "f_frsize", 0) or getattr(st, "f_bsize", 0)
        bavail = getattr(st, "f_bavail", 0)
        if frsize > 0 and bavail >= 0:
            return int(frsize) * int(bavail)
    except Exception:
        return None
    return None


# ---------------------------------------------------------------------------
# High-level operations
# ---------------------------------------------------------------------------

def make_backup_dir(base: Path = BACKUP_ROOT) -> Path:
    folder = base / datetime.now().strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def op_inspect(ssh: Any, sftp: Any, assets: Assets) -> dict[str, Any]:
    setting_info = check_setting_mount(ssh, require_rw=False)
    dat4_raw = sftp_read_bytes(sftp, DAT4_PATH)
    current_version = decode_version_bytes(dat4_raw)

    with P1MountGuard(ssh, rw=False) as mnt:
        initrd_bytes = sftp_read_bytes(sftp, f"{mnt}/boot/initrd.img")
        p1chksum_bytes = sftp_read_bytes(sftp, f"{mnt}/p1chksum")
        avail_bytes = remote_avail_bytes(sftp, mnt)

    initrd_md5 = hashlib.md5(initrd_bytes).hexdigest().encode("ascii")
    p1_md5_count = p1chksum_bytes.count(initrd_md5)
    updater_info = inspect_initrd(initrd_bytes, assets)
    return {
        "version": {
            "current": current_version,
            "dat4_hex": dat4_raw.hex(),
            "setting_mount": setting_info,
        },
        "updater": {
            **updater_info,
            "p1chksum_matches_initrd_md5": p1_md5_count == 1,
            "p1_free_bytes": avail_bytes,
        },
    }


def op_set_version(
    ssh: Any,
    sftp: Any,
    target_version: str,
    *,
    backup_dir: Path,
    dry_run: bool = False,
    assume_yes: bool = False,
    confirm_fn=input,
) -> dict[str, Any]:
    new_raw = encode_version_bytes(target_version)
    check_setting_mount(ssh, require_rw=not dry_run)
    old_raw = sftp_read_bytes(sftp, DAT4_PATH)
    old_version = decode_version_bytes(old_raw)

    (backup_dir / "dat4.orig").write_bytes(old_raw)
    plan = {
        "action": "set_version",
        "path": DAT4_PATH,
        "old_version": old_version,
        "old_hex": old_raw.hex(),
        "new_version": target_version,
        "new_hex": new_raw.hex(),
        "no_change": old_raw == new_raw,
        "backup": str(backup_dir / "dat4.orig"),
    }
    if plan["no_change"]:
        return {**plan, "status": "no_change"}
    if dry_run:
        return {**plan, "status": "dry_run"}

    if not assume_yes:
        ans = confirm_fn(
            f"[确认] 修改相机版本号 {old_version} ({old_raw.hex()}) -> {target_version} ({new_raw.hex()})？输入 y/yes 继续: "
        ).strip()
        if ans.lower() not in ("y", "yes"):
            return {**plan, "status": "cancelled"}

    # Write staged file, read back to verify, then atomic mv + sync + readback.
    sftp_write_bytes(sftp, DAT4_NEW_PATH, new_raw)
    staged_rb = sftp_read_bytes(sftp, DAT4_NEW_PATH)
    require(staged_rb == new_raw, "WRITE_VERIFY", "Staged dat4.new readback mismatch")

    rc, out, err = ssh_exec(
        ssh,
        f"sync && mv -f {shlex.quote(DAT4_NEW_PATH)} {shlex.quote(DAT4_PATH)} && sync",
        timeout=30,
    )
    if rc != 0:
        ssh_exec(ssh, f"rm -f {shlex.quote(DAT4_NEW_PATH)}", timeout=10)
        raise ToolError("WRITE_ERROR", f"Atomic mv failed for dat4 (rc={rc}): {out.strip()} {err.strip()}")

    final_rb = sftp_read_bytes(sftp, DAT4_PATH)
    require(
        final_rb == new_raw and decode_version_bytes(final_rb) == target_version,
        "READBACK_MISMATCH",
        f"Post-write dat4 readback mismatch: got {final_rb.hex()}, expected {new_raw.hex()}",
    )
    return {**plan, "status": "verified", "readback_hex": final_rb.hex()}


def op_set_signature(
    ssh: Any,
    sftp: Any,
    assets: Assets,
    *,
    public_key_path: Path | None = None,
    restore_initrd_path: Path | None = None,
    backup_dir: Path,
    dry_run: bool = False,
    assume_yes: bool = False,
    confirm_fn=input,
) -> dict[str, Any]:
    require(
        (public_key_path is not None) ^ (restore_initrd_path is not None),
        "ARGS",
        "Specify exactly one of public_key_path or restore_initrd_path",
    )

    with P1MountGuard(ssh, rw=not dry_run) as mnt:
        initrd_remote = f"{mnt}/boot/initrd.img"
        sum_remote = f"{mnt}/p1chksum"
        old_initrd = sftp_read_bytes(sftp, initrd_remote)
        old_sum = sftp_read_bytes(sftp, sum_remote)
        p1_avail = remote_avail_bytes(sftp, mnt)

        (backup_dir / "initrd.img.orig").write_bytes(old_initrd)
        (backup_dir / "p1chksum.orig").write_bytes(old_sum)

        if restore_initrd_path is not None:
            new_initrd = restore_initrd_path.read_bytes()
            restored_state = inspect_initrd(new_initrd, assets)
            require(
                restored_state["official"],
                "NO_OFFICIAL_BACKUP",
                f"Restore file {restore_initrd_path} is not a verified unmodified official initrd.img",
            )
            before_state = inspect_initrd(old_initrd, assets)
            evidence: dict[str, Any] = {
                "mode": "restore_official",
                "before": before_state,
                "after": restored_state,
                "restore_source": str(restore_initrd_path),
            }
        else:
            assert public_key_path is not None
            require(public_key_path.is_file(), "KEY", f"Public key file not found: {public_key_path}")
            new_initrd, evidence = patch_initrd_signing_key(old_initrd, public_key_path.read_bytes(), assets)

        new_sum = update_p1chksum(old_sum, old_initrd, new_initrd)
        no_change = (new_initrd == old_initrd) and (new_sum == old_sum)
        plan = {
            "action": "set_signature",
            "mode": evidence["mode"],
            "before_key_fingerprint": evidence["before"]["key_fingerprint"],
            "after_key_fingerprint": evidence["after"]["key_fingerprint"],
            "before_initrd_sha256": digest(old_initrd),
            "after_initrd_sha256": digest(new_initrd),
            "before_initrd_size": len(old_initrd),
            "after_initrd_size": len(new_initrd),
            "p1_free_bytes": p1_avail,
            "no_change": no_change,
            "backup_initrd": str(backup_dir / "initrd.img.orig"),
            "backup_p1chksum": str(backup_dir / "p1chksum.orig"),
        }
        if no_change:
            return {**plan, "status": "no_change"}
        if dry_run:
            return {**plan, "status": "dry_run"}

        if not assume_yes:
            ans = confirm_fn(
                f"[确认] 更新 {P1_DEV} 签名信任 ({plan['mode']}: "
                f"{plan['before_key_fingerprint'][:12]} -> {plan['after_key_fingerprint'][:12]}, "
                f"initrd {len(new_initrd)} B)？输入 y/yes 继续: "
            ).strip()
            if ans.lower() not in ("y", "yes"):
                return {**plan, "status": "cancelled"}

        new_initrd_sha = digest(new_initrd)
        new_sum_sha = digest(new_sum)

        # Strategy 1 (preferred): atomic rename inside /dev/nflasha1 if free space is known and sufficient.
        # Strategy 2 (fallback): stage to /tmp (/dev/nflasha10), verify, then fast local eMMC copy.
        if p1_avail is not None and p1_avail >= len(new_initrd) + 1024 * 1024:
            initrd_tmp = f"{mnt}/boot/initrd.img.new"
            sum_tmp = f"{mnt}/p1chksum.new"
            strategy = "in_partition_atomic_mv"
            try:
                sftp_write_bytes(sftp, initrd_tmp, new_initrd, show_progress=True)
                sftp_write_bytes(sftp, sum_tmp, new_sum)
                require(digest(sftp_read_bytes(sftp, initrd_tmp)) == new_initrd_sha, "WRITE_VERIFY", "Staged initrd.img.new SHA-256 mismatch")
                require(digest(sftp_read_bytes(sftp, sum_tmp)) == new_sum_sha, "WRITE_VERIFY", "Staged p1chksum.new SHA-256 mismatch")
                rc, out, err = ssh_exec(
                    ssh,
                    (
                        f"sync && mv -f {shlex.quote(initrd_tmp)} {shlex.quote(initrd_remote)} "
                        f"&& mv -f {shlex.quote(sum_tmp)} {shlex.quote(sum_remote)} && sync"
                    ),
                    timeout=60,
                )
                require(rc == 0, "WRITE_ERROR", f"Atomic mv on {P1_DEV} failed (rc={rc}): {out.strip()} {err.strip()}")
            except Exception:
                ssh_exec(ssh, f"rm -f {shlex.quote(initrd_tmp)} {shlex.quote(sum_tmp)}", timeout=15)
                raise
        else:
            if p1_avail is not None:
                require(
                    p1_avail + len(old_initrd) >= len(new_initrd) + 256 * 1024,
                    "DISK_SPACE",
                    f"Insufficient space on {P1_DEV}: avail={p1_avail}, old={len(old_initrd)}, new={len(new_initrd)}",
                )
            strategy = "tmp_stage_local_copy"
            rc, out, err = ssh_exec(ssh, f"mkdir -p {shlex.quote(P1_STAGE)}", timeout=15)
            require(rc == 0, "STAGE", f"Failed to create {P1_STAGE}: {err.strip()}")
            stage_initrd = f"{P1_STAGE}/initrd.img.new"
            stage_sum = f"{P1_STAGE}/p1chksum.new"
            try:
                sftp_write_bytes(sftp, stage_initrd, new_initrd, show_progress=True)
                sftp_write_bytes(sftp, stage_sum, new_sum)
                require(digest(sftp_read_bytes(sftp, stage_initrd)) == new_initrd_sha, "WRITE_VERIFY", "Staged /tmp initrd SHA-256 mismatch")
                require(digest(sftp_read_bytes(sftp, stage_sum)) == new_sum_sha, "WRITE_VERIFY", "Staged /tmp p1chksum SHA-256 mismatch")
                rc, out, err = ssh_exec(
                    ssh,
                    (
                        f"sync && cp -f {shlex.quote(stage_initrd)} {shlex.quote(initrd_remote)} "
                        f"&& cp -f {shlex.quote(stage_sum)} {shlex.quote(sum_remote)} && sync"
                    ),
                    timeout=90,
                )
                require(rc == 0, "WRITE_ERROR", f"Local copy to {P1_DEV} failed (rc={rc}): {out.strip()} {err.strip()}")
            finally:
                ssh_exec(ssh, f"rm -rf {shlex.quote(P1_STAGE)}", timeout=15)

        # Full SFTP readback verification from /dev/nflasha1 before unmount.
        rb_initrd = sftp_read_bytes(sftp, initrd_remote)
        rb_sum = sftp_read_bytes(sftp, sum_remote)
        require(
            digest(rb_initrd) == new_initrd_sha,
            "READBACK_MISMATCH",
            f"Post-write initrd.img readback mismatch: got {digest(rb_initrd)}, expected {new_initrd_sha}",
        )
        require(
            digest(rb_sum) == new_sum_sha,
            "READBACK_MISMATCH",
            f"Post-write p1chksum readback mismatch: got {digest(rb_sum)}, expected {new_sum_sha}",
        )
        return {
            **plan,
            "status": "verified",
            "write_strategy": strategy,
            "readback_initrd_sha256": digest(rb_initrd),
            "readback_p1chksum_sha256": digest(rb_sum),
        }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    env_host, env_user = _parse_host_env()
    env_port = int(os.environ.get("A7M4_SSH_PORT", "22"))
    env_key = os.environ.get("A7M4_SSH_KEY")

    parser = argparse.ArgumentParser(
        description="Modify ILCE-7M4 report version (/setting/updater/dat4) and updater signing key (/dev/nflasha1) via SSH."
    )
    parser.add_argument("--host", default=env_host, help="Camera IP/hostname (or set A7M4_SSH / A7M4_SSH_HOST)")
    parser.add_argument("--port", type=int, default=env_port, help=f"SSH port (default: {env_port})")
    parser.add_argument("--user", default=env_user, help=f"SSH username (default: {env_user})")
    parser.add_argument("--key", type=Path, default=Path(env_key) if env_key else None, help="Optional SSH private key")
    parser.add_argument("--host-key", type=Path, default=None, help="Optional pinned SSH host public key file")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("inspect", help="Read-only check of current version and updater signature trust")

    p_ver = sub.add_parser("set-version", help="Modify report version (/setting/updater/dat4)")
    p_ver.add_argument("--version", required=True, help="Target version X.YY (e.g. 6.01, 6.02, 0.00)")
    p_ver.add_argument("--dry-run", action="store_true", help="Inspect and compute plan without writing")
    p_ver.add_argument("--yes", action="store_true", help="Skip interactive YES confirmation")

    p_sig = sub.add_parser("set-sig", help="Unlock updater / switch signing public key / restore official initrd")
    sig_grp = p_sig.add_mutually_exclusive_group()
    sig_grp.add_argument(
        "--public-key",
        type=Path,
        default=None,
        help=f"RSA-2048 public key PEM (default: {DEFAULT_PUBLIC_KEY})",
    )
    sig_grp.add_argument(
        "--restore-initrd",
        type=Path,
        default=None,
        help="Path to a verified official initrd.img backup to restore",
    )
    p_sig.add_argument("--dry-run", action="store_true", help="Build and verify locally without writing")
    p_sig.add_argument("--yes", action="store_true", help="Skip interactive YES confirmation")

    p_apply = sub.add_parser("apply", help="Update version and/or signing key in a single SSH session")
    p_apply.add_argument("--version", default=None, help="Target version X.YY (optional)")
    app_grp = p_apply.add_mutually_exclusive_group()
    app_grp.add_argument("--public-key", type=Path, default=None, help="Custom RSA-2048 public key PEM")
    app_grp.add_argument(
        "--unlock",
        action="store_true",
        help=f"Unlock updater using default project key ({DEFAULT_PUBLIC_KEY.name})",
    )
    app_grp.add_argument("--restore-initrd", type=Path, default=None, help="Restore official initrd.img backup")
    p_apply.add_argument("--dry-run", action="store_true", help="Run all checks and local builds without writing")
    p_apply.add_argument("--yes", action="store_true", help="Skip interactive YES confirmation")

    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.host:
        parser.error("Missing --host (or set A7M4_SSH / A7M4_SSH_HOST)")
    if not (1 <= args.port <= 65535):
        parser.error(f"Invalid port: {args.port}")

    # Validate arguments before connecting.
    if args.command == "set-version":
        encode_version_bytes(args.version)
    elif args.command == "set-sig":
        if args.restore_initrd is None and args.public_key is None:
            args.public_key = DEFAULT_PUBLIC_KEY
        if args.public_key is not None:
            require(args.public_key.is_file(), "KEY", f"Public key not found: {args.public_key}")
            public_key(args.public_key.read_bytes())
        if args.restore_initrd is not None:
            require(args.restore_initrd.is_file(), "BACKUP", f"Restore initrd not found: {args.restore_initrd}")
    elif args.command == "apply":
        if args.unlock:
            args.public_key = DEFAULT_PUBLIC_KEY
        if args.version is None and args.public_key is None and args.restore_initrd is None:
            parser.error("apply requires at least one of --version, --public-key, --unlock, or --restore-initrd")
        if args.version is not None:
            encode_version_bytes(args.version)
        if args.public_key is not None:
            require(args.public_key.is_file(), "KEY", f"Public key not found: {args.public_key}")
            public_key(args.public_key.read_bytes())
        if args.restore_initrd is not None:
            require(args.restore_initrd.is_file(), "BACKUP", f"Restore initrd not found: {args.restore_initrd}")

    assets = Assets()
    ssh = open_ssh(args.host, args.port, args.user, key_path=args.key, host_key_path=args.host_key)
    try:
        with ssh.open_sftp() as sftp:
            require_root_uid(sftp)
            if args.command == "inspect":
                result = op_inspect(ssh, sftp, assets)
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0

            backup_dir = make_backup_dir()
            receipt: dict[str, Any] = {
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "host": args.host,
                "port": args.port,
                "command": args.command,
                "dry_run": bool(args.dry_run),
                "backup_dir": str(backup_dir),
                "operations": [],
            }
            try:
                if args.command == "set-version":
                    receipt["operations"].append(
                        op_set_version(
                            ssh, sftp, args.version,
                            backup_dir=backup_dir, dry_run=args.dry_run, assume_yes=args.yes,
                        )
                    )
                elif args.command == "set-sig":
                    receipt["operations"].append(
                        op_set_signature(
                            ssh, sftp, assets,
                            public_key_path=args.public_key,
                            restore_initrd_path=args.restore_initrd,
                            backup_dir=backup_dir, dry_run=args.dry_run, assume_yes=args.yes,
                        )
                    )
                elif args.command == "apply":
                    if args.version is not None:
                        receipt["operations"].append(
                            op_set_version(
                                ssh, sftp, args.version,
                                backup_dir=backup_dir, dry_run=args.dry_run, assume_yes=args.yes,
                            )
                        )
                    if args.public_key is not None or args.restore_initrd is not None:
                        receipt["operations"].append(
                            op_set_signature(
                                ssh, sftp, assets,
                                public_key_path=args.public_key,
                                restore_initrd_path=args.restore_initrd,
                                backup_dir=backup_dir, dry_run=args.dry_run, assume_yes=args.yes,
                            )
                        )
            finally:
                write_json(backup_dir / "receipt.json", receipt)

            print(json.dumps(receipt, ensure_ascii=False, indent=2))
            if any(op.get("status") == "verified" for op in receipt["operations"]):
                print("\n[完成] 写后全量回读校验已通过。请正常关机并拆装电池冷重启使更改生效。")
            return 0
    except ToolError as err:
        print(json.dumps({"error": str(err), "code": err.code, "hint": err.hint}, ensure_ascii=False), file=sys.stderr)
        return 1
    finally:
        ssh.close()


if __name__ == "__main__":
    raise SystemExit(main())
