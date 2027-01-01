// SPDX-License-Identifier: MPL-2.0
// Pure scheduling policy. No guest addresses, refresh-rate counters or OS calls.
// One host pass may admit at most one original simulation step.
#pragma once
#include <stdint.h>

#ifdef __cplusplus
#define YWW_INLINE static constexpr
#else
#define YWW_INLINE static inline
#endif

typedef struct {
    int64_t last, balance;
} FixedClock;

typedef struct {
    int simulate, reset;
    double alpha;
} FramePlan;

YWW_INLINE FramePlan fixed_plan(FixedClock *clock, int64_t now, int64_t period) {
    const int64_t elapsed = now - clock->last;
    const int restart = !clock->last || elapsed < 0 || elapsed >= 6 * period;
    clock->last = now;
    if (restart) {
        clock->balance = 0;
        FramePlan first = {1, 1, 1.0};
        return first;
    }
    // Allow a little wakeup jitter around the deadline. Carry the signed
    // remainder rather than rounding each measured interval independently.
    int64_t due = clock->balance + elapsed;
    const int simulate = due >= period - period / 16;
    if (simulate) due -= period;
    // Below the simulation rate, shed overdue work rather than advancing the
    // world several times with one input sample or bursting after a load.
    clock->balance = due > period ? period : due;
    // Half a tick of visual latency at 2x. At or below 1x show live poses.
    double alpha = elapsed >= period - period / 16 ? 1.0 :
                   0.5 + (double)clock->balance / (double)period;
    // Snap within the same tolerance at the endpoint too. An odd period
    // split across two integer timestamps must not request a second blend.
    FramePlan plan = {simulate, 0, alpha >= 1.0 - 1.0/16 ? 1.0 : alpha};
    return plan;
}

// Refuse discontinuities and mismatches. Ordered comparisons also reject NaN.
YWW_INLINE int continuous_xyz(const float *a, const float *b, double limit) {
    double sum = 0;
    for (int i = 0; i < 3; ++i) {
        const double d = (double)b[i] - a[i];
        sum += d * d;
    }
    return sum <= limit * limit;
}
YWW_INLINE double draw_sample(float previous, float current, double live, double alpha) {
    return live == current && alpha < 1 ?
        (double)(float)(previous + alpha * ((double)current - previous)) : live;
}
#undef YWW_INLINE
