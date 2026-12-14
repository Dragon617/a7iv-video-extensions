#!/usr/bin/env python3
"""Build and inject optional persistent SSH support into official Sony ILCE-7M4 6.02 dev/nflasha15.

Workflow (host-side only, no camera connection, zero hardcoded credentials):
  1. prepare: Apply patch/optional-ssh/{bootin.elf.json,libnss_ssh.so.2.json} to stock Ver. 6.02
              binaries, generate/verify user-chosen SHA-256 crypt password hash ($5$...) and ECDSA
              host key, and write ready-to-inject files + manifest.json.
  2. inject : Inject the 5 prepared files into a local dev/nflasha15 ext2 image via debugfs,
              run e2fsck -fn, and perform full dump-and-SHA256 readback verification.

Only enable on a spare test camera. Never combine with the Official-Return (6.01) variant.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

REPO_ROOT = Path(__file__).resolve().parent.parent
PATCH_DIR = REPO_ROOT / "patch/optional-ssh"

SSHD_CONFIG = (
    "Port 22\n"
    "HostKey /usr/ssh/ssh_host_ecdsa_key\n"
    "PubkeyAuthentication no\n"
    "PasswordAuthentication yes\n"
    "ChallengeResponseAuthentication no\n"
    "PermitEmptyPasswords no\n"
    "AllowUsers service\n"
    "PermitRootLogin yes\n"
    "UsePAM no\n"
    "MaxSessions 10\n"
    "PermitTTY yes\n"
    "StrictModes no\n"
    "PidFile /tmp/sshd-capture.pid\n"
    "Subsystem sftp internal-sftp\n"
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def to_linux_path(path: Path) -> str:
    p = path.resolve()
    if os.name == "nt":
        return "/mnt/" + p.drive[0].lower() + p.as_posix()[2:]
    return str(p)


def run_linux(args: list[str], *, wsl_distro: str | None = None, input_bytes: bytes | None = None, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    if os.name == "nt":
        prefix = ["wsl"] + (["-d", wsl_distro] if wsl_distro else []) + ["--exec"]
    else:
        prefix = []
    res = subprocess.run(
        prefix + args,
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=120,
    )
    if check and res.returncode != 0:
        out = res.stdout.decode("utf-8", "replace")[-4000:]
        raise SystemExit(f"Command failed ({res.returncode}): {' '.join(args)}\n{out}")
    return res


def find_linux_tool(name: str, *, wsl_distro: str | None = None) -> str:
    for cand in (f"/sbin/{name}", f"/usr/sbin/{name}", f"/usr/bin/{name}", f"/bin/{name}"):
        res = run_linux(["test", "-x", cand], wsl_distro=wsl_distro, check=False)
        if res.returncode == 0:
            return cand
    return name


def find_stock_file(base: Path, candidates: tuple[str, ...]) -> Path:
    for rel in candidates:
        p = base / rel
        if p.is_file():
            return p
    raise SystemExit(f"Missing required official 6.02 input under {base}: tried {', '.join(candidates)}")


def apply_json_patch(src_bytes: bytes, manifest_path: Path) -> tuple[bytes, dict]:
    plan = json.loads(manifest_path.read_text(encoding="utf-8"))
    actual_src = sha256_bytes(src_bytes)
    if actual_src != plan["source_sha256"]:
        raise SystemExit(
            f"Input SHA-256 mismatch for {plan['file']}:\n"
            f"  got     : {actual_src}\n"
            f"  expected: {plan['source_sha256']}"
        )
    if len(src_bytes) != plan["size"]:
        raise SystemExit(f"Input size mismatch for {plan['file']}: got {len(src_bytes)}, expected {plan['size']}")
    buf = bytearray(src_bytes)
    for item in plan["patches"]:
        off = int(item["offset"], 16)
        patch_bytes = bytes.fromhex(item["hex"])
        buf[off : off + len(patch_bytes)] = patch_bytes
    out = bytes(buf)
    actual_tgt = sha256_bytes(out)
    if actual_tgt != plan["target_sha256"]:
        raise SystemExit(
            f"Patched SHA-256 mismatch for {plan['file']}:\n"
            f"  got     : {actual_tgt}\n"
            f"  expected: {plan['target_sha256']}"
        )
    return out, plan


def validate_password_hash(pw_hash: str) -> str:
    pw_hash = pw_hash.strip()
    if not pw_hash.startswith("$5$") or "\n" in pw_hash or "\r" in pw_hash or len(pw_hash) > 79:
        raise SystemExit("Password hash must be a single-line SHA-256 crypt hash ($5$..., <= 79 chars).")
    return pw_hash


def generate_sha256_crypt_hash(password: str, *, wsl_distro: str | None = None) -> str:
    if not password:
        raise SystemExit("Refusing empty SSH password.")
    openssl = shutil.which("openssl")
    if openssl:
        res = subprocess.run(
            [openssl, "passwd", "-5", "-stdin"],
            input=(password + "\n").encode("utf-8"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )
        if res.returncode == 0:
            return validate_password_hash(res.stdout.decode("ascii").strip())
    res = run_linux(
        [find_linux_tool("openssl", wsl_distro=wsl_distro), "passwd", "-5", "-stdin"],
        wsl_distro=wsl_distro,
        input_bytes=(password + "\n").encode("utf-8"),
    )
    return validate_password_hash(res.stdout.decode("ascii").strip())


def generate_host_key(dest: Path, *, wsl_distro: str | None = None) -> None:
    ssh_keygen = shutil.which("ssh-keygen")
    if ssh_keygen:
        subprocess.run(
            [ssh_keygen, "-t", "ecdsa", "-b", "256", "-N", "", "-m", "PEM", "-f", str(dest)],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=30,
        )
    else:
        run_linux(
            [find_linux_tool("ssh-keygen", wsl_distro=wsl_distro), "-t", "ecdsa", "-b", "256", "-N", "", "-m", "PEM", "-f", to_linux_path(dest)],
            wsl_distro=wsl_distro,
        )
    if not dest.is_file():
        raise SystemExit(f"Failed to generate ECDSA host key at {dest}")


def cmd_prepare(args: argparse.Namespace) -> int:
    out_dir = args.out.resolve()
    if out_dir.exists():
        raise SystemExit(f"Output directory already exists (use a new path): {out_dir}")

    boot_src = find_stock_file(args.base, ("nflasha15/bin/bootin.elf", "bin/bootin.elf", "bootin.elf"))
    nss_src = find_stock_file(args.base, ("nflasha15/lib/libnss_ssh.so.2", "lib/libnss_ssh.so.2", "libnss_ssh.so.2"))

    boot_patched, boot_plan = apply_json_patch(boot_src.read_bytes(), PATCH_DIR / "bootin.elf.json")
    nss_patched, nss_plan = apply_json_patch(nss_src.read_bytes(), PATCH_DIR / "libnss_ssh.so.2.json")

    if args.password_hash:
        pw_hash = validate_password_hash(args.password_hash)
    elif args.password_file:
        pw_hash = generate_sha256_crypt_hash(args.password_file.read_text(encoding="utf-8").strip("\r\n"), wsl_distro=args.wsl_distro)
    else:
        p1 = getpass.getpass("Enter new SSH password for user 'service': ")
        p2 = getpass.getpass("Confirm SSH password: ")
        if p1 != p2:
            raise SystemExit("Passwords do not match.")
        pw_hash = generate_sha256_crypt_hash(p1, wsl_distro=args.wsl_distro)

    (out_dir / "bin").mkdir(parents=True)
    (out_dir / "lib").mkdir(parents=True)
    (out_dir / "ssh").mkdir(parents=True)

    (out_dir / "bin/bootin.elf").write_bytes(boot_patched)
    (out_dir / "lib/libnss_ssh.so.2").write_bytes(nss_patched)
    (out_dir / "ssh/sshd_config").write_bytes(SSHD_CONFIG.encode("ascii"))
    # NSS preserves trailing newlines; ssh_name_password MUST NOT end with LF.
    (out_dir / "ssh/ssh_name_password").write_bytes(("service," + pw_hash).encode("ascii"))

    host_key_out = out_dir / "ssh/ssh_host_ecdsa_key"
    if args.host_key:
        if not args.host_key.is_file():
            raise SystemExit(f"Host key file not found: {args.host_key}")
        shutil.copyfile(args.host_key, host_key_out)
    else:
        generate_host_key(host_key_out, wsl_distro=args.wsl_distro)

    entries = {
        "/bin/bootin.elf": {"local": "bin/bootin.elf", "mode": "0100755", "replace": True},
        "/lib/libnss_ssh.so.2": {"local": "lib/libnss_ssh.so.2", "mode": "0100644", "replace": True},
        "/ssh/sshd_config": {"local": "ssh/sshd_config", "mode": "0100644", "replace": False},
        "/ssh/ssh_host_ecdsa_key": {"local": "ssh/ssh_host_ecdsa_key", "mode": "0100600", "replace": False},
        "/ssh/ssh_name_password": {"local": "ssh/ssh_name_password", "mode": "0100600", "replace": False},
    }
    for info in entries.values():
        p = out_dir / info["local"]
        info["size"] = p.stat().st_size
        info["sha256"] = sha256_file(p)

    manifest = {
        "schema": 1,
        "user": "service",
        "port": 22,
        "auth": "password",
        "sftp": "internal-sftp",
        "bootin_target_sha256": boot_plan["target_sha256"],
        "nss_target_sha256": nss_plan["target_sha256"],
        "files": entries,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": "PREPARED",
        "out": str(out_dir),
        "user": "service",
        "port": 22,
        "bootin_sha256": entries["/bin/bootin.elf"]["sha256"],
        "nss_sha256": entries["/lib/libnss_ssh.so.2"]["sha256"],
        "host_key_pub": str(host_key_out.with_suffix(".pub")) if host_key_out.with_suffix(".pub").is_file() else None,
    }, indent=2))
    return 0


def _stat_mode(debugfs: str, img_linux: str, path: str, *, wsl_distro: str | None) -> str | None:
    res = run_linux([debugfs, "-R", f"stat {path}", img_linux], wsl_distro=wsl_distro, check=False)
    text = res.stdout.decode("utf-8", "replace")
    m = re.search(r"Mode:\s+(0[0-7]+)", text)
    if not m:
        return None
    # debugfs `stat` prints only permission bits (e.g. 0555); preserve S_IFREG (0100000).
    perm = int(m.group(1), 8) & 0o7777
    return "0" + format(0o100000 | perm, "o")


def cmd_inject(args: argparse.Namespace) -> int:
    img = args.nflasha15.resolve()
    ssh_dir = args.ssh_dir.resolve()
    if not img.is_file():
        raise SystemExit(f"nflasha15 image not found: {img}")
    manifest_path = ssh_dir / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"Missing manifest.json in {ssh_dir}; run 'prepare' first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    # Verify all prepared files before touching the image.
    for remote_path, info in manifest["files"].items():
        local_p = ssh_dir / info["local"]
        if not local_p.is_file():
            raise SystemExit(f"Missing prepared file: {local_p}")
        if sha256_file(local_p) != info["sha256"]:
            raise SystemExit(f"Prepared file hash mismatch: {local_p}")

    np = (ssh_dir / "ssh/ssh_name_password").read_bytes()
    if not np.startswith(b"service,$5$") or b"\n" in np or b"\r" in np:
        raise SystemExit("Invalid ssh/ssh_name_password format (must be 'service,$5$...' with no trailing newline).")

    debugfs = find_linux_tool("debugfs", wsl_distro=args.wsl_distro)
    e2fsck = find_linux_tool("e2fsck", wsl_distro=args.wsl_distro)
    img_linux = to_linux_path(img)

    # Preserve original modes for replaced binaries.
    cmds: list[str] = []
    if _stat_mode(debugfs, img_linux, "/ssh", wsl_distro=args.wsl_distro) is None:
        cmds.append("mkdir /ssh")
    cmds.extend([
        "set_inode_field /ssh mode 040755",
        "set_inode_field /ssh uid 0",
        "set_inode_field /ssh gid 0",
    ])

    for remote_path, info in manifest["files"].items():
        local_linux = to_linux_path(ssh_dir / info["local"])
        orig_mode = _stat_mode(debugfs, img_linux, remote_path, wsl_distro=args.wsl_distro)
        if orig_mode is not None:
            cmds.append(f"rm {remote_path}")
        mode = orig_mode if (info.get("replace") and orig_mode) else info["mode"]
        cmds.extend([
            f'write "{local_linux}" {remote_path}',
            f"set_inode_field {remote_path} mode {mode}",
            f"set_inode_field {remote_path} uid 0",
            f"set_inode_field {remote_path} gid 0",
        ])

    with tempfile.TemporaryDirectory(prefix="a7m4-opt-ssh-") as td:
        td_p = Path(td)
        cmd_file = td_p / "debugfs.cmds"
        cmd_file.write_text("\n".join(cmds) + "\n", encoding="utf-8")
        run_linux([debugfs, "-w", "-f", to_linux_path(cmd_file), img_linux], wsl_distro=args.wsl_distro)
        run_linux([e2fsck, "-f", "-n", img_linux], wsl_distro=args.wsl_distro)

        # Full dump-and-SHA256 readback verification from the ext2 image.
        verified: dict[str, str] = {}
        for remote_path, info in manifest["files"].items():
            rb_path = td_p / ("rb_" + remote_path.strip("/").replace("/", "__"))
            run_linux([debugfs, "-R", f'dump {remote_path} "{to_linux_path(rb_path)}"', img_linux], wsl_distro=args.wsl_distro)
            actual = sha256_file(rb_path)
            if actual != info["sha256"]:
                raise SystemExit(
                    f"Readback SHA-256 mismatch for {remote_path}:\n"
                    f"  got     : {actual}\n"
                    f"  expected: {info['sha256']}"
                )
            verified[remote_path] = actual

    print(json.dumps({
        "status": "INJECTED_AND_VERIFIED",
        "nflasha15": str(img),
        "e2fsck": "PASS",
        "verified_files": verified,
    }, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Prepare and inject optional SSH support into official 6.02 dev/nflasha15.")
    p.add_argument("--wsl-distro", default=None, help="Optional WSL distro name on Windows (default: system default WSL)")
    sub = p.add_subparsers(dest="command", required=True)

    p_prep = sub.add_parser("prepare", help="Patch bootin.elf + libnss_ssh.so.2 and generate /ssh credentials locally")
    p_prep.add_argument("--base", type=Path, required=True, help="Official 6.02 extracted directory containing bin/bootin.elf & lib/libnss_ssh.so.2")
    p_prep.add_argument("--out", type=Path, required=True, help="New output directory for prepared SSH files")
    pw_grp = p_prep.add_mutually_exclusive_group()
    pw_grp.add_argument("--password-hash", default=None, help="Pre-generated SHA-256 crypt hash ($5$..., <= 79 chars)")
    pw_grp.add_argument("--password-file", type=Path, default=None, help="File containing plaintext password (hashed locally, never logged)")
    p_prep.add_argument("--host-key", type=Path, default=None, help="Optional existing ECDSA private key (auto-generated if omitted)")

    p_inj = sub.add_parser("inject", help="Inject prepared SSH files into a dev/nflasha15 ext2 image and verify with e2fsck + readback")
    p_inj.add_argument("--nflasha15", type=Path, required=True, help="Target dev/nflasha15 ext2 image to modify in-place")
    p_inj.add_argument("--ssh-dir", type=Path, required=True, help="Output directory produced by 'prepare'")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "prepare":
        return cmd_prepare(args)
    return cmd_inject(args)


if __name__ == "__main__":
    raise SystemExit(main())
