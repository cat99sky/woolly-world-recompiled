# JP v32 native 120 Hz experiment

This single-player Linux experiment ports the [motion benchmark](https://github.com/cat99sky/twilight-princess-hd-recomp/pull/7) and [playable build](https://github.com/cat99sky/steamos/blob/main/scripts/yww/build-playable120.py) to a fresh source build. Track acceptance in [SteamOS #144](https://github.com/cat99sky/steamos/issues/144). Use the [normal build requirements](docs/BUILD.md) and a GNU-compatible ELF linker with --wrap. The normal build and its build marker stay separate.

## Fixed simulation (the new --native120)

Use `python3 yww.py build GAME --native120` after updating. Run
`python3 yww.py run GAME --native120 --save COPY` for the trial and
`--native60` for the same binary at the original rate. The normal executable
is untouched. The historical player substep option is now `--substep120`.

The JP v32 adapter observes two swaps with one frame root, one logic child and
one draw root before requesting double virtual vsync. Only the child at
`root + 0x2c` is gated. Player detection never switches back to half steps.
The fixed path leaves the original movement increments, collision requests,
world actions and engine clock at unity. The old task-pairing heuristic stays off.
A mismatching tree, player update outside the logic child or second player
disarms the fast clock. The host step counter advances on simulation passes.
GX2 swaps still count render passes.

`fixed_step.h` uses a 16,683,333 ns simulation period. Slow draws consume the
budget for extra passes first. Below 59.94 draws/s simulation can slow down.
Long stalls (six periods or more) discard accumulated time and pose history.
At most one simulation runs in a pass. Pro Controller edges polled on an
identified extra pass are carried into the next poll on the same thread.

The first draw after an update can read a fractional position. On an ideal
119.88 Hz schedule it reads the midpoint, then the next draw reads the endpoint.
Only translated scalar and paired float loads in the draw callback are eligible.
Samples are limited to JP v32 player XYZ and the map camera fields. Changes of
object, discontinuities, missed ticks or a changed live value use original data.
The adapter never writes a pose into the guest object. Already prepared model
matrices, animation palettes and draws on another thread can bypass these reads.
This is an experimental render path. There is no verified interpolation for
enemy skeletons, platforms or boss models. Side effects in sibling tasks and
the exact timing of input polls still require device testing.

Look for `[yww-fixed]` windows with `armed=1`, positive `extra_draws`,
logic and active player rates near 59.94/s and draw/swap rates near 119.88/s.
`projected_loads` counts changed draw reads, `player_loads` counts the player
subset. Zero player hits during movement means the path did not demonstrate
player smoothing. Check adjacent displayed frames even with nonzero hits.
No physical scanout rate can be inferred from swap counts alone.

## Full-rate logic experiment (--logic120 only)

Build with `python3 yww.py build GAME --native120`. For JP v32 single-player tests use
`python3 compare_native120.py GAME --save SAVE --logic120` or run a disposable save
directly with `python3 yww.py run GAME --save COPY --logic120`.

This option halves the engine's elapsed seconds and normalized frame delta at
boot and across scene changes. It preserves the original rate constants used by
player physics. It disables logic-child deferral and world task pairing. Enemy action
callbacks run on both steps. Their original integer counters advance once per
pair, so check for repeated events triggered by equality tests. Scripted scenes
and fades read the shared clock. Confirmation panel progress, title orbit,
map movement and air control have separate adjustments.
The player's action state at controller + 0x1C8 and flutter timer
at +0xDC retain original counter units. The flutter curve at +0xD0 advances by
half a frame per update. Read the integer action age directly in this mode.
The startup sequence and other unconverted animations and timers can still run
early. Keep this mode experimental until more routes have been measured.

Set `YWW_TRACE_TASKS=1 YWW_TRACE_MOTION=1` to record per-window logic, draw and
swap rates, per-tick camera angle and map X/Z, and player positions. Compare
elapsed time and displacement at matching input durations. Scheduler rates alone
cannot establish game speed.

## Replaying the first island

Run `python3 compare_native120.py GAME --save SAVE --replay-1-1` on Linux with an
existing save positioned at the first island. The script copies the save twice,
uses the SDL offscreen driver, disables live input and audio, then replays the
same nominal input windows at 60 and 120 Hz. The trial selects the fixed path by default. Add `--logic120` to reproduce the older double-logic trial. It assumes the same slot and menu layout as
the JP v32 single-player test route. A missing transition or jump fails the run.

The report uses monotonic time from the first sampled map update at or just
after the scheduled confirmation to state 17, state 18 and the first player
callback. Loading can affect the last interval. Input windows are still tied to
display frame numbers. A long fallback or stall can invalidate the route.
Jump durations use the first airborne sample and the next grounded sample
(player byte +0x524). The comparison counts simulation samples for displacement,
allowing gaps in swap numbers. A fixed replay with no active extra draws fails.

## Global rendering option

Build once with `python3 yww.py build GAME --native120`. Run `python3 yww.py run GAME --global120 --save SAVE` for the experimental global clock. The legacy `--substep120` mode still uses 60 Hz outside gameplay and `--native60` stays at 60 throughout. Use separate copies of SAVE for testing.

Global mode targets 119.88 draws and swaps per second from the title onward. The JP v32 frame scheduler at 02BD817C enters from 02BBDF8C. Its logic child at root + 0x2C dispatches through 02BD7C24. Outside detected gameplay the wrapper runs this child every other frame, leaving the other siblings and the draw root at the higher cadence. The intentionally omitted tick preserves the player detection history. Once the same single player is seen on two successive logic ticks, the normal native substeps take over.

The additional draws use the game renderer without image synthesis. UI, map movement and animations driven by 60 Hz updates may keep the same pose on consecutive draws. No claim of 120 independent motion samples across all scenes. The scheduler layout is specific to JP v32. Check input, transitions and cutscenes when testing another route.

In the log, `[yww-native] target` refers to the simulation and `[yww-global]` reports actual draw and swap rates plus counts of logic ticks and extra draws over each interval. With stable frame pacing outside a level expect equal counts. In single-player gameplay expect extra_draws=0 and player/s near 119.88. A 120 Hz or faster display is needed to see the higher output rate.

## One-session comparison

Use an existing save directory. Replace GAME and SAVE with actual paths. Omit --save SAVE to use the launcher's default save if it exists.

```sh
python3 yww.py build GAME --native120
python3 compare_native120.py GAME --save SAVE
```

The helper makes two private copies under .build/comparisons, runs the same executable at 60 and 120 in sequence, and saves 60.log, 120.log and summary.txt. Close each run normally after playing the same route. Copies preserve progress, but enemy random choices and manually timed input can differ. Diagnostic logging can affect frame times. Only the logs and summary are useful for review. Keep the save copies private.

## Experimental world task cadence

The JP v32 player callback is observed at the dispatch site returning to 02BD7C88. The experiment tests whether other objects updated through this site can retain a 60 Hz cadence while the player and draw root run at 120. It keys on thread, callback and object, requires two consecutive observations with a stable zero or self return in r3, then executes one complete update for each pair. The second dispatch reuses the observed r3. The collision helper leaves enemy displacement at full scale during that complete update to avoid applying the half step twice.

The translator recognizes JP v32 member-function adapters by their instruction sites and both indirect tail exits. These adapters forward to the actual callback without changing LR. Resolve the adapter every time and track the destination PC and adjusted actor pointer. Tracking the adapter itself misclassified the forwarding call as a nested scheduler and prevented pairing on hardware.

A host import, nested scheduler, draw root, repeated dispatch in one exchange or changed result disqualifies a task. A missing pair, table overflow or unrecognized call site passes through. YWW_WORLD_TASKS=0 on a direct --substep120 launch disables this experiment while keeping the player substeps. The comparison helper explicitly enables it. YWW_TRACE_TASKS=1 adds bounded samples to both logs.

On SteamOS in World 1-1, the corrected build reached 119.88 player callbacks and draw roots per second with nonzero paired counts. A standing jump with equal hold time landed about 40 ms later than the 60 Hz control. Enemy paths varied between runs. These results cover one segment only.

This is a scheduling heuristic. A stable return does not establish callback semantics or predict future side effects. The available traces do not identify the actual camera, animation or global timer PCs. Updates within paired tasks advance at 60 Hz and can show 60 Hz motion. Nested player animation, other call sites, protected actors and frame counters outside these tasks may still advance too fast. Wall-clock, OS and audio time are unchanged. Do not infer complete coverage from the number of paired calls.

The [yww-world] line counts executed, paired (second half omitted), protected and overflow events. A zero paired count in active 120 Hz gameplay means no world correction was observed. The [yww-task] blocked mask uses 1 for imports, 2 for duplicate calls, 4 for return or frame changes and 8 for nested dispatch or draw. Sampled PCs in summary.txt are candidates, not proof of a particular subsystem. Compare camera scroll against fixed landmarks, idle and flutter cycles, multiple enemy patrols and a timed effect against wall time. Report stalls, skipped events or speed changes along with the scene and logs.

## Run a comparison

Use a 120 Hz or faster display, disable external frame generation and remove any 60 fps compositor cap. GAME is the extracted JP v32 directory. Use two independent copies of the same save for comparisons. These example paths start empty unless populated. With an existing save, copy its directory to each path before the first run. The default save is shared with the normal launcher if --save is omitted.

```sh
python3 yww.py build GAME --native120
python3 yww.py run GAME --native60 --save "$HOME/yww-test/control/save" 2>control.log
python3 yww.py run GAME --native120 --save "$HOME/yww-test/trial/save" 2>trial.log
```

Use WWHD_RES_SCALE=3 on both launches for the 2160-line target once performance at 1× is adequate. The experimental executable starts at the control rate unless the launcher requests 120. No legacy wwhd-120, GPU synthesis or TP hold passes are involved.

## What to measure

- Compare title and map duration, displacement, jump and flutter, the first enemy encounter, a moving platform, a boss attack cycle, pause, death, return to map and audio. Repeat the 60 Hz control to bound random variation.
- Check the new fixed counters above for the 120 trial. Test both steady rendering and restricted frame rates. Compare elapsed real time at matching gameplay events.
- For a separate diagnostic pass set YWW_TRACE_MOTION=1 on both launches. Each [yww-motion] line gives completed swaps, monotonic seconds, phase (0 normal, 1/2 half steps), player X/Y and raw bytes at offsets 0x45f and 0x524 in hex. Compare times relative to motion onset. Logging can affect performance. Enemy random state may differ even with matching saves.
- If speed or collision diverges, keep the scene, settings and relevant log excerpt. Restore the normal build with python3 yww.py run GAME. No game files, generated code, executables or saves should be published.

## Coverage

In the legacy `--substep120` mode the guest timing setter and its swap interval stay intact. The experimental clock doubles virtual vsync in detected gameplay. The generated C transformation scales running, airborne increments, hurt timeout reads, specific collision requests and the Enemy100 action clock. It verifies function sites and opcode markers before writing changes. Each game update can draw its own state. Other enemy actions, flutter, animation, camera, effects, timers and scripted sequences still need auditing. This is an experimental port, with no full-course speed or 4K scanout claim.

Run python3 yww.py fetch followed by python3 -m unittest test_yww test_native120 for the offline suite including translation. The synthetic linker test counts callbacks without a frame limiter and its rates are unrelated to hardware performance.
