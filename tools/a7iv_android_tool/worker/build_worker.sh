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

echo ">>> Stripping section headers to compact loadable worker.elf..."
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
    if p_type == 1:  # PT_LOAD
        limit = max(limit, p_offset + p_filesz)
assert limit > 64, f"Bad PT_LOAD limit: {limit}"
compact = bytearray(raw[:limit])
struct.pack_into("<Q", compact, 40, 0)       # e_shoff = 0
struct.pack_into("<3H", compact, 58, 0, 0, 0) # e_shentsize, e_shnum, e_shstrndx = 0
Path(sys.argv[2]).write_bytes(compact)

lines = [f"static const unsigned char worker_blob[{len(compact)}] = {{"]
for i in range(0, len(compact), 16):
    chunk = ",".join(str(b) for b in compact[i:i+16])
    lines.append(f"  {chunk},")
lines.append("};")
Path(sys.argv[3]).write_text("\n".join(lines) + "\n", encoding="ascii")
print(f"worker.elf compact size = {len(compact)} bytes")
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
