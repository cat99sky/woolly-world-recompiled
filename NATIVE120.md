# JP v32 native 120 Hz experiment

This single-player Linux experiment ports the [motion benchmark](https://github.com/cat99sky/twilight-princess-hd-recomp/pull/7) and [playable build](https://github.com/cat99sky/steamos/blob/main/scripts/yww/build-playable120.py) to a fresh source build. Track acceptance in [SteamOS #144](https://github.com/cat99sky/steamos/issues/144). Use the [normal build requirements](docs/BUILD.md) and a GNU-compatible ELF linker with --wrap. The normal build and its build marker stay separate.

## Run a comparison

Use a 120 Hz or faster display, disable external frame generation and remove any 60 fps compositor cap. GAME is the extracted JP v32 directory. Use two independent copies of the same save for comparisons. These example paths start empty unless populated. With an existing save, copy its directory to each path before the first run. The default save is shared with the normal launcher if --save is omitted.

```sh
python3 yww.py build GAME --native120
python3 yww.py run GAME --native60 --save "$HOME/yww-test/control/save" 2>control.log
python3 yww.py run GAME --native120 --save "$HOME/yww-test/trial/save" 2>trial.log
```

Use WWHD_RES_SCALE=3 on both launches for the 2160-line target once performance at 1× is adequate. The experimental executable starts at the control rate unless the launcher requests 120. No legacy wwhd-120, GPU synthesis or TP hold passes are involved.

## What to measure

- Compare title and World 1 map duration. The clock should stay at 60 there. Enter 1-1 and check the [yww-native] lines for next=120. Two consecutive swaps must each observe one valid player callback for the same actor and one draw root. A missing or extra callback, changed player or map entry resets the clock. This heuristic can miss a gameplay segment or run during a cutscene that still updates the player.
- In stable movement, expect player/s, draw/s and swap/s near 60 for the control and 120 for the trial. The labels count guest callbacks and exchanges. Check visible display pacing separately. A low frame rate can slow simulation. Compare the same real-time input sequence, travel after one second, standing jump apex and landing time, the first enemy hit and recovery, camera scroll, pause, death, return to map and audio.
- For a separate diagnostic pass set YWW_TRACE_MOTION=1 on both launches. Each [yww-motion] line gives completed swaps, monotonic seconds, phase (0 normal, 1/2 half steps), player X/Y and raw bytes at offsets 0x45f and 0x524 in hex. Compare times relative to motion onset. Logging can affect performance. Enemy random state may differ even with matching saves.
- If speed or collision diverges, keep the scene, settings and relevant log excerpt. Restore the normal build with python3 yww.py run GAME. No game files, generated code, executables or saves should be published.

## Coverage

The guest timing setter and its swap interval stay intact. The experimental clock doubles virtual vsync in detected gameplay. The generated C transformation scales running, airborne increments, hurt timeout reads, specific collision requests and the Enemy100 action clock. It verifies function sites and opcode markers before writing changes. Each game update can draw its own state. Other enemy actions, flutter, animation, camera, effects, timers and scripted sequences still need auditing. This is an experimental port, with no full-course speed or 4K scanout claim.

Run python3 yww.py fetch followed by python3 -m unittest test_yww test_native120 for the offline suite including translation. The synthetic linker test counts callbacks without a frame limiter and its rates are unrelated to hardware performance.
