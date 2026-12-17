#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
OUT="$DIR/build"
ASSETS="$DIR/../app/src/main/assets"
mkdir -p "$OUT" "$ASSETS"

CC="${A64_CC:-aarch64-linux-gnu-gcc}"
READELF="${A64_READELF:-aarch64-linux-gnu-readelf}"

COMMON_FLAGS=(
    -Oz
    -flto
    -fno-ident
    -ffreestanding
    -fno-builtin
    -fno-stack-protector
    -fno-unwind-tables
    -fno-asynchronous-unwind-tables
    -nostdlib
    -ffunction-sections
    -fdata-sections
    -Wall -Wextra
    -Wl,--gc-sections
    -Wl,--no-undefined
    -Wl,--build-id=none
    -Wl,-z,noexecstack
    -Wl,-z,max-page-size=4096
    -Wl,-z,common-page-size=4096
)

echo ">>> Building freestanding AArch64 worker.elf..."
"$CC" "${COMMON_FLAGS[@]}" -static -fno-pic -Wl,-e,_start \
    "$DIR/worker.c" -o "$OUT/worker.debug.elf"

echo ">>> Building QEMU test worker (A7IV_TEST_MODE)..."
"$CC" "${COMMON_FLAGS[@]}" -DA7IV_TEST_MODE -static -fno-pic -Wl,-e,_start \
    "$DIR/worker.c" -o "$OUT/worker_test.elf"

echo ">>> Stripping section headers and LZSS-packing compact loadable worker.elf..."
python3 - "$OUT/worker.debug.elf" "$OUT/worker.elf" "$OUT/worker_blob.h" <<'PY'
import struct, sys
from pathlib import Path

raw = Path(sys.argv[1]).read_bytes()
assert raw[:4] == b"\x7fELF" and raw[4] == 2 and raw[5] == 1, "Not ELF64 LE"
e_phoff = struct.unpack_from("<Q", raw, 32)[0]
e_phentsize, e_phnum = struct.unpack_from("<HH", raw, 54)
limit = 0
for i in range(e_phnum):
    off = e_phoff + i * e_phentsize
    p_type = struct.unpack_from("<I", raw, off)[0]
    p_offset = struct.unpack_from("<Q", raw, off + 8)[0]
    p_filesz = struct.unpack_from("<Q", raw, off + 32)[0]
    if p_type == 1 and p_filesz > 0:  # PT_LOAD with file payload
        limit = max(limit, p_offset + p_filesz)
assert limit > 64, f"Bad PT_LOAD limit: {limit}"
compact = bytearray(raw[:limit])
struct.pack_into("<Q", compact, 40, 0)        # e_shoff = 0
struct.pack_into("<3H", compact, 58, 0, 0, 0) # e_shentsize, e_shnum, e_shstrndx = 0
compact_bytes = bytes(compact)
Path(sys.argv[2]).write_bytes(compact_bytes)

def lzss_compress(src: bytes) -> bytes:
    """LZSS (13-bit dist 1..8192, 3-bit len 3..10) for tiny AArch64 bootstrap."""
    n = len(src)
    out = bytearray()
    i = 0
    while i < n:
        fpos = len(out)
        out.append(0)
        flags = 0
        for b in range(8):
            if i >= n:
                break
            best_l, best_d = 0, 0
            if i + 3 <= n:
                start = max(0, i - 8192)
                sub = src[i:i+3]
                pos = src.find(sub, start, i)
                while pos != -1:
                    l = 3
                    while l < 10 and i + l < n and src[pos + l] == src[i + l]:
                        l += 1
                    if l > best_l:
                        best_l, best_d = l, i - pos
                        if best_l == 10:
                            break
                    pos = src.find(sub, pos + 1, i)
            if best_l >= 3:
                flags |= (1 << b)
                v = ((best_d - 1) << 3) | (best_l - 3)
                out.append(v & 0xff)
                out.append((v >> 8) & 0xff)
                i += best_l
            else:
                out.append(src[i])
                i += 1
        out[fpos] = flags
    return bytes(out)

def lzss_decompress(src: bytes, expected_len: int) -> bytes:
    ip, n = 0, len(src)
    out = bytearray()
    while ip < n:
        flags = src[ip]; ip += 1
        for b in range(8):
            if ip >= n:
                break
            if flags & (1 << b):
                v = src[ip] | (src[ip + 1] << 8); ip += 2
                off = (v >> 3) + 1
                mlen = (v & 7) + 3
                assert 0 < off <= len(out), f"Bad LZSS offset {off}"
                for _ in range(mlen):
                    out.append(out[-off])
            else:
                out.append(src[ip]); ip += 1
    assert len(out) == expected_len, f"LZSS length mismatch {len(out)} != {expected_len}"
    return bytes(out)

packed = lzss_compress(compact_bytes)
assert lzss_decompress(packed, len(compact_bytes)) == compact_bytes, "LZSS round-trip mismatch!"

fnv = 0x811c9dc5
for b in compact_bytes:
    fnv = ((fnv ^ b) * 0x01000193) & 0xffffffff

lines = [
    f"#define WORKER_RAW_LEN {len(compact_bytes)}U",
    f"#define WORKER_RAW_FNV 0x{fnv:08x}U",
    f"static const unsigned char worker_blob[{len(packed)}] = {{",
]
for i in range(0, len(packed), 16):
    chunk = ",".join(str(b) for b in packed[i:i+16])
    lines.append(f"  {chunk},")
lines.append("};")
Path(sys.argv[3]).write_text("\n".join(lines) + "\n", encoding="ascii")
print(f"worker.elf compact size = {len(compact_bytes)} bytes -> LZSS packed = {len(packed)} bytes (FNV=0x{fnv:08x})")
PY

echo ">>> Building libJit_template.so..."
"$CC" "${COMMON_FLAGS[@]}" -shared -fPIC -Wl,-Bsymbolic -Wl,-init,_init -Wl,-z,norelro -s \
    -I"$OUT" -I"$DIR" "$DIR/bootstrap.c" -o "$OUT/libJit_template.so"

SIZE=$(stat -c%s "$OUT/libJit_template.so")
SINGLE_USB_MAX=$((16384 - 19))
echo ">>> libJit_template.so size = $SIZE bytes (single Android 16KB USB packet max: $SINGLE_USB_MAX, Jiritsu max: 65520)"
if [ "$SIZE" -gt "$SINGLE_USB_MAX" ]; then
    echo "ERROR: libJit_template.so ($SIZE B) exceeds $SINGLE_USB_MAX-byte single-packet target!" >&2
    exit 1
fi

echo ">>> Verifying ELF integrity (DT_INIT present, zero DT_NEEDED, zero UND imports, RELATIVE-only relocs)..."
"$READELF" -d "$OUT/libJit_template.so" | grep -E "INIT|NEEDED|RELA|SYMBOLIC"
if "$READELF" -d "$OUT/libJit_template.so" | grep -q "NEEDED"; then
    echo "ERROR: Unexpected DT_NEEDED dependency in libJit_template.so!" >&2
    exit 1
fi
if "$READELF" --dyn-syms "$OUT/libJit_template.so" | awk '$7=="UND" && $8!="" {exit 1}'; then
    :
else
    echo "ERROR: Unexpected undefined dynamic symbol in libJit_template.so!" >&2
    exit 1
fi
if "$READELF" -r -W "$OUT/libJit_template.so" | grep -E "R_AARCH64_" | grep -qv "R_AARCH64_RELATIVE"; then
    echo "ERROR: Non-RELATIVE relocation found in libJit_template.so!" >&2
    exit 1
fi

echo ">>> Verifying single A7IVBT01 BootConfig slot..."
python3 - "$OUT/libJit_template.so" <<'PY'
import sys
from pathlib import Path
data = Path(sys.argv[1]).read_bytes()
magic = b"A7IVBT01"
positions = []
start = 0
while True:
    idx = data.find(magic, start)
    if idx < 0:
        break
    positions.append(idx)
    start = idx + 1
assert len(positions) == 1, f"Expected exactly 1 A7IVBT01 slot, found {positions}"
print(f"BootConfig slot verified at file offset 0x{positions[0]:x} ({positions[0]})")
PY

cp "$OUT/libJit_template.so" "$ASSETS/libJit_template.so"
echo ">>> Copied to $ASSETS/libJit_template.so"
