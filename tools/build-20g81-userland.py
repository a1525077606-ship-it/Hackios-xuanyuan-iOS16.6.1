#!/usr/bin/env python3
"""Select local 20G81 IPSW inputs and build the upstream HakiOS APFS volumes."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import tempfile
import zipfile

BUILD = "20G81"
CACHE = "20G81__iPhone10,3_6"
DEVICE_TREE = "Firmware/all_flash/DeviceTree.d22ap.im4p"
COMPONENTS = {"OS": "ROOTFS_DMG", "Cryptex1,SystemOS": "CRYPTEX_DMG",
              "Cryptex1,AppOS": "APP_CRYPTEX_DMG"}


def select_inputs(ipsw):
    with zipfile.ZipFile(ipsw) as archive:
        info = archive.getinfo("BuildManifest.plist")
        if info.file_size > 16 << 20:
            raise ValueError("unexpected BuildManifest.plist size")
        manifest = plistlib.loads(archive.read(info))
        if manifest.get("ProductBuildVersion") != BUILD or "iPhone10,3" not in manifest.get("SupportedProductTypes", []):
            raise ValueError("expected the iPhone X (iPhone10,3) 20G81 restore IPSW")
        matches = set()
        for identity in manifest["BuildIdentities"]:
            if identity["Info"].get("DeviceClass") != "d22ap":
                continue
            files = identity["Manifest"]
            paths = tuple(files[name]["Info"]["Path"] for name in (*COMPONENTS, "DeviceTree"))
            matches.add(paths)
        if len(matches) != 1:
            raise ValueError("missing or inconsistent d22ap restore identity")
        paths = matches.pop()
        if paths[-1] != DEVICE_TREE or any(not re.fullmatch(r"[0-9-]+\.dmg", p) for p in paths[:-1]):
            raise ValueError("unexpected d22ap member paths")
        members = archive.namelist()
        for path in paths:
            if members.count(path) != 1 or not archive.getinfo(path).file_size:
                raise ValueError(f"missing, empty or duplicate IPSW member: {path}")
    return dict(zip((*COMPONENTS, "DeviceTree"), paths))


def recipe(path, replacements):
    source = path.read_text()
    for key, value in replacements.items():
        source, count = re.subn(rf"(?m)^{key}=[^\n]*$", lambda _: f"{key}={value}", source)
        if count != 1:
            raise ValueError(f"could not adapt {key} in {path}; use the documented HakiOS revision")
    return source


def run_recipe(original, source, env, *args):
    with tempfile.NamedTemporaryFile(mode="w", prefix=".20g81-", suffix=".sh", dir=original.parent) as script:
        script.write(source)
        script.flush()
        subprocess.run(["bash", script.name, *args], env=env, check=True)


def build(ipsw, hakios, inputs):
    sysimage = hakios / "sysimage"
    userland = hakios / "userland"
    if any(path.is_symlink() for path in (sysimage, userland, hakios / "xnu-deps")):
        raise ValueError("use a dedicated HakiOS checkout with local build directories")
    unpack = sysimage / "unpack.sh"
    pack = userland / "build.sh"
    unpack_source = recipe(unpack, {**{var: inputs[key] for key, var in COMPONENTS.items()}, "CACHE": CACHE})
    pack_source = recipe(pack, {"CACHE": f"$DARWIN/{CACHE}"})
    clean = subprocess.run(["git", "clean", "-ndx", "--", "sysimage/", "userland/"], cwd=hakios,
                           capture_output=True, text=True, check=True)
    if clean.stdout.strip():
        raise ValueError("sysimage/ or userland/ already contains build files; use a fresh HakiOS checkout")
    subprocess.run(["git", "diff", "--exit-code", "HEAD", "--", "sysimage/", "userland/"], cwd=hakios, check=True)
    # Keep host tool paths and SDK configuration. Start from the upstream RAM-volume recipe.
    env = os.environ.copy()
    for name in ("KEEP", "FLASHBOOT", "CRYPTEXES", "JB", "GL", "TURNIP", "M2V", "ADSP", "MODEM",
                 "JOBS", "RC", "RC_JOBS", "EXTRA", "EXTRA_SHARE", "PREBUILT"):
        env.pop(name, None)
    env.update(ANY_IPSW="1", SYSTEM="1", INJECT="")
    run_recipe(unpack, unpack_source, env, ipsw)
    run_recipe(pack, pack_source, env)
    for name in ("root.apfs", "system.apfs"):
        output = userland / name
        with output.open("rb") as file:
            file.seek(32)
            if file.read(4) != b"NXSB":
                raise ValueError(f"invalid APFS container: {output}")
        print(f"{output.stat().st_size:>12}  {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipsw", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inspect", action="store_true", help="report the validated IPSW member names")
    mode.add_argument("--hakios", type=Path, help="dedicated HakiOS checkout with the SDK and toolchain ready")
    args = parser.parse_args()
    try:
        inputs = select_inputs(args.ipsw)
        print(json.dumps(inputs, indent=2), flush=True)
        if args.hakios:
            build(args.ipsw.resolve(), args.hakios.resolve(), inputs)
    except (OSError, KeyError, ValueError, plistlib.InvalidFileException, zipfile.BadZipFile,
            subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
