# SPDX-License-Identifier: MPL-2.0
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import yww


class LaunchTimingTest(unittest.TestCase):
    def test_high_refresh_environment(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            binary = root / "jp-v32/cmake/wwhd"
            binary.parent.mkdir(parents=True)
            binary.touch()
            binary.with_name("runtime-revision").write_text(yww.BUILD_STAMP)
            inherited = dict(WWHD_DISPLAY_HZ="120", WWHD_INTERP="1", WWHD_INTERP_FPS="120",
                             WWHD_UNCAPPED="1", WWHD_VK_UNCAPPED="1", WWHD_RES_SCALE="3")
            with (patch.object(yww, "WORK", root), patch.object(yww, "verify"),
                  patch.dict(os.environ, inherited), patch("os.chdir"), patch("os.execve") as launch):
                yww.run(root, root / "save")
                self.assertEqual(launch.call_args.args[2]["YWW_OUTPUT_FPS"], "60")
                yww.run(root, root / "save", fps=120)
            env = launch.call_args.args[2]
            self.assertEqual(env["YWW_OUTPUT_FPS"], "120")
            self.assertEqual(env["WWHD_DISPLAY_HZ"], "60")
            self.assertEqual(env["WWHD_INTERP_FPS"], "60")
            for key in ("WWHD_INTERP", "WWHD_UNCAPPED", "WWHD_VK_UNCAPPED"):
                self.assertEqual(env[key], "0")
            self.assertEqual(env["WWHD_RES_SCALE"], "3")
