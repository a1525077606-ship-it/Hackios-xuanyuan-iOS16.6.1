#!/usr/bin/env python3
"""Stage the 15U firmware source package or build the minimal RAM receiver."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BOARD = "xuanyuanHighMem2gPkg"


def stage_board(checkout, dtb):
    package = checkout / "Platforms/Xiaomi" / BOARD
    if not (checkout / "Mu_Basecore").is_dir() or not (checkout / "build_uefi.py").is_file():
        raise ValueError("expected the uefi-dada checkout root")
    if not dtb.is_file():
        raise ValueError("build and verify the Android boot DTB first")
    shutil.copytree(ROOT / "efi" / BOARD, package)
    blob = package / "FdtBlob/sm8750-xiaomi-xuanyuan.dtb"
    blob.parent.mkdir()
    shutil.copyfile(dtb, blob)
    print(package / "DeviceBuild.py")


def build_receiver(hakios, identity, llvm, output):
    xnuloader = hakios / "xnuloader"
    output = output.resolve()
    if output.exists():
        raise FileExistsError(output)
    llvm = llvm.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        loader = stage / "loader.c"
        shutil.copyfile(xnuloader / "loader.c", loader)
        if identity is None:
            with (stage / "identity.h").open("wb") as file:
                subprocess.run(["python3", xnuloader / "mkidentity.py", "--placeholder"], stdout=file, check=True)
        else:
            shutil.copyfile(identity, stage / "identity.h")
        subprocess.run(["patch", "--batch", "--forward", "-s", loader,
                        ROOT / "patches/efi-ram-only-loader.patch"], cwd=stage, check=True)
        flags = [
            llvm / "clang", "--target=aarch64-unknown-windows", "-ffreestanding",
            "-fno-builtin", "-fno-stack-protector", "-fshort-wchar",
            "-mgeneral-regs-only", "-Os", "-DRAM_ONLY_HANDOFF", "-DHANDOFF_HIGHMEM2G",
            "-I", xnuloader,
        ]
        objects = []
        for name, source in (("loader.obj", loader), ("receiver.obj", ROOT / "efi/xnup-receiver.c")):
            obj = stage / name
            subprocess.run([*flags, "-c", source, "-o", obj], check=True)
            objects.append(obj)
        efi = stage / "XnupReceiver.efi"
        subprocess.run([llvm / "lld-link", "/subsystem:efi_application", "/entry:efi_main",
                        "/nodefaultlib", "/base:0x10000", f"/out:{efi}", *objects], check=True)
        with output.open("xb") as file:
            file.write(efi.read_bytes())
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    board = sub.add_parser("stage-board")
    board.add_argument("uefi", type=Path)
    board.add_argument("dtb", type=Path)
    efi = sub.add_parser("receiver")
    efi.add_argument("hakios", type=Path)
    efi.add_argument("output", type=Path)
    efi.add_argument("--llvm", type=Path, required=True)
    identity = efi.add_mutually_exclusive_group(required=True)
    identity.add_argument("--identity", type=Path, help="locally generated xnuloader/identity.h")
    identity.add_argument("--placeholder", action="store_true", help="open kernel smoke tests only")
    args = parser.parse_args()
    try:
        if args.operation == "stage-board":
            stage_board(args.uefi, args.dtb)
        else:
            build_receiver(args.hakios, args.identity, args.llvm, args.output)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
