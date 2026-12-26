#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay the extracted Sun CPU selector using Android mksh and fake sysfs."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

TOP = Path(__file__).resolve().parents[5]
SYSTEM = TOP / "out/target/product/hummer/system"
VENDOR = TOP / "vendor/oneplus/hummer/proprietary/vendor"


def simulate(script, policies, initial="schedutil", cluster_id=True):
    shell = ["qemu-aarch64", "-E", f"LD_LIBRARY_PATH={SYSTEM}/lib64/bootstrap",
             SYSTEM / "bin/bootstrap/linker64", SYSTEM / "bin/sh"]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for number, (cpus, cluster) in policies.items():
            policy = root / f"cpu/cpufreq/policy{number}"
            policy.mkdir(parents=True)
            (policy / "related_cpus").write_text(" ".join(map(str, cpus)) + "\n")
            (policy / "scaling_governor").write_text(initial + "\n")
            topology = root / f"cpu/cpu{number}/topology"
            topology.mkdir(parents=True)
            (topology / "physical_package_id").write_text("0\n")
            if cluster_id:
                (topology / "cluster_id").write_text(f"{cluster}\n")
        functions = re.findall(r"(?ms)^(?:get_num_logical_cores_in_physical_cluster|"
                               r"fallback_setting)\(\)\s*\{.*?^\}$", script)
        if len(functions) != 2:
            raise ValueError("review Sun CPU selector functions")
        start = script.index("variant=$(get_num_logical_cores_in_physical_cluster")
        script = "\n".join([*functions, script[start:script.index("\nesac", start) + 5]])
        script = script.replace("/sys/devices/system/cpu/", "cpu/")
        script = script.replace("/vendor/bin/sh /vendor/bin/", "echo selected ")
        if any(s in script for s in ("/dev/", "/sys/", "/vendor/", "/proc/")):
            raise ValueError("unmocked external operation")
        result = subprocess.run([*shell, "-c", script, "selector", "2"], cwd=root,
                                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                                capture_output=True, text=True, check=True, timeout=10)
        return result.stdout, [p.read_text().strip() for p in
                               sorted(root.glob("cpu/cpufreq/*/scaling_governor"))]


class CpuPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = (VENDOR / "bin/init.kernel.post_boot-sun.sh").read_text()

    def test_vendor_variants(self):
        for first, second in ((6, 2), (6, 1), (5, 2)):
            with self.subTest(first=first, second=second):
                out, governors = simulate(self.script, {
                    0: (range(first), 0), first: (range(first, first + second), 1)})
                self.assertIn(f"CPU topology: {first}_{second}", out)
                self.assertIn(f"_{first}_{second}.sh", out)
                self.assertEqual(governors, ["schedutil", "schedutil"])

    def test_incomplete_policies_preserve_governor(self):
        for initial in ("schedutil", "performance"):
            for clusters, policies in (
                (True, {0: (range(6), 0)}),
                (True, {6: (range(6, 8), 1)}),
                (False, {0: (range(6), 0), 6: (range(6, 8), 1)}),
                (True, {0: (range(6), 0), 6: (range(6, 8), 0)}),
                (True, {0: (range(4), 0), 6: (range(6, 8), 1)}),
            ):
                with self.subTest(initial=initial, clusters=clusters, policies=policies):
                    out, governors = simulate(self.script, policies, initial, clusters)
                    self.assertNotIn("selected ", out)
                    self.assertEqual(governors, [initial] * len(policies))


if __name__ == "__main__":
    unittest.main()
