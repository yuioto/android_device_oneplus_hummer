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

    def test_composer_registries(self):
        def put(file, data):
            path = self.root / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(data)
            return path

        init = ("service vndservicemanager /vendor/bin/vndservicemanager /dev/vndbinder\n"
                "    class core\n    user system\n")
        rc = put("vendor/etc/init/vndservicemanager.rc", init)
        vnd = "display.qservice u:object_r:vendor_qdisplay_service:s0\n"
        legacy = put("vendor/etc/selinux/vndservice_contexts", vnd)
        cwb = ("vendor.oplus.hardware.cwb.ICwbService/default "
               "u:object_r:vendor_hal_vnddisplayconfig_service:s0\n")
        aidl = put("vendor/etc/selinux/vendor_service_contexts", cwb)
        xml = ('<manifest type="device"><hal format="aidl"><name>vendor.oplus.hardware.cwb</name>'
               '<version>2</version><fqname>ICwbService/default</fqname></hal></manifest>')
        manifest = put("odm/etc/vintf/manifest/cwb.xml", xml)
        binary = vendor.Dynamic((), (), "")
        objects = {"vendor/bin/vndservicemanager": binary,
                   "vendor/bin/hw/vendor.qti.hardware.display.composer-service": binary,
                   "vendor/lib64/libcwb_qcom_aidl.so": vendor.Dynamic(
                       ("vendor.oplus.hardware.cwb-V2-ndk.so",), (), "")}
        self.assertEqual(vendor.check_display(self.root, objects), "2")
        for name in objects:
            missing = objects.copy()
            del missing[name]
            with self.subTest(binary=name), self.assertRaisesRegex(ValueError, "missing"):
                vendor.check_display(self.root, missing)
        for path, bad in ((rc, init.replace("/dev/vndbinder", "/dev/binder")),
                          (rc, init + "    disabled\n"), (rc, init + init),
                          (legacy, ""), (legacy, vnd + vnd), (aidl, cwb + cwb),
                          (aidl, cwb.replace("vendor_hal_vnddisplayconfig", "hal_oplus_aidl")),
                          (manifest, xml.replace(">2<", ">1<"))):
            with self.subTest(file=path.name, data=bad):
                original = path.read_text()
                path.write_text(bad)
                with self.assertRaises(ValueError):
                    vendor.check_display(self.root, objects)
                path.write_text(original)

    def test_power_version_follows_provider(self):
        name = "vendor/bin/hw/android.hardware.power-service-qti"
        path = self.root / "vendor/etc/vintf/manifest/power.xml"
        path.parent.mkdir(parents=True)
        xml = ('<manifest type="device"><hal format="aidl"><name>android.hardware.power</name>'
               '<version>7</version><fqname>IPower/default</fqname></hal></manifest>')
        path.write_text(xml)
        lib = "android.hardware.power-V7-ndk.so"
        objects = {name: vendor.Dynamic((lib, "android.hardware.power.stats-V2-ndk.so"), (), "")}
        self.assertEqual(vendor.check_power(self.root, objects), "7")
        path.write_text(xml.replace("<fqname>IPower/default</fqname>",
                                    "<interface><name>IPower</name><instance>default</instance></interface>"))
        self.assertEqual(vendor.check_power(self.root, objects), "7")
        with self.assertRaisesRegex(ValueError, "missing"):
            vendor.check_power(self.root, {})
        for deps in ((), (lib, "android.hardware.power-V6-ndk.so")):
            with self.assertRaisesRegex(ValueError, "IPower/default"):
                vendor.check_power(self.root, {name: vendor.Dynamic(deps, (), "")})
        for changed in (xml.replace(">7<", ">6<"), xml.replace("/default", "/other"),
                        xml.replace("<version>7</version>", "")):
            path.write_text(changed)
            with self.assertRaisesRegex(ValueError, "IPower/default"):
                vendor.check_power(self.root, objects)
        path.write_text(xml)
        extra = self.root / "odm/etc/vintf/manifest/other.xml"
        extra.parent.mkdir(parents=True)
        extra.write_text(xml)
        with self.assertRaisesRegex(ValueError, "IPower/default"):
            vendor.check_power(self.root, objects)

    def snapdragon(self):
        package = "vendor.qti.snapdragonServices"
        instance = f"{package}.ISnapdragonServices/default"
        etc = self.root / "vendor/etc"
        manifest = etc / "vintf/manifest/snapdragon_services.xml"
        rc = etc / "init/snapdragon_services.rc"
        contexts = etc / "selinux/vendor_service_contexts"
        for path in (manifest, rc, contexts):
            path.parent.mkdir(parents=True)
        manifest.write_text(f'<manifest type="device"><hal format="aidl"><name>{package}</name>'
                            '<fqname>ISnapdragonServices/default</fqname></hal></manifest>')
        rc.write_text(f"# Provider\nservice {package} /vendor/bin/snapdragon_services\n"
                      f"    class hal\n    interface aidl {instance}\n"
                      "    user system\n    group system  # primary group\n")
        contexts.write_text(f"{instance} u:object_r:vendor_hal_snapx_service:s0\n")
        deps = vendor.Dynamic((f"{package}-V1-ndk.so",), (), "")
        objects = {"vendor/bin/snapdragon_services": deps,
                   "vendor/bin/hw/vendor.qti.hardware.perf2-hal-service": deps}
        return objects, manifest, rc, contexts

    def test_perf2_requires_a_provider(self):
        objects, manifest, _, _ = self.snapdragon()
        self.assertEqual(vendor.check_snapdragon(self.root, objects), "1")
        for path in objects:
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "missing"):
                vendor.check_snapdragon(self.root, {k: v for k, v in objects.items() if k != path})
        client = "vendor/bin/hw/vendor.qti.hardware.perf2-hal-service"
        qape = vendor.Dynamic(("vendor.qti.snapdragonServices.qape-V1-ndk.so",), (), "")
        with self.assertRaisesRegex(ValueError, "perf2 client"):
            vendor.check_snapdragon(self.root, {**objects, client: qape})
        xml = manifest.read_text()
        for changed in (xml.replace("/default", "/other"),
                        xml.replace("<fqname>", "<version>2</version><fqname>")):
            manifest.write_text(changed)
            with self.assertRaisesRegex(ValueError, "ISnapdragonServices/default"):
                vendor.check_snapdragon(self.root, objects)
        manifest.write_text(xml)
        duplicate = self.root / "odm/etc/vintf/duplicate.xml"
        duplicate.parent.mkdir(parents=True)
        duplicate.write_text(xml)
        with self.assertRaisesRegex(ValueError, "VINTF versions"):
            vendor.check_snapdragon(self.root, objects)

    def test_snapdragon_service_identity(self):
        objects, _, rc, contexts = self.snapdragon()
        service = rc.read_text()
        for changed in (service.replace("user system", "user root"), service.replace("/default", "/other"),
                        service.replace("class hal", "class main"), service + "    disabled\n", service * 2, ""):
            rc.write_text(changed)
            with self.subTest(rc=changed), self.assertRaisesRegex(ValueError, "snapdragon_services.rc"):
                vendor.check_snapdragon(self.root, objects)
        rc.write_text(service)
        labels = contexts.read_text()
        for changed in (labels.replace("snapx", "perf"), labels * 2, ""):
            contexts.write_text(changed)
            with self.assertRaisesRegex(ValueError, "service context"):
                vendor.check_snapdragon(self.root, objects)

    def test_transport_for_local_aidl(self):
        path = self.root / "odm/etc/vintf/manifest/nfc.xml"
        path.parent.mkdir(parents=True)
        xml = ('<manifest type="device"><hal format="aidl"><name>vendor.oplus.hardware.nfc</name>'
               '<transport>hwbinder</transport><fqname>IOplusNfc/default</fqname></hal></manifest>')
        path.write_text(xml)
        with self.assertRaisesRegex(ValueError, "AIDL transport"):
            list(vendor.aidl_instances(self.root, "odm"))
        path.write_text(xml.replace("hwbinder", "inet"))
        self.assertEqual(len(list(vendor.aidl_instances(self.root, "odm"))), 1)
        path.write_text(xml.replace('format="aidl"', 'format="hidl"'))
        self.assertEqual(list(vendor.aidl_instances(self.root, "odm")), [])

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
