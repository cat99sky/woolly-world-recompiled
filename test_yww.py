"""Driver tests using only temporary data and a local Git remote."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import yww


class DriverTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.work = self.root / ".build"
        self.runtime = self.work / "runtime"
        self.enterContext(patch.multiple(yww, WORK=self.work, RUNTIME=self.runtime))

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

    def test_rebuild_and_profile(self):
        game = self.root / "game"
        save = self.root / "data/save"
        output = self.work / "jp-v32/cmake"
        output.mkdir(parents=True)
        (output / "wwhd").touch()
        stamp = output / "runtime-revision"
        with patch.object(yww, "verify"), patch.object(os, "chdir"), patch.object(os, "execve") as run:
            for old in (None, yww.PREVIOUS_REVISION):
                if old:
                    stamp.write_text(old)
                with self.assertRaisesRegex(ValueError, "Rebuild"):
                    yww.run(game, save)
            run.assert_not_called()
            stamp.write_text(yww.REVISION)
            yww.run(game, save)
            _, args, env = run.call_args.args
            self.assertEqual(args[-2:], ["--save", str(save)])
            self.assertEqual(env["XDG_CONFIG_HOME"], str(save.parent / "runtime/config"))
            self.assertEqual(env["WWHD_INTERP"], "0")
            self.assertEqual(env["WWHD_INTERP_FPS"], "60")
            self.assertEqual(env["WWHD_GAME_UI_ONLY"], "1")


if __name__ == "__main__":
    unittest.main()
