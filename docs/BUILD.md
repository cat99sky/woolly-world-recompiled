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

### High-refresh displays

Keep your monitor at its usual refresh rate. Launch with `python3 yww.py run` to cap the runtime's virtual display at 60 Hz and disable inherited uncapped flags. The shared 120/240 fps modes rely on draw-only passes that this game does not implement. Running the binary directly bypasses the launcher guard. Leave interpolation, debug uncapped mode and turbo off in the runtime settings.

The launcher checks the runtime tree recorded at build time before starting the game. Run the build command after updating the driver. Runtime settings and caches live under a sibling directory named `runtime` next to the save directory. This keeps other games’ settings and mod profiles separate.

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

Run `python3 yww.py check-patches` with Git and network access. The command fetches the base and pinned commits into a temporary bare repository, applies the [source patches](../runtime-patches/README.md) to its index and checks two Git trees. Patches 01 through 06 must reproduce the shared revision. Patches 07 through 10 must then produce the standalone tree pinned in `yww.py`. This checks file contents, paths and modes. It leaves the build checkout and saves alone. Run `python3 test_yww.py` for offline driver tests.

Keep the patches, base and runtime pin in sync when updating the shared runtime. Preserve its license and attribution. The normal build already includes the fixes, so applying the patches to `.build/runtime` a second time would fail.
