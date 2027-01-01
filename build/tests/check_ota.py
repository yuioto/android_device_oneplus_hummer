#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare a complete hummer A/B OTA with the target files that produced it."""
import argparse
import base64
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import check_vendor

DEVICE = Path(__file__).resolve().parents[2]
ANDROID = Path(os.environ.get("ANDROID_BUILD_TOP", DEVICE.parents[2])).resolve()
OUT = ANDROID / os.environ.get("OUT_DIR", "out")
HOST = ANDROID / os.environ.get("ANDROID_HOST_OUT", OUT / "host/linux-x86") / "bin"
sys.path.insert(0, str(DEVICE / "build"))
import stage_kernel

sys.path.insert(0, str(ANDROID / "system/update_engine/scripts"))
# The bundled Python interpreter can reuse releasetools' own protobuf runtime.
try:
    from update_metadata_pb2 import DeltaArchiveManifest
except ModuleNotFoundError as error:
    if error.name not in ("google", "google.protobuf"):
        raise
    sys.path.append(str(HOST / "ota_from_target_files"))
    from update_metadata_pb2 import DeltaArchiveManifest

HEADER = struct.Struct(">4sQQI")
STOCK_ABL_SHA256 = "a20904c9969cf1adb4c8dd06acceff90f4d3ba249209914c273540d457146d26"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(text):
    return dict(line.split("=", 1) for line in text.splitlines()
                if "=" in line and not line.lstrip().startswith("#"))


def sha256(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").digest()


def unique(names, label):
    names = list(names)
    result = set(names)
    require(len(names) == len(result), f"Duplicate name in {label}")
    return result


def expected_partitions():
    config = (DEVICE / "BoardConfig.mk").read_text().replace("\\\n", " ")
    android = unique((name for row in re.findall(r"^AB_OTA_PARTITIONS\s*\+=\s*(.*)$",
                                                   config, re.MULTILINE)
                      for name in row.split()), "BoardConfig.mk")
    lines = (DEVICE / "proprietary-firmware.txt").read_text().splitlines()
    radio = unique((line.split(".img;", 1)[0] for line in map(str.strip, lines)
                    if line and not line.startswith("#") and line.endswith(".img;AB")),
                   "proprietary-firmware.txt")
    require(android and radio and not android & radio, "Invalid OTA partition inputs")
    names = android | radio
    require(all(re.fullmatch(r"[a-z0-9_]+", part) for part in names), "Invalid partition name")
    require(not names & {"abl", "ocdt", "persist", "metadata", "userdata"},
            "Unexpected bootloader or per-device partition in the OTA inputs")
    return android, radio


def payload_manifest(package, build):
    with zipfile.ZipFile(package) as archive:
        unique(archive.namelist(), "OTA zip")
        meta = fields(archive.read("META-INF/com/android/metadata").decode())
        require(meta["ota-type"] == "AB", "Expected A/B OTA")
        for key, prop in (("pre-device", "ro.product.system.device"),
                          ("post-build", "ro.build.fingerprint"),
                          ("post-timestamp", "ro.build.date.utc"),
                          ("post-sdk-level", "ro.build.version.sdk")):
            require(meta[key] == build[prop], f"Incorrect {key} for build")
        require(meta.get("ota-wipe", "no").lower() == "no", "Unexpected data wipe request")
        props = fields(archive.read("payload_properties.txt").decode())
        require(props.get("POWERWASH", "0") == "0", "Payload requested a data wipe")
        info = archive.getinfo("payload.bin")
        require(info.compress_type == zipfile.ZIP_STORED, "payload.bin must be stored")
        with package.open("rb") as raw:
            raw.seek(info.header_offset)
            local = raw.read(30)
            require(local[:4] == b"PK\x03\x04", "Missing local payload header")
            offset = raw.tell() + sum(struct.unpack_from("<HH", local, 26))
        require(info.file_size == int(props["FILE_SIZE"]), "Payload size changed")
        for key in ("ota-property-files", "ota-streaming-property-files"):
            require(f"payload.bin:{offset}:{info.file_size}" in meta[key].strip().split(","),
                    f"Inconsistent payload offset or length in {key}")
        with archive.open(info) as src:
            header = src.read(HEADER.size)
            magic, version, size, signature = HEADER.unpack(header)
            require(magic == b"CrAU" and version == 2, "Expected v2 A/B payload")
            require(0 < size <= min(info.file_size - HEADER.size - signature, 64 << 20),
                    "Invalid manifest length")
            data = src.read(size)
            digest = hashlib.sha256(header + data)
            metadata = f"payload_metadata.bin:{offset}:{HEADER.size + size + signature}"
            require(metadata in meta["ota-property-files"].strip().split(","),
                    "Inconsistent payload metadata location")
            require(int(props["METADATA_SIZE"]) == HEADER.size + size and
                    digest.digest() == base64.b64decode(props["METADATA_HASH"], validate=True),
                    "Payload metadata checksum mismatch")
            manifest = DeltaArchiveManifest.FromString(data)
            require(manifest.IsInitialized() and manifest.block_size == 4096,
                    "Incomplete payload or incorrect block size")
            require(not manifest.partial_update and manifest.minor_version == 0,
                    "Expected full update")
            while chunk := src.read(1 << 20):
                digest.update(chunk)
            require(digest.digest() == base64.b64decode(props["FILE_HASH"], validate=True),
                    "Payload file checksum mismatch")
    return manifest, offset


def validate_partitions(manifest, target, radio_root, *, include_stock_abl=False):
    android, radio = expected_partitions()
    if include_stock_abl:
        radio = radio | {"abl"}
    else:
        require(not (target / "RADIO/abl.img").exists(), "Unexpected OTA partition file: abl")
    names = unique((p.partition_name for p in manifest.partitions), "payload")
    ab = unique((target / "META/ab_partitions.txt").read_text().split(), "target files")
    require(names == android | radio, f"Unexpected OTA partition changes: {names ^ (android | radio)}")
    require(ab == names, f"A/B list differs from payload: {ab ^ names}")
    images = {}
    for part in manifest.partitions:
        name = part.partition_name
        require(not part.HasField("old_partition_info") and part.operations,
                f"Not a full update for {name}")
        path = target / ("RADIO" if name in radio else "IMAGES") / (name + ".img")
        entry = part.new_partition_info
        require(entry.size > 0 and path.stat().st_size == entry.size and
                sha256(path) == entry.hash, f"Target file mismatch for {name}")
        if name == "abl":
            require(entry.size == 278528 and entry.hash.hex() == STOCK_ABL_SHA256,
                    "Expected stock PKR110 17.0.0.101 ABL")
        if name in radio:
            require(sha256(radio_root / path.name) == entry.hash, f"Firmware mismatch for {name}")
        images[name] = path
    misc = fields((target / "META/misc_info.txt").read_text())
    for flag in ("avb_enable", "ab_update", "use_dynamic_partitions", "virtual_ab", "vintf_enforce"):
        require(misc.get(flag) == "true", f"Missing target setting {flag}")
    for name in ("boot", "init_boot", "recovery", "vendor_boot", "dtbo"):
        require(images[name].stat().st_size == int(misc[name + "_size"]),
                f"Incorrect partition size for {name}")
    dynamic = manifest.dynamic_partition_metadata
    require(dynamic.snapshot_enabled and
            dynamic.vabc_enabled == (misc.get("virtual_ab_compression") == "true"),
            "Virtual A/B settings mismatch")
    if dynamic.vabc_enabled:
        require(dynamic.vabc_compression_param == misc["virtual_ab_compression_method"] and
                dynamic.cow_version == int(misc["virtual_ab_cow_version"]) and
                dynamic.compression_factor == int(misc["virtual_ab_compression_factor"]),
                "Snapshot compression parameters mismatch")
    groups = dynamic.groups
    require(unique((g.name for g in groups), "super groups") == set(misc["super_partition_groups"].split()),
            "Dynamic partition group mismatch")
    covered = set()
    for group in groups:
        prefix = "super_" + group.name
        members = unique(group.partition_names, group.name)
        require(members == set(misc[prefix + "_partition_list"].split()) and
                not members & covered and members <= android, f"Bad membership in {group.name}")
        covered |= members
        used = sum(images[p].stat().st_size for p in members)
        require(used <= group.size == int(misc[prefix + "_group_size"]),
                f"Invalid capacity for {group.name}")
        print(f"{group.name} uses {used} of {group.size} bytes")
    require(covered == set(misc["dynamic_partition_list"].split()), "Dynamic partition list mismatch")
    print(f"Verified {len(android)} Android images and {len(radio)} firmware images")
    return images


def dtbo(path):
    # add_img_to_target_files may regenerate the AVB footer with a different salt.
    with path.open("rb") as src:
        magic, size = struct.unpack(">II", src.read(8))
        require(magic == 0xd7b7ab1e and 32 <= size <= path.stat().st_size, "Invalid DTBO header")
        src.seek(0)
        return src.read(size)



def check_avb(images, target, host, variant):
    avbtool = host / "avbtool"
    root = images["vbmeta"]
    info = subprocess.check_output([avbtool, "info_image", "--image", root], text=True)
    match = re.search(r"^Flags:\s+([0-9]+)$", info, re.MULTILINE)
    require(match, "Missing top-level vbmeta flags")
    flags = int(match[1])
    if variant in ("user", "userdebug"):
        require(flags == 0, f"Unexpected vbmeta flags {flags} in {variant}")
    digest = subprocess.check_output([avbtool, "calculate_vbmeta_digest", "--image", root,
                                      "--hash_algorithm", "sha256"], text=True).strip()
    require(digest and digest == (target / "META/vbmeta_digest.txt").read_text().strip(),
            "Stale vbmeta digest")
    subprocess.run([avbtool, "verify_image", "--image", root, "--follow_chain_partitions"],
                   check=True, stdout=subprocess.DEVNULL)
    print(f"Verified AVB descriptors and chain using embedded keys, flags={flags}")


def check_first_stage_avb(table):
    # libavb reads chained footers before ueventd creates the remaining nodes.
    entries = [line.split("#", 1)[0].split() for line in table.splitlines()]
    for name in ("boot", "dtbo", "recovery"):
        node = "/dev/block/by-name/" + name
        rows = [row for row in entries if row and row[0] == node]
        require(len(rows) == 1 and len(rows[0]) == 5 and
                rows[0][1:4] == ["/" + name, "emmc", "defaults"] and
                {"first_stage_mount", "recoveryonly", "slotselect", "avb=" + name}
                <= set(rows[0][4].split(",")), f"Missing first-stage AVB device {name}")


def check_modules(images, product, host, tmp):
    dirs = {}
    for part in ("system_dlkm", "vendor_dlkm"):
        dest = tmp / part
        subprocess.run([host / "fsck.erofs", "--no-preserve", f"--extract={dest}", images[part]],
                       check=True)
        dirs[part] = dest / "lib/modules"
    ramdisk = tmp / "ramdisk"
    ramdisk.mkdir()
    fragments = list((tmp / "vendor_boot").glob("vendor_ramdisk*"))
    require(len(fragments) == 1, "Expected one vendor ramdisk")
    with subprocess.Popen([host / "lz4", "-dc", fragments[0]], stdout=subprocess.PIPE) as lz4:
        subprocess.run(["cpio", "-id", "--no-absolute-filenames", "--no-preserve-owner",
                        "--quiet", "lib/modules/*", "system/etc/fstab.qcom"],
                       cwd=ramdisk, stdin=lz4.stdout, check=True)
        require(lz4.wait() == 0, "Invalid LZ4 ramdisk")
    check_first_stage_avb((ramdisk / "system/etc/fstab.qcom").read_text())
    dirs["vendor_boot"] = ramdisk / "lib/modules"
    stage_kernel.validate_layout(dirs, stage_kernel.LAYOUT)
    for part, directory in dirs.items():
        src = product / ("vendor_ramdisk" if part == "vendor_boot" else part) / "lib/modules"
        for path in directory.iterdir():
            require(path.is_file() and sha256(path) == sha256(src / path.name),
                    f"Mismatch in {part}/lib/modules/{path.name}")
    print(f"Verified all {len(stage_kernel.contents(dirs))} module and loader files")


def check_task_profiles(system, vendor):
    etc = system / "etc"
    first_api = fields((vendor / "build.prop").read_text())["ro.product.first_api_level"]
    require(first_api.isdecimal(), "Invalid launch API")
    memory = None
    for path in (etc / "cgroups.json", etc / "task_profiles" / f"cgroups_{first_api}.json",
                 vendor / "etc/cgroups.json"):
        if path != etc / "cgroups.json" and not path.exists():
            continue
        groups = json.loads(path.read_text())
        for group in groups.get("Cgroups", []):
            if group["Controller"] == "memory":
                memory = None
        v2 = groups.get("Cgroups2", {})
        for group in v2.get("Controllers", []):
            if group["Controller"] == "memory":
                require(v2["Path"] == "/sys/fs/cgroup" and group["Path"] == ".",
                        "Unexpected memcg hierarchy")
                memory = group
    require(memory and memory.get("NeedsActivation") and memory.get("MaxActivationDepth", 3) >= 3,
            "Missing v2 memory controls at apps/uid_*/pid_*")
    for name in ("init.qcom.rc", "init.qti.kernel.rc"):
        text = (vendor / "etc/init/hw" / name).read_text()
        require(not re.search(r"/sys/fs/cgroup/memory/bg|/proc/sys/kernel/sched_boost\b|"
                              r"cpu\.uclamp\.(?:colocate|sched_boost_no_override)\b", text),
                f"Legacy task controls in {name}")
    selector = (vendor / "bin/init.kernel.post_boot-sun.sh").read_text()
    require(not re.search(r"/dev/cpuctl/(?:top-app|foreground|ssfg|sstop)/cpu\.shares", selector),
            "Unexpected override of Android CPU weights")
    print("Verified app memory controller and Sun CPU policy")


def zram_defaults():
    defaults = dict(re.findall(r"(?m)^[ \t]*(mmd\.zram\.[\w.]+)=([^\s\\]+)", (DEVICE / "device.mk").read_text()))
    require(defaults.get("mmd.zram.enabled") == "true" and defaults.get("mmd.zram.comp_algorithm"),
            "Missing Android zram policy")
    return defaults


def check_zram_kernel(config, modules):
    algorithm = zram_defaults()["mmd.zram.comp_algorithm"]
    backend = "LZO" if algorithm == "lzo-rle" else algorithm.upper()
    require(config.get(f"CONFIG_ZRAM_BACKEND_{backend}") == "y", f"Missing zram backend for {algorithm}")
    order = []
    for name in ("zsmalloc", "zram"):
        value = config.get("CONFIG_" + name.upper())
        require(value in ("m", "y"), f"Missing {name} in kernel")
        if value == "m":
            require(modules.count(name + ".ko") == 1, f"Missing or duplicate {name} in system_dlkm load list")
            order.append(modules.index(name + ".ko"))
        else:
            require(not order, f"Built-in {name} needs built-in zsmalloc")
    require(order == sorted(order), "Load zsmalloc before zram")


def check_memory_boot(system, vendor, host):
    defaults = zram_defaults()
    props = fields((system / "build.prop").read_text())
    overrides = fields((vendor / "build.prop").read_text())
    for key, value in defaults.items():
        require(props.get(key) == value and overrides.get(key, value) == value, f"Unexpected {key} in image")

    flag = "android.mmd.flags.mmd_enabled"
    result = subprocess.check_output([host / "aconfig", "dump-cache", "--cache", system / "etc/aconfig_flags.pb",
                                      "--filter=fully_qualified_name:" + flag, "--format={state:bool}"],
                                     text=True, timeout=30)
    require(result.splitlines() == ["true"], "Memory daemon disabled in system AConfig")
    services = "\n".join(line.strip() for line in (system / "etc/init/mmd.rc").read_text().splitlines())
    for name in ("mmd", "mmd_setup"):
        binary = system / "bin" / name
        require(binary.is_file() and binary.stat().st_size and
                f"service {name} /system/bin/{name}" in services.splitlines(), f"Missing service {name}")
    for trigger, command in (("sys.boot_completed=1", "exec /system/bin/mmd --set-property"),
                             ("mmd.enabled_aconfig=true", "start mmd_setup"),
                             ("mmd.setup_complete=true", "enable mmd")):
        action = re.search(rf"(?ms)^on property:{re.escape(trigger)}\n(.*?)(?=^(?:on|service|import)[ \t]|\Z)",
                           services)
        require(action and command in action[1].splitlines(),
                f"Missing mmd action for {trigger}")

    script = shell_lines(vendor / "bin/init.kernel.post_boot-memory.sh")
    _, marker, entry = script.partition("function configure_memory_parameters() {")
    require(marker and "configure_memory_parameters" in entry.splitlines(), "Missing memory setup")
    # The extracted vendor script still defines its unused zram helpers.
    helper = r"(?:oplus_)?configure_(?:zram_parameters|hybridswap)"
    active = re.sub(rf"(?ms)^function {helper}\(\) \{{.*?^\}}$", "", script)
    require(not re.search(rf"\b(?:{helper}|swapon|mkswap)\b|>[ \t]*/sys/block/zram0/", active),
            "Vendor memory setup conflicts with mmd")
    print("Verified mmd services, AConfig, zram defaults and vendor memory setup")


def shell_lines(path):
    return "\n".join(line.strip() for line in path.read_text().splitlines() if not line.lstrip().startswith("#"))


def check_sun_boot(vendor):
    props = fields((vendor / "build.prop").read_text())
    for key, value in (("ro.board.platform", "sun"), ("ro.soc.model", "SM8750"),
                       ("ro.bionic.arch", "arm64"), ("ro.bionic.cpu_variant", "oryon"),
                       ("dalvik.vm.isa.arm64.variant", "oryon")):
        require(props.get(key) == value, f"Unexpected {key} for hummer")
    scripts = vendor / "bin"
    dispatcher = shell_lines(scripts / "init.kernel.post_boot.sh")
    require('case "${platformid:-$(getprop ro.board.platform)}" in\n'
            '"618"|"639"|"sun")\n/vendor/bin/sh /vendor/bin/init.kernel.post_boot-sun.sh 2\n;;' in dispatcher,
            "Missing Sun post-boot dispatch when socinfo is unavailable")
    require('if [ -n "$version_mode" ] && [ "$version_mode" != "release" ]; then' in dispatcher.splitlines(),
            "Missing engineering property guard")
    selector = shell_lines(scripts / "init.kernel.post_boot-sun.sh")
    idle = "echo N > /sys/devices/system/cpu/qcom_lpm/parameters/sleep_disabled"
    fallback = re.search(r"(?ms)^\*\)(.*?)^;;", selector)
    require(fallback and idle in fallback[1].splitlines() and "fallback_setting" not in fallback[1],
            "Missing idle release on incomplete CPU topology")
    for suffix, second in (("default_6_2", 6), ("6_1", 6), ("5_2", 5)):
        filename = f"init.kernel.post_boot-sun_{suffix}.sh"
        variant = suffix.removeprefix("default_")
        arm = re.search(rf'(?ms)^"{variant}"\)(.*?)^;;', selector)
        require(arm and "/vendor/bin/sh /vendor/bin/" + filename in arm[1].splitlines(),
                f"Missing selector entry for {suffix}")
        profile = shell_lines(scripts / filename).splitlines()
        for cpu in (0, second):
            require(f'echo "schedutil" > /sys/devices/system/cpu/cpufreq/policy{cpu}/scaling_governor' in profile,
                    f"Missing schedutil for policy{cpu} on {suffix}")
        require(idle in profile and "setprop vendor.post_boot.parsed 1" in profile,
                f"Incomplete post-boot profile {suffix}")
    print("Verified SM8750 Oryon runtime, Sun CPU profiles and idle release")


def check_firmware(vendor):
    mounts = {"firmware_mnt": ("modem", "vfat"), "dsp": ("dsp", "ext4"),
              "bt_firmware": ("bluetooth", "vfat")}
    for table, required in (("fstab.qcom", mounts), ("charger_fw_fstab.qti", ("firmware_mnt",))):
        rows = [line.split("#", 1)[0].split() for line in (vendor / "etc" / table).read_text().splitlines()]
        for name in required:
            dest = vendor / name
            require(dest.is_dir() and not dest.is_symlink(), f"Missing firmware mount {name}")
            volume, fs_type = mounts[name]
            entries = [row for row in rows if len(row) >= 5 and row[1] == "/vendor/" + name]
            require(len(entries) == 1, f"Check {name} in {table}")
            source, _, fs, flags, options = entries[0][:5]
            require(source.endswith("/by-name/" + volume) and fs == fs_type and
                    "ro" in flags.split(",") and "slotselect" in options.split(","),
                    f"Unexpected {name} source or flags in {table}")
    ini = Path("peach_v2/WCNSS_qcom_cfg.ini")
    src = vendor / "etc/wifi" / ini
    firmware = vendor / "firmware/wlan/qca_cld" / ini
    require(src.stat().st_size and sha256(src) == sha256(firmware), "Missing or stale WLAN settings")
    print("Verified normal and charger firmware mount points and WLAN configuration")


def check_bluetooth_profiles(product):
    props = fields(product.read_text())
    require(props.get("bluetooth.device.class_of_device") == "90,2,12",
            "Wrong Bluetooth phone class")
    for role in ("a2dp.source", "avrcp.target", "bas.client", "gatt", "hfp.ag",
                 "hid.device", "hid.host", "map.server", "opp", "pan.nap", "pan.panu",
                 "pbap.server"):
        key = f"bluetooth.profile.{role}.enabled"
        require(props.get(key) == "true", f"Missing Bluetooth role {key}")


def check_bluetooth_audio(vendor, extracted):
    aidl = vendor / "etc/aidl"
    hfp = ET.parse(aidl / "hfp/hfp_codec_capabilities.xml").getroot()
    require(hfp.tag == "hfpOffloadSetting" and
            {"CVSD", "MSBC"} <= {x.get("codec") for x in hfp.findall("configuration")},
            "Incomplete HFP codec settings")
    data = {}
    for kind in ("configurations", "scenarios"):
        name = f"aidl_audio_set_{kind}"
        for ext in (".bfbs", ".json"):
            path = Path("etc/aidl/le_audio") / (name + ext)
            require((vendor / path).is_file() and (extracted / path).is_file() and
                    sha256(vendor / path) == sha256(extracted / path),
                    f"Missing or stale LE Audio input {path}")
        base = aidl / "le_audio" / name
        require(base.with_suffix(".bfbs").read_bytes()[4:8] == b"BFBS",
                f"Invalid LE Audio schema {name}")
        data[kind] = json.loads(base.with_suffix(".json").read_text())[kind]
        require(data[kind], f"Empty LE Audio {kind}")
    names = unique((x["name"] for x in data["configurations"]), "LE Audio configurations")
    for scenario in data["scenarios"]:
        require(names.intersection(scenario["configurations"]),
                f"No matching LE Audio configuration for {scenario['name']}")


def check_ipa(vendor):
    init = vendor / "etc/init"
    actions = ((init / "ipacm-diag.rc").read_text() + "\n" + (init / "ipacm.rc").read_text())
    lines = [line.partition("#")[0].split() for line in actions.splitlines()]
    dest = "/data/vendor/ipa/IPACM_Filter_cfg.xml"
    require(not any(line[:2] == ["service", "vendor.ipacm-diag"] for line in lines),
            "Unshipped IPACM logger scheduled")
    require((vendor / "etc/IPACM_Filter_cfg.xml").is_file() and (vendor / "bin/ipacm").is_file(),
            "Missing IPACM inputs")
    for expected in (["service", "vendor.ipacm", "/system/vendor/bin/ipacm"],
                     ["mkdir", "/data/vendor/ipa", "0770", "radio", "radio"],
                     ["chmod", "0770", "/data/vendor/ipa"],
                     ["copy", "/vendor/etc/IPACM_Filter_cfg.xml", dest],
                     ["chown", "radio", "radio", dest]):
        require(lines.count(expected) == 1, f"Check IPACM action {expected}")


def check_wifi(root):
    for name in ("odm/etc/init/hw/init.oplus.wifi.rc", "odm/bin/init.oplus.wifi.sh",
                 "odm/etc/init/init.vendor.oplus.connectivity.rc", "odm/bin/wlan_ko_insmod.sh",
                 "vendor/etc/init/init.vendor.wlan.rc", "odm/bin/wifisar"):
        require(not (root / name).exists(), f"Stale Wi-Fi input {name}")
    for name in ("vendor/bin/cnss-daemon", "odm/etc/wifi/peach/bdwlan.elf",
                 "odm/etc/wifi/peach/bdwlan1.elf", "odm/etc/wifi/peach/regdb.bin",
                 "odm/etc/wifi/wifisar.cfg", "odm/etc/wifi/sar-vendor-cmd.xml"):
        path = root / name
        require(path.is_file() and path.stat().st_size, f"Missing Wi-Fi input {name}")
    rc = (root / "vendor/etc/init/hw/init.qcom.rc").read_text()
    lines = [line.partition("#")[0].split() for line in rc.splitlines()]
    require(["import", "/odm/etc/init/hw/init.oplus.wifi.rc"] not in lines, "Stale Wi-Fi import")
    for name in ("/mnt/vendor/persist/wlan", "/data/vendor/wifi", "/data/vendor/wifi/sockets",
                 "/data/vendor/wifi/wpa", "/data/vendor/wifi/wpa/sockets"):
        require(any(line[:2] == ["mkdir", name] for line in lines), f"Missing Wi-Fi directory {name}")
    require(["service", "cnss-daemon", "/system/vendor/bin/cnss-daemon", "-n", "-l"] in lines,
            "Missing CNSS daemon")


def check_charger_overheat(vendor):
    resources = vendor / "etc/res"
    desc = resources / "values/charger/animation.txt"
    # Vendor healthd falls back to the default when the descriptor omits overheat or fails.
    names = ["default/charger/battery_overheat"]
    if desc.is_file():
        overrides = re.findall(r"(?m)^[ \t]*overheat:[ \t]*(\S.*)$", desc.read_text())
        if overrides:
            names.append(overrides[-1])
    for name in names:
        image = Path(name + ".png")
        require(not image.is_absolute() and ".." not in image.parts, "Invalid overheat icon path")
        path = resources / "images" / image
        require(path.is_file(), f"Missing charger overheat icon {image}")
        png = path.read_bytes()
        require(png.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR") and b"IDAT" in png[33:-12] and
                png.endswith(b"\0\0\0\0IEND\xae\x42\x60\x82") and all(struct.unpack_from(">II", png, 16)),
                f"Invalid overheat PNG {image}")
        depth, color = png[24:26]
        require((color == 2 and depth == 8) or (color in (0, 3) and depth in (1, 2, 4, 8)),
                f"Unsupported minui PNG format in {image}")


def check_power_supply_labels(vendor):
    policy = (vendor / "etc/selinux/vendor_sepolicy.cil").read_text()
    entries = re.findall(r'(?m)^\s*\(genfscon sysfs "([^"]+)" \(u object_r (\w+) ', policy)
    for topic, supply in (("gauge", "battery"), ("wired", "usb")):
        path = f"/devices/platform/soc/soc:oplus,mms_{topic}/oplus_mms/{topic}/{supply}"
        for suffix, label in (("", f"vendor_sysfs_{supply}_supply"), ("/wakeup", "sysfs_wakeup")):
            require([kind for name, kind in entries if name == path + suffix] == [label],
                    f"Wrong power supply label for {path}{suffix}")


def check_thermal_engine(vendor):
    key = "vendor.thermal-engine.completed"
    contexts = vendor / "etc/selinux/vendor_property_contexts"
    entries = [line.partition("#")[0].split() for line in contexts.read_text().splitlines()]
    require([row[1:] for row in entries if row and row[0] == key] ==
            [["u:object_r:vendor_hummer_thermal_engine_prop:s0", "exact", "bool"]],
            f"Missing exact vendor property context for {key}")


def check_project_id(root):
    key = "ro.separate.soft"
    owners = []
    for name in ("system/system/build.prop", "system_ext/etc/build.prop", "vendor/build.prop",
                 "odm/etc/build.prop", "product/etc/build.prop"):
        for line in (root / name).read_text().splitlines():
            prop, sep, value = line.partition("=")
            if sep and prop.strip() == key:
                owners.append((name, value.strip()))
    require(owners == [("product/etc/build.prop", "24811")],
            f"Wrong product project ID or owner: {owners}")
    contexts = root / "system_ext/etc/selinux/system_ext_property_contexts"
    entries = [line.partition("#")[0].split() for line in contexts.read_text().splitlines()]
    require([row[1:] for row in entries if row and row[0] == key] ==
            [["u:object_r:build_prop:s0", "exact", "string"]],
            f"Missing exact build property context for {key}")
    nfc = root / "odm/etc/nfc"
    mappings = (nfc / "nfc_conf_ref").read_text().splitlines()
    projects = [line.partition("#")[0].partition(":") for line in mappings]
    require([name.strip() for name, sep, ids in projects if sep and "24811" in ids.split()] ==
            ["24811"], "Incorrect NFC project mapping")
    require((nfc / "libnfc-nci.conf_24811").stat().st_size, "Empty NFC project configuration")
    print("Verified PKR110 project ID, property type and NFC configuration")


def check_service_contexts(root):
    owners = {}
    for prefix in ("plat", "system_ext", "product", "vendor", "odm"):
        folder = "system/system" if prefix == "plat" else prefix
        table = root / folder / "etc/selinux" / f"{prefix}_service_contexts"
        for n, line in enumerate(table.read_text().splitlines(), 1):
            fields = line.partition("#")[0].split()
            if not fields:
                continue
            require(len(fields) == 2, f"Invalid service context at {table}:{n}")
            name, label = fields
            require(name not in owners, f"Duplicate Binder service {name} at {table}:{n}")
            owners[name] = label
    require(owners.get("android.hardware.media.c2.IComponentStore/default2") ==
            "u:object_r:hal_codec2_service:s0", "Missing Codec2 default2 service context")
    print(f"Verified {len(owners)} unique Binder service contexts")


def check_ab_properties(root, partitions):
    expected = ",".join(sorted(partitions))
    for path, key in (("vendor/build.prop", "ro.vendor.build.ab_ota_partitions"),
                      ("product/etc/build.prop", "ro.product.ab_ota_partitions")):
        entries = (line.partition("=") for line in (root / path).read_text().splitlines())
        values = [value for prop, sep, value in entries if sep and prop.strip() == key]
        require(values == [expected], f"Missing, duplicate or inconsistent {key} in {path}")


def check_filesystems(images, host, tmp):
    for name in ("system", "system_ext", "vendor", "odm", "product"):
        subprocess.run([host / "fsck.erofs", "--no-preserve", f"--extract={tmp / name}",
                        images[name]], check=True)
    check_ab_properties(tmp, images)
    check_project_id(tmp)
    check_service_contexts(tmp)
    check_vendor.check(tmp, tmp / "system/system")
    check_charger_overheat(tmp / "vendor")
    check_power_supply_labels(tmp / "vendor")
    check_thermal_engine(tmp / "vendor")
    check_firmware(tmp / "vendor")
    check_wifi(tmp)
    check_ipa(tmp / "vendor")
    check_bluetooth_profiles(tmp / "product/etc/build.prop")
    check_bluetooth_audio(tmp / "vendor", ANDROID / "vendor/oneplus/hummer/proprietary/vendor")
    check_task_profiles(tmp / "system/system", tmp / "vendor")
    check_memory_boot(tmp / "system/system", tmp / "vendor", host)
    check_sun_boot(tmp / "vendor")


def check_recovery_init(ramdisk, host):
    def read_entry(name):
        with subprocess.Popen([host / "lz4", "-dc", ramdisk], stdout=subprocess.PIPE) as lz4:
            data = subprocess.check_output(["cpio", "-i", "--quiet", "--to-stdout", name],
                                           stdin=lz4.stdout)
            require(lz4.wait() == 0, "Invalid recovery ramdisk")
            return data

    init = read_entry("system/etc/init/hw/init.rc")
    require(any(line.split() == [b"import", b"/init.recovery.${ro.hardware}.rc"]
                for line in init.splitlines()), "Recovery does not import board init")
    board = "init.recovery.qcom.rc"
    require(read_entry(board) == (DEVICE / "recovery/root" / board).read_bytes(),
            "Missing or stale recovery board init")


def check_kernel(images, target, product, host, tmp):
    for part in ("boot", "init_boot", "recovery", "vendor_boot"):
        with images[part].open("rb") as src:
            header = src.read(44)
        if part == "vendor_boot":
            require(struct.unpack_from("<8sII", header) == (b"VNDRBOOT", 4, 4096),
                    "Invalid vendor_boot v4 header")
        else:
            magic, kernel, ramdisk = struct.unpack_from("<8sII", header)
            require(magic == b"ANDROID!" and struct.unpack_from("<I", header, 40)[0] == 4,
                    f"Invalid {part} v4 header")
            require((kernel > 0) == (part == "boot") and (ramdisk > 0) == (part != "boot"),
                    f"Unexpected contents in {part}")
    for part in ("boot", "vendor_boot", "recovery"):
        subprocess.run([host / "unpack_bootimg", "--boot_img", images[part], "--out", tmp / part],
                       stdout=subprocess.DEVNULL, check=True)
    check_recovery_init(tmp / "recovery/ramdisk", host)
    kernel = tmp / "boot/kernel"
    require(sha256(kernel) == sha256(target / "BOOT/kernel") == sha256(product / "kernel"),
            "Boot kernel mismatch")
    require(sha256(tmp / "vendor_boot/dtb") == sha256(target / "VENDOR_BOOT/dtb") ==
            sha256(product / "dtb.img"), "Vendor DTB mismatch")
    require(dtbo(images["dtbo"]) == dtbo(product / "dtbo.img"), "DTBO data mismatch")
    with kernel.open("rb") as src:
        header = src.read(64)
    size, flags = struct.unpack_from("<QQ", header, 16)
    require(header[56:60] == b"ARMd" and flags & 7 == 2 and 0 < size < (39 << 20),
            "Invalid arm64 4K Image or runtime size")
    bootconfig = fields((tmp / "vendor_boot/bootconfig").read_text())
    require(bootconfig.get("androidboot.hardware") == "qcom" and
            bootconfig.get("androidboot.load_modules_parallel") == "true",
            "Unexpected early boot settings")
    check_modules(images, product, host, tmp)
    configs = tmp / "config"
    release = tmp / "release"
    subprocess.run([sys.executable, "-B", "build/make/tools/extract_kernel.py", "--tools",
                    f"lz4:{host}/lz4", "--input", kernel, "--output-configs", configs,
                    "--output-release", release], check=True)
    for path, name in ((configs, "kernel_configs.txt"), (release, "kernel_version.txt")):
        metadata = target / "META" / name
        require(metadata.is_file() and path.read_bytes() == metadata.read_bytes(),
                f"Missing or stale {metadata}")
    config = fields(configs.read_text())
    modules = (tmp / "system_dlkm/lib/modules/modules.load").read_text().splitlines()
    check_zram_kernel(config, modules)
    for flag in ("CONFIG_ARM64_4K_PAGES", "CONFIG_ANDROID_BINDER_IPC_RUST",
                 "CONFIG_MEMCG", "CONFIG_PSI", "CONFIG_UCLAMP_TASK_GROUP",
                 "CONFIG_CPUSETS_V1", "CONFIG_FAIR_GROUP_SCHED", "CONFIG_CPU_FREQ_GOV_SCHEDUTIL",
                 "CONFIG_ARM_SCMI_CPUFREQ", "CONFIG_CPU_IDLE", "CONFIG_SWAP"):
        require(config.get(flag) == "y", f"Missing {flag} in boot kernel")
    print(f"Verified boot, ramdisks, DTB, DTBO and kernel metadata ({release.read_text().strip()}, "
          f"{size} bytes)")


def readback(host, tmp, package, offset, manifest):
    output = tmp / "partitions"
    output.mkdir()
    subprocess.run([host / "ota_extractor", "--single_thread", f"--payload={package}",
                    f"--payload_offset={offset}", f"--output_dir={output}"], check=True)
    for part in manifest.partitions:
        file = output / (part.partition_name + ".img")
        entry = part.new_partition_info
        require(file.stat().st_size == entry.size and sha256(file) == entry.hash,
                f"Reconstructed partition mismatch for {part.partition_name}")
    print(f"Reconstructed and checked {len(manifest.partitions)} partitions")


def target_files_dir(product, name, explicit=None):
    if explicit is not None:
        target = explicit
    else:
        root = product / "obj/PACKAGING/target_files_intermediates"
        if name:
            require(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", name), "Invalid TARGET_PRODUCT")
            target = root / f"{name}-target_files"
        else:
            candidates = [p for p in root.glob("*-target_files") if p.is_dir()]
            require(len(candidates) == 1, "Select one target-files directory with --target-files or TARGET_PRODUCT")
            target, = candidates
    require((target / "META/misc_info.txt").is_file() and (target / "IMAGES").is_dir(),
            f"Incomplete target files at {target}")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--target-files", type=Path,
                        help="Unpacked target files for this package, overriding TARGET_PRODUCT")
    parser.add_argument("--readback", action="store_true",
                        help="Rebuild every image from payload.bin with AOSP ota_extractor")
    parser.add_argument("--include-stock-abl", action="store_true",
                        help="Require the matching PKR110 17.0.0.101 ABL in this full OTA")
    args = parser.parse_args()
    package = args.package.resolve()
    explicit = args.target_files.resolve() if args.target_files else None
    os.umask(0o022)
    os.chdir(ANDROID)
    product = ANDROID / os.environ.get("ANDROID_PRODUCT_OUT", OUT / "target/product/hummer")
    target = target_files_dir(product, os.environ.get("TARGET_PRODUCT"), explicit)
    props = fields((product / "system/build.prop").read_text())
    manifest, offset = payload_manifest(package, props)
    images = validate_partitions(manifest, target, ANDROID / "vendor/oneplus/hummer/radio",
                                 include_stock_abl=args.include_stock_abl)
    with tempfile.TemporaryDirectory(dir=product.parent) as folder:
        check_kernel(images, target, product, HOST, Path(folder))
        check_avb(images, target, HOST, props["ro.build.type"])
        check_filesystems(images, HOST, Path(folder))
    if args.readback:
        # Drop extracted filesystems before reconstructing the full payload.
        with tempfile.TemporaryDirectory(dir=product.parent) as folder:
            readback(HOST, Path(folder), package, offset, manifest)


if __name__ == "__main__":
    main()
