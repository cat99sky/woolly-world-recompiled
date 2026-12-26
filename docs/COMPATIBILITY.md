# Compatibility

The following observations come from Japanese v32 development builds on SteamOS x86-64 with Radeon RX 7900 XT. They describe the scenes that were actually checked; independent reproduction using the public build driver is welcome.

| Area | Observed behavior |
| --- | --- |
| World 1-1 | Completed on a development build at 1×, including platform knitting and the goal. A new process read the resulting save and entered 1-2. |
| Archive loading and saves | Concurrent archive header reads and positioned save writes were fixed. The character and distant scenery also needed GPU corrections. [Runtime changes](https://github.com/cat99sky/twilight-princess-hd-recomp/pull/3) |
| Frame pacing | A timed 1-1 route showed recurrent amiibo-worker stalls and first-use shader compilation stalls. The runtime includes polling and shader-cache changes. Patches 08 and 09 add [Vulkan warmup and SteamOS measurements](FRAME_PACING.md). [Measurements and test method](https://github.com/cat99sky/twilight-princess-hd-recomp/blob/bd8d16b9166bc8ad02eb5f0f17bd335222325fb0/docs/yww-steamos-frame-pacing.md) |
| World map | The Japanese build uses its own 60 Hz map timing path. [Timing change](https://github.com/cat99sky/twilight-princess-hd-recomp/pull/8) |
| World 1-4 | A room transition was checked after the unbound Vulkan sampled-image fix. This check covered the first blue door. [Renderer fix](https://github.com/cat99sky/twilight-princess-hd-recomp/pull/9) |
| World 1-8 | [Patch 10](../runtime-patches/10-clear-as-depth.patch) clears the bloom scratch image before thresholding. The opening and first two swings were checked offscreen on RX 7900 XT at 3× and 60 Hz in both the standalone build and a local co-op build. The fixture redirected the 1-1 entry to the original 1-8 map, background and lighting in an isolated copy of the stage list. |

The local build profile targets the 60 Hz baseline. Other regions, whole-game completion, co-op and performance on Steam Deck's integrated GPU have yet to be verified with this profile. The separate 120 Hz development experiment depends on additional motion-timing changes and is outside this build. A 3× internal rendering setting alone does not establish the display's final output resolution or frame rate.

## Vulkan regression coverage

The [pinned renderer](https://github.com/cat99sky/twilight-princess-hd-recomp/blob/661056590dcab025df91ca8366575f6b21c9dc20/docs/yww-vulkan-regression.md) covers depth and stencil planes, volume slices, packed texels, direct stream-output vertex reads and ordered indexed vertex exports in addition to subresource sampling, cache checks and bounded swap pacing. Indexed draws preserve repeated IDs and can gather from a preceding GPU export. The Vulkan renderer supports GX2 geometry stream output and counts complete primitives across restart and cut boundaries. Fixed point outputs and single lines or triangles can use asynchronous forwarding. [Patch 07](../runtime-patches/07-geometry-raster-and-async.patch) allows variable-length appends to queue on the render thread. Cursor reads, conflicting accesses, queue pressure and batch completion can still require a fence wait. Dynamic records are compacted on the CPU at publication.

The Vulkan renderer also rasterizes geometry shader points, line strips and triangle strips from supported Latte copy programs with a position export and a pixel shader. It requires device geometry shader support and uses the geometry point-size feature for points. Combined raster and stream draws run two passes. The synthetic checks exercise both paths with pixel and guest-memory readback. The assembly order still needs a Wii U hardware comparison. Set WWHD_VK_STREAM_ASYNC=0 to compare with synchronous writeback. Rebuild the runtime after upgrading. The current regression pass used synthetic inputs on Linux software Vulkan. The earlier stage reports above still refer to the development builds.

## Reporting a result

Include the build-driver revision, runtime commit, RPX digest, OS, GPU and driver; specify the world, stage, display mode, render scale and steps to reproduce. For a save regression, describe whether you exited the process and relaunched before loading. For timing, report the scene, sampling interval, frame-time distribution and whether the measurement is a game swap counter or actual presentation. A short, redacted diagnostic excerpt is enough. Keep game files, generated C, saves and GPU captures local.


## Host regression checks

The current runtime stages save writes next to the destination and publishes each file on a successful close. Rollback cancels pending writes. It does not undo an already closed file. A forced exit can leave a hidden temporary file, which directory enumeration ignores. Built-in game saves remain separate from emulator-style snapshots. The latter have no frame hook in this profile, so host shortcuts and settings are disabled.

Linux tests cover interrupted writes, queue restart, virtual input and offscreen Vulkan rendering. The patch 08 and 09 regressions used a physical AMD GPU with offscreen rendering. Stage completion and save reload observations predate this run. Full-game coverage is still pending.
