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
// JP v32 dispatches the logic subtree separately from draw and presentation.
enum { FRAME_ROOT = 0x02BD817C, FRAME_LR = 0x02BBDF8C,
       NODE = 0x02BD7C24, CHILD_LR = 0x02BD7CE4, LOGIC_OFFSET = 0x2C };
static _Thread_local uint32_t frame_root;
static atomic_int global_rate, full_logic, deferred;
static atomic_uint logic_ticks, draw_only;

static int enabled(const char *key, const char *expected) {
    const char *value = getenv(key);
    return value && !strcmp(value, expected);
}

// The JP task dispatcher invokes the player's update at 02BD7C84.
// A callback address alone is insufficient: actors share methods, and a
// method can be entered from update, draw and maintenance dispatchers.
enum { SLOT_COUNT = 2048, PLAYER = 0x028F5C9C, DRAW = 0x02BD89A0, UPDATE_LR = 0x02BD7C88 };
typedef struct {
    uint32_t pc, object, frame, result;
    unsigned streak, blocked, ran_full;
} Task;
static _Thread_local Task slots[SLOT_COUNT];
static _Thread_local Task *current_task;
static _Thread_local int world_tick;
static atomic_uint paired, passed, protected, overflow;
static atomic_int task_mode, task_log, pair_enabled;
static atomic_uint task_reports;
static _Thread_local int in_player;


// Direct import arguments in the translated C call this barrier. Never
// suppress a task observed to enter graphics, input, I/O or OS services.
Cpu *yww_host_call(Cpu *c) {
    if (current_task) current_task->blocked |= 1;
    return c;
}

static Task *lookup(uint32_t pc, uint32_t object, unsigned frame) {
    unsigned start = ((pc >> 2) * 2654435761u) ^ (object >> 4);
    Task *free_slot = NULL;
    for (unsigned i = 0; i < 16; ++i) {
        Task *t = &slots[(start + i) % SLOT_COUNT];
        if (t->pc == pc && t->object == object) return t;
        if (!free_slot && (!t->pc || frame-t->frame > 2)) free_slot = t;
    }
    if (free_slot) *free_slot = (Task){.pc=pc, .object=object};
    return free_slot;
}

static void dispatch_world(Cpu *c) {
    unsigned frame = atomic_load(&swaps_seen), step = atomic_load(&phase);
    if (atomic_load(&trace) && c->pc == 0x02AAB100) {
        uint32_t obj = c->r[3];
        struct timespec now;
        clock_gettime(CLOCK_MONOTONIC, &now);
        fprintf(stderr, "[yww-camera] %u %.7f %.7f %.7f\n", frame,
                ldf32(obj+0x33c), ldf32(obj+0x2b0), ldf32(obj+0x2b8));
        fprintf(stderr, "[yww-map-state] %u %.6f %u\n", frame,
                (double)now.tv_sec + now.tv_nsec * 1e-9, ld32(obj+0x118));
    }
    Task *t = lookup(c->pc, c->r[3], frame);
    if (!t) {
        ++overflow;
        __real_ppc_dispatch(c);
        return;
    }
    if (frame-t->frame != 1) {
        t->streak = 0;
        t->ran_full = 0;
        if (frame == t->frame && frame) t->blocked |= 2;
    }
    t->frame = frame;
    if (step == 2 && t->ran_full && !t->blocked && !atomic_load(&returning)) {
        // Only a matching second half may consume the first half's result.
        // Callback results other than stable zero/self never qualify.
        t->ran_full = 0;
        c->r[3] = t->result;
        ++paired;
        return;
    }
    t->ran_full = atomic_load(&pair_enabled) && step == 1 && t->streak >= 2 && !t->blocked && !atomic_load(&returning);
    world_tick = t->ran_full;
    current_task = t;
    __real_ppc_dispatch(c);
    current_task = NULL;
    world_tick = 0;
    if ((c->r[3] && c->r[3] != t->object) ||
        (t->streak && t->result != c->r[3]) || frame != atomic_load(&swaps_seen))
        t->blocked |= 4;
    t->result = c->r[3];
    if (t->streak < 3) ++t->streak;
    ++passed;
    if (t->blocked) ++protected;
    if (atomic_load(&task_log) && (t->streak == 2 || (step == 1 && frame % 120 < 2))
        && atomic_fetch_add(&task_reports, 1) < 128)
        fprintf(stderr,"[yww-task] frame=%u pc=%08x actor=%08x blocked=%u full=%u\n",
                frame,t->pc,t->object,t->blocked,t->ran_full && !t->blocked);
}

static int forwarder(uint32_t pc) {
    switch (pc) {
        /* YWW_FORWARDERS */
        default: return 0;
    }
}

#include "fixed120.inc"

void __wrap_ppc_dispatch(Cpu *c) {
    if (atomic_load(&fixed_mode)) {
        fixed_dispatch(c);
        return;
    }
    if (atomic_load(&global_rate)) {
        if (c->pc == FRAME_ROOT && c->lr == FRAME_LR && c->r[3]) {
            uint32_t saved = frame_root;
            frame_root = c->r[3];
            __real_ppc_dispatch(c);
            frame_root = saved;
            return;
        }
        if (frame_root && c->pc == NODE && c->lr == CHILD_LR &&
            c->r[3] == frame_root + LOGIC_OFFSET) {
            // Zero asks the scheduler to continue with the next sibling.
            // Never suppress a draw, swap or input callback individually.
            if (!atomic_load(&full_logic) && !atomic_load(&phase) && (atomic_load(&swaps_seen) & 1u)) {
                atomic_store(&deferred, 1);
                ++draw_only;
                c->r[3] = 0;
                return;
            }
            ++logic_ticks;
        }
    }
    if (c->pc == DRAW) atomic_fetch_add(&draws, 1);
    // Keep schedulers and their children together at the original dispatch cadence.
    if (current_task && (c->pc == DRAW || c->lr == UPDATE_LR))
        current_task->blocked |= 8;  // scheduler or draw container
    if (atomic_load(&task_mode) && c->lr == UPDATE_LR && c->pc && c->r[3] &&
        c->pc != PLAYER && c->pc != DRAW && !current_task && !in_player) {
        // Resolve the member pointer on every tick. Only the destination
        // has the actual actor in r3. Its tail dispatch keeps UPDATE_LR.
        if (forwarder(c->pc)) __real_ppc_dispatch(c);
        else dispatch_world(c);
        return;
    }
    if (c->pc != PLAYER || c->lr != UPDATE_LR || !c->r[3]) {
        __real_ppc_dispatch(c);
        return;
    }
    uint32_t object = c->r[3], part = ld32(object + 0x4fc);
    uint32_t old_controller = controller, old_body = body;
    controller = part ? ld32(part + 0x28) : 0;
    body = ld32(object + 0x59c);
    atomic_store(&first_player, controller && body ? object : 0);
    atomic_fetch_add(&players, 1);
    ++in_player;
    __real_ppc_dispatch(c);
    --in_player;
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
int __wrap__ZN6interp10vsync_rateEv(void) {
    if (atomic_load(&fixed_mode)) return atomic_load(&fixed_fast) ? 2 : 1;
    return atomic_load(&global_rate) || atomic_load(&phase) ? 2 : 1;
}
uint32_t __wrap__ZN6interp23effective_swap_intervalEj(uint32_t n) { return n; }
void yww_map(void) {
    if (atomic_load(&fixed_mode)) fx.player = (DrawTrack){0};
    else atomic_store(&returning, 1);
}
double yww_dt(uint32_t owner) {
    return owner && owner == controller && atomic_load(&phase) ? 0.5 : 1.0;
}
double yww_tick(void) { return atomic_load(&full_logic) ? 0.5 : 1.0; }
// The engine publishes time units during boot, before the first guest swap.
double yww_clock_step(void) {
    return !enabled("YWW_FIXED_120", "1") && enabled("YWW_NATIVE_RATE", "120") && enabled("YWW_GLOBAL_120", "1") &&
           enabled("YWW_LOGIC_120", "1") ? 0.5 : 1.0;
}
double yww_air_dt(uint32_t owner) {
    return atomic_load(&full_logic) ? yww_dt(owner) : 1.0;
}
double yww_counter_dt(uint32_t owner) {
    return atomic_load(&full_logic) ? 1.0 : yww_dt(owner);
}
unsigned yww_player_unit(uint32_t owner) {
    return yww_air_dt(owner) == 1.0 || atomic_load(&phase) != 2;
}
double yww_decay(double v) {
    return atomic_load(&full_logic) && v > 0 ? __builtin_sqrt(v) : v;
}
unsigned yww_action_step(uint32_t lr) {
    return world_tick || lr != 0x02431B08 || atomic_load(&phase) != 2;
}
int yww_skip_action(uint32_t lr) {
    return !atomic_load(&full_logic) && !yww_action_step(lr);
}
unsigned yww_state_step(uint32_t lr, uint32_t state) {
    if (controller && state == controller + 0x1c8)
        return yww_player_unit(controller);
    return yww_action_step(lr);
}
void yww_request(uint32_t lr, uint32_t handle, uint32_t request) {
    if (!atomic_load(&phase)) return;
    int player = (lr == 0x028FFE78 || lr == 0x028FFE98) && body && body == handle;
    // A paired actor already gets one complete update per two guest swaps.
    int enemy = !world_tick && (lr == 0x0249681C || lr == 0x0249683C);
    if (!player && !enemy) return;
    // Scale the copied X/Y request once, before terrain resolution.
    stf32(request + 0x53c, ldf32(request + 0x53c) * 0.5);
    stf32(request + 0x540, ldf32(request + 0x540) * 0.5);
}

void __wrap__ZN6interp9step_doneEv(void) {
    static int requested = -1;
    if (requested < 0) {
        requested = enabled("YWW_NATIVE_RATE", "120");
        int fixed = requested && enabled("YWW_FIXED_120", "1");
        atomic_store(&fixed_mode, fixed);
        atomic_store(&global_rate, requested && !fixed && enabled("YWW_GLOBAL_120", "1"));
        int full = yww_clock_step() == 0.5;
        atomic_store(&full_logic, full);
        int log_tasks = enabled("YWW_TRACE_TASKS", "1");
        int pair_tasks = requested && !fixed && !full && !enabled("YWW_WORLD_TASKS", "0");
        atomic_store(&pair_enabled, pair_tasks);
        atomic_store(&task_mode, log_tasks || pair_tasks);
        atomic_store(&task_log, log_tasks);
        atomic_store(&trace, enabled("YWW_TRACE_MOTION", "1"));
    }
    ++swaps_seen;
    if (atomic_load(&fixed_mode)) {
        fixed_swap();
        return;
    }
    unsigned p = atomic_exchange(&players, 0), d = atomic_exchange(&draws, 0);
    unsigned id = atomic_load(&first_player), old = atomic_load(&phase);
    int map = atomic_exchange(&returning, 0);
    int intentional_gap = atomic_exchange(&deferred, 0) && !old && !p && d == 1 && !map;
    if (!intentional_gap) {
        if (!requested || map || p != 1 || d != 1 || !id) consecutive = 0;
        else if (previous_player != id) consecutive = 1;
        else if (consecutive < 2) ++consecutive;
        previous_player = id;
    }
    // Full logic also needs half steps before player discovery, during
    // transitions, and on the first tick after returning to the world map.
    unsigned next = (atomic_load(&full_logic) || consecutive == 2) ? (old == 1 ? 2 : 1) : 0;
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
    if (elapsed > 0 && (!!old != !!next || elapsed >= 2.0)) {
        if (elapsed > 0.0)
            fprintf(stderr,"[yww-native] target=%u player/s=%.2f draw/s=%.2f swap/s=%.2f next=%u\n",
                    old || atomic_load(&full_logic) ? 120 : 60, updates/elapsed, roots/elapsed,
                    swaps/elapsed, next || atomic_load(&full_logic) ? 120 : 60);
        if (atomic_load(&task_mode)) {
            if (atomic_load(&global_rate)) {
                unsigned ticks = atomic_exchange(&logic_ticks, 0);
                unsigned extra = atomic_exchange(&draw_only, 0);
                fprintf(stderr, "[yww-global] logic=%u extra_draws=%u draw/s=%.2f swap/s=%.2f logic/s=%.2f\n",
                        ticks, extra, roots/elapsed, swaps/elapsed, ticks/elapsed);
            }
            atomic_store(&task_reports, 0);
            unsigned ran = atomic_exchange(&passed, 0), held = atomic_exchange(&paired, 0);
            unsigned keep = atomic_exchange(&protected, 0), missed = atomic_exchange(&overflow, 0);
            fprintf(stderr, "[yww-world] ran=%u paired=%u protected=%u overflow=%u\n",
                    ran, held, keep, missed);
        }
        last = now;
        swaps = updates = roots = 0;
    }
}
