# SPDX-License-Identifier: Apache-2.0
"""Exercise both AIDL battery-current paths without starting a HAL."""
import subprocess
import tempfile
import unittest
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[2]
HEALTH = DEVICE / "health"
SERVICE = "android.hardware.health-service.hummer"

BASE = r"""
#pragma once
#include <cstdint>

namespace ndk {
struct ScopedAStatus {
    int code;
    bool isOk() const { return code == 0; }
    static ScopedAStatus fromServiceSpecificError(int code) { return {code}; }
};
}

namespace aidl::android::hardware::health {
struct IHealth {
    enum { STATUS_UNKNOWN = 3 };
};
struct HealthInfo {
    int32_t batteryCurrentMicroamps;
    int32_t batteryCurrentAverageMicroamps;
    int32_t maxChargingCurrentMicroamps;
};
class Health {
  public:
    int32_t raw = 0;
    int error = 0;
    virtual ~Health() = default;
    virtual ndk::ScopedAStatus getCurrentNowMicroamps(int32_t* out) {
        *out = error ? 0 : raw;
        return {error};
    }
    HealthInfo snapshot() {
        HealthInfo info{raw, 0, 2500000};
        UpdateHealthInfo(&info);
        return info;
    }
  protected:
    virtual void UpdateHealthInfo(HealthInfo*) {}
};
}
"""

TEST = r"""
#include <cassert>
#include "HummerHealth.h"

using namespace aidl::android::hardware::health;

int main() {
    HummerHealth service;
    Health& base = service;
    int32_t out = 0;
    for (int i = -32768; i <= 32767; ++i) {
        base.raw = i;
        assert(base.getCurrentNowMicroamps(&out).isOk());
        assert(out == -1000 * i);
        auto snapshot = base.snapshot();
        assert(snapshot.batteryCurrentMicroamps == out);
        assert(snapshot.batteryCurrentAverageMicroamps == 0);
        assert(snapshot.maxChargingCurrentMicroamps == 2500000);
    }
    base.raw = INT32_MIN;
    assert(base.getCurrentNowMicroamps(&out).code == IHealth::STATUS_UNKNOWN && out == 0);
    base.raw = INT32_MAX;
    assert(base.snapshot().batteryCurrentMicroamps == 0);
    base.raw = -323;
    base.error = 7;
    assert(base.getCurrentNowMicroamps(&out).code == 7 && out == 0);
}
"""


class BatteryTest(unittest.TestCase):
    def test_current(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            (tmp / "health-impl").mkdir()
            (tmp / "health-impl/Health.h").write_text(BASE)
            (tmp / "test.cpp").write_text(TEST)
            subprocess.run(["c++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-I", HEALTH,
                            "-I", tmp, "test.cpp", "-o", "test"], cwd=tmp, check=True)
            subprocess.run([tmp / "test"], check=True)

    def test_init_paths(self):
        regular = (HEALTH / f"{SERVICE}.rc").read_text()
        self.assertIn(f"service vendor.health-default /vendor/bin/hw/{SERVICE}\n", regular)
        self.assertIn(f"service vendor.charger /vendor/bin/hw/{SERVICE} --charger\n", regular)
        recovery = (HEALTH / f"{SERVICE}_recovery.rc").read_text()
        self.assertIn(f"service vendor.health-default /system/bin/hw/{SERVICE}_recovery\n", recovery)
        self.assertNotIn("vendor.charger", recovery)
