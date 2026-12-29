# SPDX-License-Identifier: Apache-2.0
"""Run the QTI interaction worker and rendering state machine with a fake perf backend."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOP = Path(os.environ.get("ANDROID_BUILD_TOP", HERE.parents[4])).resolve()
POWER = TOP / "vendor/qcom/opensource/power"
HARDWARE = TOP / "hardware/libhardware/include_all"


class PowerStateTest(unittest.TestCase):
    def test_boost_lifetime(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for name in ("hardware", "log", "cutils"):
                (work / name).mkdir()
            (work / "hardware/hardware.h").write_text(
                "#pragma once\nstruct hw_module_t { int unused; };\n")
            (work / "log/log.h").write_text(
                "#define ALOGW_IF(c, ...) ((void)(c))\n"
                "#define ALOGW(...) ((void)0)\n#define ALOGI(...) ((void)0)\n"
                "#define ALOGV(...) ((void)0)\n#define ALOGE(...) ((void)0)\n")
            (work / "cutils/properties.h").write_text(
                "#define PROP_VALUE_MAX 92\n#define PROPERTY_VALUE_MAX PROP_VALUE_MAX\n")
            (work / "idle").write_text("idle\n")
            binary = work / "power-state"
            subprocess.run(["cc", "-std=gnu17", "-pthread", "-Wall", "-Werror",
                            "-ffunction-sections", "-Wl,--gc-sections", "-I", work,
                            "-I", HARDWARE, "-I", POWER, HERE / "power_state.c", "-o", binary],
                           cwd=work, check=True, timeout=60)
            subprocess.run([binary], cwd=work, check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
