# SPDX-License-Identifier: Apache-2.0
"""Replay the AOSP state-node path with a fake property store and control sink."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[2]
TOP = Path(os.environ.get("ANDROID_BUILD_TOP", DEVICE.parents[2])).resolve()
COMMON = TOP / "frameworks/opt/net/wifi/libwifi_hal/wifi_hal_common.cpp"

FIXTURE = r"""
#include <cassert>
#include <cstring>
#include <string>
#define PROPERTY_VALUE_MAX 92
#define WIFI_DRIVER_STATE_CTRL_PARAM "/dev/wlan"
#define WIFI_DRIVER_STATE_ON "ON"
#define WIFI_DRIVER_STATE_OFF "OFF"
static const char DRIVER_PROP_NAME[] = "wlan.driver.status";
static bool is_driver_loaded;
static std::string status, events;
static bool fail_write;
static int property_get(const char *key, char *value, const char *) {
    assert(!strcmp(key, DRIVER_PROP_NAME));
    strcpy(value, status.c_str());
    return status.size();
}
static int property_set(const char *key, const char *value) {
    assert(!strcmp(key, DRIVER_PROP_NAME));
    status = value;
    return 0;
}
static int wifi_change_driver_state(const char *state) {
    if (fail_write) return -1;
    events += state;
    return 0;
}
"""

SCENARIOS = r"""
int main() {
    assert(wifi_unload_driver() == 0 && events.empty());
    fail_write = true;
    assert(wifi_load_driver() != 0);
    assert(wifi_unload_driver() == 0 && events.empty());
    fail_write = false;

    // A cold start may be cancelled before WifiLegacyHal::start publishes ok.
    assert(wifi_load_driver() == 0 && events == "ON" && status.empty());
    assert(wifi_unload_driver() == 0 && events == "ONOFF");
    assert(wifi_unload_driver() == 0 && events == "ONOFF");

    for (const bool ready : {false, true}) {
        events.clear();
        status.clear();
        assert(wifi_load_driver() == 0);
        if (ready) {
            status = "ok";
            assert(is_wifi_driver_loaded());
            assert(wifi_load_driver() == 0);
        }
        fail_write = true;
        assert(wifi_unload_driver() != 0 && events == "ON");
        fail_write = false;
        assert(wifi_unload_driver() == 0 && events == "ONOFF");
        assert(status == "unloaded" && !is_wifi_driver_loaded());
        assert(wifi_unload_driver() == 0 && events == "ONOFF");
    }
}
"""


class WifiDriverState(unittest.TestCase):
    def test_board_control(self):
        board = (DEVICE / "BoardConfig.mk").read_text()
        for suffix, value in (("CTRL_PARAM", "/dev/wlan"), ("ON", "ON"), ("OFF", "OFF")):
            self.assertRegex(board, rf'(?m)^WIFI_DRIVER_STATE_{suffix}\s*:=\s*"{value}"$')
        self.assertNotRegex(board, r"(?m)^WIFI_DRIVER_(?:MODULE_PATH|FW_PATH_\w+)\s*[:?+]?=")
        rc = (DEVICE / "rootdir/etc/init.hummer.rc").read_text()
        self.assertNotIn("/sys/module/wlan/parameters/fwpath", rc)

    def test_stop_before_ready(self):
        source = COMMON.read_text()
        start = source.index("int is_wifi_driver_loaded() {")
        end = source.index("const char *wifi_get_fw_path(", start)
        with tempfile.TemporaryDirectory() as tmp:
            binary = Path(tmp) / "wifi-state"
            subprocess.run(["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-x", "c++",
                            "-", "-o", binary], input=FIXTURE + source[start:end] + SCENARIOS,
                           text=True, check=True, timeout=60)
            subprocess.run([binary], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
