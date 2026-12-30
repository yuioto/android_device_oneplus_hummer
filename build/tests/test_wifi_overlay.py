# SPDX-License-Identifier: Apache-2.0
"""Check Hummer's resource names against the Wi-Fi module in this checkout."""
import os
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[2]
ANDROID = Path(os.environ.get("ANDROID_BUILD_TOP", DEVICE.parents[2]))
WIFI = ANDROID / "packages/modules/Wifi/service/ServiceWifiResources/res/values"
OVERLAY = DEVICE / "overlay/WifiResHummer"
NS = "{http://schemas.android.com/apk/res/android}"


class WifiOverlayTests(unittest.TestCase):
    def test_product_resources(self):
        manifest = ET.parse(OVERLAY / "AndroidManifest.xml").find("overlay")
        self.assertEqual(manifest.get(NS + "targetPackage"), "com.android.wifi.resources")
        group = manifest.get(NS + "targetName")
        schema = ET.parse(WIFI / "overlayable.xml")
        allowed = {(item.get("type"), item.get("name"))
                   for policy in schema.findall(f"./overlayable[@name='{group}']/policy")
                   if {"public", "product"} & set(policy.get("type").split("|"))
                   for item in policy.findall("item")}
        self.assertTrue(allowed)
        resources = ET.parse(OVERLAY / "res/values/config.xml").getroot()
        for item in resources:
            with self.subTest(name=item.get("name")):
                self.assertIn((item.tag, item.get("name")), allowed)

    def test_pno_and_softap(self):
        resources = ET.parse(OVERLAY / "res/values/config.xml")
        for name in ("config_wifi_background_scan_support", "config_wifi_softap_ieee80211ac_supported"):
            with self.subTest(name=name):
                self.assertEqual(resources.findtext(f"bool[@name='{name}']"), "true")


if __name__ == "__main__":
    unittest.main()
