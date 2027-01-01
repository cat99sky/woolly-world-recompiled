// SPDX-License-Identifier: MPL-2.0
// Included after funcs.h, in translated C units only. The adapter itself and
// the runtime always read the original guest memory.
#pragma once
extern _Thread_local int yww_view_active;
extern double yww_view_read(uint32_t, double);

static inline double yww_lfs(uint32_t address) {
    double live = ldf32(address);
    return __builtin_expect(yww_view_active, 0) ? yww_view_read(address, live) : live;
}

static inline void yww_psq(Cpu *c, int fd, uint32_t ea, int w, int i) {
    psq_load(c, fd, ea, w, i);
    if (__builtin_expect(yww_view_active, 0) && ((c->gqr[i] >> 16) & 7) < 4) {
        c->f[fd].ps0 = yww_view_read(ea, c->f[fd].ps0);
        if (!w) c->f[fd].ps1 = yww_view_read(ea + 4, c->f[fd].ps1);
    }
}
#define ldf32 yww_lfs
#define psq_load yww_psq
