// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <health/utils.h>
#include <memory>

namespace aidl::android::hardware::health {

// Oplus charger v2 registers "battery" asynchronously when its gauge topic is ready.
inline std::unique_ptr<healthd_config> CreateHummerBatteryConfig() {
    auto config = std::make_unique<healthd_config>();
    ::android::hardware::health::InitHealthdConfig(config.get());
    auto path = [](const char* field) {
        return ::android::String8::format("/sys/class/power_supply/battery/%s", field);
    };
    config->batteryStatusPath = path("status");
    config->batteryHealthPath = path("health");
    config->batteryPresentPath = path("present");
    config->batteryCapacityPath = path("capacity");
    config->batteryVoltagePath = path("voltage_now");
    config->batteryTemperaturePath = path("temp");
    config->batteryTechnologyPath = path("technology");
    config->batteryCurrentNowPath = path("current_now");
    config->batteryChargeCounterPath = path("charge_counter");
    config->batteryFullChargePath = path("charge_full");
    config->batteryCycleCountPath = path("cycle_count");
    config->batteryCapacityLevelPath = path("capacity_level");
    config->batteryChargeTimeToFullNowPath = path("time_to_full_now");
    config->batteryFullChargeDesignCapacityUahPath = path("charge_full_design");
    config->batteryModelNamePath = path("model_name");
    return config;
}

}  // namespace aidl::android::hardware::health
