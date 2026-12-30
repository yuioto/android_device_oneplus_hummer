# SPDX-License-Identifier: Apache-2.0
"""Ask the Android Kati and Ninja binaries to expand both hummer kernel modes."""
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[2]
ROOT = Path(os.environ.get("ANDROID_BUILD_TOP", DEVICE.parents[2])).resolve()
BIN = ROOT / "prebuilts/build-tools/linux-x86/bin"
ACK = Path("kernel/oneplus/sm8750")
CONSTANTS = ACK / "bazel/constants.scl"
MAKEFILE = r"""
SHELL := /bin/bash
TARGET_DEVICE := hummer
TARGET_OUT_INTERMEDIATES := $(OUT)/obj
HOST_OUT_EXECUTABLES := out/host/linux-x86/bin
TARGET_KERNEL_SOURCE := kernel/oneplus/sm8750
TARGET_KERNEL_MODULES_SOURCE := $(TARGET_KERNEL_SOURCE)-modules
TARGET_KERNEL_DT_SOURCE := $(TARGET_KERNEL_SOURCE)-devicetrees
BOARD_PREBUILT_DTBOIMAGE := $(TARGET_OUT_INTERMEDIATES)/KERNEL_73_BUILD/dist/dtbo.img
TARGET_OUT_SYSTEM_DLKM := $(OUT)/system_dlkm
TARGET_OUT_VENDOR_DLKM := $(OUT)/vendor_dlkm
TARGET_VENDOR_RAMDISK_OUT := $(OUT)/vendor_ramdisk
INSTALLED_KERNEL_TARGET := $(OUT)/kernel
INSTALLED_DTBIMAGE_TARGET := $(OUT)/dtb.img
INSTALLED_DTBOIMAGE_TARGET := $(OUT)/dtbo.img
INTERNAL_VENDOR_RAMDISK_TARGET := $(OUT)/vendor_ramdisk.cpio
INSTALLED_FILES_FILE_SYSTEM_DLKM := $(OUT)/system_dlkm.txt
INSTALLED_FILES_FILE_VENDOR_DLKM := $(OUT)/vendor_dlkm.txt
INSTALLED_SYSTEM_DLKMIMAGE_TARGET := $(OUT)/system_dlkm.img
INSTALLED_VENDOR_DLKMIMAGE_TARGET := $(OUT)/vendor_dlkm.img
system_dlkmimage_intermediates := $(OUT)/obj/system_dlkm
vendor_dlkmimage_intermediates := $(OUT)/obj/vendor_dlkm
vendor_ramdisk_intermediates := $(OUT)/obj/vendor_ramdisk
$(INSTALLED_DTBOIMAGE_TARGET): $(BOARD_PREBUILT_DTBOIMAGE)
	cp -f $< $@
include $(KERNEL_73_DEVICE_DIR)/build/tasks/kernel_73.mk
"""


class KernelRules(unittest.TestCase):
    def graph(self, cache="", extra="", output=None):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            mk = out / "test.mk"
            mk.write_text(f"OUT := {out}\nTARGET_KERNEL_DIST_CACHE := {cache}\n"
                          f"KERNEL_73_DEVICE_DIR := {DEVICE}\n{extra}\n" + MAKEFILE)
            env = os.environ.copy()
            for key in list(env):
                if key.startswith(("KERNEL_73_", "RUST_PREBUILTS_")):
                    del env[key]
            target = out / output if output else "kernel_73"
            subprocess.run([BIN / "ckati", "--ninja", f"--ninja_dir={out}", "--ninja_suffix=-test",
                            "-f", mk, target], check=True, cwd=ROOT, env=env)
            ninja = out / "build-test.ninja"
            cmds = subprocess.check_output([BIN / "ninja", "-f", ninja, "-t", "commands", target],
                                           text=True, cwd=ROOT, env=env)
            stamp = out / "obj/KERNEL_73_BUILD/kernel_73.stamp"
            lines = ninja.read_text().splitlines()
            edge, = (line for line in lines if line.startswith(f"build {stamp} | "))
            if output == "target_files.zip.list":
                package, = (line for line in lines if line.startswith(f"build {target}: "))
                self.assertIn(str(stamp), package.partition(" || ")[0].split())
            outputs, inputs = edge.split(": ", 1)
            start = lines.index("rule " + inputs.split()[0])
            rule = []
            for line in lines[start + 1:]:
                if not line.startswith((" ", "\t")):
                    break
                rule.append(line.strip())
            self.assertIn("restat = 1", rule)
            actual = set(outputs.split(" | ", 1)[1].split())
            layout = (DEVICE / "build/kernel_73.layout").read_text().splitlines()
            expected = {str(out / name.replace("vendor_boot/", "vendor_ramdisk/")) for name in layout}
            expected.update(str(stamp.parent / "dist" / name)
                            for name in ("Image", "dtbo.img", "dtb.img", "SHA256SUMS", "kernel.release"))
            self.assertSetEqual(actual, expected)
            self.assertIn("stage_kernel.py", cmds)
            return inputs, cmds

    def test_implicit_outputs_keep_restat(self):
        layout = (DEVICE / "build/kernel_73.layout").read_text().splitlines()
        modules = [next(name for name in layout if name.startswith(part + "/"))
                   for part in ("system_dlkm", "vendor_boot", "vendor_dlkm")]
        dist = "obj/KERNEL_73_BUILD/dist/"
        for output in ("kernel", "dtb.img", "dtbo.img", dist + "SHA256SUMS", dist + "kernel.release",
                       *(name.replace("vendor_boot/", "vendor_ramdisk/") for name in modules)):
            for cache in ("", "local-dist"):
                with self.subTest(output=output, cache=cache):
                    self.graph(cache=cache, output=output)

    def test_target_files_wait_for_staged_modules(self):
        packaging = r"""
BUILT_TARGET_FILES_DIR := $(OUT)/target_files.zip.list
$(BUILT_TARGET_FILES_DIR): $(OUT)/obj/KERNEL_73_BUILD/dist/dtbo.img
	touch $@
"""
        for cache in ("", "local-dist"):
            with self.subTest(cache=cache):
                self.graph(cache=cache, extra=packaging, output="target_files.zip.list")

    def test_source(self):
        inputs, commands = self.graph()
        clang = re.search(r'^CLANG_VERSION="([^"]+)"', (ROOT / CONSTANTS).read_text(), re.MULTILINE)[1]
        self.assertIn(str(CONSTANTS), inputs)
        self.assertIn(f"/clang-{clang}/bin/clang", inputs)
        self.assertIn(f"/clang-{clang}/bin", commands)
        self.assertIn("/kernel-build-tools/linux-x86/bin/dtc", commands)
        self.assertIn("/bin/rustc", inputs)
        recipe = shlex.split(commands.splitlines()[0])[2]
        path = re.search(r'\bPATH="([^"]+)"', recipe)[1]
        for exe in ("make", "flex", "bison", "m4", "perl"):
            with self.subTest(exe=exe):
                binary = str(BIN / exe)
                if exe == "perl":
                    candidate = (ROOT / "prebuilts" / d / "linux-x86/bin/perl"
                                 for d in ("build-tools", "kernel-build-tools", "tools-lineage"))
                    binary = str(next(p for p in candidate if p.is_file()))
                self.assertIn(binary, inputs)
                self.assertEqual(shutil.which(exe, path=path), binary)
        self.assertIn(f'BISON_PKGDATADIR="{ROOT}/prebuilts/build-tools/common/bison"', recipe)
        perl = Path(shutil.which("perl", path=path))
        lib = perl.parents[2] / "common/perl-base"
        self.assertIn(f'PERL5LIB="{lib if lib.is_dir() else ""}"', recipe)
        self.assertIn("--all", commands)
        self.assertIn("HUMMER_THERMAL_PROFILE=", commands)
        self.assertIn("--thermal-profile", commands)
        self.assertIn("qcom", commands)
        self.assertNotIn("--cache ", commands)

    def test_board_profile(self):
        for cache in ("", "local-dist"):
            inputs, commands = self.graph(cache=cache, extra="KERNEL_73_THERMAL_PROFILE := board")
            self.assertIn("verify_hummer_dtb.py", inputs)
            self.assertIn("/bin/fdtoverlay", inputs)
            self.assertIn("/bin/fdtget", inputs)
            self.assertIn("--thermal-profile", commands)
            self.assertIn("board", commands)
            self.assertNotIn("qcom", commands)
            self.assertEqual("HUMMER_THERMAL_PROFILE=" in commands, not cache)

    def test_override(self):
        inputs, commands = self.graph(extra="KERNEL_73_VENDOR_DTC := /custom/bin/dtc")
        self.assertIn("/custom/bin/dtc", inputs)
        self.assertIn("/custom/bin/dtc", commands)

    def test_perl_override(self):
        inputs, commands = self.graph(extra="KERNEL_73_PERL_BIN := /custom/bin\n"
                                            "KERNEL_73_PERL5LIB := /custom/lib")
        self.assertIn("/custom/bin/perl", inputs)
        self.assertNotIn("tools-lineage", commands)
        self.assertIn("/custom/lib", commands)

    def test_cached(self):
        inputs, commands = self.graph(cache="local-dist", extra="KERNEL_73_PERL_BIN :=")
        self.assertIn("local-dist/SHA256SUMS", inputs)
        self.assertIn("--cache ", commands)
        self.assertNotIn("--all", commands)
        self.assertNotIn("/bin/bindgen", inputs)
        self.assertNotIn("/bin/make", inputs)
        self.assertNotIn("/bin/perl", inputs)


if __name__ == "__main__":
    unittest.main()
