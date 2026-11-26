#!/usr/bin/env python3
"""Stage the Peach kernel-side dependencies and build a local firmware object."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess

XNU = "xnu-src/xnu-8796.121.2"
FIRMWARE = {
    "amss20.bin": "fbf5171fa6320768fc0f0309ff9b6e79e90b2384ffb3baf80f2ac498d1cc3e11",
    "regdb_xiaomi.bin": "05c76c86a07847749291fa35e2e32c8a823d17b6cb2bfe9883dcea737f729d15",
    "bd_o1.elf": "07f8d3f804d1ee03cc54554e694c58cfd153de04e7ea619de05b16d27cf61d70",
    "phy_ucode20.elf": "7de8eca998b789e20a227c346790de935e46b08ffc59892a1fc9ce83d4fd284e",
    "aux_ucode20.elf": "e57403a20d2002fef851744c6d5c01f0746be6dd032ae949d20d0cb17340118d",
    "qdss_trace_config_v2.cfg": "17a855ff76656f3f8ea2571e2523a52a20d0ce036f42bd5728dcae49425ad889",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("hakios", "pagani", "reference", "firmware", "output"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    src = args.hakios / "drivers/input/xuanyuan"
    kernel = args.hakios / XNU / "bsd/dev"
    if not (src / "xuanyuan-wifi-xnu.inc").is_file() or not (kernel / "hakios.input.c").is_file():
        parser.error("apply the kernel patches and run HakiOS xnu/apply.sh first")
    sources = []
    for name, expected in FIRMWARE.items():
        file = args.firmware / name
        data = file.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            parser.error(f"firmware digest differs: {name}")
        sources.append((name, data))
    out = args.output.resolve()
    out.mkdir(parents=True)
    assembly = [".section __TEXT,__const"]
    declarations = []
    rows = []
    for index, (name, data) in enumerate(sources):
        (out / name).write_bytes(data)
        symbol = f"peach_fw_{index}"
        assembly.extend((".balign 16", f".globl _{symbol}", f"_{symbol}:", f'.incbin "{name}"'))
        declarations.append(f"extern const uint8_t {symbol}[];")
        rows.append(f'    {{ "{name}", {symbol}, {len(data)}, {len(data)} }},')
    (out / "wifi-firmware.S").write_text("\n".join(assembly) + "\n")
    subprocess.run(["xcrun", "clang", "-target", "arm64-apple-ios16.5", "-c",
                    "wifi-firmware.S", "-o", "wifi-firmware.o"], cwd=out, check=True)
    dest = kernel / "xuanyuan"
    shutil.copytree(src, dest, dirs_exist_ok=True)
    pagani_wifi = args.pagani / "drivers/PaganiWifi"
    for name in ("WifiDma.c", "WifiDma.h", "WifiUtil.h"):
        shutil.copyfile(pagani_wifi / name, dest / name)
    shutil.copyfile(pagani_wifi / "Ath12kWifi/include/nw_abi.h", dest / "nw_abi.h")
    reference = args.reference / "xnu-src/xnu-12377.121.6/bsd/dev"
    shutil.copyfile(reference / "hakios_mhi_boot.h", dest / "hakios_mhi_boot.h")
    (dest / "wifi-firmware.inc").write_text("\n".join([
        *declarations,
        "static const struct { const char *name; const uint8_t *data; size_t size, stored_size; } peach_firmware[] = {",
        *rows, "};", "",
    ]))
    print(out / "wifi-firmware.o")


if __name__ == "__main__":
    main()
