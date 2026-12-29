# SPDX-License-Identifier: Apache-2.0
"""Check the Hummer product fragments with and without an IMS implementation."""
from pathlib import Path
import subprocess
import unittest
import xml.etree.ElementTree as ET

DEVICE = Path(__file__).resolve().parents[2]
FLAGS = {"config_device_volte_available", "config_device_vt_available", "config_device_wfc_ims_available"}
FEATURE = "android.hardware.telephony.ims.xml"
OVERLAY = "device/oneplus/hummer/overlay-ims"


def product(ims):
    makefile = """
TARGET_COPY_OUT_VENDOR := vendor
include device.mk
""" + ("include ims.mk\n" if ims else "") + """
$(info files=$(filter %telephony.ims.xml %telephony.cdma.xml %telephony.gsm.xml,$(PRODUCT_COPY_FILES)))
$(info overlays=$(PRODUCT_PACKAGE_OVERLAYS))
$(info packages=$(PRODUCT_PACKAGES))
all: ;
"""
    output = subprocess.run(["make", "-rRs", "-f", "-", "all"], text=True, cwd=DEVICE,
                            input=makefile, check=True, capture_output=True)
    return {key: value.split() for key, value in (line.split("=", 1) for line in output.stdout.splitlines())}


class ImsTests(unittest.TestCase):
    def test_fragment(self):
        base, full = product(False), product(True)
        entry = f"frameworks/native/data/etc/{FEATURE}:vendor/etc/permissions/{FEATURE}"
        self.assertEqual(sorted(f.split("/")[-1] for f in base["files"]),
                         ["android.hardware.telephony.cdma.xml", "android.hardware.telephony.gsm.xml"])
        self.assertEqual(full["files"], base["files"] + [entry])
        self.assertNotIn(OVERLAY, base["overlays"])
        self.assertEqual(full["overlays"], base["overlays"] + [OVERLAY])
        self.assertEqual(full["packages"], base["packages"])

    def test_overlay(self):
        common = ET.parse(DEVICE / "overlay/FrameworksResHummer/res/values/config.xml")
        self.assertFalse(FLAGS & {e.get("name") for e in common.getroot()})
        extra = ET.parse(DEVICE / "overlay-ims/frameworks/base/core/res/res/values/config.xml")
        self.assertEqual(sorted((e.tag, e.get("name"), e.text) for e in extra.getroot()),
                         sorted(("bool", name, "true") for name in FLAGS))


if __name__ == "__main__":
    unittest.main()
