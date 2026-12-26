#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the two init oneshots with a temporary filesystem and host stubs only."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[2]


class BootModules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        scripts = {
            "modprobe": 'printf "%s\\n" "$*" >> modules.log\nexit "$FAIL"',
            "setprop": 'test "$DENY" = 0 || exit 1\nprintf "%s\\n" "$2" > "$1"',
            "getprop": 'if [ -f "$1" ]; then cat "$1"; fi',
        }
        for name, stub in scripts.items():
            file = self.base / name
            file.write_text("#!/bin/sh\n" + stub + "\n")
            file.chmod(0o755)
        for part in ("system", "vendor"):
            self.list_file(part).parent.mkdir(parents=True)
            self.list_file(part).write_text("zsmalloc.ko\nzram.ko\n")

    def list_file(self, part):
        return self.base / f"{part}_dlkm/lib/modules/modules.load"

    def stage(self, part, fail=False, deny=False):
        name = "system_dlkm_modprobe.sh" if part == "system" else "vendor_modprobe.sh"
        source = (DEVICE / "rootdir/bin" / name).read_text()
        source = source.replace("/vendor/bin/", "./").replace("list=/", "list=./")
        self.assertNotIn("/vendor/bin/", source)
        proc = subprocess.run(["/bin/sh", "-c", source], cwd=self.base, capture_output=True,
                              env={"PATH": "/usr/bin:/bin", "FAIL": str(int(fail)),
                                   "DENY": str(int(deny))}, timeout=3)
        return proc.returncode

    def ready(self):
        return (self.base / "vendor.all.modules.ready").read_text().strip()

    def test_single_process_per_stage(self):
        self.assertEqual(self.stage("system"), 0)
        self.assertFalse((self.base / "vendor.all.modules.ready").exists())
        self.assertEqual(self.stage("vendor"), 0)
        self.assertEqual(self.ready(), "1")
        self.assertEqual((self.base / "modules.log").read_text().splitlines(),
                         [f"-b --all=./{p}_dlkm/lib/modules/modules.load" for p in ("system", "vendor")])

    def test_gki_failure_still_attempts_vendor(self):
        self.assertNotEqual(self.stage("system", fail=True), 0)
        self.assertNotEqual(self.stage("vendor"), 0)
        self.assertEqual(self.ready(), "0")
        self.assertEqual(len((self.base / "modules.log").read_text().splitlines()), 2)

    def test_missing_gki_status(self):
        self.assertNotEqual(self.stage("vendor"), 0)
        self.assertEqual(self.ready(), "0")

    def test_vendor_failure(self):
        self.assertEqual(self.stage("system"), 0)
        self.assertNotEqual(self.stage("vendor", fail=True), 0)
        self.assertEqual(self.ready(), "0")

    def test_property_failure(self):
        self.assertNotEqual(self.stage("system", deny=True), 0)
        self.assertNotEqual(self.stage("vendor"), 0)
        self.assertEqual(self.ready(), "0")
        self.assertEqual(self.stage("system"), 0)
        self.assertNotEqual(self.stage("vendor", deny=True), 0)
        self.assertEqual(self.ready(), "0")

    def test_empty_or_missing_list(self):
        self.list_file("system").write_text("")
        self.list_file("vendor").unlink()
        self.assertNotEqual(self.stage("system"), 0)
        self.assertNotEqual(self.stage("vendor"), 0)
        self.assertEqual(self.ready(), "0")
        self.assertFalse((self.base / "modules.log").exists())


if __name__ == "__main__":
    unittest.main()
