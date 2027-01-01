#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Validate the Hummer vendor namespace, display, audio, power, performance and sensor services."""
import argparse
import os
import posixpath
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import NamedTuple

# AOSP system/linkerconfig/contents/namespace/vendordefault.cc
SEARCH = ("odm/lib64", "vendor/lib64", "vendor/lib64/hw", "vendor/lib64/egl")
AUDIO_SERVICES = {
    "android.hardware.audio.core.IModule/binaural_record",
    "android.hardware.audio.core.IModule/virtual",
    "vendor.oplus.hardware.virtual_device.audio.IStatusProvider/default",
}
REQUIRED = {"agmservice", "palservice", "audiohal-qti", "audiohal-default", "audioeffecthal", "sthal"}
AUDIO = REQUIRED | {"paleventnotifierservice", "listenSoundModel", "btaudio_sw", "asr",
                    "binaural_record", "virtual_audio"}


class Dynamic(NamedTuple):
    needed: tuple
    paths: tuple
    soname: str


def readelf(root, mode, *paths):
    return subprocess.run(["readelf", "-W", mode, *paths], cwd=root, check=True,
                          env={**os.environ, "LC_ALL": "C"}, stdout=subprocess.PIPE,
                          text=True, errors="replace").stdout


def scan(root):
    files = []
    for partition in ("vendor", "odm"):
        for directory in ("bin", "lib64"):
            for path in sorted((root / partition / directory).rglob("*")):
                if path.is_symlink() or not path.is_file():
                    continue
                with path.open("rb") as stream:
                    head = stream.read(20)
                if not head.startswith(b"\x7fELF\x02"):
                    continue  # Includes 32-bit Hexagon DSP libraries.
                if head[5:6] != b"\x01" or head[18:20] != b"\xb7\x00":
                    raise ValueError(f"unexpected ELF64 architecture in {path}")
                files.append(str(path.relative_to(root)))

    objects = {}
    for offset in range(0, len(files), 96):
        batch = files[offset:offset + 96]
        text = readelf(root, "-d", *batch)
        if len(batch) == 1:
            text = f"File: {batch[0]}\n{text}"
        for block in re.split(r"^File: ", text, flags=re.MULTILINE)[1:]:
            name, _, info = block.partition("\n")
            needed = re.findall(r"\(NEEDED\).*\[(.*)\]", info)
            paths = re.findall(r"\(RUNPATH\).*\[(.*)\]", info)
            soname = re.findall(r"\(SONAME\).*\[(.*)\]", info)
            objects[name] = Dynamic(tuple(needed), tuple(":".join(paths).split(":")),
                                    soname[0] if soname else "")
    if not objects or set(objects) != set(files):
        raise ValueError("incomplete readelf report for vendor and ODM")
    return objects


def resolve(objects, name, origin="", paths=()):
    if name.startswith(("/vendor/", "/odm/")):
        return name[1:] if name[1:] in objects else None
    if "/" in name or not name:
        return None
    for path in paths:
        for token in ("$ORIGIN", "${ORIGIN}"):
            path = path.replace(token, "/" + posixpath.dirname(origin))
        path = posixpath.normpath(path)
        if path.startswith(("/odm/", "/vendor/")):
            candidate = f"{path[1:]}/{name}"
            if candidate in objects:
                return candidate
    return next((f"{directory}/{name}" for directory in SEARCH if f"{directory}/{name}" in objects), None)


def check_dependencies(objects, llndk):
    missing = {}
    for path, info in objects.items():
        for name in info.needed:
            if name not in llndk and not resolve(objects, name, path, info.paths):
                missing.setdefault(name, path)
    if missing:
        samples = ", ".join(f"{lib} needed by {src}" for lib, src in sorted(missing.items())[:12])
        raise ValueError(f"{len(missing)} missing vendor dependencies: {samples}")


def exports(root, path, method):
    for line in readelf(root, "--dyn-syms", path).splitlines():
        row = line.split()
        if (len(row) >= 8 and row[3] == "FUNC" and row[4] in ("GLOBAL", "WEAK")
                and row[5] in ("DEFAULT", "PROTECTED") and row[6] != "UND"
                and row[7].split("@@", 1)[0] == method):
            return True
    return False


def check_sounddose(objects, root):
    # Check local-group breadth-first order, including indirect ALSA and NBAIO imports.
    private = "libaudioutils_hummer.so"
    public = "libaudioutils.so"
    impl = "libaudioserviceexampleimpl_hummer.so"
    order = {}
    pending = [root]
    for path in pending:
        if path in order:
            continue
        order[path] = objects[path].soname
        for dep in objects[path].needed:
            target = resolve(objects, dep, path, objects[path].paths)
            if target:
                pending.append(target)
    names = list(order.values())
    if impl not in names:
        return
    first = next((name for name in names if name in (public, private)), None)
    if first != private or private not in objects[root].needed or public in objects[root].needed:
        raise ValueError(f"wrong SoundDose audio utils provider for {root}")


def check_audio(root, objects):
    if "vendor/bin/hw/audiohalservice.qti" not in objects:
        raise ValueError("missing AudioReach HAL service")
    xml = ET.parse(root / "vendor/etc/audio/vendor_audio_interfaces.xml").getroot()
    services = set()
    for entry in xml.findall("library"):
        name = entry.get("name")
        method = entry.get("method")
        library = entry.get("libraryName", "")
        if not name or name in services or not method:
            raise ValueError(f"invalid or duplicate audio module {name!r}")
        if name in REQUIRED and entry.get("mandatory") != "true":
            raise ValueError(f"mandatory audio service made optional: {name}")
        path = resolve(objects, library)
        if not path or objects[path].soname != posixpath.basename(library) or not exports(root, path, method):
            raise ValueError(f"missing audio library or entry point: {library} {method}")
        check_sounddose(objects, path)
        services.add(name)
    if not AUDIO <= services:
        raise ValueError(f"missing audio plug-ins: {sorted(AUDIO - services)}")
    extras = {
        "vendor/lib64/libaudioserviceexampleimpl_hummer.so": "libaudioutils_hummer.so",
        "vendor/lib64/android.hardware.bluetooth.audio-impl_hummer.so": "libbluetooth_audio_session_aidl_hummer.so",
        "odm/lib64/liboprec_audrec.so": "libm.so",
    }
    for path, dep in extras.items():
        if path not in objects or dep not in objects[path].needed:
            raise ValueError(f"missing direct dependency {dep} in {path}")
    for library in ("libaudioutils.so", "libaudioutils_hummer.so", "libaudioserviceexampleimpl_hummer.so",
                    "libbluetooth_audio_session_aidl_hummer.so", "android.hardware.bluetooth.audio-impl_hummer.so"):
        path = resolve(objects, library)
        if not path or objects[path].soname != library:
            raise ValueError(f"wrong or absent audio SONAME: {library}")
    return len(services)


def aidl_instances(root, partition):
    for path in (root / partition / "etc/vintf").rglob("*.xml"):
        manifest = ET.parse(path).getroot()
        if manifest.tag != "manifest" or manifest.get("type") != "device":
            continue
        for hal in manifest.findall("./hal[@format='aidl']"):
            package = hal.findtext("name")
            if hal.findtext("transport") not in (None, "inet"):
                raise ValueError(f"unsupported AIDL transport for {package} in {path}")
            for tag in hal.findall("fqname"):
                yield f"{package}.{tag.text}", hal
            for iface in hal.findall("interface"):
                name = iface.findtext("name")
                for instance in iface.findall("instance"):
                    yield f"{package}.{name}/{instance.text}", hal


def provider_version(root, objects, service, instance):
    package = instance.rsplit(".", 1)[0]
    if service not in objects:
        raise ValueError(f"missing {service}")
    linked = [match[1] for dep in objects[service].needed
              if (match := re.fullmatch(rf"{re.escape(package)}-V([1-9]\d*)-ndk\.so", dep))]
    declared = []
    for part in ("vendor", "odm"):
        for name, hal in aidl_instances(root, part):
            if name == instance:
                declared.extend([v.text for v in hal.findall("version")] or ["1"])
    if len(linked) != 1 or declared != linked:
        raise ValueError(f"{instance} VINTF versions {declared}, linked QTI AIDL versions {linked}")
    return linked[0]


def check_display(root, objects):
    registry = "vendor/bin/vndservicemanager"
    composer = "vendor/bin/hw/vendor.qti.hardware.display.composer-service"
    for binary in (registry, composer):
        if binary not in objects:
            raise ValueError(f"missing {binary}")

    def records(name):
        path = root / "vendor/etc" / name
        if not path.is_file():
            raise ValueError(f"missing {name}")
        return [row for line in path.read_text().splitlines() if (row := line.partition("#")[0].split())]

    rc = records("init/vndservicemanager.rc")
    if (not rc or rc[0] != ["service", "vndservicemanager", "/" + registry, "/dev/vndbinder"]
            or ["class", "core"] not in rc or ["user", "system"] not in rc
            or any(row[0] in {"disabled", "oneshot", "service", "on"} for row in rc[1:])):
        raise ValueError("unexpected vndservicemanager init definition")

    cwb = "vendor.oplus.hardware.cwb.ICwbService/default"
    for contexts, instance, label in (
            ("vndservice_contexts", "display.qservice", "vendor_qdisplay_service"),
            ("vendor_service_contexts", cwb, "vendor_hal_vnddisplayconfig_service")):
        entries = [row[1:] for row in records("selinux/" + contexts) if row[0] == instance]
        if entries != [[f"u:object_r:{label}:s0"]]:
            raise ValueError(f"missing or incorrect service context for {instance}")
    return provider_version(root, objects, "vendor/lib64/libcwb_qcom_aidl.so", cwb)


def check_power(root, objects):
    return provider_version(root, objects, "vendor/bin/hw/android.hardware.power-service-qti",
                            "android.hardware.power.IPower/default")


def check_snapdragon(root, objects):
    service = "vendor/bin/snapdragon_services"
    package = "vendor.qti.snapdragonServices"
    instance = f"{package}.ISnapdragonServices/default"
    version = provider_version(root, objects, service, instance)
    client = "vendor/bin/hw/vendor.qti.hardware.perf2-hal-service"
    if client not in objects or f"{package}-V{version}-ndk.so" not in objects[client].needed:
        raise ValueError(f"missing perf2 client for {instance} V{version}")

    # This dedicated stock rc contains one service and no actions.
    script = root / "vendor/etc/init/snapdragon_services.rc"
    if not script.is_file():
        raise ValueError(f"missing {script.name}")
    rows = [line.partition("#")[0].split() for line in script.read_text().splitlines()]
    rows = [row for row in rows if row]
    options = [["class", "hal"], ["interface", "aidl", instance], ["user", "system"], ["group", "system"]]
    if not rows or rows[0] != ["service", package, "/" + service] or sorted(rows[1:]) != sorted(options):
        raise ValueError(f"unexpected {script.name} service for {instance}")

    contexts = root / "vendor/etc/selinux/vendor_service_contexts"
    rows = [line.partition("#")[0].split() for line in contexts.read_text().splitlines()]
    if [row[1:] for row in rows if row and row[0] == instance] != [["u:object_r:vendor_hal_snapx_service:s0"]]:
        raise ValueError(f"missing or incorrect service context for {instance}")
    return version


def check_services(root):
    declared = {name for name, _ in aidl_instances(root, "odm")}
    contexts = root / "vendor/etc/selinux/vendor_service_contexts"
    labeled = set()
    for line in contexts.read_text().splitlines():
        row = line.partition("#")[0].split()
        if len(row) == 2 and row[1] == "u:object_r:hal_audio_service:s0":
            labeled.add(row[0])
    for records, source in ((declared, "device manifest"), (labeled, "vendor service contexts")):
        if not AUDIO_SERVICES <= records:
            raise ValueError(f"missing audio services in {source}: {sorted(AUDIO_SERVICES - records)}")


def check_sensors(root, objects):
    # HalProxy reads whitespace-separated entries from both partitions.
    files = [root / part / "etc/sensors/hals.conf" for part in ("vendor", "odm")]
    names = [name for config in files if config.is_file() for name in config.read_text().split()]
    if not names or len(names) != len(set(names)):
        raise ValueError("missing or duplicate sensor sub-HAL entries")
    for name in names:
        path = resolve(objects, name)
        if path is None and "/" not in name and f"odm/lib64/hw/{name}" in objects:
            path = f"odm/lib64/hw/{name}"
        if path is None:
            raise ValueError(f"missing sensor sub-HAL {name}")
        if not any(exports(root, path, method) for method in
                   ("sensorsHalGetSubHal", "sensorsHalGetSubHal_2_1")):
            raise ValueError(f"missing sensor sub-HAL entry point in {path}")
    return len(names)


def check(root, system):
    llndk = set((system / "etc/llndk.libraries.txt").read_text().split())
    objects = scan(root)
    check_dependencies(objects, llndk)
    cwb = check_display(root, objects)
    count = check_audio(root, objects)
    power = check_power(root, objects)
    snap = check_snapdragon(root, objects)
    check_services(root)
    sensors = check_sensors(root, objects)
    print(f"Vendor namespace: {len(objects)} ARM64 ELF files, {count} audio entry points, "
          f"{len(AUDIO_SERVICES)} ODM audio declarations and labels, {sensors} sensor sub-HALs, "
          f"ICwbService/default V{cwb}, IPower/default V{power}, ISnapdragonServices/default V{snap}")


if __name__ == "__main__":
    os.umask(0o022)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("product", type=Path)
    args = parser.parse_args()
    check(args.product, args.product / "system")
