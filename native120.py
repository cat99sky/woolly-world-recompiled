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
# Keep velocity in original units. Scale acceleration and displacement
# separately. Two applications of half-step drag must equal one full step.
TIME_SITES = {
    # Opening and closing the confirmation panel uses a fixed per-frame
    # change in opacity, independent of the script clock.
    "02098394": (("02098450: ED8C682A", "c->f[13].ps0"),
                 ("0209850C: ED8C0028", "c->f[0].ps0")),
    # Engine seconds and normalized frames per update. Scale at publication
    # so script tracks, layout animations and fades all read the same clock.
    "02BD94A8": (("02BD9540: D1AB1F7C", "c->f[13].ps0"),
                 ("02BD95A0: D1AB1F7C", "c->f[13].ps0"),
                 ("02BD95CC: D16C1F78", "c->f[11].ps0")),
    "028863EC": (("02886458: EC0C07BA", "c->f[12].ps0"),),
    "028864F4": (("028865C4: EC0A5FFA", "c->f[10].ps0"),
                 ("028865E8: EC0A5FFA", "c->f[10].ps0")),
    # Flutter curve at +0xd0 is fractional, the +0xdc timer is integral.
    "028963F8": (("028965B4: EC3C0272", "c->f[28].ps0"),
                 ("028965C4: EC3C0032", "c->f[28].ps0"),
                 ("02896624: EDAD482A", "c->f[9].ps0"),
                 ("02896678: 38C60001", "0x00000001u")),
    "02886640": (("02886654: EDAD082A", "c->f[1].ps0"),
                 ("0288666C: EDAD0828", "c->f[1].ps0")),
    "02886688": (("02886694: EC0D0828", "c->f[1].ps0"),
                 ("028866B4: EC0D082A", "c->f[1].ps0")),
    "02A63250": (("02A63350: EFC941FC", "c->f[9].ps0"),),
    "02A9C508": (
        ("02A9C9C0: C007C0B4", "ldf32(ea)"),
        ("02A9C9F0: ECE80272", "c->f[8].ps0"),
        ("02A9CAE4: EDA0302A", "c->f[6].ps0"),
        ("02A9CAEC: 114B602A", "c->f[12].ps0"),
        ("02A9CAEC: 114B602A", "c->f[12].ps1"),
    ),
    "02192154": tuple((site, "0x00000001u") for site in (
        "02192298: 396B0001", "021922AC: 398C0001",
        "021922B4: 38E70001", "021922D4: 396B0001")),
}
ENTRIES = {
    "02312E74": "const uint32_t yww_caller = c->lr;",
    "02192154": ("if (yww_skip_action(c->lr)) return;\n"
                 "    const unsigned yww_inc = yww_state_step(c->lr, c->r[3]);"),
    "02AA82A4": "yww_map();",
}
DECL = """
extern void yww_map(void);
extern double yww_tick(void);
extern double yww_clock_step(void);
extern double yww_air_dt(uint32_t);
extern double yww_counter_dt(uint32_t);
extern unsigned yww_player_unit(uint32_t);
extern unsigned yww_state_step(uint32_t, uint32_t);
extern double yww_decay(double);
extern unsigned yww_action_step(uint32_t);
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
    for marker, operand in SITES.get(name, ()) + TIME_SITES.get(name, ()):
        lines = [line for line in body.splitlines() if marker in line]
        if len(lines) != 1:
            raise ValueError(f"Unexpected JP v32 opcode at {marker}")
        if name == "02BD94A8":
            replacement = "yww_clock_step() * " + operand
        elif name == "02192154":
            replacement = "yww_inc"
        elif name == "0289EA98":
            # Full logic adjusts the action age at its source (+0x1c8+0x24).
            replacement = "yww_counter_dt(c->r[31]) * " + operand
        elif name == "028963F8" and operand == "0x00000001u":
            replacement = "yww_player_unit(c->r[31])"
        elif name in TIME_SITES and name.startswith(("02886", "028963")):
            owner = 3 if name in ("02886640", "02886688") else 31
            replacement = f"yww_air_dt(c->r[{owner}]) * " + operand
        elif name in TIME_SITES:
            replacement = ("yww_decay(ldf32(ea))" if operand == "ldf32(ea)"
                           else "yww_tick() * " + operand)
        else:
            replacement = "yww_dt(c->r[31]) * " + operand
        changed = once(lines[0], operand, replacement)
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
    pad = "imp_padscore_KPADReadEx"
    if pad in symbols:
        guards += ["extern void yww_kpad_read(Cpu *);", f"#define {pad} yww_kpad_read"]
    guards += [f"#define {sym}(cpu) {sym}(yww_host_call(cpu))" for sym in symbols if sym != pad]
    (directory / "yww_import_guard.h").write_text("\n".join(guards) + "\n")
    # The translator's indirect import table also holds plain function pointers.
    # Mark these calls through typed thunks instead of changing import bodies.
    table = directory / "table.c"
    src = table.read_text()
    thunks = ['extern Cpu *yww_host_call(Cpu *);']
    for sym in symbols:
        if ", " + sym + "}," not in src:
            raise ValueError(f"Missing import table entry: {sym}")
        if sym == pad:
            src = src.replace(", " + sym + "},", ", yww_kpad_read},")
            thunks.append("extern void yww_kpad_read(Cpu *);")
            continue
        src = src.replace(", " + sym + "},", ", yww_guard_" + sym + "},")
        thunks.append(f"static void yww_guard_{sym}(Cpu *c) {{ {sym}(yww_host_call(c)); }}")
    table.write_text(once(src, '#include "funcs.h"', '#include "funcs.h"\n' + "\n".join(thunks)))
    return pad in symbols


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


def emit_native(directory, adapters, has_pad=False):
    for header in ("fixed120.inc", "fixed_step.h", "draw_view.h"):
        (directory / header).write_bytes(Path(__file__).with_name(header).read_bytes())
    cases = "".join(f"        case 0x{name}u:\n" for name in sorted(adapters))
    native = Path(__file__).with_suffix(".c").read_text()
    if has_pad:
        native = "#define YWW_HAS_KPAD 1\n" + native
    code = cases + "            return 1;" if cases else ""
    (directory / "code_yww_native.c").write_text(
        once(native, "        /* YWW_FORWARDERS */", code))


def install(directory):
    pending = {}
    found = set()
    adapters = set()
    names = SITES.keys() | ENTRIES.keys() | TIME_SITES.keys()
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
    has_pad = guard_imports(directory)
    for path in sorted(directory.glob("code_[0-9]*.c")):
        source = pending[path] if path in pending else path.read_text()
        include = '#include "funcs.h"'
        headers = '#include "yww_import_guard.h"' if "imp_" in source else include
        if "ldf32(" in source or "psq_load(" in source:
            headers += '\n#include "draw_view.h"'
        if headers != include or path in pending:
            path.write_text(once(source, include, headers))
    emit_native(directory, adapters, has_pad)
