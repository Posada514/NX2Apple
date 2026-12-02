"""A command line over Windows' 32,767 character limit still starts (`[WinError 206] The filename or extension is too long`).

A fast shader build (`--seen-shaders`) gives `own_compilers.py` every playtested shader key as an argument: 8,176 keys
for Pokopia, about 139,000 characters, which stopped the build at `[4/6] iOS shaders`. `driver.spill_long_args` puts such
arguments in a file and runs the script through a small runner. These tests run on every platform: they start the real
rewritten command with this Python.

    python3 -m unittest discover -s frontend-qt/tests -p "test_win_long_cmdline.py" -v
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
QT = HERE.parent
sys.path.insert(0, str(QT))

from nspb_qt.win import driver  # noqa: E402

# Reports what a script sees when started the normal way.
PROBE = (
    "import json, os, sys\n"
    "print(json.dumps({'argv': sys.argv, 'name': __name__, 'file': __file__, "
    "'path0': os.path.abspath(sys.path[0]), 'cwd': os.getcwd()}))\n"
    "if os.environ.get('PROBE_EXIT'):\n"
    "    sys.exit(int(os.environ['PROBE_EXIT']))\n"
)


class SpillLongArgsTests(unittest.TestCase):
    def setUp(self):
        self.r = Path(tempfile.mkdtemp(prefix='qt-longcmd-'))
        self.addCleanup(shutil.rmtree, self.r, True)
        self.script = self.r / 'tools' / 'probe.py'
        self.script.parent.mkdir()
        self.script.write_text(PROBE)

    def keys(self, n: int = 8176) -> list[str]:
        return [f'{i:016x}' for i in range(n)]

    def test_short_command_is_left_alone(self):
        cmd = [sys.executable, str(self.script), 'pkg', 'out', *self.keys(5)]
        out, spill = driver.spill_long_args(cmd)
        self.assertEqual(out, cmd)
        self.assertIsNone(spill)

    def test_long_command_that_is_not_a_python_script_is_left_alone(self):
        cmd = ['clang', '-c', 'x.c', *self.keys()]
        out, spill = driver.spill_long_args(cmd)
        self.assertEqual(out, cmd)
        self.assertIsNone(spill)

    def test_the_pokopia_sized_list_is_over_the_windows_limit_and_is_spilled(self):
        cmd = [sys.executable, str(self.script), 'pkg', 'out', *self.keys()]
        self.assertGreater(len(subprocess.list2cmdline(cmd)), 32767)   # what raised WinError 206
        out, spill = driver.spill_long_args(cmd)
        try:
            self.assertIsNotNone(spill)
            self.assertLess(len(subprocess.list2cmdline(out)), 1000)
            self.assertEqual(out[0], sys.executable)
        finally:
            shutil.rmtree(spill, ignore_errors=True)

    def run_spilled(self, cmd: list[str], **env: str) -> tuple[subprocess.CompletedProcess, dict | None]:
        out, spill = driver.spill_long_args(cmd)
        self.assertIsNotNone(spill)
        try:
            res = subprocess.run(out, capture_output=True, text=True, cwd=str(self.r),
                                 env={**os.environ, **env})
        finally:
            shutil.rmtree(spill, ignore_errors=True)
        self.assertFalse(Path(spill).exists())
        try:
            seen = json.loads(res.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            seen = None
        return res, seen

    def test_the_script_sees_the_same_argv_name_and_folder_as_when_started_directly(self):
        keys = self.keys()
        cmd = [sys.executable, str(self.script), 'pkg dir', 'out', *keys]
        res, seen = self.run_spilled(cmd)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(seen['argv'], [str(self.script), 'pkg dir', 'out', *keys])
        self.assertEqual(seen['name'], '__main__')
        self.assertEqual(Path(seen['path0']), self.script.parent.resolve())   # its folder, for sibling imports
        self.assertEqual(Path(seen['cwd']).resolve(), self.r.resolve())

    def test_the_exit_status_carries_over(self):
        cmd = [sys.executable, str(self.script), *self.keys()]
        res, _ = self.run_spilled(cmd, PROBE_EXIT='3')
        self.assertEqual(res.returncode, 3)

    def test_arguments_with_spaces_quotes_and_unicode_survive(self):
        odd = ['a b', 'say "hi"', "it's", 'ünï', '', '--flag=x y']
        cmd = [sys.executable, str(self.script), *odd, *self.keys()]
        _, seen = self.run_spilled(cmd)
        self.assertEqual(seen['argv'][1:7], odd)


if __name__ == '__main__':
    unittest.main()
