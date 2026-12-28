# SPDX-License-Identifier: MPL-2.0
"""Apply the JP v32 substep experiment to freshly translated, local C units."""
from pathlib import Path

# Correspond to the Linux Itanium ABI references in gx2_core.cpp.
WRAPS = ("ppc_dispatch", "_ZN6interp9step_doneEv", "_ZN6interp10vsync_rateEv",
         "_ZN6interp23effective_swap_intervalEj")
LINK_FLAGS = " ".join("-Wl,--wrap=" + name for name in WRAPS)

# Sites from run_substep.rs. Keep per-tick increments inside to_single()
# and leave collision corrections, initial impulses and velocity caps alone.
SITES = {
    "02886130": (
        ("02886234: EFFF082A", "c->f[1].ps0);"),
        ("028862D4: EFFF0828", "c->f[1].ps0);"),
        ("02886340: ED60573A", "c->f[0].ps0 *"),
    ),
    "028866EC": (
        ("02886734: C01F0664", "ldf32(ea);"),
        ("028867FC: C01F0664", "ldf32(ea);"),
        ("0288689C: C17F0664", "ldf32(ea);"),
        ("02886914: C13F0660", "ldf32(ea);"),
        ("02886784: EC00582A", "c->f[11].ps0);"),
        ("0288684C: EC00382A", "c->f[7].ps0);"),
        ("02886968: ECE7602A", "c->f[12].ps0);"),
    ),
    "0289EA98": (("0289EAB8: 83DF01EC", "ld32("),),
}
ENTRIES = {
    "02312E74": "const uint32_t yww_caller = c->lr;",
    "02192154": "if (yww_skip_action(c->lr)) return;",
    "02AA82A4": "yww_map();",
}
DECL = """
extern void yww_map(void);
extern double yww_dt(uint32_t);
extern int yww_skip_action(uint32_t);
extern void yww_request(uint32_t, uint32_t, uint32_t);
"""


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"JP v32 native site missing or duplicated: {old}")
    return text.replace(old, new)


def transform(body, name):
    enter = f"PPC_ENTER(0x{name}u);"
    if name in ENTRIES:
        body = once(body, enter, enter + "\n    " + ENTRIES[name])
    if name == "02312E74":
        site = "/* 02312ECC: 90EC0540 */"
        body = once(body, site, site + "\n    yww_request(yww_caller, c->r[29], c->r[12]);")
    for marker, operand in SITES.get(name, ()):
        lines = [line for line in body.splitlines() if marker in line]
        if len(lines) != 1:
            raise ValueError(f"Unexpected JP v32 opcode at {marker}")
        changed = once(lines[0], operand, "yww_dt(c->r[31]) * " + operand)
        body = once(body, lines[0], changed)
    return body


def install(directory):
    pending = {}
    found = set()
    names = SITES.keys() | ENTRIES.keys()
    for path in sorted(directory.glob("code_[0-9]*.c")):
        source = path.read_text()
        if "yww_dt(" in source:
            raise ValueError("Regenerate clean JP v32 units before applying native steps")
        for name in sorted(names):
            key = f"void f_{name}(Cpu* __restrict c) {{"
            if key not in source:
                continue
            if name in found or source.count(key) != 1:
                raise ValueError(f"Duplicate JP v32 function {name}")
            found.add(name)
            start = source.index(key)
            end = source.index("\n}", start) + 2
            source = source[:start] + transform(source[start:end], name) + source[end:]
            pending[path] = once(source, '#include "funcs.h"', '#include "funcs.h"\n' + DECL)
    if found != names:
        raise ValueError(f"Missing JP v32 functions: {sorted(names-found)}")
    for path, source in pending.items():
        path.write_text(source)
    (directory / "code_yww_native.c").write_bytes(Path(__file__).with_suffix(".c").read_bytes())
