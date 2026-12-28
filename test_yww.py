"""Driver tests using only temporary data and a local Git remote."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import check_pacing
import yww


class PacingTests(unittest.TestCase):
    def test_effect_counters_require_both_boundaries_and_no_new_compiles(self):
        def sample(frame, shaders, pipelines):
            return (f"[vulkan perf] frame {frame} 59.95 fps\n"
                    f"[gx2] slow swap {frame + 1}: 16.7 ms\n"
                    f"[vulkan shader disk] hits 0; SPIR-V compiles {shaders} 10.0 ms\n"
                    f"[vulkan pipelines] creates {pipelines} total 20.0 ms\n")

        start = sample(6600, 30, 25)
        with redirect_stdout(StringIO()):
            check_pacing.check_effects(start + sample(7080, 30, 25))
        with self.assertRaisesRegex(ValueError, "Missing counter"):
            check_pacing.check_effects(start)
        with self.assertRaisesRegex(ValueError, "shaders changed"):
            check_pacing.check_effects(start + sample(7080, 32, 25))
        with self.assertRaisesRegex(ValueError, "pipelines changed"):
            check_pacing.check_effects(start + sample(7080, 30, 27))

    def test_include_outliers_and_reject_incomplete_logs(self):
        numbers = [*range(490, 541), *range(6601, 9001)]
        times = {518: 6373.7, 6617: 35.6, 6618: 39.1, 6957: 89.0, 7500: 42.0}
        trace = "".join(f"[gx2] slow swap {n}: {times.get(n, 16.7)} ms\n" for n in numbers)
        with redirect_stdout(StringIO()) as output:
            check_pacing.report(trace)
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                check_pacing.report(trace + trace)
            with self.assertRaisesRegex(ValueError, "Missing swap 9000"):
                check_pacing.report(trace.rsplit("\n", 2)[0])
            with self.assertRaisesRegex(ValueError, "diagnostics"):
                check_pacing.report(trace + "[vulkan shader key] VIOLATION")
        result = output.getvalue()
        self.assertIn("6373.7 ms at swap 518", result)
        self.assertIn("Swap 6617 took 35.6 ms", result)
        self.assertIn("Swap 6957 took 89.0 ms", result)
        self.assertIn("Swap 6618 took 39.1 ms", result)
        for n in (6631, 6639, 6816):
            self.assertIn(f"Swap {n} took 16.7 ms", result)
        self.assertIn("Peak within five swaps 39.1 ms at 6618", result)
        self.assertIn("4 swaps above 24 ms", result)


class DriverTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.work = self.root / ".build"
        self.runtime = self.work / "runtime"
        self.enterContext(patch.multiple(yww, WORK=self.work, RUNTIME=self.runtime, LOCAL_PATCHES=()))

    def test_upgrade_only_clean_managed_checkout(self):
        remote = self.root / "remote"
        remote.mkdir()

        def git(*args):
            return subprocess.check_output(["git", "-C", str(remote), *args], text=True).strip()

        git("init", "-q")
        versions = []
        for content in ("before", "after"):
            (remote / "file").write_text(content)
            git("add", "file")
            git("-c", "user.name=test", "-c", "user.email=test@example.invalid",
                "commit", "-qm", content)
            versions.append(git("rev-parse", "HEAD"))
        with patch.multiple(yww, REMOTE=remote.as_uri(), REVISION=versions[0]):
            yww.fetch_runtime()
        tracked = self.runtime / "file"
        with patch.multiple(yww, REMOTE=remote.as_uri(), PREVIOUS_REVISION=versions[0],
                            REVISION=versions[1]):
            tracked.write_text("user change")
            with self.assertRaisesRegex(ValueError, "clean"):
                yww.fetch_runtime()
            self.assertEqual(tracked.read_text(), "user change")
            tracked.write_text("before")
            yww.fetch_runtime()
            self.assertEqual(tracked.read_text(), "after")
            with patch.object(yww, "REMOTE", "offline"):
                yww.fetch_runtime()

        # A user may skip a release. Only managed detached checkouts move.
        with patch.multiple(yww, REMOTE=remote.as_uri(), LEGACY_REVISIONS=("unused", versions[0]),
                            REVISION=versions[1]):
            checkout = ["git", "-C", str(self.runtime), "checkout", "-q"]
            subprocess.run(checkout + ["-b", "local", versions[0]], check=True)
            with self.assertRaisesRegex(ValueError, "Unexpected runtime"):
                yww.fetch_runtime()
            self.assertEqual(tracked.read_text(), "before")
            subprocess.run(checkout + ["--detach", versions[0]], check=True)
            yww.fetch_runtime()
            self.assertEqual(tracked.read_text(), "after")

    def test_patch_replay_checks_content_and_leaves_build_alone(self):
        remote = self.root / "remote"
        patches = self.root / "patches"
        patches.mkdir()
        self.runtime.mkdir(parents=True)
        local = self.runtime / "file"
        local.write_text("local edit")
        subprocess.run(["git", "init", "-q", str(remote)], check=True)

        def git(*args):
            return subprocess.check_output(["git", "-C", str(remote), "-c", "user.name=test",
                                            "-c", "user.email=test@example.invalid", *args])

        versions = []
        for i, value in enumerate(("base", "first", "second")):
            (remote / "file").write_bytes(value.encode() + b"\n")
            git("add", "file")
            git("commit", "-qm", value)
            versions.append(git("rev-parse", "HEAD").decode().strip())
            if i:
                (patches / f"{i}.patch").write_bytes(git("diff", "HEAD^", "HEAD"))

        with patch.multiple(yww, REMOTE=remote.as_uri(), PATCH_DIR=patches,
                            PATCH_BASE=versions[0], REVISION=versions[-1]):
            yww.check_patches()
            # A truncated series still applies cleanly but produces a different tree.
            (patches / "2.patch").unlink()
            with self.assertRaisesRegex(ValueError, "tree mismatch"):
                yww.check_patches()
            (patches / "1.patch").unlink()
            with self.assertRaisesRegex(ValueError, "No runtime patches"):
                yww.check_patches()
        self.assertEqual(local.read_text(), "local edit")

    def test_standalone_patch_upgrade_and_offline_reuse(self):
        repo = self.root / "remote"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)

        def git(*args):
            return subprocess.check_output(["git", "-C", str(repo), "-c", "user.name=test",
                                            "-c", "user.email=test@example.invalid", *args])

        versions = []
        for i, content in enumerate(("base", "shared", "standalone")):
            (repo / "file").write_text(content + "\n")
            git("add", "file")
            git("commit", "-qm", content)
            versions.append(git("rev-parse", "HEAD").decode().strip())
            if i:
                (self.root / f"{i}.patch").write_bytes(git("diff", "HEAD^", "HEAD"))
        tree = git("rev-parse", "HEAD^{tree}").decode().strip()
        with patch.multiple(yww, REMOTE=repo.as_uri(), PATCH_DIR=self.root, PATCH_BASE=versions[0],
                            REVISION=versions[1], RUNTIME_TREE=tree):
            yww.fetch_runtime()
            tracked = self.runtime / "file"
            self.assertEqual(tracked.read_text(), "shared\n")
            with patch.object(yww, "LOCAL_PATCHES", ("2.patch",)):
                with patch.object(yww, "RUNTIME_TREE", "0" * 40):
                    for action in (yww.check_patches, yww.fetch_runtime):
                        with self.assertRaisesRegex(ValueError, "tree mismatch"):
                            action()
                self.assertEqual(tracked.read_text(), "shared\n")
                yww.check_patches()
                with patch.object(yww, "REMOTE", "offline"):
                    yww.fetch_runtime()
                    self.assertEqual(tracked.read_text(), "standalone\n")
                    yww.fetch_runtime()
                    (repo / "file").write_text("prewarm\n")
                    git("commit", "-qam", "prewarm")
                    next_tree = git("rev-parse", "HEAD^{tree}").decode().strip()
                    (self.root / "3.patch").write_bytes(git("diff", "HEAD^", "HEAD"))
                    with patch.multiple(yww, LOCAL_PATCHES=("2.patch", "3.patch"),
                                        RUNTIME_TREE=next_tree, PREVIOUS_TREES=("unused", tree)):
                        with patch.object(yww, "PREVIOUS_TREES", ("0" * 40,)):
                            with self.assertRaisesRegex(ValueError, "Unexpected runtime"):
                                yww.fetch_runtime()
                        tracked.write_text("custom build")
                        with self.assertRaisesRegex(ValueError, "clean"):
                            yww.fetch_runtime()
                        self.assertEqual(tracked.read_text(), "custom build")
                        tracked.write_text("standalone\n")
                        yww.fetch_runtime()
                        self.assertEqual(tracked.read_text(), "prewarm\n")
                        yww.fetch_runtime()
                    (self.root / "3.patch").unlink()
                    tracked.write_text("local edit")
                    with self.assertRaisesRegex(ValueError, "clean"):
                        yww.fetch_runtime()
                    self.assertEqual(tracked.read_text(), "local edit")
                (self.root / "2.patch").unlink()
                with self.assertRaisesRegex(ValueError, "Missing"):
                    yww.check_patches()

    def test_rebuild_and_profile(self):
        game = self.root / "game"
        save = self.root / "data/save"
        output = self.work / "jp-v32/cmake"
        output.mkdir(parents=True)
        (output / "wwhd").touch()
        stamp = output / "runtime-revision"
        with patch.object(yww, "verify"), patch.object(os, "chdir"), patch.object(os, "execve") as run:
            for old in (None, yww.PREVIOUS_REVISION, yww.REVISION, yww.RUNTIME_TREE):
                if old:
                    stamp.write_text(old)
                with self.assertRaisesRegex(ValueError, "Rebuild"):
                    yww.run(game, save)
            run.assert_not_called()
            stamp.write_text(yww.BUILD_STAMP)
            yww.run(game, save)
            _, args, env = run.call_args.args
            self.assertEqual(args[-2:], ["--save", str(save)])
            self.assertEqual(env["XDG_CONFIG_HOME"], str(save.parent / "runtime/config"))
            self.assertEqual(env["WWHD_INTERP"], "0")
            self.assertEqual(env["WWHD_INTERP_FPS"], "60")
            self.assertEqual(env["WWHD_GAME_UI_ONLY"], "1")


if __name__ == "__main__":
    unittest.main()
