#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Run a JP v32 control and trial sequentially with separate copies of one save."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import yww


def summarize(log):
    samples = []
    logic = []
    extra = 0
    paired = protected = overflow = 0
    observed = set()
    with log.open(errors="replace") as stream:
        for line in stream:
            if not line.startswith(("[yww-native]", "[yww-world]", "[yww-task]", "[yww-global]")):
                continue
            fields = dict(re.findall(r"([a-z_/]+)=([0-9a-f.]+)", line))
            if line.startswith("[yww-global]"):
                extra += int(fields["extra_draws"])
                if "logic/s" in fields:
                    logic.append(float(fields["logic/s"]))
            if line.startswith("[yww-native]") and fields.get("next") == fields.get("target"):
                samples.append((fields["target"], fields["player/s"], fields["draw/s"], fields["swap/s"]))
            elif line.startswith("[yww-world]"):
                paired += int(fields["paired"])
                protected += int(fields["protected"])
                overflow += int(fields["overflow"])
            elif line.startswith("[yww-task]") and fields.get("full") == "1":
                observed.add(fields["pc"])
    stats = (f"Logic/s min {min(logic):.2f} max {max(logic):.2f}  extra draws {extra}\n"
             if logic else "")
    return (f"{log.name}  stable windows {len(samples)}  120 Hz windows "
            f"{sum(s[0] == '120' for s in samples)}  paired {paired}  "
            f"protected {protected}  overflow {overflow}\n{stats}"
            f"Sampled full-step PC candidates  {', '.join(sorted(observed)) or 'none'}\n"
            "Target  Player/s  Draw/s  Swap/s\n" + "\n".join("  ".join(s) for s in samples))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("game", type=Path)
    parser.add_argument("--logic120", action="store_true", help="test full-rate global logic")
    data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    parser.add_argument("--save", type=Path, default=data / "woolly-world-recompiled/save")
    args = parser.parse_args()
    game, save = args.game.resolve(), args.save.resolve()
    yww.verify(game)
    if not save.is_dir():
        parser.error("Provide an existing baseline save directory with --save")
    root = yww.WORK / "comparisons"
    if root.resolve().is_relative_to(save):
        parser.error("The comparison output cannot be inside the save directory")
    root.mkdir(parents=True, exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix="session-", dir=root))
    print(f"Test directory {run}", flush=True)
    for rate in (60, 120):
        shutil.copytree(save, run / str(rate) / "save")
    for rate in (60, 120):
        log = run / f"{rate}.log"
        print(f"Play the same segment at {rate} Hz and close the game normally.", flush=True)
        cmd = [sys.executable, str(yww.ROOT / "yww.py"), "run", str(game),
               "--logic120" if args.logic120 and rate == 120 else f"--native{rate}",
               "--save", str(run / str(rate) / "save")]
        with log.open("w") as stream:
            result = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT,
                                    env=dict(os.environ, YWW_TRACE_TASKS="1",
                                             YWW_TRACE_MOTION="1", YWW_WORLD_TASKS="1"))
        report = summarize(log)
        with (run / "summary.txt").open("a") as stream:
            print(report, file=stream)
        if result.returncode:
            sys.exit(f"Game exited with status {result.returncode}. Check {log}")
    print(f"Read {run / 'summary.txt'} and keep both logs. Do not share save folders.")


if __name__ == "__main__":
    main()
