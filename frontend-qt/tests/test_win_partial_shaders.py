"""A partial iOS shader library (`--seen-shaders`) is packed by the Windows app build instead of refused.

`build_ipa_from_nsp.py` sets DM_PARTIAL_SHADERS=1 for a fast shader build, and `build_ipa.sh` then skips the
`inputs.tsv` stamp and `c1_full.tsv` comparisons, since a partial library is never a full build. The Windows
rewrite, `nspb_qt/win/build_app.py`, did not: the build stopped at `[5/6] game framework` with "the iOS shader
libraries ... are not a full build from this profile's current tables". A full library must still be refused
when its stamp is stale, so the safety check is only skipped for the partial case.

    python3 -m unittest discover -s frontend-qt/tests -p "test_win_partial_shaders.py" -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from nspb_qt.win import build_app  # noqa: E402

GAME = '0400A3A01EE4C000'
CHAIN = 'e885e184f677'
DIGEST = 'dea862dc2f16'


class CheckShaderStampTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='qt-partial-')
        self.addCleanup(self.tmp.cleanup)
        self.gd = Path(self.tmp.name, 'game')
        self.gd.mkdir()
        self.repo = Path(self.tmp.name, 'repo')
        self.lib = Path(self.tmp.name, 'lib', f'b-{CHAIN}')
        self.notes: list[str] = []
        self.py = mock.patch.object(build_app, 'py', return_value=DIGEST)
        self.t = mock.patch.object(build_app, 't', side_effect=self.notes.append)
        self.py_mock = self.py.start()
        self.t.start()
        self.addCleanup(self.py.stop)
        self.addCleanup(self.t.stop)

    def stamp(self, *lines: str):
        return mock.patch.object(build_app, 'shader_lib_stamp_lines', return_value=list(lines))

    def check(self, *, partial: bool):
        build_app.check_shader_stamp(self.repo, self.lib, GAME, self.gd, CHAIN, {}, partial=partial)

    def test_partial_library_is_accepted_without_any_stamp_or_c1_table(self):
        with self.stamp():                                    # no stamp at all, no c1_full.tsv in the profile
            self.check(partial=True)
        self.assertFalse(self.py_mock.called, 'the digest must not even be asked for')
        self.assertTrue(any('partial iOS shaders' in n for n in self.notes))

    def test_full_library_with_a_stale_stamp_is_still_refused(self):
        with self.stamp(f'game\t{GAME}', 'inputs\tffffffffffff'):
            with self.assertRaises(SystemExit):
                self.check(partial=False)

    def test_full_library_for_another_game_is_still_refused(self):
        with self.stamp('game\t0100000000000000', f'inputs\t{DIGEST}'):
            with self.assertRaises(SystemExit):
                self.check(partial=False)

    def test_full_library_needs_a_matching_c1_full_table(self):
        with self.stamp(f'game\t{GAME}', f'inputs\t{DIGEST}'):
            with self.assertRaises(SystemExit):               # stamp fits, but there is no c1_full.tsv
                self.check(partial=False)
            (self.gd / 'c1_full.tsv').write_text(f'# chain b-{CHAIN} inputs {DIGEST} extra\n', encoding='utf-8')
            self.check(partial=False)                          # now a complete, current full build passes

    def test_full_library_with_a_c1_table_from_other_inputs_is_refused(self):
        (self.gd / 'c1_full.tsv').write_text(f'# chain b-{CHAIN} inputs 000000000000\n', encoding='utf-8')
        with self.stamp(f'game\t{GAME}', f'inputs\t{DIGEST}'):
            with self.assertRaises(SystemExit):
                self.check(partial=False)


if __name__ == '__main__':
    unittest.main()
