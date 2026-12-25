/*
 * SPDX-FileCopyrightText: 2026 The Yukire Project
 * SPDX-License-Identifier: Apache-2.0
 *
 * Optical UDFPS SurfaceFlinger Z-order extension for OnePlus Ace 5 Pro (PKR110 / hummer).
 * Triggers OPLUS SM8750 SDM HWC SDMLayer::IsFodLayer() (z in [0x41000031, 0x41000033])
 * and BOE X2 AA590_P_3_A0020 hardware LHBM / dimlayer via CONNECTOR_PROP_HBM_ENABLE.
 */

#include <compositionengine/UdfpsExtension.h>

uint32_t getUdfpsDimZOrder(uint32_t /*z*/) {
    return 0x41000005;
}

uint32_t getUdfpsZOrder(uint32_t z, bool touched) {
    return touched ? 0x41000033 : z;
}

uint64_t getUdfpsUsageBits(uint64_t usageBits, bool /*touched*/) {
    return usageBits;
}
