// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <cstdint>
#include <health-impl/Health.h>
#include <health/utils.h>

namespace aidl::android::hardware::health {

class HummerHealth final : public Health {
  public:
    using Health::Health;

    void OnInit(HalHealthLoop* loop, healthd_config* config) override {
        Health::OnInit(loop, config);

        // A missing gauge at startup puts BatteryMonitor in mains-only mode.
        if (config->periodic_chores_interval_fast == -1 &&
            config->periodic_chores_interval_slow == -1) {
            healthd_config defaults;
            ::android::hardware::health::InitHealthdConfig(&defaults);
            config->periodic_chores_interval_fast = defaults.periodic_chores_interval_fast;
            config->periodic_chores_interval_slow = defaults.periodic_chores_interval_slow;
        }
    }

    ndk::ScopedAStatus getCurrentNowMicroamps(int32_t* out) override {
        auto status = Health::getCurrentNowMicroamps(out);
        if (status.isOk() && !convertCurrent(out)) {
            return ndk::ScopedAStatus::fromServiceSpecificError(IHealth::STATUS_UNKNOWN);
        }
        return status;
    }

  protected:
    void UpdateHealthInfo(HealthInfo* info) override {
        Health::UpdateHealthInfo(info);
        convertCurrent(&info->batteryCurrentMicroamps);
        if (!info->batteryPresent) return;

        // Oplus reports Normal for every nonzero capacity, including 100%.
        if (info->batteryCapacityLevel == BatteryCapacityLevel::NORMAL && info->batteryLevel == 100) {
            info->batteryCapacityLevel = BatteryCapacityLevel::FULL;
        }

        // Until the vendor estimator supplies a value, let BatteryStats estimate the time.
        auto& seconds = info->batteryChargeTimeToFullNowSeconds;
        if (info->batteryCapacityLevel == BatteryCapacityLevel::FULL) {
            if (seconds > 0) seconds = 0;
        } else if (seconds == 0 && info->batteryCapacityLevel != BatteryCapacityLevel::UNKNOWN) {
            seconds = HealthInfo::BATTERY_CHARGE_TIME_TO_FULL_NOW_SECONDS_UNSUPPORTED;
        }
    }

  private:
    // Oplus charger v2 reports battery discharge in positive mA. AIDL reports charging in positive uA.
    static bool convertCurrent(int32_t* current) {
        if (__builtin_mul_overflow(*current, -1000, current)) {
            *current = 0;
            return false;
        }
        return true;
    }
};

}  // namespace aidl::android::hardware::health
