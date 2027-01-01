# Yoshi's Woolly World Recompiled

An early, community-maintained native Linux build of *Yoshi's Woolly World* for Wii U. The build translates the Japanese v32 PowerPC executable into C on your computer and links it to a Vulkan renderer and Cafe OS runtime. The game runs with a standard controller. Nintendo and Good-Feel are unaffiliated with this project.

**Supported input:** a locally extracted copy of the Japanese v32 release. Its `code/pj023.rpx` must match SHA-256 `b403574f845cb3375444dbd10a3d6c16bf2e916a36079ef803cfe981caaf0005`. Keep the original `content/` directory alongside `code/`. This repository distributes the build driver, runtime source patches and documentation. You supply the game files.

## Build and play

Use Linux x86-64 with Python 3.11+, Git, Clang/Clang++, CMake, Ninja and the Vulkan/SDL development packages listed in the [build guide](docs/BUILD.md). From this checkout:

```sh
python3 yww.py verify "/path/to/extracted-game"
python3 yww.py build "/path/to/extracted-game"
python3 yww.py run "/path/to/extracted-game"
```

After updating the driver, run the build command again before playing. The default save directory stays the same.

World 1-1 completion, a cold save reload into 1-2 and a world 1-4 room transition have been reported on the development runtime. A SteamOS regression run covers the opening and part of 1-1. A full playthrough is still pending. See [compatibility and reporting](docs/COMPATIBILITY.md) for the exact scope. This profile starts with the 60 Hz configuration and 1× internal resolution. Set `WWHD_RES_SCALE=3` for the 2160-line internal rendering target.

For the experimental single-player build, pass `--native120` to both build and run. It now targets 59.94 logic updates and up to 119.88 draw passes per second. The previous player substeps are available with `--substep120` at launch. See [native 120 Hz testing](NATIVE120.md) for the comparison and limitations. Default builds remain at the normal rate.

## Runtime and credits

Review the [ten runtime patches](runtime-patches/README.md) for the save, task queue and Vulkan fixes. Run `python3 yww.py check-patches` to reproduce the pinned source tree without game data. Normal builds fetch the first six fixes from the shared runtime, apply patches 07 through 10 locally and verify the resulting source tree.

The driver fetches [the Yoshi-specific runtime revision](https://github.com/cat99sky/twilight-princess-hd-recomp/tree/661056590dcab025df91ca8366575f6b21c9dc20). It includes the Yoshi title fixes, the PowerPC translator, GPU backend and controller support. The revision stays pinned so that two builds start from the same source. [AsadSi's Twilight Princess HD port](https://github.com/AsadSi/twilight-princess-hd-recomp) and [ZeldaWWHDRecomp](https://github.com/ZeldaWWHDRecomp/ZeldaWWHDRecomp) supplied the shared foundation. See the runtime's [credits](https://github.com/cat99sky/twilight-princess-hd-recomp/blob/661056590dcab025df91ca8366575f6b21c9dc20/CREDITS.md) and its third-party notices for individual contributions.

This project's build driver is distributed under the [Mozilla Public License 2.0](LICENSE). Dependencies retain their respective licenses. Contributions and bug reports should contain your own source or a short description of the problem. Keep dumps, generated game code, compiled game binaries, caches, keys and personal saves on your machine.

**中文简介**：面向 SteamOS/Linux 的 Wii U《毛线耀西》原生重编译构建入口，当前支持日版 v32。请自行准备匹配版本的已提取游戏目录。可先用 `verify` 核对版本，再在本机生成代码并编译。运行配置和已验证关卡见上述两份文档。
