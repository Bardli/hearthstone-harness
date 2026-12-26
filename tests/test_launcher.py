# SPDX-FileCopyrightText: 2026 Bardli
# SPDX-License-Identifier: GPL-3.0-only

"""Exercise the CLI with fake child processes, without accessing the desktop."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Launcher(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        mac = self.root / "mac"
        mac.mkdir()
        shutil.copy(ROOT / "hs", self.root)
        shutil.copy(ROOT / "mac/play_hud.py", mac)
        (mac / "mac_harness.py").write_text(
            'import play_hud\n'
            'def serve(mode, hand_shadow):\n'
            '    print(mode, hand_shadow, play_hud.configured().clear())\n')
        (mac / "native").touch(mode=0o700)
        self.panel = mac / "overlay"
        self.panel.write_text("#!/bin/sh\nexit 3\n")
        self.panel.chmod(0o700)

    def launch(self, *args):
        return subprocess.run([sys.executable, "-B", self.root / "hs", *args],
                              capture_output=True, text=True, timeout=10)

    def test_explicit_mode_and_arm_required(self):
        self.assertEqual(self.launch("serve", "--mode", "ranked").returncode, 2)
        self.assertEqual(self.launch("serve", "--arm").returncode, 2)

    def test_panel_failed(self):
        proc = self.launch("serve", "--mode", "practice", "--arm")
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")

    def test_stop_latch_overrides_heartbeat(self):
        self.panel.write_text('#!/bin/sh\ntouch "$1/stop" "$1/heartbeat"\n'
                              'while [ ! -f "$1/close" ]; do sleep .05; done\n')
        proc = self.launch("serve", "--mode", "ranked", "--arm")
        self.assertNotEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout, "")

    def test_session_and_close(self):
        self.panel.write_text('#!/bin/sh\ntouch "$1/heartbeat"\n'
                              'while [ ! -f "$1/close" ]; do sleep .05; done\n'
                              'touch "$(dirname "$0")/closed"\n')
        proc = self.launch("serve", "--mode", "practice", "--arm")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "practice True True")
        self.assertTrue((self.panel.parent / "closed").exists())


if __name__ == "__main__":
    unittest.main()
