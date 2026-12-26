# Woolly World runtime fixes

Patches 01 through 06 contain the six source changes from [runtime PR #9](https://github.com/cat99sky/twilight-princess-hd-recomp/pull/9), including their C++ tests and Vulkan checks. The starting point is the [JP v32 map timing revision](https://github.com/cat99sky/twilight-princess-hd-recomp/tree/2b1a6adba01279d7b0b6e174242db3a117c978e3). Patches 07 through 10 build on that shared revision and live in this repository.

| Patch in application order | Runtime commit | What to review |
| --- | --- | --- |
| [01 · Sampled images](01-sampled-images.patch) | [657f057](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/657f057fbd78bbe3e7c596eaccf75103c0238f2a) | Handle unbound textures in Vulkan draws. |
| [02 · Saves and task queues](02-save-and-task-queues.patch) | [bd8d16b](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/bd8d16b9166bc8ad02eb5f0f17bd335222325fb0) | Preserve previous saves on interrupted writes and resume stopped queues without losing work. |
| [03 · Vulkan surfaces and pacing](03-vulkan-surfaces-and-pacing.patch) | [3a50a4a](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/3a50a4a12ebbd8dca102565067abb89cdfe9b20d) | Correct subresource selection and CPU overlays, bound queued swaps and reuse cache helpers. |
| [04 · Partial writes and stream output](04-depth-volume-and-streams.patch) | [7550439](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/7550439c0092dac7a458b5bd7f341626fe4424fb) | Preserve depth, stencil and volume data and forward GPU exports to later vertex reads. |
| [05 · Indexed stream output](05-indexed-streams.patch) | [e08a2e8](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/e08a2e8e3544a864e13ee29dd899c2245846844b) | Separate guest vertex IDs from output positions, including repeated indices and instanced draws. |
| [06 · Geometry and primitives](06-geometry-and-primitives.patch) | [6610565](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/661056590dcab025df91ca8366575f6b21c9dc20) | Handle geometry shader stream output, cuts, restart boundaries and complete primitive counts. |
| [07 - Geometry rasterization and async exports](07-geometry-raster-and-async.patch) | Standalone | Link ES, GS and PS. Publish variable-length exports on demand in submission order. |
| [08 - Vulkan warmup](08-vulkan-pacing.patch) | Standalone | Replay JP v32 pipeline state, compile in the background and reuse the results on matching draws. |
| [09 - Particle pipeline warmup](09-particle-pipeline-warmup.patch) | Standalone | Read checked blocks from the player's particle archive and precompile ten additional Vulkan pipelines. |
| [10 - Clear color through a depth binding](10-clear-as-depth.patch) | Standalone | Reset the bloom target before thresholding so discarded pixels cannot carry bright trails across frames. |

## Verify or inspect

From the project root, run `python3 yww.py check-patches` to replay the complete series in isolation. To inspect the staged changes in an editable checkout, run the following script from the same project root.

```sh
set -e
review=$(mktemp -d)
echo "$review"
git -C "$review" init -q
git -C "$review" fetch --depth=1 https://github.com/cat99sky/twilight-princess-hd-recomp.git 2b1a6adba01279d7b0b6e174242db3a117c978e3
git -C "$review" checkout --detach FETCH_HEAD
for patch in "$PWD"/runtime-patches/*.patch; do
    git -C "$review" apply --index "$patch"
done
git -C "$review" diff --cached --stat
git -C "$review" write-tree
```

The complete series produces tree `cd72224fcd361f39edb42dae70ae271f499bd3e4`. See the [build guide](../docs/BUILD.md) for the no-game build and the [renderer regression guide](https://github.com/cat99sky/twilight-princess-hd-recomp/blob/661056590dcab025df91ca8366575f6b21c9dc20/docs/yww-vulkan-regression.md) for coverage. Patch 07 extends the vendored Cemu Latte translator and follows [Cemu's Vulkan stage layout](https://github.com/cemu-project/Cemu/blob/c9f3f1b43562e819a393f1cc92ce877484aeb368/src/Cafe/HW/Latte/Renderer/Vulkan/VulkanPipelineCompiler.cpp). Raster draws use descriptor sets 0, 1 and 2 for export, pixel and geometry shaders respectively. When a draw requests both outputs, a separate storage-buffer pass captures stream data. The runtime tracks the guest cursors and fences locally.

Patch 08 follows Cemu's [stable pipeline replay](https://github.com/cemu-project/Cemu/blob/c9f3f1b43562e819a393f1cc92ce877484aeb368/src/Cafe/HW/Latte/Renderer/Vulkan/VulkanPipelineStableCache.cpp) and [background compilation](https://github.com/cemu-project/Cemu/blob/c9f3f1b43562e819a393f1cc92ce877484aeb368/src/Cafe/HW/Latte/Renderer/Vulkan/RendererShaderVk.cpp). It uses the runtime's vendored Cemu Latte translator, SPIR-V cache and normal Vulkan pipeline builder. The scheduler and the JP v32 state table are specific to this port. See [frame pacing](../docs/FRAME_PACING.md) for coverage and limitations.

The synthetic renderer tests cover background pipeline reuse, changed stream strides, indexed triangles, lines, points, cuts, SPI defaults, restart boundaries, simultaneous raster and stream output, cursor saves and resets, partial CPU writes and producer ring wraparound. Software Vulkan checks do not establish hardware frame rates or Wii U parity.

The patches retain the runtime's [MPL 2.0 license](../LICENSE) and [credits](https://github.com/cat99sky/twilight-princess-hd-recomp/blob/661056590dcab025df91ca8366575f6b21c9dc20/CREDITS.md), including the work of the ZeldaWWHDRecomp and Cemu contributors.

## Bloom in World 1-8

The game uses a depth binding to clear an RGBA8 render target before extracting highlights. A depth-only draw left previous color values in pixels discarded by the threshold shader. Blurring and adding those values produced a bright trail across the swinging yarn balls.

Patch 10 follows [Cemu’s clear-as-depth handling](https://github.com/cemu-project/Cemu/blob/c9f3f1b43562e819a393f1cc92ce877484aeb368/src/Cafe/HW/Latte/Renderer/RendererCore.cpp#L12-L80). It records special states 0 and 8 in command order and uses the existing Vulkan color clear for matching full-size, single-layer RGBA8 bindings. The runtime stores byte addresses in DB_DEPTH_BASE. Its HTILE register holds dimensions. Other draws keep their original path. The renderer smoke test replays recorded state changes, checks the clear color on the GPU and rejects unrelated bindings and partial scissors.
