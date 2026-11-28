#!/usr/bin/env python3
"""Build and verify the 15U Android boot-v4 container on the host."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
FD_SIZE = 3 << 20
FAT_SIZE = 64 << 20
PAGE = 4096
FDT_MAGIC = 0xD00DFEED
EXPECTED_DTB = "c58087f5fe0e830ef18a3d17d58e0da3ea38d8542a8314f37c929d2aea259c3e"
CONFIG = b'''version = 1

[boot]
default = "xnup"
timeout = 1

[[entry]]
id = "xnup"
title = "HakiOS XNUP receiver"
type = "efi"
path = "Payloads/XnupReceiver.efi"
'''


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def aligned(value, page):
    return (value + page - 1) // page * page


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fdt_at(data, offset):
    magic, size = struct.unpack_from(">II", data, offset)
    if magic != FDT_MAGIC or size < 40 or offset + size > len(data):
        raise ValueError("invalid or truncated FDT")
    return data[offset:offset + size]


def extract_dtb(vendor_path, overlay_path, output, expected):
    with vendor_path.open("rb") as file:
        header = file.read(2128)
        version, page = struct.unpack_from("<II", header, 8)
        if header[:8] != b"VNDRBOOT" or version not in (3, 4) or page not in (4096, 16384):
            raise ValueError("expected a vendor_boot v3/v4 image")
        ramdisk_size, = struct.unpack_from("<I", header, 24)
        header_size, size = struct.unpack_from("<II", header, 2096)
        if not 2112 <= header_size <= page or not 40 <= size <= 32 << 20:
            raise ValueError("invalid vendor_boot header or DTB size")
        file.seek(aligned(header_size, page) + aligned(ramdisk_size, page))
        table = file.read(size)
    if len(table) != size:
        raise ValueError("truncated vendor_boot DTB table")
    base = fdt_at(table, 0)
    with overlay_path.open("rb") as file:
        header = file.read(32)
        magic, total, header_size, entry_size, count, offset, _, version = struct.unpack(">8I", header)
        if (magic != 0xD7B7AB1E or version != 0 or count != 1 or
                not 32 <= header_size <= offset <= total - entry_size or entry_size < 32):
            raise ValueError("expected 15U DTBO v0 with exactly one overlay")
        file.seek(offset)
        size, start = struct.unpack(">II", file.read(8))
        if start < offset + entry_size or not 40 <= size <= 16 << 20 or start + size > total:
            raise ValueError("invalid DTBO entry")
        file.seek(start)
        overlay = file.read(size)
    if len(overlay) != size or fdt_at(overlay, 0) != overlay:
        raise ValueError("invalid DTBO payload")
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        (stage / "base.dtb").write_bytes(base)
        (stage / "board.dtbo").write_bytes(overlay)
        run("fdtoverlay", "-i", stage / "base.dtb", "-o", stage / "merged.dtb", stage / "board.dtbo")
        merged = (stage / "merged.dtb").read_bytes()
        run("fdtget", "-t", "s", stage / "merged.dtb", "/", "compatible")
        if sha(merged) != expected:
            raise ValueError(f"merged DTB SHA-256 is {sha(merged)}, expected {expected}")
        with output.open("xb") as file:
            file.write(merged)
    print(f"{sha(merged)}  {output}")


def validate_xnup(data):
    if len(data) > 63 << 20 or len(data) < 32:
        raise ValueError("XNUP must fit within the 63 MiB FAT payload budget")
    if struct.unpack_from("<4sI", data) != (b"XNUP", len(data) - 8):
        raise ValueError("invalid XNUP header")
    names = set()
    offset = 8
    while offset + 24 <= len(data):
        name, size, reserved = struct.unpack_from("<16sII", data, offset)
        name = name.rstrip(b"\0")
        offset += 24
        if not name:
            if size or reserved or offset != len(data):
                break
            if not {b"kernel", b"ramdisk", b"cmdline"}.issubset(names):
                raise ValueError("XNUP needs kernel, ramdisk and cmdline")
            return
        if not size or reserved or offset + aligned(size, 16) > len(data) or name in names:
            break
        names.add(name)
        offset += aligned(size, 16)
    raise ValueError("invalid XNUP sections or terminator")


def check_efi(data):
    if data[:2] != b"MZ":
        raise ValueError("receiver must be an ARM64 PE/COFF EFI application")
    offset, = struct.unpack_from("<I", data, 60)
    if (data[offset:offset + 6] != b"PE\0\0\x64\xaa" or
            struct.unpack_from("<H", data, offset + 24)[0] != 0x20B or
            struct.unpack_from("<H", data, offset + 24 + 68)[0] != 10):
        raise ValueError("receiver must be an ARM64 PE32+ EFI application")


def boot_header(payload_size):
    header = bytearray(PAGE)
    struct.pack_into("<8sIIII", header, 0, b"ANDROID!", payload_size, 0, 0, 1584)
    struct.pack_into("<I", header, 40, 4)
    struct.pack_into("<I", header, 1580, PAGE)
    return header


def pack(args):
    fd, receiver, dtb, xnup = [p.read_bytes() for p in (args.fd, args.receiver, args.dtb, args.xnup)]
    if len(fd) != FD_SIZE or fd[40:44] != b"_FVH":
        raise ValueError("expected the 3 MiB xuanyuan RAM-handoff firmware volume")
    if fdt_at(dtb, 0) != dtb or sha(dtb) != args.dtb_sha256:
        raise ValueError("boot DTB differs from the selected board profile")
    check_efi(receiver)
    validate_xnup(xnup)
    llvm = args.llvm.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        obj, elf, shim = [stage / name for name in ("shim.o", "shim.elf", "shim.bin")]
        run(llvm / "clang", "--target=aarch64-none-elf", "-c", ROOT / "efi/BootShim.S", "-o", obj)
        run(llvm / "ld.lld", "--image-base=0", "-Ttext=0", "-e", "_Head", obj, "-o", elf)
        run(llvm / "llvm-objcopy", "-O", "binary", "-j", ".text", elf, shim)
        shim_bytes = shim.read_bytes()
        if (shim_bytes[56:60] != b"ARM\x64" or
                struct.unpack_from("<QQ", shim_bytes, 8) != (0xA7100000, len(shim_bytes) + FD_SIZE + FAT_SIZE)):
            raise ValueError("unexpected boot shim layout")
        fat = stage / "payload.fat"
        with fat.open("wb") as file:
            file.truncate(FAT_SIZE)
        run("mformat", "-F", "-i", fat, "::")
        for name in ("EFI", "EFI/hakios", "EFI/UniXNU", "EFI/UniXNU/Payloads"):
            run("mmd", "-i", fat, f"::/{name}")
        entries = {
            "EFI/hakios/payload.bin": xnup,
            "EFI/UniXNU/unixnu.toml": CONFIG,
            "EFI/UniXNU/Payloads/XnupReceiver.efi": receiver,
        }
        for name, contents in entries.items():
            item = stage / Path(name).name
            item.write_bytes(contents)
            run("mcopy", "-i", fat, item, f"::/{name}")
        raw = shim_bytes + fd + fat.read_bytes()
        wrapped = gzip.compress(raw, mtime=0) + dtb
        image = boot_header(len(wrapped)) + wrapped + bytes(aligned(len(wrapped), PAGE) - len(wrapped) + PAGE)
        decoder = zlib.decompressobj(31)
        unpacked = decoder.decompress(image[PAGE:PAGE + len(wrapped)])
        if not decoder.eof or decoder.unused_data != dtb or unpacked != raw:
            raise ValueError("boot-v4 decompression readback failed")
        fat.write_bytes(unpacked[len(shim_bytes) + FD_SIZE:])
        for name, contents in entries.items():
            item = stage / "readback"
            run("mcopy", "-i", fat, f"::/{name}", item)
            if item.read_bytes() != contents:
                raise ValueError(f"FAT readback differs: {name}")
            item.unlink()
        with args.output.open("xb") as file:
            file.write(image)
    print(json.dumps({"image": args.output.name, "sha256": sha(image),
                      "dtb_sha256": sha(dtb), "fd_sha256": sha(fd),
                      "receiver_sha256": sha(receiver), "xnup_sha256": sha(xnup)}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    dtb = commands.add_parser("dtb")
    for name in ("vendor_boot", "dtbo", "output"):
        dtb.add_argument(name, type=Path)
    dtb.add_argument("--sha256", default=EXPECTED_DTB)
    boot = commands.add_parser("boot")
    for name in ("fd", "receiver", "dtb", "xnup", "output"):
        boot.add_argument(name, type=Path)
    boot.add_argument("--llvm", type=Path, required=True, help="LLVM bin directory with clang, ld.lld and llvm-objcopy")
    boot.add_argument("--dtb-sha256", default=EXPECTED_DTB)
    args = parser.parse_args()
    try:
        if args.command == "dtb":
            extract_dtb(args.vendor_boot, args.dtbo, args.output, args.sha256)
        else:
            pack(args)
    except (OSError, ValueError, struct.error, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
