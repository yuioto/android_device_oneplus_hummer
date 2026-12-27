# SPDX-License-Identifier: Apache-2.0
"""Small fixtures for Hummer's final image checks."""
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_vendor as vendor


class VendorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_namespace(self):
        files = {"vendor/lib64/hw/hal.so", "odm/lib64/hw/hal.so", "odm/lib64/app/hal.so",
                 "vendor/lib64/hal.so", "odm/lib64/hal.so", "vendor/lib64/egl/demo.so"}
        self.assertEqual(vendor.resolve(files, "hal.so"), "odm/lib64/hal.so")
        files.remove("odm/lib64/hal.so")
        self.assertEqual(vendor.resolve(files, "hal.so"), "vendor/lib64/hal.so")
        files.remove("vendor/lib64/hal.so")
        self.assertEqual(vendor.resolve(files, "hal.so"), "vendor/lib64/hw/hal.so")
        self.assertEqual(vendor.resolve(files, "/odm/lib64/hw/hal.so"), "odm/lib64/hw/hal.so")
        self.assertEqual(vendor.resolve(files, "demo.so"), "vendor/lib64/egl/demo.so")
        files.remove("vendor/lib64/hw/hal.so")
        self.assertIsNone(vendor.resolve(files, "hal.so"))
        self.assertIsNone(vendor.resolve(files, "../hw/hal.so"))
        self.assertIsNone(vendor.resolve(files, "hal.so", paths=["/host/lib"]))
        self.assertEqual(vendor.resolve(files, "hal.so", paths=["/odm/lib64/app"]), "odm/lib64/app/hal.so")
        for relative in ("$ORIGIN", "${ORIGIN}/../app"):
            self.assertEqual(vendor.resolve(files, "hal.so", "odm/lib64/app/lib.so", [relative]),
                             "odm/lib64/app/hal.so")

    @patch.object(vendor, "readelf")
    def test_elf_inventory(self, elf):
        lib = self.root / "vendor/lib64"
        lib.mkdir(parents=True)
        header = b"\x7fELF\x02\x01" + bytes(12) + b"\xb7\x00"
        (lib / "liba.so").write_bytes(header)
        (lib / "libdsp.so").write_bytes(b"\x7fELF\x01")
        (lib / "dup.so").symlink_to("liba.so")
        row = ("0x0001 (NEEDED) Shared library: [libc.so]\n"
               "0x001d (RUNPATH) Library runpath: [$ORIGIN:/odm/lib64]\n"
               "0x000e (SONAME) Library soname: [liba.so]\n")
        elf.return_value = row
        one = vendor.scan(self.root)
        self.assertEqual(one, {"vendor/lib64/liba.so": vendor.Dynamic(
            ("libc.so",), ("$ORIGIN", "/odm/lib64"), "liba.so")})
        vendor.check_dependencies(one, {"libc.so"})
        with self.assertRaisesRegex(ValueError, "libc.so needed by"):
            vendor.check_dependencies(one, set())
        (lib / "libb.so").write_bytes(header)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            vendor.scan(self.root)
        elf.return_value = ("File: vendor/lib64/liba.so\n" + row + "File: vendor/lib64/libb.so\n" +
                            row.replace("liba.so", "libb.so").replace("libc.so", "liba.so"))
        vendor.check_dependencies(vendor.scan(self.root), {"libc.so"})
        (lib / "libb.so").write_bytes(header[:-2] + b"\x3e\x00")
        with self.assertRaisesRegex(ValueError, "architecture"):
            vendor.scan(self.root)

    @patch.object(vendor, "readelf")
    def test_defined_entry_point(self, elf):
        row = "23: 0001 12 FUNC GLOBAL DEFAULT 7 registerService"
        for line in (row.replace("7 ", "UND "), row.replace("DEFAULT", "HIDDEN"),
                     row.replace("GLOBAL", "LOCAL"), row.replace("FUNC", "OBJECT"), row + "@OLD"):
            elf.return_value = line
            self.assertFalse(vendor.exports(self.root, "libfoo.so", "registerService"))
        elf.return_value = row + "@@CURRENT"
        self.assertTrue(vendor.exports(self.root, "libfoo.so", "registerService"))

    @patch.object(vendor, "exports", return_value=True)
    def test_sensor_subhals(self, exports):
        configs = [self.root / part / "etc/sensors/hals.conf" for part in ("vendor", "odm")]
        for path in configs:
            path.parent.mkdir(parents=True)
        vendor_conf, odm_conf = configs
        qsh = "vendor/lib64/sensors.qsh.so"
        dynamic = "vendor/lib64/hw/sensors.dynamic_sensor_hal.so"
        extra = "odm/lib64/hw/sensors.other.so"
        files = {qsh, dynamic, extra}
        with self.assertRaisesRegex(ValueError, "missing or duplicate"):
            vendor.check_sensors(self.root, files)
        vendor_conf.write_text("sensors.qsh.so\nsensors.dynamic_sensor_hal.so\n")
        with self.assertRaisesRegex(ValueError, "missing sensor sub-HAL sensors.dynamic"):
            vendor.check_sensors(self.root, {qsh})
        entries = {qsh: "sensorsHalGetSubHal_2_1", dynamic: "sensorsHalGetSubHal_2_1",
                   extra: "sensorsHalGetSubHal"}
        exports.side_effect = lambda root, name, method: entries.get(name) == method
        self.assertEqual(vendor.check_sensors(self.root, files), 2)
        odm_conf.write_text("sensors.other.so\n")
        self.assertEqual(vendor.check_sensors(self.root, files), 3)
        # An earlier implementation with no entry point shadows the working file.
        with self.assertRaisesRegex(ValueError, "entry point in odm/lib64/sensors.qsh"):
            vendor.check_sensors(self.root, files | {"odm/lib64/sensors.qsh.so"})
        odm_conf.write_text("sensors.qsh.so\n")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            vendor.check_sensors(self.root, files)

    @patch.object(vendor, "exports", return_value=True)
    def test_audio_modules(self, exports):
        xml = self.root / "vendor/etc/audio/vendor_audio_interfaces.xml"
        xml.parent.mkdir(parents=True)
        doc = ET.Element("libraries")
        files = {"vendor/bin/hw/audiohalservice.qti": vendor.Dynamic((), (), "")}
        for name in vendor.AUDIO:
            filename = "lib" + name + ".so"
            files["vendor/lib64/" + filename] = vendor.Dynamic((), (), filename)
            ET.SubElement(doc, "library", name=name, libraryName=filename,
                          method="registerService", mandatory="true")
        for name in ("libaudioutils.so", "libaudioutils_hummer.so"):
            files["vendor/lib64/" + name] = vendor.Dynamic((), (), name)
        example = "libaudioserviceexampleimpl_hummer.so"
        impl = "android.hardware.bluetooth.audio-impl_hummer.so"
        bt = "libbluetooth_audio_session_aidl_hummer.so"
        files["vendor/lib64/" + example] = vendor.Dynamic(("libaudioutils_hummer.so",), (), example)
        files["vendor/lib64/" + impl] = vendor.Dynamic((bt,), (), impl)
        files["vendor/lib64/" + bt] = vendor.Dynamic((), (), bt)
        files["odm/lib64/liboprec_audrec.so"] = vendor.Dynamic(("libm.so",), (), "")
        xml.write_bytes(ET.tostring(doc))
        self.assertEqual(vendor.check_audio(self.root, files), 12)
        exports.return_value = False
        with self.assertRaisesRegex(ValueError, "entry point"):
            vendor.check_audio(self.root, files)
        exports.return_value = True
        for remove in ("vendor/lib64/libaudioutils_hummer.so", "odm/lib64/liboprec_audrec.so"):
            with self.assertRaises(ValueError):
                vendor.check_audio(self.root, {k: v for k, v in files.items() if k != remove})
        mandatory = doc.find("library[@name='audiohal-qti']")
        mandatory.set("mandatory", "false")
        xml.write_bytes(ET.tostring(doc))
        with self.assertRaisesRegex(ValueError, "made optional"):
            vendor.check_audio(self.root, files)
        doc.remove(mandatory)
        xml.write_bytes(ET.tostring(doc))
        with self.assertRaisesRegex(ValueError, "audiohal-qti"):
            vendor.check_audio(self.root, files)

    def test_sounddose_provider(self):
        private, public = "libaudioutils_hummer.so", "libaudioutils.so"
        impl, alsa = "libaudioserviceexampleimpl_hummer.so", "libalsautilsv2.so"
        plugin = "vendor/lib64/hw/libaudiocorehal.qti.so"
        objects = {"vendor/lib64/" + name: vendor.Dynamic(deps, (), name)
                   for name, deps in ((private, ()), (public, ()), (impl, (private, alsa)), (alsa, (public,)))}
        for deps in ((public, impl), (alsa, impl), (impl, private, public)):
            objects[plugin] = vendor.Dynamic(deps, (), "libaudiocorehal.qti.so")
            with self.assertRaisesRegex(ValueError, "SoundDose"):
                vendor.check_sounddose(objects, plugin)
        objects[plugin] = vendor.Dynamic((alsa, impl, private), (), "libaudiocorehal.qti.so")
        vendor.check_sounddose(objects, plugin)

    def test_device_manifest_and_labels(self):
        manifest = self.root / "odm/etc/vintf/manifest/audio.xml"
        manifest.parent.mkdir(parents=True)
        manifest.write_text("""<manifest type="device">
            <hal format="aidl">
                <name>android.hardware.audio.core</name>
                <fqname>IModule/virtual</fqname>
                <fqname>IModule/binaural_record</fqname>
            </hal>
            <hal format="aidl">
                <name>vendor.oplus.hardware.virtual_device.audio</name>
                <interface><name>IStatusProvider</name><instance>default</instance></interface>
            </hal>
        </manifest>""")
        contexts = self.root / "vendor/etc/selinux/vendor_service_contexts"
        contexts.parent.mkdir(parents=True)
        labels = "".join(f"{s} u:object_r:hal_audio_service:s0\n" for s in vendor.AUDIO_SERVICES)
        contexts.write_text(labels)
        vendor.check_services(self.root)
        contexts.write_text(labels.replace("hal_audio_service", "default_android_service", 1))
        with self.assertRaisesRegex(ValueError, "service contexts"):
            vendor.check_services(self.root)
        contexts.write_text(labels)
        manifest.write_text(manifest.read_text().replace("IModule/virtual", "IModule/other"))
        with self.assertRaisesRegex(ValueError, "device manifest"):
            vendor.check_services(self.root)
