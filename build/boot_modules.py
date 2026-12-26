# SPDX-FileCopyrightText: 2026 The Yukire Project
# SPDX-License-Identifier: Apache-2.0
"""Keep a self-contained recovery and let ueventd supply normal-boot DSP firmware."""
import filecmp
import shutil
from pathlib import Path


def split_boot(modules, graph, boot, common, vendor):
    """Input names are already sorted by the verified kernel load order."""
    deferred = set()
    for name in boot:
        if name == "qcom_q6v5_pas" or graph[name] & deferred:
            deferred.add(name)
    early = [name for name in boot if name not in deferred]
    late = [name for name in boot if name in deferred] + vendor
    if "qcom_q6v5_pas" not in late or "msm_drm" not in boot:
        raise ValueError("missing normal PAS or recovery display driver")
    if not {"ufs_qcom", "dwc3_msm", "gpio_shared_proxy"}.issubset(early):
        raise ValueError("normal first stage lost storage, USB or shared GPIO")
    seen = set()
    for name in early + common + late:
        if name in seen or graph[name] - seen:
            raise ValueError(f"duplicate or out-of-order driver in normal boot: {name}")
        seen.add(name)
    if seen != set(boot + common + vendor) or not seen.issubset(modules):
        raise ValueError("normal boot lost a driver")
    return early, late, deferred


def install(boot, common, vendor):
    """Transform private staging copies only. The kernel dist remains reusable."""
    import verify_dist as vd

    dirs = (boot, common, vendor)
    files = {vd.module_name(f.stem): f.name for d in dirs for f in d.glob("*.ko")}
    modules = vd.read_modules(f for d in dirs for f in d.glob("*.ko"))
    graph = vd.dependencies(modules)

    def names(path):
        return [vd.module_name(Path(f).stem) for f in vd.lines(path)]

    def write(path, rows):
        path.write_text("".join(row + "\n" for row in rows))

    lists = [names(d / "modules.load") for d in dirs]
    early, late, deferred = split_boot(modules, graph, *lists)
    if lists[2] != names(vendor / "modules.order"):
        raise ValueError("review vendor blocklist before moving drivers")
    shutil.copyfile(boot / "modules.load", boot / "modules.load.recovery")
    write(boot / "modules.load", (files[n] for n in early))
    for name in sorted(deferred):
        src = boot / files[name]
        dst = vendor / files[name]
        shutil.copy2(src, dst)
        if not filecmp.cmp(src, dst, shallow=False):
            raise ValueError(f"recovery copy mismatch: {src.name}")

    for meta in ("modules.load", "modules.order"):
        write(vendor / meta, (files[n] for n in late))
    aliases = [line for line in vd.lines(boot / "modules.alias")
               if vd.module_name(line.split()[-1]) in deferred]
    write(vendor / "modules.alias", aliases + vd.lines(vendor / "modules.alias"))
    write(vendor / "modules.softdep", vd.local_softdeps(modules, set(late)))

    # libmodprobe reads hard dependencies from right to left within this mount.
    paths = {n: vd.MOUNTS["vendor_dlkm"] + files[n] for n in late}
    rows = []
    for name in late:
        needed = vd.closure(modules, name)
        deps = [paths[n] for n in reversed(late) if n in needed]
        rows.append(f"{paths[name]}: {' '.join(deps)}".rstrip())
    write(vendor / "modules.dep", rows)
    return early, late
