# SPDX-License-Identifier: Apache-2.0
"""Validate the CPU profile against the two PKR110 SCMI policy tables."""
import unittest
from pathlib import Path
from xml.etree import ElementTree

DEVICE = Path(__file__).resolve().parents[2]
PROFILE = DEVICE / "overlay/FrameworksResHummer/res/xml/power_profile.xml"

# SM8750 rev 2.0, PKR110_17.0.0.101. Both cpufreq and time_in_state agree.
POLICIES = {
    0: (384000, 556800, 748800, 960000, 1152000, 1363200, 1555200, 1785600, 1996800, 2227200,
        2400000, 2745600, 2918400, 3072000, 3321600, 3532800),
    6: (1017600, 1209600, 1401600, 1689600, 1958400, 2246400, 2438400, 2649600, 2841600, 3072000,
        3283200, 3513600, 3801600, 4089600, 4204800, 4320000),
}


class CpuProfile(unittest.TestCase):
    def test_profile(self):
        profile = ElementTree.parse(PROFILE)

        def values(name, cast):
            array, = profile.findall(f"./array[@name='{name}']")
            return tuple(cast(el.text) for el in array.findall("value"))

        cores = values("cpu.clusters.cores", int)
        self.assertEqual(cores, (6, 2))
        policy = 0
        for cluster, size in enumerate(cores):
            with self.subTest(policy=policy):
                speeds = values(f"cpu.core_speeds.cluster{cluster}", int)
                current = values(f"cpu.core_power.cluster{cluster}", float)
                self.assertEqual(speeds, POLICIES[policy])
                self.assertEqual(len(current), len(speeds))
                self.assertTrue(all(0 < value < float("inf") for value in current))
            policy += size


if __name__ == "__main__":
    unittest.main()
