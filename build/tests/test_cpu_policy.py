# SPDX-License-Identifier: Apache-2.0
"""Replay the extracted Sun CPU selector using Android mksh and fake sysfs."""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

TOP = Path(__file__).resolve().parents[5]
SYSTEM = TOP / "out/target/product/hummer/system"
VENDOR = TOP / "vendor/oneplus/hummer/proprietary/vendor"


def android_shell():
    return ["qemu-aarch64", "-E", f"LD_LIBRARY_PATH={SYSTEM}/lib64/bootstrap",
            SYSTEM / "bin/bootstrap/linker64", SYSTEM / "bin/sh"]


def simulate(script, policies, initial="schedutil", cluster_id=True, has_lpm=True):
    shell = android_shell()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        disabled = root / "cpu/qcom_lpm/parameters/sleep_disabled"
        disabled.parent.mkdir(parents=True)
        if has_lpm:
            disabled.write_text("1\n")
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
        governors = [p.read_text().strip() for p in
                     sorted(root.glob("cpu/cpufreq/*/scaling_governor"))]
        return result.stdout, governors, disabled.read_text().strip() if disabled.exists() else None


class CpuPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = (VENDOR / "bin/init.kernel.post_boot-sun.sh").read_text()

    def test_android_owns_foreground_weights(self):
        self.assertNotRegex(self.script, r"/dev/cpuctl/(?:foreground|top-app|ssfg|sstop)/cpu\.shares")

    def test_optional_scheduler_interfaces(self):
        paths = (
            "/proc/sys/kernel/sched_pelt_multiplier",
            "/proc/oplus_cl/cl_glthread",
            "/proc/oplus_scheduler/sched_assist/silver_perf_core",
        )
        for suffix in ("default_6_2", "6_1", "5_2"):
            with self.subTest(suffix=suffix), tempfile.TemporaryDirectory() as tmp:
                variant = VENDOR / f"bin/init.kernel.post_boot-sun_{suffix}.sh"
                content = variant.read_text()
                self.assertIn("if [ -d /proc/sys/walt ]; then", content)
                self.assertIn('echo "schedutil" > ', content)
                self.assertIn("setprop vendor.post_boot.parsed 1", content)
                self.assertIn("echo N > /sys/devices/system/cpu/qcom_lpm/parameters/sleep_disabled",
                              content)
                calls = [line for line in content.splitlines() if any(p in line for p in paths)]
                self.assertTrue(any(paths[0] in line for line in calls))
                for line in calls:
                    path, = [p for p in paths if p in line]
                    self.assertRegex(line, rf"^\s*if \[ -e {re.escape(path)} \]; then .*; fi$")
                script = "\n".join(calls).replace("chown system system ", "echo group > ")
                for i, path in enumerate(paths):
                    script = script.replace(path, f"node{i}")
                if "/" in script:
                    raise ValueError("unmocked external operation")
                root = Path(tmp)
                for available in (False, True):
                    writes = {}
                    if available:
                        for i, path in enumerate(paths):
                            if path in content:
                                node = root / f"node{i}"
                                node.touch()
                                writes[node] = "group" if i == 1 else "1"
                    result = subprocess.run([*android_shell(), "-c", script], cwd=root,
                                            capture_output=True, text=True, check=True,
                                            env={"PATH": "/usr/bin:/bin"}, timeout=10)
                    # qemu-user starts the linker outside Android's /linkerconfig.
                    errors = [line for line in result.stderr.splitlines()
                              if 'failed to find generated linker configuration' not in line]
                    self.assertEqual(errors, [])
                    self.assertEqual({p: p.read_text().strip() for p in root.iterdir()}, writes)

    def test_vendor_variants(self):
        for first, second in ((6, 2), (6, 1), (5, 2)):
            with self.subTest(first=first, second=second):
                out, governors, disabled = simulate(self.script, {
                    0: (range(first), 0), first: (range(first, first + second), 1)})
                self.assertIn(f"CPU topology: {first}_{second}", out)
                self.assertIn(f"_{first}_{second}.sh", out)
                self.assertEqual(governors, ["schedutil", "schedutil"])
                # The chosen vendor script owns this write in the normal path.
                self.assertEqual(disabled, "1")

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
                    out, governors, disabled = simulate(self.script, policies, initial, clusters)
                    self.assertNotIn("selected ", out)
                    self.assertEqual(governors, [initial] * len(policies))
                    self.assertEqual(disabled, "N")

    def test_no_policies(self):
        for present in (True, False):
            with self.subTest(present=present):
                out, governors, disabled = simulate(self.script, {}, has_lpm=present)
                self.assertNotIn("selected ", out)
                self.assertEqual(governors, [])
                self.assertEqual(disabled, "N" if present else None)


if __name__ == "__main__":
    unittest.main()
