#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check extraction against fixtures and the local offline vendor tree."""
import runpy
import sys
import tempfile
import unittest
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[2]
TOP = DEVICE.parents[2]
VENDOR = TOP / "vendor/oneplus/hummer/proprietary/vendor"
sys.path.insert(0, str(TOP / "tools/extract-utils"))
FIXUPS = runpy.run_path(str(DEVICE / "extract-files.py"))

LOADER = "    write /proc/sys/kernel/firmware_config/force_sysfs_fallback 1\n"
START = "    start vendor.modprobe\n"
WAIT = "    wait_for_prop vendor.all.modules.ready 1\n"
STOPPED = "    wait_for_prop init.svc.vendor.modprobe stopped\n"
MOUNT = "    mount_all /vendor/etc/charger_fw_fstab.qti --early\n"
COMPLETE = "    trigger firmware_mounts_complete\n"
READY = "        write /sys/kernel/cnss/fs_ready 1\n"
CHARGE = "    write /sys/kernel/cnss/charger_mode 1\n"
SUN = "    on property:ro.boot.product.vendor.sku=sun\n"
TARGET = (SUN + "        wait /sys/kernel/cnss/fs_ready\n" + READY +
          "on init && property:ro.boot.mode=charger\n" + WAIT + MOUNT +
          "on charger\n" + CHARGE)


def transform(name, text, **kwargs):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fixture"
        path.write_text(text)
        fixup = FIXUPS[name]
        fixup(None, None, str(path), **kwargs)
        fixed = path.read_text()
        fixup(None, None, str(path), **kwargs)
        if fixed != path.read_text():
            raise AssertionError(f"{name} changed the file twice")
        return fixed


class BootFixups(unittest.TestCase):
    def test_firmware_before_pas(self):
        line = "    exec_start gki.modprobe\n"
        self.assertEqual(transform("enable_firmware_requests", line + START + LOADER),
                         line + LOADER + START)
        for bad in (START, LOADER, START + START + LOADER, START + "on boot\n" + LOADER):
            with self.subTest(text=bad), self.assertRaises(ValueError):
                transform("enable_firmware_requests", bad)

    def test_normal_boot_releases_firmware_waiters_before_waiting_for_modules(self):
        fixed = transform("order_firmware_actions", "on post-fs-data\n" + WAIT)
        self.assertEqual(fixed, "on early-boot && property:init.svc.vendor.modprobe=running\n" +
                         STOPPED)
        init = (TOP / "system/core/rootdir/init.rc").read_text()
        self.assertIn("on firmware_mounts_complete\n    rm /dev/.booting", init)
        events = init.split("on late-init\n", 1)[1].split("\non ", 1)[0]
        self.assertLess(events.index("trigger fs\n"), events.index(COMPLETE))
        self.assertLess(events.index(COMPLETE), events.index("trigger early-boot\n"))
        self.assertLess(events.index("trigger early-boot\n"), events.index("trigger boot\n"))

    def test_charger_only_and_transition(self):
        fixed = transform("order_firmware_actions", TARGET, charger=True)
        self.assertIn(MOUNT + COMPLETE, fixed)
        self.assertNotIn("wait_for_prop", fixed)
        self.assertIn("on charger\n    wait /sys/kernel/cnss/charger_mode\n" + CHARGE, fixed)
        self.assertIn("on boot\n", fixed)
        self.assertIn("wait /sys/kernel/cnss/fs_ready\n"
                      "        write /sys/kernel/cnss/charger_mode 0\n" + READY, fixed)
        self.assertNotIn(SUN, fixed)
        for before in (MOUNT, CHARGE, READY, SUN, WAIT, "        wait /sys/kernel/cnss/fs_ready\n"):
            for replacement in ("", before * 2):
                with self.subTest(line=before, copies=replacement.count(before)), self.assertRaises(ValueError):
                    transform("order_firmware_actions", TARGET.replace(before, replacement),
                              charger=True)

    def test_zram_single_owner(self):
        source = ("function configure_memory_parameters() {\n"
                  "#ifdef OPLUS_FEATURE_ZRAM_OPT\n\toplus_configure_hybridswap\n"
                  "#endif /*OPLUS_FEATURE_ZRAM_OPT*/\n\tconfigure_read_ahead_kb_values\n}\n")
        policy = transform("use_android_zram", source)
        self.assertIn("echo 0 > /proc/sys/vm/page-cluster", policy)
        self.assertIn("configure_read_ahead_kb_values", policy)
        self.assertNotIn("oplus_configure_hybridswap", policy)
        for bad in (source + "\tconfigure_zram_parameters\n", source + source, source[1:]):
            with self.subTest(text=bad), self.assertRaises(ValueError):
                transform("use_android_zram", bad)

    def test_extracted_boot_actions(self):
        for name, fixup, charger in (
            ("etc/init/hw/init.qti.kernel.rc", "enable_firmware_requests", False),
            ("etc/init/hw/init.target.rc", "order_firmware_actions", True),
            ("etc/init/hw/init.qti.kernel.target.rc", "order_firmware_actions", False),
            ("bin/init.kernel.post_boot-memory.sh", "use_android_zram", False),
        ):
            with self.subTest(name=name):
                text = (VENDOR / name).read_text()
                self.assertEqual(text, transform(fixup, text, charger=charger))
        rc = (VENDOR / "etc/init/hw/init.qti.kernel.rc").read_text()
        self.assertLess(rc.index("exec_start gki.modprobe"), rc.index(LOADER))
        self.assertLess(rc.index(LOADER), rc.index(START))
        init = (DEVICE / "rootdir/etc/init.hummer.rc").read_text()
        self.assertNotIn("cnss/fs_ready", init)
        self.assertNotIn("scaling_governor", init)


if __name__ == "__main__":
    unittest.main()
