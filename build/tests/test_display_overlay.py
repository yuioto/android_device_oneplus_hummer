# SPDX-License-Identifier: Apache-2.0
"""Check the Hummer display policy used without a matching display ID XML."""
import os
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[2]
ANDROID = Path(os.environ.get("ANDROID_BUILD_TOP", DEVICE.parents[2]))
FRAMEWORK = ANDROID / "frameworks/base/core/res/res/values"
OVERLAY = DEVICE / "overlay/FrameworksResHummer/res/values"


class DisplayOverlayTests(unittest.TestCase):
    def test_framework_resources(self):
        def resource(item):
            return item.get("type", item.tag), item.get("name")

        for name in ("config.xml", "dimens.xml"):
            available = {resource(x) for x in ET.parse(FRAMEWORK / name).getroot()}
            for item in ET.parse(OVERLAY / name).getroot():
                with self.subTest(resource=item.get("name")):
                    self.assertIn(resource(item), available)

    def test_managed_color(self):
        config = ET.parse(OVERLAY / "config.xml")
        modes = [int(item.text) for item in config.findall(
            "integer-array[@name='config_availableColorModes']/item")]
        self.assertTrue(modes, "Android hides the color controls without a mode")
        self.assertEqual(modes[0], 0)  # ColorDisplayManager.COLOR_MODE_NATURAL
        self.assertEqual(len(modes), len(set(modes)))
        self.assertEqual(config.findtext("bool[@name='config_setColorTransformAccelerated']"),
                         "true")


if __name__ == "__main__":
    unittest.main()
