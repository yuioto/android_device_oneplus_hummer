#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Run from the Android root after xsdc has generated the display configuration parser.
set -euo pipefail
umask 022
d=$(cd "$(dirname "$0")/../.." && pwd -P)
config=${1:-$d/configs/display/display_port_0.xml}
out=${OUT_DIR:-out}/soong/.intermediates/frameworks/base/services/core/xsd/display-device-config
f=$out/gen/java/com_android_server_display_config_xsdcgen.srcjar
java=prebuilts/jdk/jdk21/linux-x86/bin
lib=libcore/xml/src/main/java
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
unzip -oq "$f" -d "$tmp"
cat >"$tmp/CheckDisplay.java" <<'JAVA'
import java.io.*;
import com.android.server.display.config.*;
public class CheckDisplay {
    public static void main(String[] args) throws Exception {
        for (String path : args) {
            DisplayConfiguration cfg;
            File file = new File(path);
            try (var in = new FileInputStream(file)) { cfg = XmlParser.read(in); }
            assert cfg != null : path;
            var points = cfg.getScreenBrightnessMap().getPoint();
            double value = -1, nits = -1;
            for (var p : points) {
                double nextValue = p.getValue().doubleValue();
                double nextNits = p.getNits().doubleValue();
                assert nextValue > value && nextNits >= nits : path;
                value = nextValue;
                nits = nextNits;
            }
            assert points.get(0).getValue().doubleValue() == 0 && value == 1 : path;
            var hbm = cfg.getHighBrightnessMode();
            assert hbm.getEnabled() && hbm.getTransitionPoint_all().doubleValue() < value;
            assert hbm.getMinimumLux_all().intValueExact() >= 10000;
            if (path.equals(args[0])) {
                assert !hbm.getAllowInLowPowerMode_all();
                assert Math.round(cfg.getScreenBrightnessDefault().doubleValue()*4094)==1638;
                assert Math.round(hbm.getTransitionPoint_all().doubleValue()*4094)==3515;
                var auto = cfg.getAutoBrightness();
                assert auto.getEnabled() && auto.getLuxToBrightnessMapping().isEmpty();
                assert auto.getBrighteningLightDebounceMillis().intValueExact() == 1000;
                assert auto.getDarkeningLightDebounceMillis().intValueExact() == 3000;
                assert cfg.getRefreshRate().getDefaultRefreshRate().intValueExact() == 120;
                assert cfg.getRefreshRate().getDefaultPeakRefreshRate().intValueExact() == 120;
            }
            System.out.println(file.getName() + " " + points.size() + " points, HBM " +
                    hbm.getTransitionPoint_all() + ", peak map " + nits);
        }
    }
}
JAVA
"$java/javac" -J-Xmx100m -J-XX:ActiveProcessorCount=1 -J-XX:+UseSerialGC -d "$tmp" \
    tools/metalava/stub-annotations/src/main/java/android/annotation/{NonNull,Nullable}.java \
    libcore/luni/src/main/java/libcore/internal/StringPool.java \
    "$lib"/com/android/org/kxml2/io/KXml{Parser,Serializer}.java \
    "$lib"/org/xmlpull/v1/Xml*.java \
    "$tmp"/com/android/server/display/config/*.java "$tmp/CheckDisplay.java"
"$java/java" -Xmx48m -XX:ActiveProcessorCount=1 -XX:+UseSerialGC -ea -cp "$tmp" CheckDisplay \
    "$config" vendor/oneplus/hummer/proprietary/vendor/etc/displayconfig/display_id_*.xml
