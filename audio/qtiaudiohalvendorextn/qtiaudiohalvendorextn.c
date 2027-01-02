/*
 * SPDX-FileCopyrightText: 2026 The Yukire Project
 * SPDX-License-Identifier: Apache-2.0
 *
 * Host daemon for android.media.audio.IHalAdapterVendorExtension/default.
 * Loads libaudiohalvendorextn.so at runtime and invokes registerInterface()
 * so audioserver (DevicesFactoryHalAidl) forwards telephony voice call
 * vendor parameters (vsid, call_state, call_type) to AHAL_Telephony_QTI.
 */

#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>

extern void ABinderProcess_setThreadPoolMaxThreadCount(uint32_t numThreads);
extern void ABinderProcess_joinThreadPool(void);

typedef void (*register_interface_fn)(void);

int main(void) {
    void *handle = dlopen("libaudiohalvendorextn.so", RTLD_NOW);
    if (!handle) {
        fprintf(stderr, "qtiaudiohalvendorextn: dlopen failed: %s\n", dlerror());
        return 1;
    }

    register_interface_fn register_interface =
            (register_interface_fn)dlsym(handle, "registerInterface");
    if (!register_interface) {
        fprintf(stderr, "qtiaudiohalvendorextn: dlsym(registerInterface) failed: %s\n",
                dlerror());
        return 1;
    }

    ABinderProcess_setThreadPoolMaxThreadCount(4);
    register_interface();
    ABinderProcess_joinThreadPool();
    return 0;
}
