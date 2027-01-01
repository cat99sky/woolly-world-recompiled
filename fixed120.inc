// SPDX-License-Identifier: MPL-2.0
// JP v32 adapter. Included by native120.c, never by the normal 60 Hz build.
#include "fixed_step.h"
enum { GUEST_PERIOD_NS = 16683333 };  // same period as gx2_core.cpp
static atomic_int fixed_mode, fixed_fast;
_Thread_local int yww_view_active;

typedef struct {
    uint32_t address[3], owner;
    float previous[3], current[3];
    uint64_t tick;
    int ready;
} DrawTrack;

typedef struct {
    FixedClock clock;
    FramePlan plan;
    uint32_t root, prior_root;
    unsigned roots, children, renders, players_this_pass, stable;
    uint32_t press, release;
    int inside_logic, dropped, invalid, live;
    uint64_t tick;
    DrawTrack player, camera;
    int64_t window;
    unsigned swaps, sims, extras, player_calls, draw_calls, hits, player_hits, fallbacks;
} FixedState;
static _Thread_local FixedState fx;

static int64_t fixed_now(void) {
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (int64_t)now.tv_sec * 1000000000 + now.tv_nsec;
}

static void reset_tracks(void) {
    fx.player = (DrawTrack){0};
    fx.camera = (DrawTrack){0};
}

static void record_track(DrawTrack *track, uint32_t id, uint32_t x, uint32_t y,
                         uint32_t z, double limit) {
    float current[3] = {(float)ldf32(x), (float)ldf32(y), (float)ldf32(z)};
    track->ready = id && track->owner == id && track->address[0] == x &&
                   track->tick + 1 == fx.tick &&
                   continuous_xyz(track->current, current, limit);
    track->address[0] = x;
    track->address[1] = y;
    track->address[2] = z;
    track->tick = fx.tick;
    track->owner = id;
    memcpy(track->previous, track->current, sizeof(current));
    memcpy(track->current, current, sizeof(current));
}

// Only translated floating-point loads under DRAW see this projection.
// No stores to the player, controller, physics body or shared render buffers.
double yww_view_read(uint32_t address, double live) {
    const DrawTrack *tracks[] = {&fx.player, &fx.camera};
    for (int i = 0; i < 2; ++i) {
        const DrawTrack *t = tracks[i];
        if (!t->ready || t->tick != fx.tick) continue;
        for (int j = 0; j < 3; ++j) {
            if (t->address[j] != address) continue;
            double value = draw_sample(t->previous[j], t->current[j], live, fx.plan.alpha);
            if (value != live && live == t->current[j]) {
                ++fx.hits;
                if (t == &fx.player) ++fx.player_hits;
            }
            return value;
        }
    }
    return live;
}

static void fixed_dispatch(Cpu *c) {
    if (c->pc == FRAME_ROOT && c->lr == FRAME_LR && c->r[3]) {
        uint32_t parent = fx.root;
        fx.root = c->r[3];
        if (++fx.roots != 1) fx.invalid = 1;
        if (fx.root != fx.prior_root) {
            if (fx.stable >= 2) ++fx.fallbacks;
            fx.press = fx.release = 0;
            fx.prior_root = fx.root;
            fx.stable = 0;
            atomic_store(&fixed_fast, 0);
            reset_tracks();
        }
        fx.live = fx.stable >= 2 && !fx.invalid;
        int64_t now = fixed_now();
        if (!fx.live) fx.clock = (FixedClock){now, 0};
        fx.plan = fx.live ? fixed_plan(&fx.clock, now, GUEST_PERIOD_NS)
                          : (FramePlan){1, 1, 1.0};
        if (fx.plan.reset) reset_tracks();
        __real_ppc_dispatch(c);
        fx.root = parent;
        return;
    }
    if (fx.root && c->pc == NODE && c->lr == CHILD_LR &&
        c->r[3] == fx.root + LOGIC_OFFSET) {
        if (++fx.children != 1) fx.invalid = 1;
        if (fx.live && !fx.invalid && !fx.plan.simulate) {
            // Only this child is deferred. Publish the scene and draw normally.
            fx.dropped = 1;
            c->r[3] = 0;
            return;
        }
        ++fx.tick;
        ++fx.sims;
        ++fx.inside_logic;
        __real_ppc_dispatch(c);
        --fx.inside_logic;
        return;
    }
    if (c->pc == DRAW) {
        ++fx.renders;
        ++fx.draw_calls;
        int old_view = yww_view_active;
        yww_view_active = fx.live && !fx.invalid && fx.children == 1 &&
                          !fx.inside_logic && fx.plan.alpha < 1 &&
                          (fx.player.ready || fx.camera.ready);
        __real_ppc_dispatch(c);
        yww_view_active = old_view;
        return;
    }
    // Never substitute a draw position inside a nested update.
    if (c->lr != UPDATE_LR || !c->r[3] || (c->pc != PLAYER && c->pc != 0x02AAB100)) {
        __real_ppc_dispatch(c);
        return;
    }
    int old_view = yww_view_active;
    yww_view_active = 0;
    uint32_t obj = c->r[3];
    unsigned frame = atomic_load(&swaps_seen);
    if (c->pc == PLAYER) {
        ++fx.player_calls;
        if (!fx.inside_logic || ++fx.players_this_pass > 1) fx.invalid = 1;
        __real_ppc_dispatch(c);
        record_track(&fx.player, obj, obj+0xa0, obj+0xa4, obj+0xa8, 2.0);
        if (atomic_load(&trace))
            fprintf(stderr, "[yww-motion] %u %.6f 0 %.7f %.7f %02x %02x\n",
                    frame, fixed_now()*1e-9, ldf32(obj+0xa0), ldf32(obj+0xa4),
                    ld8(obj+0x45f), ld8(obj+0x524));
    } else {
        if (atomic_load(&trace)) {
            fprintf(stderr, "[yww-camera] %u %.7f %.7f %.7f\n", frame,
                    ldf32(obj+0x33c), ldf32(obj+0x2b0), ldf32(obj+0x2b8));
            fprintf(stderr, "[yww-map-state] %u %.6f %u\n", frame, fixed_now()*1e-9, ld32(obj+0x118));
        }
        __real_ppc_dispatch(c);
        if (fx.inside_logic)
            record_track(&fx.camera, obj, obj+0x2b0, obj+0x2b8, obj+0x33c, 1.0);
    }
    yww_view_active = old_view;
}

static void fixed_swap(void) {
    // Disarm immediately if a swap no longer represents the known JP tree.
    // The first two complete observations run unconditionally at guest speed.
    int valid = fx.roots == 1 && fx.children == 1 && fx.renders == 1 &&
                !fx.invalid && !fx.inside_logic;
    if (!valid) {
        if (fx.stable >= 2) ++fx.fallbacks;
        fx.stable = 0;
        fx.clock = (FixedClock){0};
        reset_tracks();
    } else if (fx.stable < 2) {
        ++fx.stable;
    }
    atomic_store(&fixed_fast, fx.stable >= 2);
    if (fx.dropped && fx.children == 1) ++fx.extras;
    else __real__ZN6interp9step_doneEv();
    ++fx.swaps;
    int64_t now = fixed_now();
    if (!fx.window) fx.window = now;
    double secs = (now - fx.window) * 1e-9;
    if (secs >= 2) {
        fprintf(stderr, "[yww-fixed] logic/s=%.2f player/s=%.2f draw/s=%.2f swap/s=%.2f "
                "extra_draws=%u projected_loads=%u player_loads=%u fallbacks=%u armed=%d\n",
                fx.sims/secs, fx.player_calls/secs, fx.draw_calls/secs, fx.swaps/secs,
                fx.extras, fx.hits, fx.player_hits, fx.fallbacks, fx.stable >= 2);
        fx.window = now;
        fx.swaps = fx.sims = fx.extras = fx.player_calls = fx.draw_calls = 0;
        fx.hits = fx.player_hits = fx.fallbacks = 0;
    }
    if (!valid) fx.press = fx.release = 0;
    fx.roots = fx.children = fx.renders = fx.players_this_pass = 0;
    fx.dropped = fx.invalid = fx.live = 0;
}

#ifdef YWW_HAS_KPAD
// KPADReadEx computes edges against its previous poll, even on a pass where
// no simulation runs. Keep the edge for one logical poll, never duplicate hold.
extern void imp_padscore_KPADReadEx(Cpu *);
void yww_kpad_read(Cpu *c) {
    uint32_t channel = c->r[3], out = c->r[4];
    imp_padscore_KPADReadEx(yww_host_call(c));
    if (!atomic_load(&fixed_mode) || channel || !out || c->r[3] != 1) return;
    if (fx.live && !fx.invalid && !fx.plan.simulate) {
        fx.press |= ld32(out+0x64);
        fx.release |= ld32(out+0x68);
        st32(out+0x64, 0);
        st32(out+0x68, 0);
    } else if (fx.press || fx.release) {
        st32(out+0x64, ld32(out+0x64) | fx.press);
        st32(out+0x68, ld32(out+0x68) | fx.release);
        fx.press = fx.release = 0;
    }
}
#endif
