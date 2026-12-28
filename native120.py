# SPDX-License-Identifier: MPL-2.0
"""Apply the JP v32 substep experiment to freshly translated, local C units."""
from pathlib import Path
import re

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


def guard_imports(directory):
    """Mark imported calls without changing tail calls or weak import definitions."""
    header = (directory / "funcs.h").read_text()
    symbols = sorted(set(re.findall(r"^void (imp_\w+)\(Cpu\* c\);$", header, re.M)))
    if not symbols:
        raise ValueError("Missing JP v32 import declarations")
    # Keep the original call expression (including MUSTTAIL) intact. Macro
    # arguments are evaluated once. Only numbered code units include this file.
    guards = ['#include "funcs.h"', 'extern Cpu *yww_host_call(Cpu *);']
    guards += [f"#define {sym}(cpu) {sym}(yww_host_call(cpu))" for sym in symbols]
    (directory / "yww_import_guard.h").write_text("\n".join(guards) + "\n")
    # The translator's indirect import table also holds plain function pointers.
    # Mark these calls through typed thunks instead of changing import bodies.
    table = directory / "table.c"
    src = table.read_text()
    thunks = ['extern Cpu *yww_host_call(Cpu *);']
    for sym in symbols:
        if ", " + sym + "}," not in src:
            raise ValueError(f"Missing import table entry: {sym}")
        src = src.replace(", " + sym + "},", ", yww_guard_" + sym + "},")
        thunks.append(f"static void yww_guard_{sym}(Cpu *c) {{ {sym}(yww_host_call(c)); }}")
    table.write_text(once(src, '#include "funcs.h"', '#include "funcs.h"\n' + "\n".join(thunks)))


def forwarders(source):
    """Recognize JP member-call adapters without depending on unit numbers."""
    for match in re.finditer(r"^void f_([0-9A-F]{8})\(Cpu\* __restrict c\) \{\n(.*?)^\}",
                             source, re.M | re.S):
        name, body = match.groups()
        if body.count("MUSTTAIL return ppc_dispatch(c);") != 2 or "c->lr =" in body:
            continue
        # Both exits tail-call through CTR with the scheduler's original LR.
        start = int(name, 16)
        markers = ((0, "7C6C1B78"), (4, "A80C000A"), (8, "816C0004"),
                   (0x14, "7C6B4A14"), (0x24, "4E800420"),
                   (0x3c, "7D6903A6"), (0x40, "4E800420"))
        if all(f"/* {start+offset:08X}: {word} */" in body for offset, word in markers):
            yield name


def emit_native(directory, adapters):
    cases = "".join(f"        case 0x{name}u:\n" for name in sorted(adapters))
    native = Path(__file__).with_suffix(".c").read_text()
    code = cases + "            return 1;" if cases else ""
    (directory / "code_yww_native.c").write_text(
        once(native, "        /* YWW_FORWARDERS */", code))


def install(directory):
    pending = {}
    found = set()
    adapters = set()
    names = SITES.keys() | ENTRIES.keys()
    for path in sorted(directory.glob("code_[0-9]*.c")):
        source = path.read_text()
        adapters.update(forwarders(source))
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
    guard_imports(directory)
    for path in sorted(directory.glob("code_[0-9]*.c")):
        source = pending[path] if path in pending else path.read_text()
        if "imp_" in source:
            source = once(source, '#include "funcs.h"', '#include "yww_import_guard.h"')
        elif path not in pending:
            continue
        path.write_text(source)
    emit_native(directory, adapters)
