#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Build the JP v32 Wii U release with the pinned Linux/Vulkan runtime."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
WORK = ROOT / ".build"
RUNTIME = WORK / "runtime"
REMOTE = "https://github.com/cat99sky/twilight-princess-hd-recomp.git"
PATCH_DIR = ROOT / "runtime-patches"
PATCH_BASE = "2b1a6adba01279d7b0b6e174242db3a117c978e3"
REVISION = "661056590dcab025df91ca8366575f6b21c9dc20"
LOCAL_PATCHES = (
    "07-geometry-raster-and-async.patch",
    "08-vulkan-pacing.patch",
    "09-particle-pipeline-warmup.patch",
    "10-clear-as-depth.patch",
)
RUNTIME_TREE = "cd72224fcd361f39edb42dae70ae271f499bd3e4"
PREVIOUS_TREES = (
    "ec515c898f9a1218911a5872f84eb37693ad0cbd",
    "39e46328858ff1c94f04b23958bcaae2b027b150",
    "7760c12a5093ebb3fd0864786b1502639d97ba80",
)
PREVIOUS_REVISION = "e08a2e8e3544a864e13ee29dd899c2245846844b"
LEGACY_REVISIONS = (
    "7550439c0092dac7a458b5bd7f341626fe4424fb",
    "3a50a4a12ebbd8dca102565067abb89cdfe9b20d",
    "bd8d16b9166bc8ad02eb5f0f17bd335222325fb0",
    "657f057fbd78bbe3e7c596eaccf75103c0238f2a",
)
RPX_SHA256 = "b403574f845cb3375444dbd10a3d6c16bf2e916a36079ef803cfe981caaf0005"


def verify(game):
    rpx = game / "code" / "pj023.rpx"
    if not rpx.is_file() or not (game / "content").is_dir():
        raise ValueError("Expected an extracted game directory with code/pj023.rpx and content/.")
    with rpx.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != RPX_SHA256:
        raise ValueError(f"Unsupported executable ({digest}). See README for the JP v32 digest.")
    print("Matched JP v32 executable.", flush=True)
    return rpx


def check_tree(git, expected, env=None):
    actual = subprocess.check_output(git + ["write-tree"], text=True, env=env).strip()
    if actual != expected:
        raise ValueError(f"Runtime tree mismatch. Replayed {actual}, expected {expected}.")


def apply_local_patches(git):
    """Verify the standalone changes before touching the managed checkout."""
    with tempfile.TemporaryDirectory(prefix="yww-index-") as folder:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(folder) / "index"))
        subprocess.run(git + ["read-tree", REVISION], env=env, check=True)
        for name in LOCAL_PATCHES:
            subprocess.run(git + ["apply", "--cached", str(PATCH_DIR / name)], env=env, check=True)
        check_tree(git, RUNTIME_TREE, env)
    # A detached local commit leaves a clean worktree and requires no Git identity.
    commit = subprocess.check_output(
        git + ["-c", "user.name=YWW build", "-c", "user.email=build@example.invalid",
               "commit-tree", RUNTIME_TREE, "-p", REVISION, "-m", "Apply YWW runtime patches"],
        text=True).strip()
    subprocess.run(git + ["checkout", "--detach", commit], check=True)


def fetch_runtime():
    WORK.mkdir(exist_ok=True)
    if not RUNTIME.exists():
        subprocess.run(["git", "init", "-q", str(RUNTIME)], check=True)
    if not (RUNTIME / ".git").is_dir():
        raise ValueError("The runtime directory must be a Git checkout.")
    git = ["git", "-C", str(RUNTIME)]
    head = subprocess.run(git + ["rev-parse", "--verify", "HEAD"], capture_output=True, text=True)
    if subprocess.check_output(git + ["status", "--porcelain"]).strip():
        raise ValueError("Use a clean runtime checkout. Keep local changes in a separate directory.")
    current = head.stdout.strip()
    if not head.returncode:
        detached = subprocess.run(git + ["symbolic-ref", "-q", "HEAD"], capture_output=True)
        if detached.returncode != 1:
            raise ValueError("Unexpected runtime branch. Move .build/runtime aside and retry.")
        if LOCAL_PATCHES and current != REVISION:
            meta = subprocess.check_output(git + ["show", "-s", "--format=%T %P", "HEAD"], text=True)
            if meta.split() == [RUNTIME_TREE, REVISION]:
                print(f"Runtime tree {RUNTIME_TREE}", flush=True)
                return
            if any(meta.split() == [tree, REVISION] for tree in PREVIOUS_TREES):
                apply_local_patches(git)
                print(f"Runtime tree {RUNTIME_TREE}", flush=True)
                return
        if current not in (REVISION, PREVIOUS_REVISION, *LEGACY_REVISIONS):
            raise ValueError("Unexpected runtime revision. Move .build/runtime aside and retry.")
    if current != REVISION:
        subprocess.run(git + ["fetch", "--depth=1", REMOTE, REVISION], check=True)
        subprocess.run(git + ["checkout", "--detach", REVISION], check=True)
    if LOCAL_PATCHES:
        apply_local_patches(git)
    print(f"Runtime tree {RUNTIME_TREE}", flush=True)


def check_patches():
    """Replay the published changes in a disposable index, separate from player builds."""
    series = sorted(PATCH_DIR.glob("*.patch"))
    if not series:
        raise ValueError("No runtime patches found.")
    with tempfile.TemporaryDirectory(prefix="yww-patches-") as repo:
        subprocess.run(["git", "init", "--bare", "-q", repo], check=True)
        git = ["git", "-C", repo]
        subprocess.run(git + ["fetch", "--no-tags", "--depth=1", REMOTE, PATCH_BASE, REVISION],
                       check=True)
        subprocess.run(git + ["read-tree", PATCH_BASE], check=True)
        split = len(series) - len(LOCAL_PATCHES)
        if split < 0 or tuple(p.name for p in series[split:]) != LOCAL_PATCHES:
            raise ValueError("Missing or unexpected standalone runtime patches.")
        for patch in series[:split]:
            print(f"Checking {patch.name}", flush=True)
            subprocess.run(git + ["apply", "--cached", str(patch)], check=True)
        expected = subprocess.check_output(git + ["rev-parse", REVISION + "^{tree}"], text=True).strip()
        check_tree(git, expected)
        for patch in series[split:]:
            print(f"Checking {patch.name}", flush=True)
            subprocess.run(git + ["apply", "--cached", str(patch)], check=True)
        if LOCAL_PATCHES:
            check_tree(git, RUNTIME_TREE)
        print(f"{len(series)} patches verified. Runtime tree {RUNTIME_TREE if LOCAL_PATCHES else expected}.",
              flush=True)


def build_stamp(native):
    if not native:
        return RUNTIME_TREE
    digest = hashlib.sha256()
    for name in ("native120.py", "native120.c", "fixed120.inc", "fixed_step.h", "draw_view.h"):
        digest.update((ROOT / name).read_bytes())
    return RUNTIME_TREE + "-native-" + digest.hexdigest()


def build(game, native=False):
    rpx = verify(game) if game is not None else None
    fetch_runtime()
    mode = "jp-v32" if rpx else "smoke"
    if native:
        import native120
        mode = "jp-v32-native120"
    build_dir = WORK / mode
    generated = build_dir / "generated"
    generated.mkdir(parents=True, exist_ok=True)
    if rpx:
        # The shared runtime's default hook list belongs to another game.
        # Stage its translator with the module layout intact and an empty hook set.
        tools = build_dir / "tools"
        translator = tools / "recomp"
        translator.mkdir(parents=True, exist_ok=True)
        for module in ("analyze.py", "ppc2c.py", "recomp.py"):
            shutil.copyfile(RUNTIME / "tools" / "recomp" / module, translator / module)
        shutil.copyfile(RUNTIME / "tools" / "rpx.py", tools / "rpx.py")
        if list(translator.glob("hooks*.txt")):
            raise ValueError("Unexpected hook list in the title translator directory.")
        subprocess.run([sys.executable, str(translator / "recomp.py"), str(rpx), str(generated)], check=True)
        if native:
            native120.install(generated)
    else:
        subprocess.run([sys.executable, str(RUNTIME / "tools/recomp/stubgen.py"), str(generated)], check=True)
    binary_dir = build_dir / "cmake"
    stamp = binary_dir / "runtime-revision"
    stamp.unlink(missing_ok=True)
    subprocess.run(["cmake", "-S", str(RUNTIME), "-B", str(binary_dir), "-G", "Ninja",
                    "-DCMAKE_C_COMPILER=clang", "-DCMAKE_CXX_COMPILER=clang++",
                    "-DCMAKE_BUILD_TYPE=Release", "-DWWHD_RENDERER=VULKAN",
                    *([f"-DCMAKE_EXE_LINKER_FLAGS={native120.LINK_FLAGS}"] if native else []),
                    f"-DGEN_DIR={generated}"], check=True)
    subprocess.run(["cmake", "--build", str(binary_dir), "--target", "wwhd"], check=True)
    stamp.write_text(build_stamp(native) + "\n", encoding="ascii")
    print(binary_dir / "wwhd")


def run(game, save, native=False, control=False, global120=False, logic120=False, substep120=False):
    verify(game)
    mode = "jp-v32-native120" if native else "jp-v32"
    binary = WORK / mode / "cmake/wwhd"
    command = "python3 yww.py build GAME" + (" --native120" if native else "")
    if not binary.is_file():
        raise ValueError(f"Build this title first with: {command}")
    stamp = binary.parent / "runtime-revision"
    if not stamp.is_file() or stamp.read_text(encoding="ascii").strip() != build_stamp(native):
        raise ValueError(f"Runtime changed. Rebuild before playing: {command}")
    save.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, WWHD_RPX="pj023.rpx", WWHD_INTERP="0", WWHD_INTERP_FPS="60",
               WWHD_GAME_UI_ONLY="1", WWHD_PRO_CONTROLLER="1", WWHD_VIEW_BUTTON="0")
    if native:
        env.update(WWHD_UNCAPPED="0", WWHD_VK_UNCAPPED="0",
                   YWW_FIXED_120="0" if (control or global120 or logic120 or substep120) else "1",
                   YWW_NATIVE_RATE="60" if control else "120",
                   YWW_GLOBAL_120="1" if (global120 or logic120) and not control else "0",
                   YWW_LOGIC_120="1" if logic120 and not control else "0")
    env.setdefault("WWHD_RES_SCALE", "1")
    state = save.parent / "runtime"
    state.mkdir(parents=True, exist_ok=True)
    # The shared host appends its own "tphd" directory to XDG_CONFIG_HOME.
    # Scope settings, mod profiles and shader data to this game.
    env["XDG_CONFIG_HOME"] = str(state / "config")
    env["XDG_CACHE_HOME"] = str(state / "cache")
    os.chdir(state)
    os.execve(binary, [str(binary), "--game", str(game), "--save", str(save)], env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("fetch", help="fetch and check the pinned public runtime")
    sub.add_parser("check-patches", help="replay the runtime patches and compare the entire pinned tree")
    sub.add_parser("smoke", help="compile a placeholder runtime without game data")
    for name in ("verify", "build", "run"):
        cmd = sub.add_parser(name)
        cmd.add_argument("game", type=Path, help="root of your extracted JP v32 game")
        if name in ("build", "run"):
            rates = cmd.add_mutually_exclusive_group()
            rates.add_argument("--native120", action="store_true",
                             help="JP v32 single player, fixed simulation and up to 119.88 Hz drawing")
        if name == "run":
            rates.add_argument("--substep120", action="store_true",
                               help="legacy player substeps and world task pairing")
            rates.add_argument("--global120", action="store_true",
                               help="experimental 120 Hz rendering across menus, map and gameplay")
            rates.add_argument("--logic120", action="store_true",
                               help="experimental full-rate guest logic, timing under development")
            rates.add_argument("--native60", action="store_true",
                               help="run the experimental binary at the control rate")
            data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
            cmd.add_argument("--save", type=Path, default=data / "woolly-world-recompiled/save")
    args = parser.parse_args()
    if args.action == "fetch":
        fetch_runtime()
    elif args.action == "check-patches":
        check_patches()
    elif args.action == "smoke":
        build(None)
    elif args.action == "build":
        build(args.game.resolve(), args.native120)
    elif args.action == "verify":
        verify(args.game.resolve())
    else:
        run(args.game.resolve(), args.save.resolve(),
            args.native120 or args.native60 or args.global120 or args.logic120 or args.substep120,
            args.native60, args.global120, args.logic120, args.substep120)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
