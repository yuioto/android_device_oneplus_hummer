#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 The Yukire Project
# SPDX-License-Identifier: Apache-2.0
"""Validate and stage a consistent hummer kernel for Android image assembly."""
import argparse
import concurrent.futures
import contextlib
import filecmp
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import boot_modules

HERE = Path(__file__).resolve().parent
LAYOUT = HERE / "kernel_73.layout"
PARTS = ("system_dlkm", "vendor_boot", "vendor_dlkm")


def contents(directories):
    return sorted(f"{part}/lib/modules/{file.name}" for part, folder in directories.items()
                  for file in folder.iterdir() if file.is_file())


def validate_layout(directories, layout):
    expected = layout.read_text().splitlines()
    actual = contents(directories)
    if actual != expected:
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        raise ValueError(f"review kernel_73.layout, missing {missing[:8]}, added {extra[:8]}")


def escape(path):
    name = str(path)
    if "\n" in name or "\r" in name:
        raise ValueError("newline in kernel path")
    return name.replace("$", "$$").replace(" ", "\\ ").replace("#", "\\#")


def dependencies(tree, track_git):
    def onerror(exc):
        raise exc

    for root, dirs, files in os.walk(tree, onerror=onerror):
        base = Path(root)
        dirs[:] = sorted(set(dirs) - {".git", ".jj", "__pycache__", ".ruff_cache"})
        # A parent mtime also catches new untracked source files.
        yield base
        for name in sorted(files):
            if name != ".git" and not name.endswith(".pyc"):
                path = base / name
                if not path.is_symlink() or path.exists():
                    yield path
    git = tree / ".git"
    if track_git and git.exists():
        if git.is_file():
            yield git
        head = subprocess.check_output(
            ["git", "-C", tree, "rev-parse", "--symbolic-full-name", "HEAD"], text=True).strip()
        # A local commit advances the branch ref without changing a symbolic HEAD.
        for ref in dict.fromkeys(("HEAD", "index", "packed-refs", head)):
            value = subprocess.check_output(
                ["git", "-C", tree, "rev-parse", "--git-path", ref], text=True).strip()
            path = tree / value
            if path.is_file():
                yield path


def write_depfile(path, stamp, roots, cache):
    with path.open("w") as f:
        f.write(escape(stamp) + ":")
        for root in ([cache] if cache else roots):
            for entry in dependencies(root, not cache):
                f.write(" " + escape(entry))
        f.write("\n")


def copy_modules(stack, source, target):
    if any(path.is_symlink() for path in (target, target.parent, target.parent.parent)) or target.is_mount():
        raise ValueError(f"unsafe module destination {target}")
    if target.exists():
        for entry in target.iterdir():
            if (entry.is_symlink() or not entry.is_file() or
                    not (entry.name.endswith(".ko") or entry.name.startswith("modules."))):
                raise ValueError(f"unrelated file in module staging: {entry}")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = stack.enter_context(tempfile.TemporaryDirectory(dir=target.parent, prefix=".hummer-"))
    candidate = Path(tmp) / "modules"
    shutil.copytree(source, candidate, symlinks=True)
    for file in candidate.iterdir():
        if file.is_symlink() or not file.is_file() or not filecmp.cmp(
                file, source / file.name, shallow=False):
            raise ValueError(f"module staging mismatch: {file.name}")
    return candidate, target


def validate_targets(args, targets):
    roots = [args.dist, *targets]
    if args.cache:
        roots.append(args.cache)
    resolved = [path.resolve() for path in roots]
    for i, root in enumerate(resolved):
        for other in resolved[:i]:
            if root == other or root in other.parents or other in root.parents:
                raise ValueError(f"overlapping staging paths: {root} and {other}")
        for marker in (args.stamp, args.depfile):
            if root == marker.resolve() or root in marker.resolve().parents:
                raise ValueError(f"build marker inside staging: {marker}")
    if args.stamp.resolve() == args.depfile.resolve():
        raise ValueError("stamp and depfile must be distinct")


def prepare_modules(stack, source, targets):
    swaps = [copy_modules(stack, source / part / "lib/modules", target)
             for part, target in zip(PARTS, targets)]
    paths = dict(zip(PARTS, (tmp for tmp, _ in swaps)))
    boot_modules.install(paths["vendor_boot"], paths["system_dlkm"], paths["vendor_dlkm"])
    return paths, swaps


def list_outputs(source):
    sys.path.insert(0, str(Path("kernel/oneplus/sm8750-modules/build").resolve()))
    import verify_dist

    verify_dist.verify(source)
    with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
        targets = [Path(tmp) / part / "lib/modules" for part in PARTS]
        paths, _ = prepare_modules(stack, source, targets)
        print(*contents(paths), sep="\n")


def check_thermal_profile(args, source):
    # A prebuilt package skipped the applied-tree checks in build_dtbs.sh.
    import verify_hummer_dtb as dt

    def check(pair):
        soc, variant = pair
        with tempfile.TemporaryDirectory() as temp:
            tree = Path(temp) / "applied.dtb"
            subprocess.run([args.fdtoverlay, "-i", source / "dtbs" / f"{soc}-soc.dtb",
                            "-o", tree, source / "dtbs" / f"hummer-24811-{variant}.dtbo"], check=True)
            dt.check_skin_sensor(dt.Tree(args.fdtget, tree), args.thermal_profile)

    pairs = [(soc, board) for soc in ("sun", "sun-v2") for board in ("T0", "evb")]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(check, pairs))


def stage(args):
    sys.path.insert(0, str((args.modules / "build").resolve()))
    import pack_dist
    import verify_dist

    source = args.cache or args.dist
    targets = [part / "lib/modules" for part in (args.system, args.ramdisk, args.vendor)]
    validate_targets(args, targets)
    pack_dist.check_destination(source)
    report = verify_dist.verify(source)
    digest = hashlib.sha256((source / "SHA256SUMS").read_bytes()).hexdigest()
    with contextlib.ExitStack() as stack:
        swaps = []
        if args.cache:
            pack_dist.check_destination(args.dist)
            tmp = stack.enter_context(tempfile.TemporaryDirectory(dir=args.dist.parent, prefix=".cache-"))
            copy = Path(tmp) / "dist"
            shutil.copytree(source, copy, symlinks=True)
            verify_dist.verify(copy)
            swaps.append((copy, args.dist))
            source = copy
            check_thermal_profile(args, source)
        paths, module_swaps = prepare_modules(stack, source, targets)
        validate_layout(paths, args.layout)
        swaps.extend(module_swaps)
        if hashlib.sha256((source / "SHA256SUMS").read_bytes()).hexdigest() != digest:
            raise ValueError("kernel source package changed during staging")
        deps = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=args.dist.parent))) / "inputs.d"
        write_depfile(deps, args.stamp, [args.core, args.modules, args.dt], args.cache)
        done = []
        try:
            for candidate, target in swaps:
                pack_dist.publish(candidate, target)
                done.append((candidate, target))
            deps.replace(args.depfile)
            stamp = deps.with_name("stamp")
            stamp.write_text(digest + "\n")
            stamp.replace(args.stamp)
        except BaseException:
            for candidate, target in reversed(done):
                if candidate.exists():
                    pack_dist.publish(candidate, target)
                else:
                    target.rename(candidate)
            raise
    print(f"[hummer] Staged {report['modules']} modules, {report['signed_gki_modules']} signed GKI, "
          f"Image {report['image_size']} bytes, manifest {digest}")


def main():
    os.umask(0o022)
    if sys.argv[1:2] == ["--list-outputs"]:
        parser = argparse.ArgumentParser(description="List Ninja outputs from a verified kernel dist.")
        parser.add_argument("--list-outputs", type=Path, required=True)
        return list_outputs(parser.parse_args().list_outputs)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cache", "dist", "core", "modules", "dt", "system", "ramdisk",
                 "vendor", "stamp", "depfile"):
        parser.add_argument("--" + name, type=Path, required=name != "cache")
    parser.add_argument("--layout", type=Path, default=LAYOUT)
    parser.add_argument("--thermal-profile", choices=("board", "qcom"), default="qcom")
    parser.add_argument("--fdtget", default="fdtget")
    parser.add_argument("--fdtoverlay", default="fdtoverlay")
    stage(parser.parse_args())


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Kernel staging failed: {error}")
