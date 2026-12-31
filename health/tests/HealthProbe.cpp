// SPDX-License-Identifier: Apache-2.0
#include <aidl/android/hardware/health/BpHealth.h>
#include <android-base/file.h>
#include <linux/magic.h>
#include <stdio.h>
#include <sys/vfs.h>
#include <unistd.h>

#include "HummerBattery.h"
#include "HummerHealth.h"

using aidl::android::hardware::health::BatteryCapacityLevel;
using aidl::android::hardware::health::BpHealth;
using aidl::android::hardware::health::CreateHummerBatteryConfig;
using aidl::android::hardware::health::HealthInfo;
using aidl::android::hardware::health::HummerHealth;
using aidl::android::hardware::health::IHealth;

#define REQUIRE(expr)                                                            \
    do {                                                                         \
        if (!(expr)) {                                                           \
            fprintf(stderr, "Health probe failed at %d, %s\n", __LINE__, #expr); \
            return 1;                                                            \
        }                                                                        \
    } while (0)

int main() {
    struct statfs fs;
    REQUIRE(getuid() == 65534 && statfs("/data/tmp", &fs) == 0 && fs.f_type == TMPFS_MAGIC);
    TemporaryFile now("/data/tmp"), avg("/data/tmp"), level("/data/tmp"), full("/data/tmp");
    REQUIRE(now.fd >= 0 && avg.fd >= 0 && level.fd >= 0 && full.fd >= 0);
    TemporaryFile present("/data/tmp"), capacity("/data/tmp"), estimate("/data/tmp");
    REQUIRE(present.fd >= 0 && capacity.fd >= 0 && estimate.fd >= 0);
    auto config = CreateHummerBatteryConfig();
    REQUIRE(config->batteryPresentPath == "/sys/class/power_supply/battery/present");
    REQUIRE(config->batteryCapacityPath == "/sys/class/power_supply/battery/capacity");
    REQUIRE(config->batteryCurrentNowPath == "/sys/class/power_supply/battery/current_now");
    REQUIRE(config->batteryCurrentAvgPath.empty());
    config->batteryCurrentNowPath = android::String8(now.path);
    config->batteryCurrentAvgPath = android::String8(avg.path);
    config->batteryCapacityPath = android::String8(level.path);
    config->batteryFullChargePath = android::String8(full.path);
    config->batteryPresentPath = android::String8(present.path);
    config->batteryCapacityLevelPath = android::String8(capacity.path);
    config->batteryChargeTimeToFullNowPath = android::String8(estimate.path);
    REQUIRE(unlink(present.path) == 0 && unlink(now.path) == 0);
    REQUIRE(android::base::WriteStringToFile("Normal\n", capacity.path));
    REQUIRE(android::base::WriteStringToFile("0\n", estimate.path));
    REQUIRE(android::base::WriteStringToFile("120000\n", avg.path));
    REQUIRE(android::base::WriteStringToFile("52\n", level.path));
    REQUIRE(android::base::WriteStringToFile("6100000\n", full.path));
    auto service = ndk::SharedRefBase::make<HummerHealth>("hummer-test", std::move(config));
    auto client = ndk::SharedRefBase::make<BpHealth>(service->asBinder());
    int version;
    REQUIRE(client->getInterfaceVersion(&version).isOk() && version == 5);

    HealthInfo missing;
    int32_t current;
    REQUIRE(client->getHealthInfo(&missing).isOk() && !missing.batteryPresent);
    REQUIRE(!client->getCurrentNowMicroamps(&current).isOk());
    REQUIRE(android::base::WriteStringToFile("0\n", now.path));
    REQUIRE(android::base::WriteStringToFile("1\n", present.path));
    REQUIRE(client->update().isOk());
    HealthInfo ready;
    REQUIRE(client->getHealthInfo(&ready).isOk() && ready.batteryPresent && ready.batteryLevel == 52);
    REQUIRE(client->getCurrentNowMicroamps(&current).isOk() && current == 0);
    printf("PKR110_VM health late_gauge=1\n");

    int count = 0;
    for (int sample : {-32768, -6270, -333, -323, -1, 0, 1, 20, 300, 32767, -2147483, 2147483}) {
        REQUIRE(android::base::WriteStringToFile(std::to_string(sample) + "\n", now.path));
        int32_t value, mean;
        HealthInfo info;
        REQUIRE(client->getCurrentNowMicroamps(&value).isOk());
        REQUIRE(client->getCurrentAverageMicroamps(&mean).isOk());
        REQUIRE(client->getHealthInfo(&info).isOk());
        REQUIRE(sample * -1000 == value && value == info.batteryCurrentMicroamps);
        REQUIRE(mean == 120000 && info.batteryCurrentAverageMicroamps == mean);
        REQUIRE(info.batteryLevel == 52 && info.batteryFullChargeUah == 6100000);
        REQUIRE(client->update().isOk());
        ++count;
    }
    for (int raw : {-2147484, 2147484}) {
        REQUIRE(android::base::WriteStringToFile(std::to_string(raw) + "\n", now.path));
        int32_t result = 0;
        auto status = client->getCurrentNowMicroamps(&result);
        REQUIRE(!status.isOk() && status.getServiceSpecificError() == IHealth::STATUS_UNKNOWN);
        HealthInfo info;
        REQUIRE(client->getHealthInfo(&info).isOk() && info.batteryCurrentMicroamps == 0);
    }
    REQUIRE(android::base::WriteStringToFile("invalid\n", now.path));
    int32_t invalid;
    auto status = client->getCurrentNowMicroamps(&invalid);
    REQUIRE(!status.isOk() && status.getExceptionCode() == EX_UNSUPPORTED_OPERATION);
    HealthInfo info;
    REQUIRE(client->getHealthInfo(&info).isOk() && info.batteryCurrentMicroamps == 0);

    using Level = BatteryCapacityLevel;
    static constexpr auto noEstimate =
        HealthInfo::BATTERY_CHARGE_TIME_TO_FULL_NOW_SECONDS_UNSUPPORTED;
    static constexpr struct {
        int percent;
        const char* reported;
        int seconds;
        Level expected;
        int remaining;
    } samples[] = {
        {52, "Normal", 0, Level::NORMAL, noEstimate},
        {52, "Normal", 1800, Level::NORMAL, 1800},
        {100, "Normal", 0, Level::FULL, 0},
        {100, "Normal", 120, Level::FULL, 0},
        {99, "Normal", 0, Level::NORMAL, noEstimate},
        {0, "Critical", 0, Level::CRITICAL, noEstimate},
        {2, "Low", 3200, Level::LOW, 3200},
        {95, "High", 30, Level::HIGH, 30},
        {100, "Full", 0, Level::FULL, 0},
        {15, "Unknown", 0, Level::UNKNOWN, 0},
    };
    for (const auto& test : samples) {
        REQUIRE(android::base::WriteStringToFile(std::to_string(test.percent) + "\n", level.path));
        REQUIRE(android::base::WriteStringToFile(std::string(test.reported) + "\n", capacity.path));
        REQUIRE(
            android::base::WriteStringToFile(std::to_string(test.seconds) + "\n", estimate.path));
        REQUIRE(client->getHealthInfo(&info).isOk());
        REQUIRE(info.batteryPresent && info.batteryLevel == test.percent);
        REQUIRE(info.batteryCapacityLevel == test.expected);
        REQUIRE(info.batteryChargeTimeToFullNowSeconds == test.remaining);
    }
    printf("PKR110_VM health time_to_full=%zu\n", std::size(samples));
    printf(
        "PKR110_VM health AIDL v%d current=%d overflow=2 invalid=1 average=120000 capacity=52 "
        "full=6100000\n",
        version, count);
    return 0;
}
