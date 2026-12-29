// SPDX-License-Identifier: Apache-2.0
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <string.h>
#include <unistd.h>

static int idle_fd;
static int workers;
static int next_handle;
static int active;
static int failed;
static int timeout;
static int requests;

static int open_idle(const char *path, int flags) {
    assert(strstr(path, "idle_state"));
    idle_fd = open("idle", flags);
    return idle_fd;
}

static int start_worker(pthread_t *thread, const pthread_attr_t *attr,
                        void *(*start)(void *), void *arg) {
    if (++workers == 1)
        return EAGAIN;
    return pthread_create(thread, attr, start, arg);
}

size_t strlcpy(char *, const char *, size_t);
#define open open_idle
#define pthread_create start_worker
#include "power-common.c"
#undef pthread_create
#undef open

long long calc_timespan_us(struct timespec start, struct timespec end) {
    return (end.tv_sec - start.tv_sec) * 1000000LL + (end.tv_nsec - start.tv_nsec) / 1000;
}

int perf_hint_enable_with_type(int hint, int duration, int type) {
    assert(hint == VENDOR_HINT_SCROLL_BOOST && type == SCROLL_VERTICAL);
    requests++;
    if (failed)
        return -1;
    timeout = duration;
    assert(!active);
    return active = ++next_handle;
}

int perf_hint_enable(int hint, int duration) {
    assert(hint == PERF_HINT_EXPENSIVE_RENDERING && !duration);
    if (failed)
        return 0;
    assert(!active);
    return active = ++next_handle;
}

void release_request(int handle) {
    assert(handle > 0 && handle == active);
    active = 0;
}

static void interact(int duration) {
    power_hint(POWER_HINT_INTERACTION, &duration);
}

int main(void) {
    power_init();
    assert(workers == 1 && idle_fd >= 0 && mState == INTERACTION_STATE_UNINITIALIZED);
    assert(fcntl(idle_fd, F_GETFD) == -1 && errno == EBADF);

    failed = 1;
    interact(0);
    failed = 0;
    interact(0);
    assert(requests == 2 && active && timeout == 1000);
    failed = 1;
    interact(4000);
    assert(requests == 3 && active && s_previous_duration == 1000);
    interact(-1);
    assert(!active);

    set_expensive_rendering(true);
    assert(!active);
    failed = 0;
    set_expensive_rendering(true);
    set_expensive_rendering(true);
    assert(active);
    set_expensive_rendering(false);
    set_expensive_rendering(false);
    assert(!active);

    power_init();
    power_init();
    assert(workers == 2);
    failed = 1;
    interact(0);
    failed = 0;
    interact(0);
    pthread_mutex_lock(&interaction_lock);
    assert(requests == 5 && timeout == INT_MAX);
    for (int i = 0; i < 3000 && mState != INTERACTION_STATE_IDLE; i++) {
        pthread_mutex_unlock(&interaction_lock);
        usleep(1000);
        pthread_mutex_lock(&interaction_lock);
    }
    assert(mState == INTERACTION_STATE_IDLE && !active);
    mState = INTERACTION_STATE_UNINITIALIZED;
    pthread_cond_signal(&interaction_cond);
    pthread_mutex_unlock(&interaction_lock);
    assert(pthread_join(tid, NULL) == 0);
    assert(!close(mIdleFd) && !close(mEventFd));
    return 0;
}
