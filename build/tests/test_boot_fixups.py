# SPDX-License-Identifier: Apache-2.0
"""Check extraction against fixtures and the local offline vendor tree."""
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[2]
TOP = Path(os.environ.get("ANDROID_BUILD_TOP", DEVICE.parents[2])).resolve()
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
    def test_local_nfc_aidl_transport(self):
        key = "odm/etc/vintf/manifest/manifest_oplus_nfc_aidl.xml"
        fixup = FIXUPS["module"].blob_fixups[key]
        service = ('    <hal format="aidl">\n'
                   '        <name>vendor.oplus.hardware.nfc</name>\n'
                   '        <transport>hwbinder</transport>\n'
                   '        <version>3</version>\n'
                   '    </hal>\n')
        other = (service.replace('format="aidl"', 'format="hidl"') +
                 service.replace('hwbinder', 'inet') +
                 service.replace('.nfc<', '.nfcExtns<'))
        expected = service.replace('        <transport>hwbinder</transport>\n', '')
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.xml"
            for newline in ("\n", "\r\n"):
                path.write_bytes((service + other).replace("\n", newline).encode())
                for _ in range(2):
                    fixup.run(None, None, str(path))
                    self.assertEqual(path.read_text(), expected + other)

    def test_optional_ipa_logger(self):
        key = "vendor/etc/init/ipacm-diag.rc"
        fixup = FIXUPS["module"].blob_fixups[key]
        setup = ("on post-fs-data\n    mkdir /data/vendor/ipa 0770 radio radio\n"
                 "    chmod 0770 /data/vendor/ipa\n\n")
        service = ("service vendor.ipacm-diag /system/vendor/bin/ipacm-diag\n"
                   "    class main\n    user radio\n"
                   "    socket ipacm_log_file dgram 660 radio radio\n"
                   "    group radio diag oem_2901")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ipacm-diag.rc"
            for suffix in ("", "\n", "\r\n"):
                path.write_text(setup + service + suffix)
                for _ in range(2):
                    fixup.run(None, None, str(path))
                    self.assertEqual(path.read_text(), setup)
            for changed in (service + "\n    disabled\n", service + "\non boot\n",
                            service.replace("class main", "class core")):
                path.write_text(setup + changed)
                fixup.run(None, None, str(path))
                self.assertEqual(path.read_text(), setup + changed)

    def test_wifi_import(self):
        key = "vendor/etc/init/hw/init.qcom.rc"
        fixup = FIXUPS["module"].blob_fixups[key]
        folder = "/odm/etc/init/hw/"
        drop = "import " + folder + "init.oplus.wifi.rc"
        keep = "import " + folder + "init.oplus.bt.rc\n" + drop + ".backup\n# " + drop + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "init.qcom.rc"
            for line in (drop, drop + "\n", "\t" + drop + "  \r\n"):
                path.write_text(keep + line)
                for _ in range(2):
                    fixup.run(None, None, str(path))
                    self.assertEqual(path.read_text(), keep)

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

    def test_ack_task_controllers(self):
        # The stock descriptor caps v2 memory at apps/, above uid_*/pid_*.
        files = (DEVICE / "proprietary-files.txt").read_text().splitlines()
        self.assertNotIn("vendor/etc/cgroups.json", files)
        root = "/sys/fs/cgroup/memory/bg"
        legacy = (
            f"    mkdir {root} 0750 root system\n"
            f"    write {root}/memory.swappiness 140\n"
            f"    write {root}/memory.move_charge_at_immigrate 1\n"
            f"    chown root system {root}/tasks\n"
            f"    chmod 0660 {root}/tasks\n"
            "    write /proc/sys/kernel/sched_boost 1\n"
            "    write /dev/cpuctl/foreground/cpu.uclamp.sched_boost_no_override 1\n"
            "    write /dev/cpuctl/top-app/cpu.uclamp.colocate 1\n"
        )
        valid = (
            "    write /dev/cpuctl/top-app/cpu.uclamp.min 0\n"
            "    write /dev/cpuctl/foreground/cpu.uclamp.max max\n"
            "    write /sys/fs/cgroup/memory/bg/memory.low 8192\n"
            "    write /sys/fs/cgroup/memory/bga/tasks 123\n"
            "    write /proc/sys/vm/swappiness 100\n"
        )
        self.assertEqual(transform("use_android_cgroups", legacy + valid), valid)
        for rc in ("init.qcom.rc", "init.qti.kernel.rc"):
            with self.subTest(rc=rc):
                text = (VENDOR / "etc/init/hw" / rc).read_text()
                self.assertNotIn(root, text)
                self.assertNotIn("cpu.uclamp.colocate", text)
                self.assertNotIn("sched_boost", text)
                self.assertEqual(transform("use_android_cgroups", text), text)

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
