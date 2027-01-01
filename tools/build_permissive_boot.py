#!/usr/bin/env python3
"""Build a kernel-permissive variant of the Infinix X6851B Android 16 boot_a image.

Patches sel_write_enforce() in the raw kernel so the SELinux enforcing flag is
forced to 0 (cset w*, ne -> mov w*, wzr), recompresses the kernel using the
same LZ4 legacy framing as the stock boot image, and rebuilds the boot v4
image while preserving the ramdisk, AVB footer/tail and 64 MiB size.

Usage:
    python build_permissive_boot.py <boot_a_backup.img> <output.img>

Requires: Python 3, lz4 (pip install lz4)
"""
import hashlib
import struct
import sys

import lz4.block

# A16 X6851B kernel (sha256 of boot backup 7d0255cbd701aacd175e5eb4eadb2f9293fbf3d0c6c9f511e174dd413d3cee22)
# offsets are in the raw (decompressed) kernel:
#   0x6d5b08: cset w19, ne (1a9f07f3) -> mov w19, wzr (2a1f03f3)
#   0x6d5bbc: cset w25, ne (1a9f07f9) -> mov w25, wzr (2a1f03f9)
PATCHES = {
    0x6D5B08: (bytes.fromhex("f3079f1a"), bytes.fromhex("f3031f2a")),
    0x6D5BBC: (bytes.fromhex("f9079f1a"), bytes.fromhex("f9031f2a")),
}
LEGACY_LZ4_MAGIC = bytes.fromhex("02214c18")  # 0x184C2102 little-endian
BLOCK_SIZE = 8 * 1024 * 1024
BOOT_IMAGE_SIZE = 64 * 1024 * 1024


def decompress_kernel(comp: bytes) -> bytes:
    if not comp.startswith(LEGACY_LZ4_MAGIC):
        raise ValueError(f"not LZ4 legacy framing: {comp[:4].hex()}")
    pos = 4
    parts = []
    while pos + 4 <= len(comp):
        bsz = struct.unpack_from("<I", comp, pos)[0]
        pos += 4
        if bsz == 0:
            break
        blk = comp[pos:pos + bsz]
        pos += bsz
        parts.append(lz4.block.decompress(blk, uncompressed_size=16 * 1024 * 1024))
    return b"".join(parts)


def compress_kernel(raw: bytes) -> bytes:
    out = bytearray(LEGACY_LZ4_MAGIC)
    for i in range(0, len(raw), BLOCK_SIZE):
        chunk = raw[i:i + BLOCK_SIZE]
        blk = lz4.block.compress(chunk, mode="high_compression", compression=12, store_size=False)
        out += struct.pack("<I", len(blk))
        out += blk
    return bytes(out)


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    src, dst = sys.argv[1], sys.argv[2]
    b = open(src, "rb").read()
    if len(b) != BOOT_IMAGE_SIZE:
        raise SystemExit(f"unexpected image size {len(b)} (expected {BOOT_IMAGE_SIZE})")
    ks, rs = struct.unpack_from("<II", b, 8)
    roff = 4096 + ((ks + 4095) // 4096) * 4096
    ramdisk = b[roff:roff + rs]
    old_tail_off = (roff + rs + 0xFFF) & ~0xFFF
    tail = b[old_tail_off:]

    raw = bytearray(decompress_kernel(b[4096:4096 + ks]))
    for off, (old, new) in PATCHES.items():
        if bytes(raw[off:off + 4]) != old:
            raise SystemExit(f"patch site {off:#x} mismatch: {raw[off:off+4].hex()} != {old.hex()}")
        raw[off:off + 4] = new
    raw = bytes(raw)
    print(f"patched kernel sha256: {hashlib.sha256(raw).hexdigest()}")

    new_comp = compress_kernel(raw)
    # verify round-trip
    check = decompress_kernel(new_comp)
    if check != raw:
        raise SystemExit("kernel LZ4 round-trip verification failed")
    print(f"original kernel_size={ks}, new kernel_size={len(new_comp)}")

    hdr = bytearray(b[:4096])
    struct.pack_into("<I", hdr, 8, len(new_comp))
    struct.pack_into("<I", hdr, 12, rs)

    img = bytearray()
    img += hdr
    img += new_comp
    img += b"\0" * ((-len(img)) % 4096)
    img += ramdisk
    img += b"\0" * ((-len(img)) % 4096)
    if len(img) > old_tail_off:
        raise SystemExit(f"new boot data ({len(img):#x}) overlaps preserved tail at {old_tail_off:#x}")
    img += b"\0" * (old_tail_off - len(img))
    img += tail
    assert len(img) == BOOT_IMAGE_SIZE

    open(dst, "wb").write(img)
    print(f"wrote {dst} ({len(img)} bytes)")
    print(f"sha256: {hashlib.sha256(img).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
