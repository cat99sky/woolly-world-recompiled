# Linux build

The target is x86-64 Linux with Vulkan 1.3 and a standard gamepad. Build in a Linux development environment with the following installed:

- Python 3.11 or later and Git
- Clang and Clang++ with C++20 support, CMake 3.20 or later and Ninja
- Vulkan headers and loader, SDL 3 development files, glslang with the CMake targets for SPIR-V and default resource limits, zlib and LZ4 development files

The original SteamOS development builds used a Fedora build environment. The game needs a working Vulkan graphics driver at run time. When memory is limited, set `CMAKE_BUILD_PARALLEL_LEVEL=2` before building. Keep the game and compiler output on a filesystem with space for the generated C and object files.

## What each command does

1. `python3 yww.py verify GAME` checks the executable's SHA-256 and the presence of the content directory. This is an executable revision check. Missing or damaged files inside the content tree can still cause errors.
2. `python3 yww.py fetch` fetches the pinned public runtime into `.build/runtime/`. Subsequent builds use that checkout offline. Local edits or a different revision produce a diagnostic; move the checkout aside if you wish to retain those changes.
3. `python3 yww.py build GAME` performs both checks and recompiles the local executable. It stages the translator without the Zelda-specific hooks. The runtime contains weak stand-ins for Zelda-only linkage. The game executable is `.build/jp-v32/cmake/wwhd`; the filename is inherited from upstream.
4. `python3 yww.py run GAME` verifies the input again, sets the RPX name and Pro Controller mode, and starts the locally built binary. Saves default to `$XDG_DATA_HOME/woolly-world-recompiled/save` or `~/.local/share/woolly-world-recompiled/save`. For a separate save, append `--save /path/to/test/save`.

For Steam Game Mode, add the system Python 3 executable as a non-Steam game and set the launch arguments to the absolute path to `yww.py`, then `run`, then the absolute game directory. Quote paths that contain spaces. For instance:

```text
"/path/to/woolly-world-recompiled/yww.py" run "/path/to/extracted-game"
```

## Development without game data

Run `python3 yww.py smoke` to generate placeholder functions and compile the host renderer and runtime. The output goes to `.build/smoke/`, separate from the game build. A successful link verifies toolchain compatibility. On a machine with a Vulkan display, the resulting binary also accepts `--renderer-smoke` for upstream's hardware checks. Neither check establishes title compatibility.

The source distribution contains only the small build driver, license and documentation. Publishing changes to the shared runtime should preserve its license and attribution. Submit the source change or link the upstream PR, and update the pinned revision once the relevant scene has been checked.
