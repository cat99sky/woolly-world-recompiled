# Woolly World runtime fixes

This series contains the six source changes from [runtime PR #9](https://github.com/cat99sky/twilight-princess-hd-recomp/pull/9), including their C++ tests and Vulkan checks. The starting point is the [JP v32 map timing revision](https://github.com/cat99sky/twilight-princess-hd-recomp/tree/2b1a6adba01279d7b0b6e174242db3a117c978e3). Each row links to a patch in this repository and the corresponding original commit.

| Patch in application order | Runtime commit | What to review |
| --- | --- | --- |
| [01 · Sampled images](01-sampled-images.patch) | [657f057](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/657f057fbd78bbe3e7c596eaccf75103c0238f2a) | Handle unbound textures in Vulkan draws. |
| [02 · Saves and task queues](02-save-and-task-queues.patch) | [bd8d16b](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/bd8d16b9166bc8ad02eb5f0f17bd335222325fb0) | Preserve previous saves on interrupted writes and resume stopped queues without losing work. |
| [03 · Vulkan surfaces and pacing](03-vulkan-surfaces-and-pacing.patch) | [3a50a4a](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/3a50a4a12ebbd8dca102565067abb89cdfe9b20d) | Correct subresource selection and CPU overlays, bound queued swaps and reuse cache helpers. |
| [04 · Partial writes and stream output](04-depth-volume-and-streams.patch) | [7550439](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/7550439c0092dac7a458b5bd7f341626fe4424fb) | Preserve depth, stencil and volume data and forward GPU exports to later vertex reads. |
| [05 · Indexed stream output](05-indexed-streams.patch) | [e08a2e8](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/e08a2e8e3544a864e13ee29dd899c2245846844b) | Separate guest vertex IDs from output positions, including repeated indices and instanced draws. |
| [06 · Geometry and primitives](06-geometry-and-primitives.patch) | [6610565](https://github.com/cat99sky/twilight-princess-hd-recomp/commit/661056590dcab025df91ca8366575f6b21c9dc20) | Handle geometry shader stream output, cuts, restart boundaries and complete primitive counts. |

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

The complete series produces tree `a02013297cd8f0f3a392e6d2cefe6642f88887a2`. See the [build guide](../docs/BUILD.md) for the no-game build and the [renderer regression guide](https://github.com/cat99sky/twilight-princess-hd-recomp/blob/661056590dcab025df91ca8366575f6b21c9dc20/docs/yww-vulkan-regression.md) for coverage. Geometry rasterization remains outside the stream output path. Software Vulkan checks do not establish hardware frame rates or Wii U parity.

The patches retain the runtime's [MPL 2.0 license](../LICENSE) and [credits](https://github.com/cat99sky/twilight-princess-hd-recomp/blob/661056590dcab025df91ca8366575f6b21c9dc20/CREDITS.md), including the work of the ZeldaWWHDRecomp and Cemu contributors.
