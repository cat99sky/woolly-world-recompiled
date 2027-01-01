# SPDX-License-Identifier: MPL-2.0
"""Offline native clock tests. Run after yww.py fetch for the translation test."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import compare_native120 as compare
import native120 as n
import yww


class NativeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.runtime = Path(os.environ.get("YWW_TEST_RUNTIME", yww.RUNTIME)).resolve()

    def test_comparison(self):
        save = self.root / "original"
        save.mkdir()
        (save / "slot").write_text("original")
        seen = []

        def run(cmd, stdout, **kwargs):
            trial = Path(cmd[-1]) / "slot"
            self.assertEqual(trial.read_text(), "original")
            trial.write_text("modified")
            seen.append(cmd[-3])
            stdout.write("[yww-native] target=120 player/s=119.8 draw/s=119.9 swap/s=119.9 next=120\n")
            stdout.write("[yww-world] ran=155 paired=50 protected=55 overflow=1\n")
            if cmd[-3] == "--logic120":
                stdout.write("[yww-global] logic=240 extra_draws=0 draw/s=119.88 swap/s=119.88 logic/s=119.88\n")
            stdout.write("[yww-task] frame=322 pc=02abcdef actor=000000ff blocked=0 full=1\n")
            return subprocess.CompletedProcess(cmd, 0)

        with patch.object(yww, "WORK", self.root / "data"), patch.object(yww, "verify"), \
                patch("sys.argv", ["compare", "GAME", "--save", str(save)]), \
                patch("subprocess.run", side_effect=run):
            compare.main()
        self.assertEqual(seen, ["--native60", "--native120"])
        self.assertEqual((save / "slot").read_text(), "original")
        summary = next(self.root.rglob("summary.txt")).read_text()
        self.assertEqual(summary.count("paired 50"), 2)
        self.assertIn("02abcdef", summary)
        self.assertIn("120  119.8  119.9  119.9", summary)
        with patch.object(yww, "WORK", self.root / "full"), patch.object(yww, "verify"), \
                patch("sys.argv", ["compare", "GAME", "--save", str(save), "--logic120"]), \
                patch("subprocess.run", side_effect=run):
            compare.main()
        self.assertEqual(seen[-2:], ["--native60", "--logic120"])
        summary = next((self.root / "full").rglob("summary.txt")).read_text()
        self.assertIn("Logic/s min 119.88 max 119.88  extra draws 0", summary)

    def test_fixed_policy(self):
        self.compile("c++", "-std=c++20", "-fsyntax-only", yww.ROOT / "test_fixed_step.cpp")

    def test_fixed_report(self):
        log = self.root / "fixed.log"
        line = ("[yww-fixed] logic/s=59.94 player/s=59.94 draw/s=119.88 swap/s=119.88 "
                "extra_draws=120 projected_loads=3 player_loads=0 fallbacks=0 armed=1\n")
        log.write_text(line)
        self.assertIn("active fixed windows 1/1", compare.summarize(log, require_fixed=True))
        self.assertIn("unconfirmed", compare.summarize(log))
        log.write_text(line.replace("armed=1", "armed=0"))
        with self.assertRaisesRegex(ValueError, "never armed"):
            compare.summarize(log, require_fixed=True)

    def test_transition_replay(self):
        log = self.root / "motion.log"
        for rate in (60, 120):
            env = compare.replay_inputs(rate)
            scale = rate // 60
            self.assertIn("4160-4168:8000" if rate == 60 else "8320-8337:8000", env["WWHD_PRESS"])
            self.assertIn("6250-6270:K" if rate == 60 else "12499-12540:K", env["WWHD_KEYS"])
            log.write_text(f"[yww-map-state] {4160*scale+scale-1} 1.0 12\n")
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                compare.replay_summary(log, rate)
            with log.open("a") as out:
                out.write(f"[yww-map-state] {4203*scale} 1.7 17\n"
                          f"[yww-map-state] {4335*scale} 3.9 18\n"
                          f"[yww-motion] {4475*scale} 6.2 0 0 0 0 0\n")
                for start in (6250, 6370):
                    for i in range(62):
                        frame = start*scale + i*scale
                        height = 3 if 0 < i < 31 else int(i >= 31)
                        ground = int(i == 0 or i >= 31)
                        out.write(f"[yww-motion] {frame} {frame/rate} 0 {i/60} {height} 0 {ground}\n")
            report = compare.replay_summary(log, rate)
            self.assertIn("first player 5.2000", report)
            self.assertEqual(report.count("airtime 0.5000 s"), 2)

    def test_missing_unit(self):
        with self.assertRaisesRegex(ValueError, "Missing JP"):
            n.install(self.root)
        self.assertFalse((self.root / "code_yww_native.c").exists())

    def test_launch(self):
        binary = self.root / "jp-v32-native120/cmake/wwhd"
        binary.parent.mkdir(parents=True)
        binary.touch()
        stamp = binary.with_name("runtime-revision")
        with patch.object(yww, "WORK", self.root), patch.object(yww, "verify"), \
                patch("os.chdir"), patch("os.execve") as launch:
            stamp.write_text(yww.RUNTIME_TREE)
            with self.assertRaisesRegex(ValueError, "Rebuild"):
                yww.run(self.root, self.root / "save", True)
            stamp.write_text(yww.build_stamp(True))
            yww.run(self.root, self.root / "save", True)
            exe, _, env = launch.call_args.args
            self.assertEqual(exe, binary)
            self.assertEqual(env["YWW_NATIVE_RATE"], "120")
            self.assertEqual(env["YWW_FIXED_120"], "1")
            self.assertEqual(env["YWW_GLOBAL_120"], "0")
            yww.run(self.root, self.root / "save", True, global120=True)
            self.assertEqual(launch.call_args.args[2]["YWW_GLOBAL_120"], "1")
            self.assertEqual(launch.call_args.args[2]["YWW_FIXED_120"], "0")
            yww.run(self.root, self.root / "save", True, substep120=True)
            self.assertEqual(launch.call_args.args[2]["YWW_FIXED_120"], "0")
            self.assertEqual(launch.call_args.args[2]["YWW_LOGIC_120"], "0")
            yww.run(self.root, self.root / "save", True, logic120=True)
            self.assertEqual(launch.call_args.args[2]["YWW_LOGIC_120"], "1")
            yww.run(self.root, self.root / "save", True, True)
            self.assertEqual(launch.call_args.args[2]["YWW_NATIVE_RATE"], "60")
            for key in ("WWHD_INTERP", "WWHD_UNCAPPED", "WWHD_VK_UNCAPPED"):
                self.assertEqual(env[key], "0")

    def test_real_translator(self):
        path = self.runtime / "tools/recomp/ppc2c.py"
        if not path.is_file():
            self.skipTest("run python3 yww.py fetch to test the pinned translator")
        spec = importlib.util.spec_from_file_location("ppc2c", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.imm_override = {}
        (self.root / "funcs.h").write_text('#include "ppc.h"\nvoid imp_os_wait(Cpu* c);\nvoid imp_padscore_KPADReadEx(Cpu* c);\n')
        (self.root / "table.c").write_text(
            '#include "funcs.h"\nstruct Entry { int flag; void (*fn)(Cpu *); };\n'
            'struct Entry entries[] = {{1, imp_os_wait},{2, imp_padscore_KPADReadEx},};\n')
        (self.root / "code_099.c").write_text(
            '#include "funcs.h"\nvoid wait_for_host(Cpu *c) { imp_os_wait(c); imp_padscore_KPADReadEx(c); }\n')
        lines = ['#include "funcs.h"']
        for name in sorted(n.SITES.keys() | n.ENTRIES.keys() | n.TIME_SITES.keys()):
            lines += [f"void f_{name}(Cpu* __restrict c) {{", f"    PPC_ENTER(0x{name}u);"]
            sites = [marker for marker, _ in n.SITES.get(name, ())]
            sites.extend(dict.fromkeys(marker for marker, _ in n.TIME_SITES.get(name, ())))
            if name == "02312E74":
                sites.append("02312ECC: 90EC0540")
            for marker in sites:
                address, word = (int(part, 16) for part in marker.split(": "))
                lines.append(f"    {module.translate(address, word, self)} /* {marker} */")
            lines.append("}")
        unit = self.root / "code_011.c"
        source = "\n".join(lines)
        unit.write_text(source.replace("83DF01EC", "00000000"))
        with self.assertRaisesRegex(ValueError, "opcode"):
            n.install(self.root)
        unit.write_text(source)
        n.install(self.root)
        with self.assertRaisesRegex(ValueError, "Regenerate"):
            n.install(self.root)
        self.assertEqual(unit.read_text().count("yww_dt(c->r[31])"), 10)
        self.assertEqual(unit.read_text().count("yww_counter_dt(c->r[31])"), 1)
        self.assertEqual(unit.read_text().count("yww_tick()"), 7)
        self.assertEqual(unit.read_text().count("yww_clock_step() * "), 3)
        self.assertEqual(unit.read_text().count("yww_air_dt(c->r["), 10)
        self.assertEqual(unit.read_text().count("+ yww_inc;"), 4)
        include = str(self.runtime / "runtime/include")
        self.assertIn("yww_guard_imp_os_wait", (self.root / "table.c").read_text())
        self.assertIn("yww_kpad_read", (self.root / "table.c").read_text())
        self.assertIn("draw_view.h", unit.read_text())
        self.assertIn("yww_import_guard", (self.root / "code_099.c").read_text())
        for path in self.root.glob("*.c"):
            self.compile("cc", "-std=gnu11", "-I", include, "-DPPC_HAS_STORE_WATCH", "-c", path)

    def compile(self, *args):
        subprocess.run(args, cwd=self.root, check=True)

    def test_forwarder_detection(self):
        source = """void f_0208EEFC(Cpu* __restrict c) {
    /* 0208EEFC: 7C6C1B78 */ /* 0208EF00: A80C000A */
    /* 0208EF04: 816C0004 */ /* 0208EF10: 7C6B4A14 */
    if (direct) MUSTTAIL return ppc_dispatch(c); /* 0208EF20: 4E800420 */
    /* 0208EF38: 7D6903A6 */
    MUSTTAIL return ppc_dispatch(c); /* 0208EF3C: 4E800420 */
}"""
        self.assertEqual(list(n.forwarders(source)), ["0208EEFC"])
        for bad in [source.replace("7C6B4A14", "00000000"),
                    source.replace("if (direct)", "c->lr = 1; if (direct)")]:
            self.assertFalse(list(n.forwarders(bad)))

    def test_link_and_clock(self):
        # Separate translation units exercise the same linker redirects as GX2.
        (self.root / "ppc.h").write_text("""
#include <stdint.h>
typedef struct { uint32_t r[32], pc, lr; } Cpu;
extern float xy[2], position;
static inline unsigned ld8(uint32_t a) { return 0; }
static inline uint32_t ld32(uint32_t a) { return a; }
static inline double ldf32(uint32_t a) {
    if (a >= 0x10a0) return a == 0x10a0 ? position : 0;
    return xy[(a-0x53c)/4];
}
static inline void stf32(uint32_t a, double x) { xy[(a-0x53c)/4]=x; }
void ppc_dispatch(Cpu *);
""")
        (self.root / "host.cpp").write_text("""
#include <time.h>
#include <cassert>
#include <initializer_list>
extern "C" {
#include "ppc.h"
double yww_dt(uint32_t);
double yww_tick();
double yww_air_dt(uint32_t);
double yww_counter_dt(uint32_t);
unsigned yww_player_unit(uint32_t);
unsigned yww_state_step(uint32_t,uint32_t);
unsigned state_units;
void yww_request(uint32_t,uint32_t,uint32_t);
float xy[2], position;
uint64_t now_ns;
int __wrap_clock_gettime(clockid_t, struct timespec *now) {
    now->tv_sec=now_ns/1000000000;
    now->tv_nsec=now_ns%1000000000;
    return 0;
}
extern thread_local int yww_view_active;
double yww_view_read(uint32_t, double);
unsigned projections;
unsigned calls, ticks, counts[10], fast, pairing;
unsigned logic, render, other, active;
Cpu *yww_host_call(Cpu *);
void indirect(Cpu *);
void ppc_dispatch(Cpu *c) {
    if (c->pc == 0x02BD817C) {
        Cpu child={};
        child.pc=0x02BD7C24; child.r[3]=c->r[3]+0x2C; child.lr=0x02BD7CE4;
        indirect(&child);
        assert(child.r[3]==0);
        child.pc=0x02BD7C24; child.r[3]=c->r[3]+0xB4;
        indirect(&child);
        child.pc=0x02BD89A0; indirect(&child);
        return;
    }
    if (c->pc==0x02BD7C24) {
        if (c->r[3]==0x402C) {
            ++logic;
            if(active) {
                Cpu player={}; player.pc=0x028F5C9C; player.r[3]=0x1000;
                player.lr=0x02BD7C88; indirect(&player);
            }
        } else ++other;
        c->r[3]=0; return;
    }
    if (c->pc==0x02BD89A0) {
        ++render;
        if (yww_view_active) {
            assert(yww_view_read(0x10a0,position)==position-0.5);
            assert(yww_view_read(0x10a0,position+1)==position+1);
            ++projections;
        }
    }
    if (c->pc == 0x0208EEFC) {
        c->pc = 0x02123450;
        c->r[3] -= 0x1000;
        indirect(c);
        return;
    }
    if (c->pc == 0x02123450) {
        unsigned i = c->r[3]-0x2000;
        ++counts[i];
        if (i==4) yww_host_call(c);
        if (i==5) c->r[3]=17;
        if (i==6) {
            xy[0]=2; xy[1]=4;
            yww_request(0x0249681C,0,0);
            int half = fast && (!pairing || ticks==182) && ticks>=62;
            assert(xy[0]==(half?1:2) && xy[1]==(half?2:4));
        }
        if (i==7) c->r[3]=0;
        if (i==8 && c->lr==0x02BD7C88) {
            Cpu child=*c; child.pc=0x02234560;
            indirect(&child);
        }
        return;
    }
    if (c->pc != 0x028F5C9C) return;
    ++calls; ++position;
    bool normal = !fast || (calls<=2 && yww_tick()==1.0);
    const unsigned owner = 0x1000+0x4fc+0x28;
    assert(yww_air_dt(owner)==yww_tick());
    assert(yww_air_dt(123)==1.0 && yww_player_unit(123)==1);
    assert(yww_counter_dt(owner)==(yww_tick()<1 ? 1.0 : yww_dt(owner)));
    assert(yww_state_step(0,owner+0x1c8)==yww_player_unit(owner));
    assert(yww_state_step(0,owner+0x1c0)==1);
    state_units+=yww_player_unit(owner);
    assert(yww_dt(0x1000+0x4fc+0x28) == (normal ? 1.0 : 0.5));
    assert(yww_dt(123)==1.0);
    xy[0]=2; xy[1]=-4;
    yww_request(0x028FFE78,0x1000+0x59c,0);
    assert(xy[0]==(normal?2:1) && xy[1]==(normal?-4:-2));
}
}
namespace interp {
void step_done(){++ticks;}
int vsync_rate(){return 1;}
unsigned effective_swap_interval(unsigned){return 99;}
}
""")
        (self.root / "main.cpp").write_text("""
#include <cassert>
#include <initializer_list>
extern "C" {
#include "ppc.h"
int yww_skip_action(uint32_t);
unsigned yww_action_step(uint32_t);
double yww_tick();
double yww_decay(double);
double yww_clock_step();
void indirect(Cpu *c) { ppc_dispatch(c); }
void yww_map();
extern unsigned calls,ticks,counts[10],fast,pairing;
extern unsigned logic,render,other,active,projections;
extern uint64_t now_ns;
extern unsigned state_units;
}
namespace interp {
void step_done(); int vsync_rate(); unsigned effective_swap_interval(unsigned);
}
void frame() {
    Cpu c{}; c.r[3]=0x1000; c.pc=0x028F5C9C; c.lr=0x02BD7C88;
    ppc_dispatch(&c);
    // Four independent mock object updates, one host service, a live result,
    // an enemy request, a zero return, a nested dispatch and a repeated task.
    for(unsigned i=0;i<10;++i) {
        c.pc=0x0208EEFC; c.r[3]=0x3000+i; c.lr=0x02BD7C88;
        ppc_dispatch(&c);
        if(i==5)assert(c.r[3]==17);
        if(i==7)assert(c.r[3]==0);
        if(i==9)ppc_dispatch(&c);
    }
    c.pc=0x02BD89A0; ppc_dispatch(&c); interp::step_done();
}
int main(int argc, char **argv){
    // The engine sets its time units before step_done starts the scheduler.
    assert(yww_clock_step()==(argc==5?0.5:1.0));
    if (argc==2 && argv[1][0]=='s') {
        active=1;
        auto pump=[](uint64_t t) {
            now_ns=t;
            Cpu root={}; root.pc=0x02BD817C; root.lr=0x02BBDF8C; root.r[3]=0x4000;
            ppc_dispatch(&root); interp::step_done();
        };
        constexpr uint64_t dt=16683333;
        interp::step_done();
        pump(dt); assert(interp::vsync_rate()==1);
        pump(2*dt); assert(interp::vsync_rate()==2);
        for (int i=1;i<=120;i++) pump(2*dt+i*dt/2);
        assert(logic==62 && calls==62 && ticks==63 && state_units==62);
        assert(render==122 && other==122 && projections==60);
        for (int i=1;i<=60;i++) pump((62+i)*dt);
        assert(logic==122 && calls==122 && render==182 && projections==60);
        interp::step_done(); // missing scheduler: disarm
        assert(interp::vsync_rate()==1);
        return 0;
    }
    fast = argc>1; pairing = argc>2;
    if (argc>=4) {
        bool full=argc==5;
        auto tick=[]() {
            Cpu root={}; root.pc=0x02BD817C; root.lr=0x02BBDF8C; root.r[3]=0x4000;
            ppc_dispatch(&root); interp::step_done();
            assert(interp::vsync_rate()==2);
        };
        for(int i=0;i<120;i++) tick();
        assert(logic==(full?120:60) && render==120 && other==120 && calls==0);
        assert(yww_tick()==(full?0.5:1.0) && yww_decay(0.25)==(full?0.5:0.25));
        assert(yww_clock_step()==yww_tick());
        active=1;
        tick(); tick(); tick();
        assert(calls==(full?3:2));
        unsigned advances=0;
        state_units=0;
        for(int i=0;i<120;i++) {
            if(full) assert(!yww_skip_action(0x02431B08));
            advances+=yww_action_step(0x02431B08);
            tick();
        }
        assert(advances==60);
        assert(state_units==(full?60:120));
        assert(calls==(full?123:122) && logic==(full?243:182) && render==243 && other==243);
        active=0; yww_map(); tick();
        for(int i=0;i<120;i++) tick();
        assert(logic==(full?364:243) && render==364 && other==364);
        return 0;
    }
    assert(interp::effective_swap_interval(2)==2);
    for(int i=0;i<60;++i) {interp::step_done();assert(interp::vsync_rate()==1);}
    frame(); assert(interp::vsync_rate()==1);
    frame();
    int actions=0;
    for(int i=0;i<120;++i){
        assert(interp::vsync_rate()==(fast?2:1));
        actions+=!yww_skip_action(0x02431B08);
        assert(!yww_skip_action(0));
        frame();
    }
    assert(actions==(fast?60:120) && calls==122 && ticks==182);
    for(unsigned i:{0u,1u,2u,3u,6u,7u})assert(counts[i]==(pairing?62:122));
    assert(counts[4]==122 && counts[5]==122 && counts[8]==122 && counts[9]==244);
    yww_map(); frame(); assert(interp::vsync_rate()==1);
}
""")
        n.emit_native(self.root, {"0208EEFC"})
        self.compile("cc", "-std=gnu11", "-I.", "-c", "code_yww_native.c")
        self.compile("ar", "rcs", "libgamecode.a", "code_yww_native.o")
        self.compile("c++", "-std=c++17", "main.cpp", "host.cpp", "libgamecode.a",
                     *n.LINK_FLAGS.split(), "-Wl,--wrap=clock_gettime", "-o", "clock")
        with patch.dict(os.environ, YWW_NATIVE_RATE="120", YWW_FIXED_120="1",
                        YWW_TRACE_MOTION="0", YWW_GLOBAL_120="0", YWW_LOGIC_120="0"):
            self.compile("./clock", "scheduled")
        for rate, world, flags in [("60","1",[]), ("120","0",["fast"]), ("120","1",["fast","paired"]),
                                   ("120","1",["fast","paired","global"]),
                                   ("120","1",["fast","paired","global","full"])]:
            with self.subTest(rate=rate, world=world), patch.dict(
                os.environ, YWW_NATIVE_RATE=rate, YWW_TRACE_MOTION="0", YWW_FIXED_120="0",
                YWW_WORLD_TASKS=world, YWW_TRACE_TASKS="0",
                YWW_GLOBAL_120="1" if "global" in flags else "0",
                YWW_LOGIC_120="1" if "full" in flags else "0"
            ):
                self.compile("./clock", *flags)


if __name__ == "__main__":
    unittest.main()
