# JP v32 Vulkan frame pacing

Patch 08 targets the first large scene transition and two first-use shader groups in 1-1. It runs only with the `pj023.rpx` profile. Set `WWHD_VK_PREWARM=0` before launch to compare the regular on-demand path. Graphics packs with shader replacements disable warmup.

## How it works

The runtime reuses Cemu's Latte translation and the existing Vulkan pipeline builder. It follows the [stable pipeline cache](https://github.com/cemu-project/Cemu/blob/c9f3f1b43562e819a393f1cc92ce877484aeb368/src/Cafe/HW/Latte/Renderer/Vulkan/VulkanPipelineStableCache.cpp) approach of replaying graphics state. A first launch has no prior cache, so a small title-specific table supplies state for 347 observed pipeline misses.

- `yww_pipeline_hints.inc` describes archive names relative to `content/shader`, byte ranges, CRC32 checksums, decoded vertex attributes, topology, attachments and deltas of shader and fixed-function registers. Entries follow first use on the test route. The program index zero denotes an absent pixel shader. Each hint consumes the changes up to its exclusive end index, including when an earlier hint was skipped.
- The runtime reads the referenced ranges from the local game. CRC32 detects a different layout or changed bytes. No game shader programs, compiled caches, guest memory dumps or driver binaries are distributed.
- Starting at swap 165, the render thread prepares at most one pair of translations per swap because the Cemu pixel-input table is shared. Three workers compile GLSL and create Vulkan pipelines using private state. Only the render thread publishes results. Shutdown joins the workers before saving caches.
- Reuse checks program content, the decoded fetch layout, linkage, sampled units, exports and stream strides, followed by the ordinary Vulkan pipeline key. Speculative shaders enter the persistent SPIR-V cache only on use. Late, missing or unsupported entries draw through the normal synchronous path. This preserves first-frame geometry and effects even on a cache miss.

## Reproducing the check

Use a separate copy of a JP v32 save with 1-1 unlocked. Use a fresh parent directory for each cold run so the launcher isolates its runtime and driver caches. For a warm comparison, copy the same initial shader and Mesa caches into another test directory. Leave the live save and caches untouched.

Run with `WWHD_RES_SCALE=3`, `WWHD_LOG_SLOW_SWAP=0.001`, `WWHD_PROFILE=1` and the 60 Hz profile. Record stderr. Enter the first stage on the same schedule and move right through the opening section. For an automated replay, the reference run used these inputs with host input disabled.

```bash
export SDL_VIDEO_DRIVER=offscreen SDL_AUDIO_DRIVER=dummy WWHD_NO_HOST_INPUT=1 WWHD_NO_GAMEPAD=1 WWHD_NO_AUDIO=1
export WWHD_PRESS="1892-1900:8000,2017-2025:8000,2268-2276:8000,2333-2341:8000,2504-2512:8000,2650-2658:8000"
for ((n=3920; n<=5501; n+=120)); do WWHD_PRESS+=",$n-$((n+8)):8000"; done
export WWHD_KEYS="3520-3565:D+W,3566-3587:W,6250-6410:D"
for ((n=6411; n<=9120; n+=84)); do WWHD_KEYS+=",$n-$((n+60)):D+K,$((n+61))-$((n+83)):D"; done
export WWHD_DUMP_FRAMES=1680,6250,9100 WWHD_EXIT_AT_FRAME=9120
export WWHD_RES_SCALE=3 WWHD_LOG_SLOW_SWAP=0.001 WWHD_PROFILE=1
python3 yww.py run GAME --save TEST_SAVE >run.log 2>&1
python3 check_pacing.py run.log
```

Confirm the scene in each capture before comparing numbers. Save progress, game language and startup timing can change the route. The checker reports the peak across swaps 490-540 because the transition can shift by several frames. It also checks the two original samples and lists outliers across 6601-9000. The capture swaps fall outside both windows. To audit reuse separately, enable `WWHD_VK_CPU_ONLY_STATS=1 WWHD_VK_SHADER_KEY_VERIFY=1` and check for zero violations. Verification repeats translations and adds overhead.

## Hardware results

SteamOS 3.9.10, Radeon RX 7900 XT, RADV 26.1.99, JP v32, 3x internal resolution (3840x2160), offscreen Vulkan with synthetic input. The numbers are guest swap intervals in milliseconds, rounded to 0.1 ms. They do not measure display presentation or Steam Deck APU performance.

| Build and initial cache | Opening peak | Swap 6617 | Swap 6957 | 1-1 p99 | 1-1 maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| Patch 07, empty, opening replay | 6373.7 | - | - | - | - |
| Patch 07, existing cache | 157.6 | 35.6 | 89.0 | 16.7 | 89.0 |
| Patch 08, empty | 152.6 | 16.7 | 16.7 | 16.7 | 337.9 |
| Patch 08, existing cache | 163.4 | 16.7 | 16.7 | 16.8 | 294.3 |

The comparison builds preserved the machine's local controller changes. An instrumented cold baseline attributed about 4.31 s to 150 pipeline creations and 2.13 s to 187 SPIR-V compilations at the opening transition. The same capture showed six new pipelines at each of the two 1-1 events. The patched cold run reached 347 published pipelines by swap 623. The opening group appeared earlier in the queue.

The two targeted stalls did not recur. Other long swaps remain. The cold comparison recorded 337.9 ms at 6707 and 27.1 ms at 6816. The existing-cache comparison recorded 294.3 ms at 7112. A second GPU workload was active. During the cold comparison the kernel logged a GPU ring timeout attributed to another process at the time of a separate 5 s pause around swap 3560. That pause is outside the table's measurement windows. The cause of the other outliers is unresolved. The table describes the sampled route only.

## Standalone build

The unmodified standalone tree passed 33 CTest cases and the renderer smoke test, including the background pipeline hit and the changed-stride miss. A separate 9,120-frame cold run with shader verification checked 3,762 states with zero mismatches. The synchronous pipeline counter was unchanged from 6600 to 6720 (29) and from 6840 to 6960 (31). The two original compilation bursts were absent.

The timing run used the same standalone binary with verification off. All 347 hints were published by 570. Swaps 6617 and 6957 measured 16.6 and 16.7 ms. Across the 2,400 samples, p95 and p99 were both 16.7 ms. There were four swaps over 24 ms, at 6618 (29.0 ms), 6631 (40.4 ms), 6639 (54.5 ms) and 6816 (25.0 ms). GPU load varied between runs. These results do not establish a locked 60 Hz throughout the stage.

With empty caches and the same standalone binary, the opening peak was 6053.6 ms at swap 512 with warmup disabled and 135.6 ms at swap 514 with warmup enabled. This is a 97.8% reduction in the longest swap in the transition window. Loading and other work can still exceed a frame budget.
