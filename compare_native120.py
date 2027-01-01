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


def replay_inputs(rate):
    """JP v32, existing slot at the first island. Pad windows are inclusive."""
    scale = rate // 60
    presses = [1892, 2017, 2268, 2333, 2504, 2650, *range(3920, 5502, 120)]
    keys = [(3520, 3565, "D+W"), (3566, 3587, "W"), (6250, 6270, "K"),
            (6370, 6489, "D+K"), (6570, 6629, "D")]
    return dict(
        WWHD_NO_HOST_INPUT="1", WWHD_NO_GAMEPAD="1", WWHD_NO_AUDIO="1",
        WWHD_HIDDEN_WINDOWS="1", SDL_VIDEO_DRIVER="offscreen", SDL_AUDIO_DRIVER="dummy",
        WWHD_FULLSCREEN="0", WWHD_EXIT_AT_FRAME=str(6680 * scale),
        WWHD_PRESS=",".join(f"{n*scale}-{(n+9)*scale-1}:8000" for n in presses),
        WWHD_KEYS=",".join(f"{(a-1)*scale+1}-{b*scale}:{k}" for a, b, k in keys))


def replay_summary(log, rate, *, full_logic=False):
    """Use monotonic time for speed measurements, including dropped frames."""
    scale = rate // 60
    confirm = 4160 * scale
    stages, motion = {}, []
    with log.open(errors="replace") as stream:
        for line in stream:
            if line.startswith("[yww-map-state] "):
                _, n, t, state = line.split()
                if int(n) >= confirm:
                    stages[int(n)] = (float(t), int(state))
            elif line.startswith("[yww-motion] "):
                _, n, t, _, x, y, _, grounded = line.split()
                if motion and int(n) <= motion[-1][0]:
                    raise ValueError(f"Repeated or reversed player swap in {log}")
                motion.append((int(n), float(t), float(x), float(y), int(grounded, 16)))
    try:
        # A scheduled press can fall between two simulation ticks.
        start = next(value[0] for n, value in stages.items() if n <= confirm + 3*scale)
        enter = next(t for t, s in stages.values() if s == 17)
        fade = next(t for t, s in stages.values() if s == 18)
        first_player, player = motion[0][:2]
        if not start < enter < fade < player:
            raise ValueError("unexpected event order")
        last_map = stages[max(n for n in stages if n < first_player)][0]
        rows = [f"Seconds after confirm  entry {enter-start:.4f}  fade {fade-start:.4f}  "
                f"last map {last_map-start:.4f}  first player {player-start:.4f}"]
        ticks = rate if full_logic else 60
        for key, name in [(6250, "Short jump"), (6370, "Flutter")]:
            press = (key-1)*scale + 1
            # Compare actual contact changes, even when the landing height differs.
            first = next(i for i in range(1, len(motion))
                         if press - scale <= motion[i][0] <= press + 6*scale
                         and motion[i-1][4] and not motion[i][4]
                         and motion[i][3] > motion[i-1][3])
            _, t, x, _, _ = motion[first]
            end = next(i for i in range(first+1, min(len(motion), first+3*ticks))
                       if motion[i][4])
            height = max(row[3] for row in motion[first:end]) - motion[first-1][3]
            rows.append(f"{name}  airtime {motion[end][1]-t:.4f} s  height {height:.4f}  "
                        f"dx after {ticks} ticks {motion[first+ticks][2]-x:.4f}")
    except (IndexError, KeyError, StopIteration, ValueError) as exc:
        raise ValueError(f"Incomplete 1-1 replay in {log}. Check save position and inputs.") from exc
    return "\n".join(rows)


def summarize(log, *, require_fixed=False):
    samples = []
    fixed = []
    logic = []
    extra = 0
    paired = protected = overflow = 0
    observed = set()
    with log.open(errors="replace") as stream:
        for line in stream:
            if not line.startswith(("[yww-fixed]", "[yww-native]", "[yww-world]", "[yww-task]", "[yww-global]")):
                continue
            fields = dict(re.findall(r"([a-z_/]+)=([0-9a-f.]+)", line))
            if line.startswith("[yww-fixed]"):
                fixed.append(fields)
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
    windows = [w for w in fixed if w["armed"] == "1" and int(w["extra_draws"])]
    if require_fixed and not windows:
        raise ValueError(f"Fixed clock never armed with extra draws in {log}")
    if fixed:
        hits = sum(int(w["projected_loads"]) for w in fixed)
        player_hits = sum(int(w["player_loads"]) for w in fixed)
        resets = sum(int(w["fallbacks"]) for w in fixed)
        rows = [f"{log.name}  active fixed windows {len(windows)}/{len(fixed)}  "
                f"projected loads {hits}  player loads {player_hits}  fallbacks {resets}"]
        if not player_hits:
            rows.append("No changed player draw reads observed. Player interpolation is unconfirmed.")
        rows.append("Armed  Logic/s  Player/s  Draw/s  Swap/s  Extra draws")
        rows.extend("  ".join(w[k] for k in ("armed", "logic/s", "player/s", "draw/s",
                                             "swap/s", "extra_draws")) for w in fixed)
        return "\n".join(rows)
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
    parser.add_argument("--replay-1-1", action="store_true",
                        help="run the first-island input trace offscreen at 60 and 120 Hz")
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
        if args.replay_1_1:
            print(f"Replaying 1-1 at {rate} Hz", flush=True)
        else:
            print(f"Play the same segment at {rate} Hz and close the game normally.", flush=True)
        cmd = [sys.executable, str(yww.ROOT / "yww.py"), "run", str(game),
               "--logic120" if args.logic120 and rate == 120 else f"--native{rate}",
               "--save", str(run / str(rate) / "save")]
        env = dict(os.environ, YWW_TRACE_TASKS="1", YWW_TRACE_MOTION="1", YWW_WORLD_TASKS="1")
        if args.replay_1_1:
            env.update(replay_inputs(rate))
        with log.open("w") as stream:
            result = subprocess.run(cmd, stdout=stream, stderr=subprocess.STDOUT,
                                    env=env)
        report = summarize(log, require_fixed=bool(args.replay_1_1 and rate == 120
                                                   and not args.logic120 and not result.returncode))
        with (run / "summary.txt").open("a") as stream:
            print(report, file=stream)
            if args.replay_1_1 and not result.returncode:
                print(replay_summary(log, rate, full_logic=args.logic120), file=stream)
        if result.returncode:
            sys.exit(f"Game exited with status {result.returncode}. Check {log}")
    print(f"Read {run / 'summary.txt'} and keep both logs. Do not share save folders.")


if __name__ == "__main__":
    main()
