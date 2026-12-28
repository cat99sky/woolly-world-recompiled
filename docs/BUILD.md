# Linux build

The target is x86-64 Linux with Vulkan 1.3 and a standard gamepad. Build in a Linux development environment with the following installed:

- Python 3.11 or later and Git
- Clang and Clang++ with C++20 support, CMake 3.20 or later and Ninja
- Vulkan headers and loader, SDL 3 development files, glslang with the CMake targets for SPIR-V and default resource limits, zlib, LZ4 and zstd development files

On Debian 13 (trixie) x86-64, these are the package names for the build environment:

```sh
sudo apt install build-essential python3 git clang cmake ninja-build pkg-config \
    libvulkan-dev libsdl3-dev glslang-dev glslang-tools zlib1g-dev liblz4-dev libzstd-dev
```

The original SteamOS development builds used a Fedora build environment. The game needs a working Vulkan graphics driver at run time. When memory is limited, set `CMAKE_BUILD_PARALLEL_LEVEL=2` before building. Keep the game and compiler output on a filesystem with space for the generated C and object files.

## What each command does

1. `python3 yww.py verify GAME` checks the executable's SHA-256 and the presence of the content directory. This is an executable revision check. Missing or damaged files inside the content tree can still cause errors.
2. `python3 yww.py fetch` fetches the pinned public runtime into `.build/runtime/`. The driver applies the standalone geometry and Vulkan warmup patches in a temporary Git index, verifies the tree and checks it out as a detached local commit. The commit ID may vary between machines. The source tree and build marker are pinned. Subsequent builds reuse that checkout offline. A clean detached checkout of the previous pin upgrades on the next build or fetch. Local edits and unrelated revisions stop the upgrade.
3. `python3 yww.py build GAME` performs both checks and recompiles the local executable. It stages the translator without the Zelda-specific hooks. The runtime contains weak stand-ins for Zelda-only linkage. The game executable is `.build/jp-v32/cmake/wwhd`; the filename is inherited from upstream.
4. `python3 yww.py run GAME` verifies the input again, sets the RPX name and Pro Controller mode, and starts the locally built binary. Saves default to `$XDG_DATA_HOME/woolly-world-recompiled/save` or `~/.local/share/woolly-world-recompiled/save`. For a separate save, append `--save /path/to/test/save`.

### Experimental 120 Hz TV output

Rebuild once after updating. Set the desktop or Game Mode display to 120 Hz or higher, remove any 60 fps compositor limit and run:

```sh
python3 yww.py build GAME
python3 yww.py run GAME --fps 120
```

Replace GAME with the extracted JP v32 directory. Use `--fps 60` (default) for a same-save comparison. Leave turbo and debug uncapped mode off. Choose the output rate through the launcher. The shared runtime's interpolation menu uses another title's hooks and cannot enable this path.

Patch 11 keeps the game's requested swap interval and native virtual vsync. Two successive TV scans stay on the GPU. A 320×180 fragment pass estimates local motion from symmetric patch comparisons. A second pass warps both endpoints halfway and rejects weak matches in favor of the current image. The renderer queues this midpoint before the new original using FIFO. The extra present never advances guest input, physics, audio, GamePad presentation or frame counters. This adds presentation latency and GPU work. It cannot recover hidden detail or increase the game's input sampling rate.

On a supported display the window title reports guest flips, successful TV presents and generated presents per second. In smooth 60 Hz gameplay expect roughly 60 / 120 / 60 after warmup. The counters measure submissions accepted by the presentation queue. Check actual display cadence with a compositor overlay. On 144 or 165 Hz fixed-refresh displays, cadence can be uneven. Prefer 120 Hz for testing. A missing or low SDL refresh reading, resize, capture, menu input, long stall or missing TV scan can suppress generation.

Compare the same timed run in 1-1 at both settings. Check jump duration, music sync, horizontal scrolling, particles, fixed HUD edges, scene cuts, pause/resume and resizing. Check 1-8 bloom if available. Fast motion or occlusion can produce local judder or artifacts. Report the GPU, display Hz, title counters and scene when comparing.

The launcher checks the build marker recorded at build time before starting the game. Run the build command after updating the driver. Runtime settings and caches live under a sibling directory named `runtime` next to the save directory. This keeps other games’ settings and mod profiles separate.

For Steam Game Mode, add the system Python 3 executable as a non-Steam game and set the launch arguments to the absolute path to `yww.py`, then `run`, then the absolute game directory. Quote paths that contain spaces. For instance:

```text
"/path/to/woolly-world-recompiled/yww.py" run "/path/to/extracted-game"
```

## Development without game data

Run `python3 yww.py smoke` to generate placeholder functions and compile the host renderer and runtime. The output goes to `.build/smoke/`, separate from the game build. A successful link verifies toolchain compatibility. On a machine with a Vulkan display, the resulting binary also accepts `--renderer-smoke` for upstream's hardware checks. Neither check establishes title compatibility.

We built and linked the placeholder executable from a fresh public checkout on Debian 13 with Clang 19.1.7. We also ran the renderer checks using Mesa lavapipe and SDL's offscreen driver. Texture uploads, depth copies, triangle drawing and swapchain presentation passed. To repeat on Debian 13, install `mesa-vulkan-drivers` and run from the repository root:

```sh
python3 yww.py smoke
SDL_VIDEO_DRIVER=offscreen SDL_VIDEODRIVER=offscreen \
    VK_DRIVER_FILES=/usr/share/vulkan/icd.d/lvp_icd.json \
    .build/smoke/cmake/wwhd --renderer-smoke
```

For the full host test suite, run `cmake --build .build/smoke/cmake` followed by `ctest --test-dir .build/smoke/cmake --output-on-failure`. To check synchronous stream output, repeat the renderer command with `WWHD_VK_STREAM_ASYNC=0`. Look for the GS raster coverage and dynamic append checks in the output. These require geometry shaders and vertex pipeline stores.

This exercises the patched renderer using software Vulkan. The title-specific translation, physical controller and in-game behavior require a separate check with a supported local copy of the game.

## Reviewing runtime changes

Run `python3 yww.py check-patches` with Git and network access. The command fetches the base and pinned commits into a temporary bare repository, applies the [source patches](../runtime-patches/README.md) to its index and checks two Git trees. Patches 01 through 06 must reproduce the shared revision. Patches 07 through 10 must then produce the standalone tree pinned in `yww.py`. Patch 11 is pinned by SHA-256 on top of that verified tree. The driver reconstructs the resulting Git tree for subsequent checkout comparisons. It leaves the build checkout and saves alone. Run `python3 test_yww.py` for offline driver tests.

Keep the patches, base and runtime pin in sync when updating the shared runtime. Preserve its license and attribution. The normal build already includes the fixes, so applying the patches to `.build/runtime` a second time would fail.
