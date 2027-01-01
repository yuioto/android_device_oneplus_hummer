# SPDX-License-Identifier: Apache-2.0
"""Exercise the OTA gates with small, local full-update fixtures."""
import base64
import hashlib
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_ota as ota


class PayloadTest(unittest.TestCase):
    def setUp(self):
        self.build = {"ro.product.system.device": "hummer", "ro.build.fingerprint": "testing",
                      "ro.build.date.utc": "123", "ro.build.version.sdk": "37"}

        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.package = self.root / "update.zip"
        self.manifest = ota.DeltaArchiveManifest(block_size=4096)

    def test_recovery_board_init(self):
        board = (ota.DEVICE / "recovery/root/init.recovery.qcom.rc").read_bytes()
        init = b"import /init.recovery.${ro.hardware}.rc\n"
        self.assertTrue(board)
        with patch.object(ota.subprocess, "Popen") as process, \
                patch.object(ota.subprocess, "check_output") as read:
            process.return_value.__enter__.return_value.wait.return_value = 0
            read.side_effect = [init, board]
            ota.check_recovery_init(self.root / "ramdisk", self.root)
            self.assertEqual([c.args[0][-1] for c in read.call_args_list],
                             ["system/etc/init/hw/init.rc", "init.recovery.qcom.rc"])
            for root, rc in ((b"# " + init, board), (init, b""), (init, b"on init\n")):
                with self.subTest(root=root, rc=rc), self.assertRaises(ValueError):
                    read.side_effect = [root, rc]
                    ota.check_recovery_init(self.root / "ramdisk", self.root)

    def test_target_files_selection(self):
        root = self.root / "obj/PACKAGING/target_files_intermediates"
        first = root / "aosp_hummer-target_files"
        other = root / "other_hummer-target_files"

        def complete(path):
            (path / "IMAGES").mkdir(parents=True)
            (path / "META").mkdir()
            (path / "META/misc_info.txt").write_text("build=yes")

        with self.assertRaises(ValueError):
            ota.target_files_dir(self.root, None)
        complete(first)
        (root / "spare-target_files.zip").touch()
        self.assertEqual(ota.target_files_dir(self.root, None), first)
        for bad in ("missing", "../aosp_hummer", "/absolute", "aosp*"):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                ota.target_files_dir(self.root, bad)
        other.mkdir()
        with self.assertRaises(ValueError):
            ota.target_files_dir(self.root, None)
        with self.assertRaises(ValueError):
            ota.target_files_dir(self.root, "other_hummer")
        complete(other)
        self.assertEqual(ota.target_files_dir(self.root, "other_hummer"), other)
        self.assertEqual(ota.target_files_dir(self.root, "other_hummer", first), first)
        with self.assertRaises(ValueError):
            ota.target_files_dir(self.root, "other_hummer", root)

    def make_ota(self, offset_error=0, meta="", props="", corrupt=False):
        def b64(data):
            return base64.b64encode(hashlib.sha256(data).digest()).decode()

        manifest = self.manifest.SerializeToString()
        metadata = ota.HEADER.pack(b"CrAU", 2, len(manifest), 1) + manifest
        payload = metadata + b"_data"
        with zipfile.ZipFile(self.package, "w") as archive:
            archive.writestr("aux", b"first entry")
            with archive.open("payload.bin", "w", force_zip64=True) as out:
                offset = archive.fp.tell()
                out.write(payload[:-1] + b"!" if corrupt else payload)
            prop = (f"FILE_SIZE={len(payload)}\nFILE_HASH={b64(payload)}\n"
                    f"METADATA_SIZE={len(metadata)}\nMETADATA_HASH={b64(metadata)}\n")
            archive.writestr("payload_properties.txt", prop + props)
            path = f"payload.bin:{offset + offset_error}:{len(payload)}"
            archive.writestr("META-INF/com/android/metadata",
                             "ota-type=AB\npre-device=hummer\npost-build=testing\n"
                             "post-timestamp=123\npost-sdk-level=37\n"
                             f"ota-property-files=payload_metadata.bin:{offset}:{len(metadata)+1},{path}\n"
                             f"ota-streaming-property-files={path}\n" + meta)
        return offset

    def test_local_zip64_header(self):
        expected = self.make_ota()
        manifest, offset = ota.payload_manifest(self.package, self.build)
        self.assertEqual(manifest, self.manifest)
        self.assertEqual(offset, expected)

    def test_reject_inconsistent_or_destructive_updates(self):
        for reason, options in [
            ("offset", {"offset_error": 1}), ("checksum", {"corrupt": True}),
            ("wipe", {"meta": "ota-wipe=YES"}), ("wipe", {"props": "POWERWASH=1"}),
        ]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                self.make_ota(**options)
                ota.payload_manifest(self.package, self.build)
        self.make_ota()
        for prop in self.build:
            with self.subTest(prop=prop), self.assertRaisesRegex(ValueError, "Incorrect"):
                ota.payload_manifest(self.package, {**self.build, prop: "wrong"})

    def test_partial(self):
        self.manifest.partial_update = True
        self.make_ota()
        with self.assertRaisesRegex(ValueError, "full update"):
            ota.payload_manifest(self.package, self.build)

    def test_dtbo_footer_excluded(self):
        path = self.root / "dtbo.img"
        data = struct.pack(">II", 0xd7b7ab1e, 32) + bytes(24)
        path.write_bytes(data + b"new footer")
        self.assertEqual(ota.dtbo(path), data)
        path.write_bytes(data[:-1])
        with self.assertRaisesRegex(ValueError, "DTBO"):
            ota.dtbo(path)

    def partitions(self):
        for name in ("META", "RADIO", "IMAGES", "radio"):
            (self.root / name).mkdir()
        static = {"boot", "init_boot", "recovery", "vendor_boot", "dtbo"}
        android = static | {"system"}
        radio = {"dsp"}
        self.enterContext(patch.object(ota, "expected_partitions", return_value=(android, radio)))
        names = sorted(android | radio)
        (self.root / "META/ab_partitions.txt").write_text("\n".join(names))
        for name in names:
            data = name.encode().ljust(4096, b"\0")
            path = self.root / ("RADIO" if name in radio else "IMAGES") / (name + ".img")
            path.write_bytes(data)
            if name in radio:
                (self.root / "radio" / path.name).write_bytes(data)
            part = self.manifest.partitions.add(partition_name=name)
            part.operations.add(type=0)
            part.new_partition_info.size = len(data)
            part.new_partition_info.hash = ota.sha256(path)
        dynamic = self.manifest.dynamic_partition_metadata
        dynamic.snapshot_enabled = True
        dynamic.groups.add(name="qti", size=4096, partition_names=["system"])
        (self.root / "META/misc_info.txt").write_text(
            "avb_enable=true\nab_update=true\nuse_dynamic_partitions=true\nvirtual_ab=true\n"
            "vintf_enforce=true\nsuper_partition_groups=qti\nsuper_qti_partition_list=system\n"
            "super_qti_group_size=4096\ndynamic_partition_list=system\n" +
            "".join(f"{part}_size=4096\n" for part in sorted(static)))

    def validate(self):
        return ota.validate_partitions(self.manifest, self.root, self.root / "radio")

    def test_ab_properties_match_payload(self):
        android, firmware = ota.expected_partitions()
        normal = android | firmware
        props = {"vendor/build.prop": "ro.vendor.build.ab_ota_partitions",
                 "product/etc/build.prop": "ro.product.ab_ota_partitions"}
        for names, other in ((normal, normal | {"abl"}), (normal | {"abl"}, normal)):
            expected = ",".join(sorted(names))
            for rel, key in props.items():
                file = self.root / rel
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(f"{key}={expected}\n")
            ota.check_ab_properties(self.root, names)
            for rel, key in props.items():
                file = self.root / rel
                good = file.read_text()
                for bad in ("", good * 2, good.replace(expected, ",".join(sorted(other))),
                            good.replace(expected, ",".join(sorted(names, reverse=True)))):
                    with self.subTest(rel=rel, count=len(names), value=bad):
                        file.write_text(bad)
                        with self.assertRaisesRegex(ValueError, key):
                            ota.check_ab_properties(self.root, names)
                        file.write_text(good)

    def test_membership(self):
        self.partitions()
        self.assertEqual(len(self.validate()), 7)
        part = self.manifest.partitions.add(partition_name="abl")
        with self.assertRaisesRegex(ValueError, "Unexpected OTA partition"):
            self.validate()
        part.partition_name = "boot"
        with self.assertRaisesRegex(ValueError, "Duplicate name"):
            self.validate()

    def add_radio(self, name, data):
        with (self.root / "META/ab_partitions.txt").open("a") as out:
            out.write("\n" + name)
        for folder in ("RADIO", "radio"):
            (self.root / folder / (name + ".img")).write_bytes(data)
        part = self.manifest.partitions.add(partition_name=name)
        part.operations.add(type=0)
        part.new_partition_info.size = len(data)
        part.new_partition_info.hash = hashlib.sha256(data).digest()

    def validate_stock_abl(self):
        return ota.validate_partitions(self.manifest, self.root, self.root / "radio",
                                       include_stock_abl=True)

    def test_stock_abl_opt_in(self):
        self.partitions()
        with self.assertRaises(ValueError):
            self.validate_stock_abl()
        data = bytes(278528)
        self.add_radio("abl", data)
        with patch.object(ota, "STOCK_ABL_SHA256", hashlib.sha256(data).hexdigest()):
            images = self.validate_stock_abl()
            self.assertEqual(len(images), 8)
            self.assertEqual(images["abl"], self.root / "RADIO/abl.img")
            with self.assertRaises(ValueError):
                self.validate()
            self.add_radio("ocdt", bytes(4096))
            with self.assertRaises(ValueError):
                self.validate_stock_abl()

    def test_stock_abl_hash_and_source(self):
        self.partitions()
        data = bytes(278528)
        self.add_radio("abl", data)
        with patch.object(ota, "STOCK_ABL_SHA256", "ff" * 32), self.assertRaises(ValueError):
            self.validate_stock_abl()
        (self.root / "radio/abl.img").write_bytes(b"x" * len(data))
        with patch.object(ota, "STOCK_ABL_SHA256", hashlib.sha256(data).hexdigest()), \
                self.assertRaises(ValueError):
            self.validate_stock_abl()

    def test_stock_abl_size(self):
        self.partitions()
        data = bytes(278528 - 4096)
        self.add_radio("abl", data)
        with patch.object(ota, "STOCK_ABL_SHA256", hashlib.sha256(data).hexdigest()), \
                self.assertRaises(ValueError):
            self.validate_stock_abl()

    def test_images_and_firmware(self):
        self.partitions()
        (self.root / "radio/dsp.img").write_bytes(bytes(4096))
        with self.assertRaisesRegex(ValueError, "Firmware mismatch"):
            self.validate()
        (self.root / "IMAGES/boot.img").write_bytes(bytes(4096))
        with self.assertRaisesRegex(ValueError, "Target file mismatch"):
            self.validate()

    def test_dynamic_partitions(self):
        self.partitions()
        dynamic = self.manifest.dynamic_partition_metadata
        dynamic.groups[0].size = 1024
        with self.assertRaisesRegex(ValueError, "capacity"):
            self.validate()
        dynamic.groups[0].partition_names.append("boot")
        with self.assertRaisesRegex(ValueError, "membership"):
            self.validate()
        dynamic.snapshot_enabled = False
        with self.assertRaisesRegex(ValueError, "Virtual A/B"):
            self.validate()

    def test_first_stage_avb_devices(self):
        table = (Path(__file__).resolve().parents[2] / "rootdir/etc/fstab.qcom").read_text()
        ota.check_first_stage_avb(table)
        for name in ("boot", "dtbo", "recovery"):
            row = next(line for line in table.splitlines()
                       if line.startswith("/dev/block/by-name/" + name + " "))
            for replacement in ("", row.replace("slotselect,", ""), row.replace("emmc", "ext4"),
                                row.replace("first_stage_mount,", ""),
                                row.replace("avb=" + name, "avb=vbmeta")):
                with self.subTest(name=name, row=replacement), self.assertRaisesRegex(ValueError, name):
                    ota.check_first_stage_avb(table.replace(row, replacement))

    def test_avb_build_variant_and_digest(self):
        meta = self.root / "META"
        meta.mkdir()
        digest = "1a" * 32
        (meta / "vbmeta_digest.txt").write_text(digest + "\n")
        images = {"vbmeta": self.root / "vbmeta.img"}
        for variant, flags in (("userdebug", 0), ("user", 0), ("eng", 1)):
            with self.subTest(variant=variant), patch("subprocess.check_output",
                    side_effect=[f"Flags: {flags}\n", digest]) as output, \
                    patch("subprocess.run") as verify, patch("builtins.print"):
                ota.check_avb(images, self.root, self.root, variant)
                self.assertEqual(output.call_count, 2)
                self.assertIn("--follow_chain_partitions", verify.call_args.args[0])
                self.assertTrue(verify.call_args.kwargs["check"])
        for variant in ("userdebug", "user"):
            for flags in (1, 2, 3):
                with self.subTest(variant=variant, flags=flags), \
                        patch("subprocess.check_output", return_value=f"Flags: {flags}\n"), \
                        self.assertRaisesRegex(ValueError, "vbmeta flags"):
                    ota.check_avb(images, self.root, self.root, variant)
        with patch("subprocess.check_output", side_effect=["Flags: 0\n", "0" * 64]), \
                self.assertRaisesRegex(ValueError, "Stale vbmeta digest"):
            ota.check_avb(images, self.root, self.root, "userdebug")

    def test_project_id(self):
        inputs = {
            "system/system/build.prop": "",
            "system_ext/etc/build.prop": "",
            "vendor/build.prop": (ota.DEVICE / "vendor.prop").read_text(),
            "odm/etc/build.prop": (ota.DEVICE / "odm.prop").read_text(),
            "product/etc/build.prop": (ota.DEVICE / "product.prop").read_text(),
            "system_ext/etc/selinux/system_ext_property_contexts":
                (ota.DEVICE / "sepolicy/private/property_contexts").read_text(),
            "odm/etc/nfc/nfc_conf_ref": "# 24811:24811\n24811:24811\n",
            "odm/etc/nfc/libnfc-nci.conf_24811": "test\n",
        }
        for name, content in inputs.items():
            file = self.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content)
        ota.check_project_id(self.root)
        for name, broken, reason in (
            ("odm/etc/build.prop", "ro.separate.soft=24811\n", "owner"),
            ("product/etc/build.prop", "ro.separate.soft=24812\n", "project ID"),
            ("system_ext/etc/selinux/system_ext_property_contexts",
             "ro.separate.soft u:object_r:build_prop:s0 prefix string\n", "context"),
            ("odm/etc/nfc/nfc_conf_ref", "24811:248110\n", "mapping"),
            ("odm/etc/nfc/libnfc-nci.conf_24811", "", "configuration"),
        ):
            with self.subTest(file=name):
                (self.root / name).write_text(broken)
                with self.assertRaisesRegex(ValueError, reason):
                    ota.check_project_id(self.root)
                (self.root / name).write_text(inputs[name])

    def test_charger_overheat(self):
        resources = self.root / "etc/res"
        icon = resources / "images/default/charger/battery_overheat.png"
        icon.parent.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "Missing charger overheat icon"):
            ota.check_charger_overheat(self.root)
        png = (ota.ANDROID / "system/core/healthd/images/battery_overheat.png").read_bytes()
        icon.write_bytes(png)
        ota.check_charger_overheat(self.root)
        desc = resources / "values/charger/animation.txt"
        desc.parent.mkdir(parents=True)
        animation = "animation: 3 1 charger/battery_scale\nframe: 300 0 100\n"
        desc.write_text(animation + "# overheat: ignored\nfail: charger/battery_fail\n")
        ota.check_charger_overheat(self.root)

        desc.write_text(animation + "overheat: old\n  overheat:  charger/warm\n")
        with self.assertRaisesRegex(ValueError, "Missing charger overheat icon charger/warm"):
            ota.check_charger_overheat(self.root)
        custom = resources / "images/charger/warm.png"
        custom.parent.mkdir()
        custom.write_bytes(png)
        ota.check_charger_overheat(self.root)
        for bad in (b"", png[:32], png[:33], png[:-1], png[:16] + bytes(4) + png[20:],
                    png[:25] + b"\x06" + png[26:]):
            custom.write_bytes(bad)
            with self.assertRaisesRegex(ValueError, "PNG"):
                ota.check_charger_overheat(self.root)
        desc.write_text(animation + "overheat: ../other\n")
        with self.assertRaisesRegex(ValueError, "Invalid overheat icon path"):
            ota.check_charger_overheat(self.root)

    def test_power_supply_labels(self):
        policy = self.root / "etc/selinux/vendor_sepolicy.cil"
        policy.parent.mkdir(parents=True)
        lines = []
        for row in (ota.DEVICE / "sepolicy/vendor/genfs_contexts").read_text().splitlines():
            if row.startswith("genfscon sysfs ") and "/oplus_mms/" in row:
                _, _, path, context = row.split()
                label = context.split(":")[2]
                lines.append(f'(genfscon sysfs "{path}" (u object_r {label} ((s0) (s0))))\n')
        self.assertEqual(len(lines), 4)
        policy.write_text("".join(lines))
        ota.check_power_supply_labels(self.root)
        for row in lines:
            for replacement in ("", row + row, row.replace("object_r ", "object_r wrong_")):
                with self.subTest(row=row, replacement=replacement):
                    policy.write_text("".join(lines).replace(row, replacement))
                    with self.assertRaisesRegex(ValueError, "Wrong power supply label"):
                        ota.check_power_supply_labels(self.root)

    def test_thermal_engine_property(self):
        contexts = self.root / "etc/selinux/vendor_property_contexts"
        contexts.parent.mkdir(parents=True)
        row = ("vendor.thermal-engine.completed "
               "u:object_r:vendor_hummer_thermal_engine_prop:s0 exact bool\n")
        contexts.write_text((ota.DEVICE / "sepolicy/vendor/property_contexts").read_text())
        ota.check_thermal_engine(self.root)
        contexts.write_text(row)
        ota.check_thermal_engine(self.root)
        for broken in ("# " + row, row + row, row.replace("exact", "prefix"),
                       row.replace("bool", "string"),
                       row.replace("vendor_hummer_thermal_engine_prop", "vendor_default_prop")):
            with self.subTest(context=broken):
                contexts.write_text(broken)
                with self.assertRaisesRegex(ValueError, "Missing exact vendor property context"):
                    ota.check_thermal_engine(self.root)

    def test_service_contexts(self):
        paths = {}
        for name in ("plat", "system_ext", "product", "vendor", "odm"):
            base = self.root / ("system/system" if name == "plat" else name) / "etc/selinux"
            base.mkdir(parents=True)
            paths[name] = base / (name + "_service_contexts")
            paths[name].write_text("# generated\n")
        row = "android.hardware.media.c2.IComponentStore/default2 u:object_r:hal_codec2_service:s0\n"
        paths["plat"].write_text(row)
        ota.check_service_contexts(self.root)
        for owner in paths:
            with self.subTest(owner=owner):
                paths[owner].write_text((row if owner == "plat" else "") + row)
                with self.assertRaisesRegex(ValueError, "Duplicate Binder service"):
                    ota.check_service_contexts(self.root)
                paths[owner].write_text(row if owner == "plat" else "")
        paths["plat"].write_text(row.replace("hal_codec2", "hal_audio"))
        with self.assertRaisesRegex(ValueError, "Codec2 default2"):
            ota.check_service_contexts(self.root)

    def test_bluetooth_profiles(self):
        ota.check_bluetooth_profiles(ota.DEVICE / "product.prop")
        props = self.root / "build.prop"
        roles = [line.split("=", 1)[0] for line in (ota.DEVICE / "product.prop").read_text().splitlines()
                 if line.startswith("bluetooth.profile.") and line.endswith(".enabled=true")]
        self.assertEqual(len(set(roles)), 12)
        phone = "bluetooth.device.class_of_device=90,2,12"
        lines = ["ro.bluetooth.a2dp_offload.supported=true", phone] + [key + "=true" for key in roles]
        props.write_text("\n".join(lines))
        ota.check_bluetooth_profiles(props)
        for value in ("", "bluetooth.device.class_of_device=0,0,0"):
            props.write_text("\n".join(lines).replace(phone, value))
            with self.assertRaisesRegex(ValueError, "Wrong Bluetooth phone class"):
                ota.check_bluetooth_profiles(props)
        for key in roles:
            for value in ("", key + "=false"):
                props.write_text("\n".join(lines).replace(key + "=true", value))
                with self.assertRaisesRegex(ValueError, "Missing Bluetooth role"):
                    ota.check_bluetooth_profiles(props)

    def test_bluetooth_audio_inputs(self):
        aidl = self.root / "etc/aidl"
        le = aidl / "le_audio"
        le.mkdir(parents=True)
        (aidl / "hfp").mkdir()
        hfp = aidl / "hfp/hfp_codec_capabilities.xml"
        hfp.write_text('<hfpOffloadSetting><configuration codec="CVSD"/>'
                       '<configuration codec="MSBC"/></hfpOffloadSetting>')
        schema = b"\x08\0\0\0BFBS"
        for kind in ("configurations", "scenarios"):
            (le / f"aidl_audio_set_{kind}.bfbs").write_bytes(schema)
        (le / "aidl_audio_set_configurations.json").write_text('{"configurations":[{"name":"A"}]}')
        cases = le / "aidl_audio_set_scenarios.json"
        cases.write_text('{"scenarios":[{"name":"Media","configurations":["B","A"]}]}')
        ota.check_bluetooth_audio(self.root, self.root)
        cases.write_text('{"scenarios":[{"name":"Media","configurations":["B"]}]}')
        with self.assertRaisesRegex(ValueError, "No matching LE Audio"):
            ota.check_bluetooth_audio(self.root, self.root)
        bfbs = le / "aidl_audio_set_scenarios.bfbs"
        bfbs.write_bytes(b"placeholder")
        with self.assertRaisesRegex(ValueError, "Invalid LE Audio schema"):
            ota.check_bluetooth_audio(self.root, self.root)
        bfbs.unlink()
        with self.assertRaisesRegex(ValueError, "Missing or stale LE Audio"):
            ota.check_bluetooth_audio(self.root, self.root)
        hfp.write_text('<hfpOffloadSetting><configuration codec="CVSD"/></hfpOffloadSetting>')
        with self.assertRaisesRegex(ValueError, "Incomplete HFP"):
            ota.check_bluetooth_audio(self.root, self.root)

    def test_ipacm_startup(self):
        inputs = [self.root / "bin/ipacm", self.root / "etc/IPACM_Filter_cfg.xml"]
        for path in inputs:
            path.parent.mkdir(parents=True)
            path.write_bytes(b"data")
        folder = self.root / "etc/init"
        folder.mkdir()
        dest = "/data/vendor/ipa/IPACM_Filter_cfg.xml"
        live = ("service vendor.ipacm /system/vendor/bin/ipacm\non post-fs-data\n"
                f"    copy /vendor/etc/IPACM_Filter_cfg.xml {dest}\n    chown radio radio {dest}\n")
        setup = ("on post-fs-data\n    mkdir /data/vendor/ipa 0770 radio radio\n"
                 "    chmod 0770 /data/vendor/ipa\n")
        main, diag = folder / "ipacm.rc", folder / "ipacm-diag.rc"
        main.write_text(live)
        diag.write_text(setup)
        ota.check_ipa(self.root)
        for script, content in ((main, live.replace("chown radio", "chown system")),
                                (diag, setup.replace("mkdir", "removed")),
                                (diag, setup + "service vendor.ipacm-diag /system/vendor/bin/ipacm-diag\n")):
            script.write_text(content)
            with self.assertRaisesRegex(ValueError, "IPACM"):
                ota.check_ipa(self.root)
            script.write_text(live if script == main else setup)
        inputs[0].unlink()
        with self.assertRaisesRegex(ValueError, "Missing IPACM inputs"):
            ota.check_ipa(self.root)

    def test_peach_wifi(self):
        rc = self.root / "vendor/etc/init/hw/init.qcom.rc"
        rc.parent.mkdir(parents=True)
        cmd = "service cnss-daemon /system/vendor/bin/cnss-daemon -n -l\n"
        dirs = ["/mnt/vendor/persist/wlan", "/data/vendor/wifi", "/data/vendor/wifi/sockets",
                "/data/vendor/wifi/wpa", "/data/vendor/wifi/wpa/sockets"]
        setup = "".join(f"    mkdir {name} 0770 wifi wifi\n" for name in dirs)
        rc.write_text(setup + cmd)
        for name in ("vendor/bin/cnss-daemon", "odm/etc/wifi/peach/bdwlan.elf",
                     "odm/etc/wifi/peach/bdwlan1.elf", "odm/etc/wifi/peach/regdb.bin",
                     "odm/etc/wifi/wifisar.cfg", "odm/etc/wifi/sar-vendor-cmd.xml"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"data")
        ota.check_wifi(self.root)
        for bad, reason in ((setup, "CNSS"), (cmd, "directory"),
                            ("import /odm/etc/init/hw/init.oplus.wifi.rc\n", "import")):
            rc.write_text(bad)
            with self.assertRaisesRegex(ValueError, reason):
                ota.check_wifi(self.root)
        rc.write_text(setup + cmd)
        (self.root / "odm/etc/wifi/peach/bdwlan1.elf").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "bdwlan1"):
            ota.check_wifi(self.root)
        (self.root / "odm/bin").mkdir()
        (self.root / "odm/bin/init.oplus.wifi.sh").touch()
        with self.assertRaisesRegex(ValueError, "Stale Wi-Fi input"):
            ota.check_wifi(self.root)

    def test_firmware_mounts(self):
        root = self.root
        (root / "etc").mkdir()
        entries = []
        for name, volume, fs in (("firmware_mnt", "modem", "vfat"), ("dsp", "dsp", "ext4"),
                                 ("bt_firmware", "bluetooth", "vfat")):
            (root / name).mkdir()
            entries.append(f"/dev/block/by-name/{volume} /vendor/{name} {fs} ro wait,slotselect\n")
        table = root / "etc/fstab.qcom"
        table.write_text("".join(entries))
        charger = root / "etc/charger_fw_fstab.qti"
        charger.write_text(entries[0])
        for sub in ("etc/wifi", "firmware/wlan/qca_cld"):
            ini = root / sub / "peach_v2/WCNSS_qcom_cfg.ini"
            ini.parent.mkdir(parents=True)
            ini.write_text("END\n")
        with patch("builtins.print"):
            ota.check_firmware(root)
        ini.write_text("old\n")
        with self.assertRaisesRegex(ValueError, "WLAN settings"):
            ota.check_firmware(root)
        charger.write_text(entries[0].replace(",slotselect", ""))
        with self.assertRaisesRegex(ValueError, "source or flags"):
            ota.check_firmware(root)
        (root / "dsp").rmdir()
        with self.assertRaisesRegex(ValueError, "Missing firmware mount dsp"):
            ota.check_firmware(root)

    def test_process_controller_merge_order(self):
        system, vendor = self.root / "system", self.root / "vendor"
        (vendor / "etc/init/hw").mkdir(parents=True)
        (vendor / "bin").mkdir()
        (system / "etc/task_profiles").mkdir(parents=True)
        (vendor / "build.prop").write_text("ro.product.first_api_level=35\n")
        for name in ("init.qcom.rc", "init.qti.kernel.rc"):
            (vendor / "etc/init/hw" / name).write_text("on init\n")
        selector = vendor / "bin/init.kernel.post_boot-sun.sh"
        selector.touch()
        settings = ('{"Cgroups2":{"Path":"/sys/fs/cgroup","Controllers":['
                    '{"Controller":"memory","Path":".","NeedsActivation":true,'
                    '"MaxActivationDepth":3}]}}')
        override = settings.replace("Depth\":3", "Depth\":1")
        (system / "etc/cgroups.json").write_text(settings)
        (system / "etc/task_profiles/cgroups_30.json").write_text(override)
        with patch("builtins.print"):
            ota.check_task_profiles(system, vendor)
        for path in (system / "etc/task_profiles/cgroups_35.json", vendor / "etc/cgroups.json"):
            path.write_text(override)
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "memory controls"):
                ota.check_task_profiles(system, vendor)
        (vendor / "etc/cgroups.json").write_text(settings)
        selector.write_text("echo 4096 > /dev/cpuctl/foreground/cpu.shares\n")
        with self.assertRaisesRegex(ValueError, "CPU weights"):
            ota.check_task_profiles(system, vendor)
        (vendor / "etc/init/hw/init.qcom.rc").write_text("write /proc/sys/kernel/sched_boost 1\n")
        with self.assertRaisesRegex(ValueError, "Legacy task controls"):
            ota.check_task_profiles(system, vendor)

    def test_memory_daemon(self):
        system, vendor = self.root / "system", self.root / "vendor"
        (system / "etc/init").mkdir(parents=True)
        for part in (system, vendor):
            (part / "bin").mkdir(parents=True)
        props = "".join(f"{k}={v}\n" for k, v in ota.zram_defaults().items())
        (system / "build.prop").write_text(props)
        (vendor / "build.prop").touch()
        services = system / "etc/init/mmd.rc"
        rc = ("service mmd /system/bin/mmd\n    disabled\n"
              "service mmd_setup /system/bin/mmd_setup\n    oneshot\n"
              "on property:sys.boot_completed=1\n    # Copy flag\n    exec /system/bin/mmd --set-property\n"
              "on property:mmd.enabled_aconfig=true\n\n    start mmd_setup\n"
              "on property:mmd.setup_complete=true\n    enable mmd\n")
        services.write_text(rc)
        for name in ("mmd", "mmd_setup"):
            (system / "bin" / name).write_bytes(b"daemon")
        script = vendor / "bin/init.kernel.post_boot-memory.sh"
        setup = ("function configure_zram_parameters() {\n    swapon /dev/block/zram0\n}\n"
                 "function configure_memory_parameters() {\n    # configure_zram_parameters\n"
                 "    configure_thp\n}\nconfigure_memory_parameters\n")
        script.write_text(setup)
        with patch.object(ota.subprocess, "check_output", return_value="true\n") as flag, patch("builtins.print"):
            ota.check_memory_boot(system, vendor, self.root)
            self.assertIn(system / "etc/aconfig_flags.pb", flag.call_args.args[0])
            self.assertIn("--filter=fully_qualified_name:android.mmd.flags.mmd_enabled", flag.call_args.args[0])
            for value in ("", "false\n", "true\nfalse\n"):
                flag.return_value = value
                with self.subTest(value=value), self.assertRaisesRegex(ValueError, "AConfig"):
                    ota.check_memory_boot(system, vendor, self.root)
            flag.return_value = "true\n"
            for path, content, error in (
                (system / "build.prop", "", "mmd.zram"),
                (vendor / "build.prop", "mmd.zram.enabled=false\n", "mmd.zram"),
                (system / "bin/mmd_setup", "", "Missing service mmd_setup"),
                (services, rc.replace("start mmd_setup", "# start mmd_setup"), "action"),
                (services, rc.replace("enable mmd", "on boot\n    enable mmd"), "action"),
                (script, setup.replace("# configure_", "oplus_configure_"), "conflicts"),
                (script, setup.replace("configure_thp", "mkswap /dev/block/zram0"), "conflicts"),
                (script, "swapon /dev/block/zram0\n" + setup, "conflicts"),
                (script, setup + "echo 1 > /sys/block/zram0/reset\n", "conflicts"),
            ):
                original = path.read_bytes()
                path.write_text(content)
                with self.subTest(error=error, path=path), self.assertRaisesRegex(ValueError, error):
                    ota.check_memory_boot(system, vendor, self.root)
                path.write_bytes(original)

    def test_zram_modules(self):
        load = ["zsmalloc.ko", "zram.ko"]
        config = {"CONFIG_ZRAM": "m", "CONFIG_ZSMALLOC": "m", "CONFIG_ZRAM_BACKEND_LZ4": "y"}
        with patch.object(ota, "zram_defaults", return_value={"mmd.zram.comp_algorithm": "lz4"}):
            ota.check_zram_kernel(config, load)
            ota.check_zram_kernel(dict(config, CONFIG_ZSMALLOC="y"), load[1:])
            ota.check_zram_kernel(dict(config, CONFIG_ZSMALLOC="y", CONFIG_ZRAM="y"), [])
            for entries, change in ((load[::-1], {}), (load[:1], {}), (load[1:], {}), (load * 2, {}),
                                    (load, {"CONFIG_ZRAM_BACKEND_LZ4": "n"}), (load, {"CONFIG_ZSMALLOC": "n"}),
                                    (load, {"CONFIG_ZRAM": "y"})):
                with self.subTest(entries=entries, change=change), self.assertRaises(ValueError):
                    ota.check_zram_kernel({**config, **change}, entries)
        with patch.object(ota, "zram_defaults", return_value={"mmd.zram.comp_algorithm": "lzo-rle"}):
            ota.check_zram_kernel(dict(config, CONFIG_ZRAM_BACKEND_LZO="y"), load)

    def test_sun_profiles(self):
        props = self.root / "build.prop"
        props.write_text("ro.board.platform=sun\nro.soc.model=SM8750\nro.bionic.arch=arm64\n"
                         "ro.bionic.cpu_variant=oryon\ndalvik.vm.isa.arm64.variant=oryon\n")
        scripts = self.root / "bin"
        scripts.mkdir()
        dispatch = scripts / "init.kernel.post_boot.sh"
        dispatch.write_text('case "${platformid:-$(getprop ro.board.platform)}" in\n'
                            '\t"618"|"639"|"sun")\n\t# Sun\n'
                            '\t/vendor/bin/sh /vendor/bin/init.kernel.post_boot-sun.sh 2\n\t;;\nesac\n'
                            'if [ -n "$version_mode" ] && [ "$version_mode" != "release" ]; then\n:\nfi\n')
        idle = "echo N > /sys/devices/system/cpu/qcom_lpm/parameters/sleep_disabled"
        parsed = "setprop vendor.post_boot.parsed 1"
        variants = scripts / "init.kernel.post_boot-sun.sh"
        arms = ""
        for suffix, second in (("default_6_2", 6), ("6_1", 6), ("5_2", 5)):
            filename = f"init.kernel.post_boot-sun_{suffix}.sh"
            arms += f'"{suffix[-3:]}")\n\t/vendor/bin/sh /vendor/bin/{filename}\n\t;;\n'
            profile = scripts / filename
            body = "".join(f'echo "schedutil" > /sys/devices/system/cpu/cpufreq/policy{cpu}/scaling_governor\n'
                           for cpu in (0, second))
            profile.write_text(f"{body}{idle}\n{parsed}\n")
        selector = f'case "$variant" in\n{arms}*)\n\t{idle}\n\t;;\nesac\n'
        variants.write_text(selector)
        with patch("builtins.print"):
            ota.check_sun_boot(self.root)
        for path, start, change in (
            (props, "platform=sun", "platform="), (props, "SM8750", "unknown"),
            (props, "arch=arm64", "arch=arm"), (props, "cpu_variant=oryon", "cpu_variant=generic"),
            (props, "arm64.variant=oryon", "arm64.variant=generic"),
            (dispatch, "getprop ro.board.platform", "false"), (dispatch, '|"sun"', ''),
            (dispatch, "-n", "-z"), (dispatch, "sun.sh 2", "sun.sh 1"),
            (variants, idle, f"# {idle}"), (variants, idle, f"fallback_setting\n{idle}"),
            (variants, "sun_6_1", "sun_5_2"), (profile, "echo", "# echo"),
            (profile, parsed, f"# {parsed}"), (profile, idle, f"# {idle}"),
        ):
            original = path.read_text()
            path.write_text(original.replace(start, change))
            with self.subTest(start=start, change=change), self.assertRaises(ValueError):
                ota.check_sun_boot(self.root)
            path.write_text(original)


if __name__ == "__main__":
    unittest.main()
