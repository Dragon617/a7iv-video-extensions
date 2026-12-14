#!/usr/bin/env python3
"""Offline unit tests for tools/device/ssh_maintain_version_sig.py (no camera connection)."""
from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import shlex
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import ssh_maintain_version_sig as mod  # noqa: E402
from a7m4.common import Assets, ToolError  # noqa: E402
from a7m4.patching import new_keypair  # noqa: E402

_env_initrd = os.environ.get("A7M4_OFFICIAL_INITRD")
OFFICIAL_INITRD = (
    Path(_env_initrd)
    if _env_initrd
    else next(
        (
            p
            for p in (
                ROOT / "build/official/nor-update-review/initrd.img",
                ROOT.parent / "build/official/nor-update-review/initrd.img",
            )
            if p.is_file()
        ),
        ROOT / "build/official/nor-update-review/initrd.img",
    )
)


class FakeChannel:
    def __init__(self, rc: int):
        self._rc = rc

    def recv_exit_status(self) -> int:
        return self._rc


class FakeStream:
    def __init__(self, data: bytes, rc: int = 0):
        self._data = data
        self.channel = FakeChannel(rc)

    def read(self) -> bytes:
        return self._data


class FakeSftpFile(io.BytesIO):
    def __init__(self, fs: dict[str, bytes], path: str, mode: str):
        self._fs = fs
        self._path = path
        self._mode = mode
        initial = fs[path] if "r" in mode else b""
        super().__init__(initial)

    def close(self) -> None:
        if "w" in self._mode:
            self._fs[self._path] = self.getvalue()
        super().close()


class FakeStatVfs:
    def __init__(self, avail_kb: int):
        self.f_frsize = 1024
        self.f_bavail = avail_kb


class FakeSftp:
    def __init__(self, fs: dict[str, bytes], avail_kb: int | None = 20480):
        self.fs = fs
        self.avail_kb = avail_kb

    def file(self, path: str, mode: str = "rb") -> FakeSftpFile:
        if "r" in mode and path not in self.fs:
            raise FileNotFoundError(path)
        return FakeSftpFile(self.fs, path, mode)

    def statvfs(self, path: str) -> FakeStatVfs:
        if self.avail_kb is None:
            raise OSError("statvfs unsupported")
        return FakeStatVfs(self.avail_kb)

    def __enter__(self) -> "FakeSftp":
        return self

    def __exit__(self, *args) -> None:
        pass


class FakeSSH:
    """In-memory mock of camera BusyBox shell + VFAT mounts for offline verification."""

    def __init__(self, fs: dict[str, bytes], *, p1_free_kb: int = 20480):
        self.fs = fs
        self.p1_free_kb = p1_free_kb
        self.p1_mounted = False
        self.p1_mount_opts = ""
        self.commands: list[str] = []

    def exec_command(self, cmd: str, timeout: float = 60.0):
        self.commands.append(cmd)
        if cmd == "id -u":
            return None, FakeStream(b"0\n", 0), FakeStream(b"", 0)
        if cmd == "cat /proc/mounts":
            lines = [
                "/dev/nflasha2 /setting vfat rw,nodiratime,noatime,sync,posix_attr 0 0",
                "/dev/nflasha10 /tmp vfat rw,nodiratime,noatime,sync,posix_attr 0 0",
            ]
            if self.p1_mounted:
                lines.append(f"/dev/nflasha1 {mod.P1_MOUNT} vfat {self.p1_mount_opts} 0 0")
            return None, FakeStream(("\n".join(lines) + "\n").encode(), 0), FakeStream(b"", 0)
        if f"mount -t vfat -o " in cmd and mod.P1_DEV in cmd:
            self.p1_mounted = True
            self.p1_mount_opts = "rw" if "-o rw," in cmd else "ro"
            return None, FakeStream(b"", 0), FakeStream(b"", 0)
        if f"umount {shlex.quote(mod.P1_MOUNT)}" in cmd:
            self.p1_mounted = False
            return None, FakeStream(b"", 0), FakeStream(b"", 0)
        if cmd.startswith("df -k "):
            out = (
                "Filesystem           1K-blocks      Used Available Use% Mounted on\n"
                f"/dev/nflasha1            32768     12288 {self.p1_free_kb:9d}  38% {mod.P1_MOUNT}\n"
            )
            return None, FakeStream(out.encode(), 0), FakeStream(b"", 0)
        if cmd.startswith("mkdir -p ") or cmd.startswith("rm -"):
            return None, FakeStream(b"", 0), FakeStream(b"", 0)
        if "mv -f " in cmd:
            # Handle single or chained `mv -f src dst`
            for part in cmd.split("&&"):
                part = part.strip()
                if part.startswith("mv -f "):
                    toks = shlex.split(part)
                    src, dst = toks[2], toks[3]
                    self.fs[dst] = self.fs.pop(src)
            return None, FakeStream(b"", 0), FakeStream(b"", 0)
        if "cp -f " in cmd:
            for part in cmd.split("&&"):
                part = part.strip()
                if part.startswith("cp -f "):
                    toks = shlex.split(part)
                    src, dst = toks[2], toks[3]
                    self.fs[dst] = self.fs[src]
            return None, FakeStream(b"", 0), FakeStream(b"", 0)
        raise AssertionError(f"Unexpected mock SSH command: {cmd}")


class TestVersionBcd(unittest.TestCase):
    def test_valid_roundtrip(self):
        for ver, expected_hex in [("6.02", "0206"), ("6.01", "0106"), ("0.00", "0000"), ("9.99", "9909"), ("6.15", "1506")]:
            raw = mod.encode_version_bytes(ver)
            self.assertEqual(raw.hex(), expected_hex)
            self.assertEqual(mod.decode_version_bytes(raw), ver)

    def test_invalid_inputs(self):
        for bad in ["10.00", "6.2", "6.002", "a.00", ""]:
            with self.assertRaises(ToolError):
                mod.encode_version_bytes(bad)
        for bad_raw in [b"", b"\x06", b"\x02\x06\x00", b"\xab\x06"]:
            with self.assertRaises(ToolError):
                mod.decode_version_bytes(bad_raw)


class TestInitrdAndMockWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not OFFICIAL_INITRD.is_file():
            raise unittest.SkipTest(f"Missing official initrd fixture: {OFFICIAL_INITRD}")
        cls.assets = Assets()
        cls.official_initrd = OFFICIAL_INITRD.read_bytes()
        cls.project_pub = mod.DEFAULT_PUBLIC_KEY.read_bytes()
        cls.unlocked_initrd, cls.unlock_info = mod.patch_initrd_signing_key(
            cls.official_initrd, cls.project_pub, cls.assets
        )

    def test_official_inspect_and_unlock_and_key_switch(self):
        orig_state = mod.inspect_initrd(self.official_initrd, self.assets)
        self.assertTrue(orig_state["official"])
        self.assertFalse(orig_state["unlocked"])
        self.assertTrue(orig_state["is_official_key"])

        self.assertEqual(self.unlock_info["mode"], "unlock")
        self.assertTrue(self.unlock_info["after"]["unlocked"])
        self.assertTrue(self.unlock_info["after"]["is_project_key"])
        self.assertTrue(all(lib["patched"] for lib in self.unlock_info["after"]["libraries"]))

        # Re-applying the same key should be a clean no_change.
        same_img, same_info = mod.patch_initrd_signing_key(self.unlocked_initrd, self.project_pub, self.assets)
        self.assertEqual(same_info["mode"], "no_change")
        self.assertEqual(same_img, self.unlocked_initrd)

        # Switching to a second custom RSA-2048 key should work on an already-unlocked initrd.
        with tempfile.TemporaryDirectory(prefix="a7m4-test-key2-") as tmp:
            kp2 = new_keypair(Path(tmp))
            pub2 = Path(kp2["public_key"]).read_bytes()
            switched_img, sw_info = mod.patch_initrd_signing_key(self.unlocked_initrd, pub2, self.assets)
            self.assertEqual(sw_info["mode"], "key_switch")
            self.assertEqual(sw_info["after"]["key_fingerprint"], kp2["fingerprint"])
            self.assertTrue(sw_info["after"]["unlocked"])
            self.assertNotEqual(switched_img, self.unlocked_initrd)

    def test_p1chksum_update(self):
        old_md5 = hashlib.md5(self.official_initrd).hexdigest()
        new_md5 = hashlib.md5(self.unlocked_initrd).hexdigest()
        sample = f"{old_md5}  boot/initrd.img\ndeadbeef000000000000000000000000  boot/vmlinux\n".encode("ascii")
        updated = mod.update_p1chksum(sample, self.official_initrd, self.unlocked_initrd)
        self.assertIn(new_md5.encode("ascii"), updated)
        self.assertNotIn(old_md5.encode("ascii"), updated)

    def test_mock_ssh_end_to_end(self):
        old_md5 = hashlib.md5(self.official_initrd).hexdigest()
        p1sum = f"{old_md5}  boot/initrd.img\n".encode("ascii")
        fs = {
            "/proc/self/status": b"Name:\tsftp-server\nUid:\t0\t0\t0\t0\n",
            mod.DAT4_PATH: mod.encode_version_bytes("6.02"),
            f"{mod.P1_MOUNT}/boot/initrd.img": self.official_initrd,
            f"{mod.P1_MOUNT}/p1chksum": p1sum,
        }
        ssh = FakeSSH(fs, p1_free_kb=20480)
        sftp = FakeSftp(fs, avail_kb=20480)
        mod.require_root_uid(sftp)

        # 1. Inspect
        insp = mod.op_inspect(ssh, sftp, self.assets)
        self.assertEqual(insp["version"]["current"], "6.02")
        self.assertTrue(insp["updater"]["official"])
        self.assertTrue(insp["updater"]["p1chksum_matches_initrd_md5"])
        self.assertFalse(ssh.p1_mounted)

        with tempfile.TemporaryDirectory(prefix="a7m4-test-bk-") as tmp:
            bk = Path(tmp)
            # 2. Version dry-run does not modify dat4
            res_dry = mod.op_set_version(ssh, sftp, "6.01", backup_dir=bk, dry_run=True, assume_yes=True)
            self.assertEqual(res_dry["status"], "dry_run")
            self.assertEqual(mod.decode_version_bytes(fs[mod.DAT4_PATH]), "6.02")

            # 3. Version apply
            res_ver = mod.op_set_version(ssh, sftp, "6.01", backup_dir=bk, dry_run=False, assume_yes=True)
            self.assertEqual(res_ver["status"], "verified")
            self.assertEqual(mod.decode_version_bytes(fs[mod.DAT4_PATH]), "6.01")

            # 4. Signature unlock (in-partition atomic mv)
            res_sig = mod.op_set_signature(
                ssh, sftp, self.assets,
                public_key_path=mod.DEFAULT_PUBLIC_KEY,
                backup_dir=bk, dry_run=False, assume_yes=True,
            )
            self.assertEqual(res_sig["status"], "verified")
            self.assertEqual(res_sig["write_strategy"], "in_partition_atomic_mv")
            self.assertFalse(ssh.p1_mounted)

            # 5. Restore official via statvfs-unavailable fallback path (tmp_stage_local_copy)
            sftp.avail_kb = None
            res_rst = mod.op_set_signature(
                ssh, sftp, self.assets,
                restore_initrd_path=OFFICIAL_INITRD,
                backup_dir=bk, dry_run=False, assume_yes=True,
            )
            self.assertEqual(res_rst["status"], "verified")
            self.assertEqual(res_rst["write_strategy"], "tmp_stage_local_copy")
            self.assertEqual(fs[f"{mod.P1_MOUNT}/boot/initrd.img"], self.official_initrd)
            self.assertFalse(ssh.p1_mounted)


if __name__ == "__main__":
    unittest.main(verbosity=2)
