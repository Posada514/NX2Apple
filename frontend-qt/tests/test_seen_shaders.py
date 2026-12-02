"""Fast shader build (--seen-shaders) on iPhone builds from the Qt front end: when a game qualifies.
The rule is the Mac launcher's (frontend/Sources/NXCore/SeenShadersProfile.swift, RepoLayout.supportsIOSSeenShaders)."""
from __future__ import annotations

import importlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'frontend-qt'))

ss = importlib.import_module('nspb_qt.seen_shaders')

TID = '0100A00019DE0000'
KEY = 'a' * 16
SCRIPT_OK = "p.add_argument('--seen-shaders')\nios_seen_shaders = 1\nenv['DM_PARTIAL_SHADERS'] = '1'\n"


class SeenShadersTests(unittest.TestCase):
    def setUp(self):
        self.r = Path(tempfile.mkdtemp(prefix='qt-seen-'))
        self.addCleanup(shutil.rmtree, self.r, True)
        ss.clear_cache_for_testing()

    def put(self, rel: str, text: str) -> None:
        f = self.r / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)

    def profile(self, *, game='graphics\tnvn\nios_seen_shaders\t1\n', seen=None, shader_map=None, tid=TID):
        base = f'dm/games/{tid}'
        if game is not None:
            self.put(f'{base}/game.tsv', game)
        if seen is not None:
            self.put(f'{base}/shader_seen.tsv', seen)
        if shader_map is not None:
            self.put(f'{base}/shader_map.tsv', shader_map)

    def test_qualifying_profile_counts_unique_seen_keys_against_the_map(self):
        rows = ''.join(f'{i:016x}\tx\n' for i in range(10))
        self.profile(seen=f'{KEY}\n{KEY}\tdup\n{"b" * 16} note\n',
                     shader_map='# c\npackage\tkey\n' + rows)
        self.assertEqual(ss.inspect(TID, self.r), ss.SeenShadersInfo(2, 10))

    def test_no_map_is_still_valid_with_unknown_total(self):
        self.profile(seen=KEY + '\n')
        self.assertEqual(ss.inspect(TID, self.r), ss.SeenShadersInfo(1, 0))

    def test_needs_ios_seen_shaders_in_the_profile(self):
        self.profile(game='graphics\tnvn\n', seen=KEY + '\n')
        self.assertIsNone(ss.inspect(TID, self.r))
        ss.clear_cache_for_testing()
        self.profile(game=None, seen=KEY + '\n')   # no game.tsv: NVN, but no iOS support
        (self.r / 'dm/games' / TID / 'game.tsv').unlink(missing_ok=True)
        self.assertIsNone(ss.inspect(TID, self.r))

    def test_non_nvn_profile_is_refused(self):
        self.profile(game='graphics\tvulkan\nios_seen_shaders\t1\n', seen=KEY + '\n')
        self.assertIsNone(ss.inspect(TID, self.r))

    def test_missing_or_empty_seen_list_is_refused(self):
        self.profile()
        self.assertIsNone(ss.inspect(TID, self.r))
        self.profile(seen='# nothing\nnot-a-key\n')
        self.assertIsNone(ss.inspect(TID, self.r))

    def test_seen_list_covering_the_whole_map_saves_nothing(self):
        self.profile(seen=f'{KEY}\n', shader_map=f'package\tk\n{KEY}\tx\n')
        self.assertIsNone(ss.inspect(TID, self.r))

    def test_bad_title_ids_never_match(self):
        self.profile(seen=KEY + '\n')
        for bad in (None, '', 'xyz', TID[:-1], TID + '0', 'game-0123abcd'):
            self.assertIsNone(ss.inspect(bad, self.r))
        self.assertEqual(ss.inspect(TID.lower(), self.r), ss.SeenShadersInfo(1, 0))

    def test_engine_script_must_support_the_option(self):
        self.profile(seen=KEY + '\n')
        self.assertIsNone(ss.eligible(TID, self.r))                       # no script
        self.put('scripts/build_ipa_from_nsp.py', "p.add_argument('--seen-shaders')\n")
        self.assertIsNone(ss.eligible(TID, self.r))                       # a Mac-only script
        self.put('scripts/build_ipa_from_nsp.py', SCRIPT_OK)
        self.assertEqual(ss.eligible(TID, self.r), ss.SeenShadersInfo(1, 0))

    def test_result_follows_the_files_not_a_stale_cache(self):
        self.profile(seen=KEY + '\n')
        self.assertEqual(ss.inspect(TID, self.r), ss.SeenShadersInfo(1, 0))
        self.put(f'dm/games/{TID}/shader_seen.tsv', f'{KEY}\n{"c" * 16}\n')
        self.assertEqual(ss.inspect(TID, self.r), ss.SeenShadersInfo(2, 0))


if __name__ == '__main__':
    unittest.main()
