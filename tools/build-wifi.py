#!/usr/bin/env python3
"""Apply the Peach driver patch to public inputs and link an arm64 Mach-O object."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
LINUX = "458c6079fc1d41d564c37679c8ace02cd83ee817"
PAGANI = "c888efd3ce1b817d13f28783a77cf689cb2255c9"
PAGANI_WIFI = "drivers/PaganiWifi/Ath12kWifi"
HEADERS = (
    "linux/mhi.h", "linux/ieee80211.h", "linux/soc/qcom/qmi.h",
    "net/cfg80211.h", "net/regulatory.h", "net/codel.h", "net/ieee80211_radiotap.h",
)


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def prepare(linux, pagani, output):
    # Read committed Pagani inputs even if the caller's checkout is dirty.
    paths = subprocess.check_output(
        ["git", "-C", pagani, "ls-tree", "-r", "--name-only", PAGANI, "--", PAGANI_WIFI],
        text=True,
    ).splitlines()
    for name in paths:
        rel = Path(name).relative_to(PAGANI_WIFI)
        if rel.parts[0] not in ("include", "src", "shim"):
            continue
        target = output / "runtime" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(subprocess.check_output(["git", "-C", pagani, "show", f"{PAGANI}:{name}"]))

    linux_ath = linux / "drivers/net/wireless/ath/ath12k"
    linux_mhi = linux / "drivers/bus/mhi"
    for source in sorted(linux_ath.rglob("*")):
        if source.is_file() and source.suffix in (".c", ".h"):
            copy(source, output / "ath12k" / source.relative_to(linux_ath))
    for source in sorted((linux_mhi / "host").glob("*")):
        if source.suffix in (".c", ".h"):
            copy(source, output / "mhi" / source.name)
    copy(output / "runtime/shim/mhi/trace.h", output / "mhi/trace.h")
    copy(linux_mhi / "common.h", output / "common.h")
    for name in HEADERS:
        copy(linux / "include" / name, output / "pinned" / name)
    for source in sorted((linux / "include/linux").glob("ieee80211-*.h")):
        copy(source, output / "pinned/linux" / source.name)
    for name in ("rfkill.h", "nl80211.h"):
        copy(linux / "include/uapi/linux" / name, output / "pinned/linux" / name)
    copy(linux / "include/uapi/linux/rfkill.h", output / "pinned/uapi/linux/rfkill.h")
    copy(linux / "include/net/mac80211.h", output / "pinned/net/mac80211.real.h")
    for name in ("qmi_interface.c", "qmi_encdec.c"):
        copy(linux / "drivers/soc/qcom" / name, output / "qcom" / name)


def build(tree, jobs):
    flags = [
        "xcrun", "clang", "-target", "arm64-apple-ios16.5", "-mkernel",
        "-mgeneral-regs-only", "-fno-builtin", "-fno-common", "-ffreestanding",
        "-fno-strict-aliasing", "-nostdinc", "-std=gnu11", "-O2", "-g0",
        "-w", "-DCONFIG_ATH12K_DEBUG", "-include", "lx_pci.h",
        "-isystem", str(tree / "runtime/shim/libc"), "-isystem",
        subprocess.check_output(["xcrun", "clang", "-print-resource-dir"], text=True).strip() + "/include",
    ]
    for name in ("runtime/shim/include", "runtime/include", "pinned", "runtime/src", "ath12k", "ath12k/wifi7", "mhi"):
        flags.extend(("-I", str(tree / name)))
    runtime = "nw_crypto nw_debug nw_mac80211 nw_mhi nw_net nw_pci nw_qrtr nw_qrtr_mhi nw_sta nw_wifi".split()
    ath = ("ce core dbring dp dp_htt dp_mon dp_peer dp_rx dp_tx fw hal htc mac mhi p2p pci peer qmi reg wmi "
           "wifi7/ce wifi7/core wifi7/dp wifi7/dp_mon wifi7/dp_rx wifi7/dp_tx wifi7/hal "
           "wifi7/hal_qcc2072 wifi7/hal_qcn9274 wifi7/hal_rx wifi7/hal_tx wifi7/hal_wcn7850 wifi7/hw "
           "wifi7/mhi wifi7/pci wifi7/wmi").split()
    sources = {name: f"runtime/src/{name}.c" for name in runtime}
    sources.update({name: f"runtime/shim/src/{name}.c" for name in ("lx_rt", "mhi_hook")})
    sources.update({f"mhi_{name}": f"mhi/{name}.c" for name in ("init", "main", "pm", "boot")})
    sources.update({name: f"qcom/{name}.c" for name in ("qmi_interface", "qmi_encdec")})
    sources.update({"ath12k_" + name.replace("/", "_"): f"ath12k/{name}.c" for name in ath})
    objects = tree / "objects"
    objects.mkdir()
    def compile_one(pair):
        name, source = pair
        target = objects / f"{name}.o"
        subprocess.run([*flags, "-c", tree / source, "-o", target], check=True)
        return target

    with ThreadPoolExecutor(max_workers=jobs) as executor:
        targets = list(executor.map(compile_one, sorted(sources.items())))
    exports = objects / "exported.txt"
    exports.write_text("_nw_wifi_*\n_lx_stack_peak\n_lx_depth_peak\n")
    result = tree / "ath12k.o"
    subprocess.run(["xcrun", "ld", "-r", "-arch", "arm64", "-exported_symbols_list",
                    exports, *targets, "-o", result], check=True)
    undefined = subprocess.check_output(["xcrun", "nm", "-u", result], text=True)
    (tree / "undefined.txt").write_text(undefined)
    print(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("linux", type=Path)
    parser.add_argument("pagani", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    for path, expected in ((args.linux, LINUX), (args.pagani, PAGANI)):
        current = subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"], text=True).strip()
        if current != expected:
            parser.error(f"{path}: expected {expected}, found {current}")
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    tree = args.output.resolve()
    tree.mkdir(parents=True)
    prepare(args.linux.resolve(), args.pagani.resolve(), tree)
    patch = ROOT / "patches/peach-ath12k.patch"
    subprocess.run(["git", "apply", "--check", "--whitespace=error-all", patch], cwd=tree, check=True)
    subprocess.run(["git", "apply", "--whitespace=error-all", patch], cwd=tree, check=True)
    build(tree, args.jobs)


if __name__ == "__main__":
    main()
