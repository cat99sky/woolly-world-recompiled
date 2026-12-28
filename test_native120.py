# SPDX-License-Identifier: MPL-2.0
"""Offline native clock tests. Run after yww.py fetch for the translation test."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import native120 as n
import yww


class NativeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.runtime = Path(os.environ.get("YWW_TEST_RUNTIME", yww.RUNTIME)).resolve()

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
        (self.root / "funcs.h").write_text('#include "ppc.h"\n')
        lines = ['#include "funcs.h"']
        for name in sorted(n.SITES.keys() | n.ENTRIES.keys()):
            lines += [f"void f_{name}(Cpu* __restrict c) {{", f"    PPC_ENTER(0x{name}u);"]
            sites = [marker for marker, _ in n.SITES.get(name, ())]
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
        self.assertEqual(unit.read_text().count("yww_dt(c->r[31])"), 11)
        include = str(self.runtime / "runtime/include")
        for path in self.root.glob("code_*.c"):
            self.compile("cc", "-std=gnu11", "-I", include, "-DPPC_HAS_STORE_WATCH", "-c", path)

    def compile(self, *args):
        subprocess.run(args, cwd=self.root, check=True)

    def test_link_and_clock(self):
        # Separate translation units exercise the same linker redirects as GX2.
        (self.root / "ppc.h").write_text("""
#include <stdint.h>
typedef struct { uint32_t r[32], pc, lr; } Cpu;
extern float xy[2];
static inline unsigned ld8(uint32_t a) { return 0; }
static inline uint32_t ld32(uint32_t a) { return a; }
static inline double ldf32(uint32_t a) { return xy[(a-0x53c)/4]; }
static inline void stf32(uint32_t a, double x) { xy[(a-0x53c)/4]=x; }
void ppc_dispatch(Cpu *);
""")
        (self.root / "host.cpp").write_text("""
#include <cassert>
extern "C" {
#include "ppc.h"
double yww_dt(uint32_t);
void yww_request(uint32_t,uint32_t,uint32_t);
float xy[2];
unsigned calls, ticks;
void ppc_dispatch(Cpu *c) {
    if (c->pc != 0x028F5C9C) return;
    ++calls;
    assert(yww_dt(0x1000+0x4fc+0x28) == (calls<=2 ? 1.0 : 0.5));
    assert(yww_dt(123)==1.0);
    xy[0]=2; xy[1]=-4;
    yww_request(0x028FFE78,0x1000+0x59c,0);
    assert(xy[0]==(calls<=2?2:1) && xy[1]==(calls<=2?-4:-2));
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
extern "C" {
#include "ppc.h"
int yww_skip_action(uint32_t);
void yww_map();
extern unsigned calls,ticks;
}
namespace interp {
void step_done(); int vsync_rate(); unsigned effective_swap_interval(unsigned);
}
void frame() {
    Cpu c{}; c.r[3]=0x1000; c.pc=0x028F5C9C; c.lr=0x02BD7C88;
    ppc_dispatch(&c); c.pc=0x02BD89A0; ppc_dispatch(&c); interp::step_done();
}
int main(){
    assert(interp::effective_swap_interval(2)==2);
    for(int i=0;i<60;++i) {interp::step_done();assert(interp::vsync_rate()==1);}
    frame(); assert(interp::vsync_rate()==1);
    frame();
    int actions=0;
    for(int i=0;i<120;++i){
        assert(interp::vsync_rate()==2);
        actions+=!yww_skip_action(0x02431B08);
        assert(!yww_skip_action(0));
        frame();
    }
    assert(actions==60 && calls==122 && ticks==182);
    yww_map(); frame(); assert(interp::vsync_rate()==1);
}
""")
        self.compile("cc", "-std=gnu11", "-I.", "-c", yww.ROOT / "native120.c")
        self.compile("ar", "rcs", "libgamecode.a", "native120.o")
        self.compile("c++", "-std=c++17", "main.cpp", "host.cpp", "libgamecode.a",
                     *n.LINK_FLAGS.split(), "-o", "clock")
        with patch.dict(os.environ, YWW_NATIVE_RATE="120", YWW_TRACE_MOTION="0"):
            self.compile("./clock")


if __name__ == "__main__":
    unittest.main()
