// SPDX-License-Identifier: MPL-2.0
// JP v32 only. Compiled into the experimental gamecode archive.
// The wrapper sites follow tools/bench/yww_motion/wall_clock.cpp in the
// shared runtime. Keep the host interpolation subsystem switched off.
#include "ppc.h"
#include <stdatomic.h>
#include <stdio.h>
#include <time.h>
#include <stdlib.h>
#include <string.h>

void __real_ppc_dispatch(Cpu *);
void __real__ZN6interp9step_doneEv(void);

static atomic_uint players, draws, phase, returning;
static _Thread_local uint32_t controller, body;
static unsigned consecutive;
static uint32_t previous_player;
static atomic_uint first_player;
static atomic_int trace;
static atomic_uint swaps_seen;

static int enabled(const char *key, const char *expected) {
    const char *value = getenv(key);
    return value && !strcmp(value, expected);
}

void __wrap_ppc_dispatch(Cpu *c) {
    if (c->pc == 0x02BD89A0) atomic_fetch_add(&draws, 1);
    if (c->pc != 0x028F5C9C || c->lr != 0x02BD7C88 || !c->r[3]) {
        __real_ppc_dispatch(c);
        return;
    }
    uint32_t object = c->r[3], part = ld32(object + 0x4fc);
    uint32_t old_controller = controller, old_body = body;
    controller = part ? ld32(part + 0x28) : 0;
    body = ld32(object + 0x59c);
    atomic_store(&first_player, controller && body ? object : 0);
    atomic_fetch_add(&players, 1);
    __real_ppc_dispatch(c);
    if (atomic_load(&trace)) {
        struct timespec t;
        clock_gettime(CLOCK_MONOTONIC, &t);
        fprintf(stderr, "[yww-motion] %u %.6f %u %.7f %.7f %02x %02x\n",
                atomic_load(&swaps_seen), (double)t.tv_sec+t.tv_nsec*1e-9,
                atomic_load(&phase), ldf32(object+0xa0), ldf32(object+0xa4),
                ld8(object+0x45f), ld8(object+0x524));
    }
    controller = old_controller;
    body = old_body;
}

// 0: ordinary guest tick. 1 and 2: first and second native half steps.
// Clock and simulation read one phase, changed only at a guest swap.
int __wrap__ZN6interp10vsync_rateEv(void) { return atomic_load(&phase) ? 2 : 1; }
uint32_t __wrap__ZN6interp23effective_swap_intervalEj(uint32_t n) { return n; }
void yww_map(void) { atomic_store(&returning, 1); }
double yww_dt(uint32_t owner) {
    return owner && owner == controller && atomic_load(&phase) ? 0.5 : 1.0;
}
int yww_skip_action(uint32_t lr) {
    return lr == 0x02431B08 && atomic_load(&phase) == 2;
}
void yww_request(uint32_t lr, uint32_t handle, uint32_t request) {
    if (!atomic_load(&phase)) return;
    int player = (lr == 0x028FFE78 || lr == 0x028FFE98) && body && body == handle;
    int enemy = lr == 0x0249681C || lr == 0x0249683C;
    if (!player && !enemy) return;
    // Scale the copied X/Y request once, before terrain resolution.
    stf32(request + 0x53c, ldf32(request + 0x53c) * 0.5);
    stf32(request + 0x540, ldf32(request + 0x540) * 0.5);
}

void __wrap__ZN6interp9step_doneEv(void) {
    static int requested = -1;
    if (requested < 0) {
        requested = enabled("YWW_NATIVE_RATE", "120");
        atomic_store(&trace, enabled("YWW_TRACE_MOTION", "1"));
    }
    ++swaps_seen;
    unsigned p = atomic_exchange(&players, 0), d = atomic_exchange(&draws, 0);
    unsigned id = atomic_load(&first_player), old = atomic_load(&phase);
    int map = atomic_exchange(&returning, 0);
    if (!requested || map || p != 1 || d != 1 || !id) consecutive = 0;
    else if (previous_player != id) consecutive = 1;
    else if (consecutive < 2) ++consecutive;
    previous_player = id;
    unsigned next = consecutive == 2 ? (old == 1 ? 2 : 1) : 0;
    atomic_store(&phase, next);
    __real__ZN6interp9step_doneEv();

    static struct timespec last;
    static unsigned swaps, updates, roots;
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    if (!last.tv_sec) last = now;
    double elapsed = (now.tv_sec-last.tv_sec) + (now.tv_nsec-last.tv_nsec)*1e-9;
    ++swaps;
    updates += p;
    roots += d;
    if (!!old != !!next || elapsed >= 2.0) {
        if (elapsed > 0.0)
            fprintf(stderr,"[yww-native] target=%u player/s=%.2f draw/s=%.2f swap/s=%.2f next=%u\n",
                    old ? 120 : 60, updates/elapsed, roots/elapsed, swaps/elapsed, next ? 120 : 60);
        last = now;
        swaps = updates = roots = 0;
    }
}
