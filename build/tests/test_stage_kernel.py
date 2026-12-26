#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Host regressions for the hummer three-partition staging rule."""
import contextlib
import io
import os
import shutil
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stage_kernel as stage


class FileTests(unittest.TestCase):
    def test_pas_dependency_chain(self):
        early = ["ufs_qcom", "dwc3_msm", "gpio_shared_proxy"]
        delayed = ["qcom_q6v5_pas", "fence", "msm_drm"]
        graph = {n: set() for n in early + delayed + ["zram", "gpu"]}
        graph["fence"].add(delayed[0])
        graph["msm_drm"].add("fence")
        graph["gpu"].add("fence")
        split = stage.boot_modules.split_boot
        args = (set(graph), graph, early + delayed, ["zram"], ["gpu"])
        self.assertEqual(split(*args), (early, delayed + ["gpu"], set(delayed)))
        graph["zram"].add("fence")
        with self.assertRaisesRegex(ValueError, "zram"):
            split(*args)
        graph["zram"].clear()
        graph["dwc3_msm"].add("qcom_q6v5_pas")
        with self.assertRaises(ValueError):
            split(*args)

    def test_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            (root / ".git/ignored").touch()
            (root / "sub dir").mkdir()
            (root / "sub dir/a$b#c").touch()
            (root / "loop").symlink_to(root)
            paths = [stage.escape(path.relative_to(root)) for path in stage.dependencies(root, False)]
            self.assertEqual(paths, [".", "sub\\ dir", "sub\\ dir/a$$b\\#c"])

    def test_invalid_destination(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            base = Path(tmp)
            old = base / "lib/modules"
            old.mkdir(parents=True)
            (old / "user-file").write_text("keep")
            with self.assertRaises(ValueError):
                stage.copy_modules(stack, base, old)
            self.assertEqual((old / "user-file").read_text(), "keep")
            link = base / "linked"
            link.symlink_to(old)
            with self.assertRaises(ValueError):
                stage.copy_modules(stack, base, link)
            alias = base / "redirected"
            alias.symlink_to(base)
            with self.assertRaises(ValueError):
                stage.copy_modules(stack, base, alias / "lib/modules")

    def test_symbolic_head(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git = root / ".git"
            (git / "refs/heads").mkdir(parents=True)
            (git / "objects").mkdir()
            (git / "HEAD").write_text("ref: refs/heads/base\n")
            branch = git / "refs/heads/base"
            branch.write_text("1" * 40 + "\n")
            inputs = list(stage.dependencies(root, True))
            self.assertIn(git / "HEAD", inputs)
            self.assertIn(branch, inputs)
            (git / "HEAD").write_text(branch.read_text())
            inputs = list(stage.dependencies(root, True))
            self.assertEqual(inputs.count(git / "HEAD"), 1)
            self.assertNotIn(branch, inputs)

    def test_overlapping_targets(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            args = Namespace(dist=p / "dist", cache=p / "cache",
                             stamp=p / "stamp", depfile=p / "stamp.d")
            for targets in ([args.dist], [args.cache / "vendor/lib/modules"],
                            [p / "one", p / "one/child"], [p]):
                with self.assertRaises(ValueError):
                    stage.validate_targets(args, targets)
            args.stamp = args.depfile
            with self.assertRaises(ValueError):
                stage.validate_targets(args, [p / "new"])

    def test_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            layout = root / "layout"
            for part in stage.PARTS:
                path = root / part / "lib/modules"
                path.mkdir(parents=True)
                (path / "driver.ko").touch()
            paths = {part: root / part / "lib/modules" for part in stage.PARTS}
            layout.write_text("\n".join(stage.contents(paths)) + "\n")
            stage.validate_layout(paths, layout)
            (root / "system_dlkm/lib/modules/driver.ko").rename(root / "vendor_boot/lib/modules/early.ko")
            with self.assertRaises(ValueError):
                stage.validate_layout(paths, layout)


@unittest.skipUnless(os.getenv("TEST_KERNEL_DIST"), "set TEST_KERNEL_DIST for end-to-end checks")
class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        top = Path(os.environ.get("ANDROID_BUILD_TOP", Path(__file__).resolve().parents[5]))
        kernel = top / "kernel/oneplus"
        self.args = Namespace(
            cache=Path(os.environ["TEST_KERNEL_DIST"]).resolve(), dist=base / "dist",
            thermal_profile=os.environ.get("TEST_THERMAL_PROFILE", "qcom"),
            fdtget=top / "out/host/linux-x86/bin/fdtget",
            fdtoverlay=top / "out/host/linux-x86/bin/fdtoverlay",
            layout=stage.LAYOUT, system=base / "system", vendor=base / "vendor",
            ramdisk=base / "vendor_ramdisk", stamp=base / "stamp", depfile=base / "stamp.d",
            core=kernel / "sm8750", dt=kernel / "sm8750-devicetrees",
            modules=kernel / "sm8750-modules")
        self.paths = [base / name / "lib/modules" for name in ("system", "vendor_ramdisk", "vendor")]
        for path in self.paths:
            path.mkdir(parents=True)
            (path / "stale.ko").write_bytes(b"old")

    def run_stage(self):
        with contextlib.redirect_stdout(io.StringIO()):
            stage.stage(self.args)

    def test_cache(self):
        self.run_stage()
        self.assertTrue(self.args.stamp.is_file())
        self.assertIn(str(self.args.cache / "Image"), self.args.depfile.read_text())
        self.assertIn(str(self.args.cache / "dtbo.img"), self.args.depfile.read_text())
        import verify_dist as vd

        dirs = dict(zip(stage.PARTS, self.paths))
        self.assertEqual(stage.contents(dirs), stage.LAYOUT.read_text().splitlines())
        common, boot, vendor = self.paths
        original = self.args.cache / "vendor_boot/lib/modules"
        self.assertEqual((boot / "modules.load.recovery").read_bytes(), (original / "modules.load").read_bytes())
        recovery = set(vd.lines(boot / "modules.load.recovery"))
        delayed = recovery - set(vd.lines(boot / "modules.load"))
        self.assertIn("qcom_q6v5_pas.ko", delayed)
        self.assertIn("msm_drm.ko", delayed)
        loaded = [name for part in (boot, common, vendor) for name in vd.lines(part / "modules.load")]
        self.assertEqual(len(loaded), len(set(loaded)))
        self.assertTrue(recovery <= set(loaded))
        for part, directory in dirs.items():
            for path in directory.glob("*.ko"):
                src = self.args.cache / part / "lib/modules" / path.name
                if part == "vendor_dlkm" and path.name in delayed:
                    src = original / path.name
                self.assertEqual(path.read_bytes(), src.read_bytes())
                self.assertFalse(path.samefile(src))

        modules = vd.read_modules(f for p in stage.PARTS
                                  for f in (self.args.cache / p / "lib/modules").glob("*.ko"))
        names = [vd.module_name(Path(f).stem) for f in vd.lines(vendor / "modules.load")]
        entries = vd.lines(vendor / "modules.dep")
        self.assertEqual(len(names), len(entries))
        for name, row in zip(names, entries):
            owner, deps = row.split(":", 1)
            self.assertEqual(vd.module_name(Path(owner).stem), name)
            self.assertTrue(all(dep.startswith("/vendor/lib/modules/") for dep in deps.split()))
            chain = [vd.module_name(Path(f).stem) for f in reversed(deps.split())]
            self.assertEqual(set(chain), vd.closure(modules, name) & set(names))
            self.assertEqual(chain, sorted(set(chain), key=names.index))
        self.assertFalse((self.args.dist / "Image").samefile(self.args.cache / "Image"))

    def test_wrong_thermal_profile(self):
        self.args.thermal_profile = "board" if self.args.thermal_profile == "qcom" else "qcom"
        with self.assertRaisesRegex(ValueError, "unexpected skin trips"):
            self.run_stage()
        self.assertFalse(self.args.stamp.exists())
        self.assertFalse(self.args.dist.exists())
        for path in self.paths:
            self.assertEqual((path / "stale.ko").read_bytes(), b"old")

    def test_layout_failure_before_publish(self):
        layout = self.args.stamp.parent / "bad.layout"
        layout.write_text(stage.LAYOUT.read_text().replace("vendor_boot/lib/modules/modules.load.recovery\n", ""))
        self.args.layout = layout
        with self.assertRaisesRegex(ValueError, "modules.load.recovery"):
            self.run_stage()
        self.assertFalse(self.args.dist.exists())
        self.assertFalse(self.args.stamp.exists())
        for path in self.paths:
            self.assertEqual((path / "stale.ko").read_bytes(), b"old")

    def test_corrupt_input(self):
        cache = self.args.dist.parent / "bad"
        shutil.copytree(self.args.cache, cache)
        with (cache / "dtbo.img").open("ab") as stream:
            stream.write(b"bad")
        self.args.cache = cache
        with self.assertRaises(ValueError):
            self.run_stage()
        self.assertFalse(self.args.stamp.exists())
        self.assertFalse(self.args.dist.exists())
        for path in self.paths:
            self.assertEqual((path / "stale.ko").read_bytes(), b"old")

    def test_publish_failure(self):
        sys.path.insert(0, str((self.args.modules / "build").resolve()))
        import pack_dist

        publish = pack_dist.publish

        def fault(candidate, target):
            if target == self.paths[-1]:
                raise OSError("simulated last-partition failure")
            publish(candidate, target)

        with mock.patch.object(pack_dist, "publish", fault), self.assertRaises(OSError):
            self.run_stage()
        self.assertFalse(self.args.dist.exists())
        self.assertFalse(self.args.stamp.exists())
        for path in self.paths:
            self.assertEqual([p.name for p in path.iterdir()], ["stale.ko"])


if __name__ == "__main__":
    os.umask(0o022)
    unittest.main()
