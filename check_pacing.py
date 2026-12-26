#!/usr/bin/env python3
"""Inspect an uninterrupted JP v32 60 Hz opening and 1-1 swap trace."""

import argparse
from pathlib import Path
import re
import statistics


def check_effects(log):
    """Compare cumulative on-demand work before and after the 1-1 particle effects."""
    # The game and render threads can log adjacent swaps out of order.
    # Attribute these counters to the renderer's own periodic sample.
    frame = None
    snapshots = {}
    for line in log.splitlines():
        header = re.search(r"\[vulkan perf\] frame (\d+) ", line)
        if header:
            frame = int(header[1])
        if frame not in (6600, 7080):
            continue
        shader = re.search(r"\[vulkan shader disk\].*SPIR-V compiles (\d+)", line)
        pipeline = re.search(r"\[vulkan pipelines\] creates (\d+)", line)
        if shader or pipeline:
            counters = snapshots.setdefault(frame, {})
            if shader:
                counters["shaders"] = int(shader[1])
            if pipeline:
                counters["pipelines"] = int(pipeline[1])

    start, end = snapshots.get(6600, {}), snapshots.get(7080, {})
    for name in ("shaders", "pipelines"):
        if name not in start or name not in end:
            raise ValueError("Missing counter snapshots. Enable WWHD_VK_CPU_ONLY_STATS=1.")
        if start[name] != end[name]:
            raise ValueError(f"On-demand {name} changed from {start[name]} to {end[name]}.")
    print("No additional synchronous shader or pipeline builds between samples 6600 and 7080.")


def report(log):
    samples = {}
    for match in re.finditer(r"\[gx2\] slow swap (\d+): ([0-9.]+) ms", log):
        number, ms = int(match[1]), float(match[2])
        if number in samples:
            raise ValueError(f"Duplicate swap {number}. Use a single launch per file.")
        samples[number] = ms

    def window(start, end):
        for number in range(start, end + 1):
            if number not in samples:
                raise ValueError(f"Missing swap {number}. Record with WWHD_LOG_SLOW_SWAP=0.001.")
        return {n: samples[n] for n in range(start, end + 1)}

    opening = window(490, 540)
    worst = max(opening, key=opening.get)
    route = window(6601, 9000)
    values = sorted(route.values())
    print(f"Opening peak {opening[worst]:.1f} ms at swap {worst}")
    for n in (6617, 6618, 6631, 6639, 6816, 6957):
        nearby = max(range(n - 5, n + 6), key=route.get)
        print(f"Swap {n} took {route[n]:.1f} ms. Peak within five swaps "
              f"{route[nearby]:.1f} ms at {nearby}")
    print(f"1-1 ({len(values)} samples)  p95 {values[len(values) * 95 // 100 - 1]:.1f} ms  p99 {values[len(values) * 99 // 100 - 1]:.1f} ms"
          f"  max {values[-1]:.1f} ms  median {statistics.median(values):.1f} ms")
    outliers = [(n, t) for n, t in route.items() if t > 24]
    print(f"{len(outliers)} swaps above 24 ms. Largest five {sorted(outliers, key=lambda p: -p[1])[:5]}")
    for line in log.splitlines():
        if "[vulkan] prewarm:" in line:
            print(line)
    if re.search(r"VK_ERROR|device lost|compilation failed|pipeline failed|\bVIOLATION\b|VUID-|SYNC-HAZARD",
                 log, re.IGNORECASE):
        raise ValueError("Renderer diagnostics require investigation.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--check-effects", action="store_true",
                        help="require unchanged on-demand counters across the 1-1 effects")
    args = parser.parse_args()
    try:
        trace = args.log.read_text(encoding="utf-8", errors="replace")
        report(trace)
        if args.check_effects:
            check_effects(trace)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
