// SPDX-License-Identifier: MPL-2.0
// c++ -std=c++20 -fsyntax-only test_fixed_step.cpp
#include "fixed_step.h"

namespace {
constexpr int64_t period = 16683333;
constexpr bool steady(int hz) {
    FixedClock clock{};
    int count = 0;
    // Ten seconds measured in the guest's 59.94 Hz timebase. Use absolute
    // times so truncation of a synthetic host period cannot hide clock drift.
    for (int i = 0; i < 10*hz; ++i) {
        const auto pass = fixed_plan(&clock, 1 + (period*60*i)/hz, period);
        if (pass.alpha < 0 || pass.alpha > 1) return false;
        count += pass.simulate;
    }
    return count == (hz < 60 ? 10*hz : 600);
}
static_assert(steady(30) && steady(60) && steady(75) && steady(90));
static_assert(steady(100) && steady(120) && steady(144) && steady(240));

constexpr bool transitions() {
    FixedClock clock{};
    int64_t now = 1;
    int count = 0;
    for (int i = 0; i < 600; ++i) {
        const auto a = fixed_plan(&clock, now, period);
        const auto b = fixed_plan(&clock, now + period/2 + (i%2 ? 300000 : -300000), period);
        if (!a.simulate || b.simulate || b.alpha != 1.0 || (i && a.alpha != 0.5)) return false;
        count += a.simulate + b.simulate;
        now += period;
    }
    for (int i = 0; i < 120; ++i) {
        count += fixed_plan(&clock, now, period).simulate;
        now += period;
    }
    const auto resumed = fixed_plan(&clock, now + 2000000000, period);
    const auto next = fixed_plan(&clock, now + 2000000000 + period/2, period);
    return count == 720 && resumed.simulate && resumed.reset && !next.simulate;
}
static_assert(transitions());
constexpr float a[] = {1, 1, 1}, b[] = {2, 1, 1}, cut[] = {7, 5, 2};
static_assert(continuous_xyz(a, b, 2) && !continuous_xyz(a, cut, 2));
static_assert(draw_sample(1, 2, 2, 0.5) == 1.5);
static_assert(draw_sample(1, 2, 2, 1) == 2);
static_assert(draw_sample(1, 2, 9, 0.5) == 9);
}
