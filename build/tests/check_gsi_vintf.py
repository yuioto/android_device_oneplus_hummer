#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check a bundled Android 17 GSI against Hummer target-files offline."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

DEVICE = Path(__file__).resolve().parents[2]
MATRIX = "compatibility_matrix.hummer.xml"
FRAMEWORK = ("system", "system_ext", "product")
LINKS = {name: "/system/" + name for name in FRAMEWORK[1:]}


def image_format(image):
    if image.is_symlink() or not image.is_file():
        raise ValueError("expected a regular raw GSI image")
    with image.open("rb") as stream:
        if stream.read(4) == b"\x3a\xff\x26\xed":
            raise ValueError("convert the sparse image to raw first")
        stream.seek(1024)
        if stream.read(4) == b"\xe2\xe1\xf5\xe0":
            return "erofs"
        stream.seek(1080)
        if stream.read(2) == b"\x53\xef":
            return "ext4"
    raise ValueError("expected raw ext4 or EROFS")


def extract_ext4(image, root, host):
    def query(command, optional=False):
        result = subprocess.run([host / "bin/debugfs", "-R", command, image], cwd=root,
                                check=True, text=True, capture_output=True)
        errors = result.stderr.splitlines()
        if errors and errors[0].startswith("debugfs "):
            errors.pop(0)
        if optional and len(errors) == 1 and "File not found by ext2_lookup" in errors[0]:
            return None
        if errors:
            raise ValueError(result.stderr)
        return result.stdout

    def copy(source, dest, optional=False):
        listing = query("ls -p " + source, optional)
        if listing is None:
            return
        dest.mkdir(parents=True)
        for line in listing.splitlines():
            if not line:
                continue
            _, _, mode, _, _, name, size, _ = line.split("/")
            if name in (".", ".."):
                continue
            if not re.fullmatch(r"[A-Za-z0-9_.@+-]+", name):
                raise ValueError(f"unexpected entry in {source}: {name}")
            child = source + "/" + name
            path = dest / name
            if mode.startswith("04"):
                copy(child, path)
            elif mode.startswith("10"):
                query(f"dump {child} {path.relative_to(root)}")
                if path.stat().st_size != int(size):
                    raise ValueError(f"incomplete copy of {child}")
            else:
                raise ValueError(f"unexpected file type for {child}")

    for part, link in LINKS.items():
        if f'Fast link dest: "{link}"' not in query("stat /" + part):
            raise ValueError(f"expected /{part} -> {link}")
        query("ls -p " + link)
    for path in ("/system", *LINKS.values()):
        folder = root / path[1:]
        folder.mkdir(exist_ok=True, parents=True)
        for name in ("etc/vintf", "apex"):
            copy(path + "/" + name, folder / name, optional=path != "/system")
    for name in ("build.prop", "manifest.xml", "compatibility_matrix.xml"):
        query(f"dump /system/{name} system/{name}", optional=name != "build.prop")


def framework(image, root, host):
    if image_format(image) == "ext4":
        extract_ext4(image, root, host)
    else:
        subprocess.run([host / "bin/fsck.erofs", "--no-preserve", f"--extract={root}", image],
                       check=True)
        for part, link in LINKS.items():
            if os.readlink(root / part) != link:
                raise ValueError(f"expected /{part} -> {link}")
    paths = {p: root / "system" / ("" if p == "system" else p) for p in FRAMEWORK}
    for directory in paths.values():
        if not directory.is_dir() or directory.is_symlink():
            raise ValueError(f"missing bundled directory {directory}")
        for name in ("etc", "etc/vintf", "apex"):
            if (directory / name).is_symlink():
                raise ValueError(f"unexpected link {directory / name}")
    if "ro.build.version.sdk=37" not in (paths["system"] / "build.prop").read_text().splitlines():
        raise ValueError("expected an Android 17 system image")
    return paths


def supplement(paths, host, top, base, device=DEVICE):
    directory = paths["system_ext"] / "etc/vintf"
    directory.mkdir(parents=True, exist_ok=True)
    matrix = directory / MATRIX
    if matrix.exists() or matrix.is_symlink():
        raise ValueError(f"{MATRIX} already present, check the original image")
    shutil.copyfile(device / "configs/vintf/framework_compatibility_matrix.xml", base / "hummer.xml")
    shutil.copyfile(top / "hardware/qcom-caf/common/vendor_framework_compatibility_matrix.xml",
                    base / "qcom.xml")
    subprocess.run([host / "bin/assemble_vintf", "-i", "hummer.xml:qcom.xml", "-o", matrix],
                   cwd=base, check=True)
    schema = top / "system/libvintf/xsd/compatibilityMatrix/compatibility_matrix.xsd"
    subprocess.run([host / "bin/xmllint", "--noout", "--schema", schema, matrix], check=True)
    return matrix


def check_inputs(target):
    props = (target / "VENDOR/build.prop").read_text().splitlines()
    for expected in ("ro.product.first_api_level=35", "ro.board.platform=sun"):
        key = expected.partition("=")[0] + "="
        if [line for line in props if line.startswith(key)] != [expected]:
            raise ValueError(f"expected {expected} in VENDOR/build.prop")
    for part in ("VENDOR", "ODM"):
        directory = target / part / "etc/vintf"
        if not directory.is_dir() or not any(directory.rglob("*.xml")):
            raise ValueError(f"missing {part} VINTF files")
    release = target / "META/kernel_version.txt"
    config = target / "META/kernel_configs.txt"
    if not re.fullmatch(r"7\.3\.\d+[a-zA-Z0-9_+.-]*", release.read_text().strip()) or not config.stat().st_size:
        raise ValueError("expected matching Hummer 7.3 kernel metadata")


def check(paths, host, target, output):
    release = target / "META/kernel_version.txt"
    config = target / "META/kernel_configs.txt"
    args = [host / "bin/checkvintf", "--check-compat", "--kernel", f"{release}:{config}",
            "--property", "ro.product.first_api_level=35", "--property", "ro.boot.product.hardware.sku="]
    for name, path in sorted(paths.items()):
        args.extend(["--dirmap", f"/{name}:{path}"])
    passed = True
    for sku in ("", "sun"):
        log = output / f"check-{sku or 'default'}.log"
        with log.open("xb") as stream:
            run = subprocess.run([*args, "--property", "ro.boot.product.vendor.sku=" + sku],
                                 stdout=stream, stderr=subprocess.STDOUT)
        ok = run.returncode == 0 and "COMPATIBLE" in log.read_text().splitlines()
        print(f"{sku or 'default'}: {'compatible' if ok else 'failed'} ({log})")
        passed &= ok
    return passed


def main():
    os.umask(0o022)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("image", type=Path)
    parser.add_argument("target", type=Path, help="unpacked target-files with VENDOR, ODM and META")
    parser.add_argument("output", type=Path, help="new directory for logs and a verified optional fragment")
    parser.add_argument("--with-hummer", action="store_true", help="test Hummer and QCOM framework rules in a temporary copy")
    parser.add_argument("--top", type=Path, default=os.environ.get("ANDROID_BUILD_TOP", "."))
    parser.add_argument("--host", type=Path, default=os.environ.get("ANDROID_HOST_OUT"))
    args = parser.parse_args()
    top = args.top.resolve()
    host = (args.host or top / "out/host/linux-x86").resolve()
    target = args.target.resolve(strict=True)
    check_inputs(target)
    output = args.output.absolute()
    output.mkdir(mode=0o700)
    os.environ["LC_ALL"] = "C"
    os.environ["PATH"] = str(host / "bin") + os.pathsep + os.environ["PATH"]
    with tempfile.TemporaryDirectory(prefix="gsi-vintf-") as tmp:
        base = Path(tmp).resolve()
        root = base / "gsi"
        root.mkdir()
        paths = framework(args.image.absolute(), root, host)
        for part in ("vendor", "odm"):
            paths[part] = target / part.upper()
        matrix = supplement(paths, host, top, base) if args.with_hummer else None
        apex = base / "apex"
        apex.mkdir()
        cmd = [host / "bin/apexd_host", "--tool_path", host, "--apex_path", apex]
        for name, path in paths.items():
            cmd.extend([f"--{name}_path", path])
        with (output / "apexd.log").open("xb") as log:
            subprocess.run(cmd, check=True, stdout=log, stderr=subprocess.STDOUT)
        active = {item.get("moduleName") for item in ET.parse(apex / "apex-info-list.xml").findall("apex-info")
                  if item.get("isActive") == "true"}
        if not {"com.android.art", "com.android.runtime"} <= active:
            raise ValueError("incomplete APEX list from apexd_host")
        paths["apex"] = apex
        if not check(paths, host, target, output):
            return 1
        if matrix:
            shutil.copyfile(matrix, output / MATRIX)
            print("Only the combination with the additional framework matrix was tested.")
        return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, ET.ParseError, subprocess.CalledProcessError) as error:
        sys.exit(f"GSI check failed: {error}")
