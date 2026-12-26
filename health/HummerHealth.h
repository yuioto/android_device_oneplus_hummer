// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <cstdint>
#include <health-impl/Health.h>

namespace aidl::android::hardware::health {

class HummerHealth final : public Health {
  public:
    using Health::Health;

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
