"""Fast shader build for iPhone builds: whether `--seen-shaders` is valid for a game, and how big the saving is.

The Mac launcher decides this in `frontend/Sources/NXCore/SeenShadersProfile.swift` and
`RepoLayout.supportsIOSSeenShaders`; this module is the same rule for the Qt (Windows) front end. The build
script (`scripts/build_ipa_from_nsp.py`) stops for a profile that does not qualify, so the launcher checks first
and never passes the flag where the build would refuse it or silently skip it.

A game qualifies for an iPhone fast shader build when all of these hold:
  * the engine's build script takes `--seen-shaders`, knows `ios_seen_shaders` and `DM_PARTIAL_SHADERS`;
  * `dm/games/<TITLE ID>/shader_seen.tsv` lists at least one shader key;
  * `dm/games/<TITLE ID>/game.tsv` says `ios_seen_shaders 1` and its graphics API is NVN (or unset);
  * when `shader_map.tsv` exists, the seen list is smaller than the map (otherwise nothing would be saved).

Results are cached by file metadata, so the Builds page can ask on every refresh without re-reading a map of
130,000 lines.
"""
from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass
from pathlib import Path

_HEX16 = re.compile(r'^[0-9A-Fa-f]{16}$')
_BUILD_SCRIPT = ('scripts', 'build_ipa_from_nsp.py')


@dataclass(frozen=True)
class SeenShadersInfo:
    """`seen` shaders would be built out of `total` (0 when the profile has no `shader_map.tsv`)."""
    seen: int
    total: int


_lock = threading.Lock()
_cache: dict[str, tuple[tuple, SeenShadersInfo | None]] = {}


def normalize_title_id(raw: str | None) -> str | None:
    """The 16-digit upper-case hex title ID, or None for anything else."""
    s = (raw or '').strip()
    return s.upper() if _HEX16.match(s) else None


def supports_ios_seen_shaders(engine_root: str | os.PathLike[str]) -> bool:
    """Whether the engine's build script supports a partial iPhone shader build at all."""
    try:
        text = Path(engine_root, *_BUILD_SCRIPT).read_text(encoding='utf-8', errors='replace')
    except OSError:
        return False
    return (('--seen-shaders' in text)
            and 'ios_seen_shaders' in text
            and 'DM_PARTIAL_SHADERS' in text)


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_size, st.st_mtime_ns)


def _read_profile_flags(game_tsv: Path) -> tuple[bool, bool]:
    """(is_nvn, supports_ios) from game.tsv. A profile without game.tsv is NVN but has no iOS support."""
    try:
        text = game_tsv.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return True, False
    is_nvn = True
    supports_ios = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        parts = re.split(r'[\t ]+', line, maxsplit=1)
        if len(parts) != 2:
            continue
        key, value = parts[0], parts[1].strip().lower()
        if key == 'graphics':
            is_nvn = value == '' or value == 'nvn'
        elif key == 'ios_seen_shaders' and value == '1':
            supports_ios = True
    return is_nvn, supports_ios


def _count_seen_keys(path: Path) -> int | None:
    """Unique 16-hex shader keys at line starts (`build_ipa_from_nsp.py:seen_listed`)."""
    keys: set[str] = set()
    try:
        with path.open('r', encoding='utf-8', errors='replace') as f:
            for line in f:
                line = line.rstrip('\r\n')
                if len(line) < 16 or not _HEX16.match(line[:16]):
                    continue
                if len(line) == 16 or line[16] in '\t ':
                    keys.add(line[:16].lower())
    except OSError:
        return None
    return len(keys)


def _count_map_rows(path: Path) -> int | None:
    """Data rows of shader_map.tsv: no blank lines, no `#` comments, not the `package<TAB>` header."""
    n = 0
    try:
        with path.open('r', encoding='utf-8', errors='replace') as f:
            for line in f:
                s = line.lstrip(' \t').rstrip('\r\n')
                if not s.strip() or s.startswith('#') or s.startswith('package\t'):
                    continue
                n += 1
    except OSError:
        return None
    return n


def inspect(title_id: str | None, engine_root: str | os.PathLike[str] | None) -> SeenShadersInfo | None:
    """The saving a fast iPhone shader build gives this game, or None when it does not qualify."""
    tid = normalize_title_id(title_id)
    if not tid or not engine_root:
        return None
    base = Path(engine_root, 'dm', 'games', tid)
    seen_p, map_p, game_p = base / 'shader_seen.tsv', base / 'shader_map.tsv', base / 'game.tsv'
    seen_stamp = _stamp(seen_p)
    if seen_stamp is None:
        return None
    stamp = (seen_stamp, _stamp(map_p), _stamp(game_p))
    key = str(base)
    with _lock:
        hit = _cache.get(key)
        if hit is not None and hit[0] == stamp:
            return hit[1]

    info: SeenShadersInfo | None = None
    is_nvn, supports_ios = _read_profile_flags(game_p)
    if is_nvn and supports_ios:
        seen = _count_seen_keys(seen_p)
        if seen:
            if map_p.is_file():
                total = _count_map_rows(map_p)
                if total is not None and seen < total:
                    info = SeenShadersInfo(seen, total)
            else:
                info = SeenShadersInfo(seen, 0)
    with _lock:
        _cache[key] = (stamp, info)
    return info


def eligible(title_id: str | None, engine_root: str | os.PathLike[str] | None) -> SeenShadersInfo | None:
    """`inspect`, and only when the engine's script supports the flag for iPhone builds."""
    if not engine_root or not supports_ios_seen_shaders(engine_root):
        return None
    return inspect(title_id, engine_root)


def clear_cache_for_testing() -> None:
    with _lock:
        _cache.clear()
