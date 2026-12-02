"""`metalrun cache`: D3DMetal shader cache.

D3DMetal stores translated shaders in $(getconf DARWIN_USER_CACHE_DIR)/d3dm/<executable>/. The
Game Porting Toolkit Read Me recommends deleting it if a game stops launching without anything
having changed. The first session after deleting it stutters while shaders are recompiled.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

GTA_EXE = "GTA5.exe"


def cache_root() -> Optional[Path]:
    res = subprocess.run(["getconf", "DARWIN_USER_CACHE_DIR"], capture_output=True, text=True)
    base = res.stdout.strip()
    return Path(base) / "d3dm" if res.returncode == 0 and base else None


def dir_size(path: Path) -> int:
    total = 0
    for p in path.rglob("*"):
        if p.is_file() and not p.is_symlink():
            total += p.stat().st_size
    return total


def entries(root: Path) -> List[Tuple[str, int]]:
    if not root.is_dir():
        return []
    return sorted((p.name, dir_size(p)) for p in root.iterdir() if p.is_dir())


def is_exe_running(exe: str, ps_output: str) -> bool:
    """True if there is a Wine process whose executable is `exe` (case-insensitive).

    Looks for `\\<exe>` followed by a space or the end of the line: it doesn't stop at " -" because
    the game's path may have " - " in a folder name.
    """
    pat = re.compile(r"(?:^|\\)" + re.escape(exe) + r"(?=\s|$)", re.IGNORECASE)
    return any(pat.search(line.strip()) for line in ps_output.splitlines())


def _fmt(n: int) -> str:
    return f"{n / 1048576:.1f} MB"


def list_cmd() -> int:
    root = cache_root()
    items = entries(root) if root else []
    if not items:
        print("ℹ️  There is no D3DMetal shader cache yet")
        return 0
    print(f"D3DMetal cache in {root}:")
    for name, size in items:
        print(f"  {name:28s} {_fmt(size)}")
    return 0


def clear(exe: Optional[str] = GTA_EXE, everything: bool = False) -> int:
    root = cache_root()
    if root is None or not root.is_dir():
        print("ℹ️  There is no D3DMetal shader cache")
        return 0
    targets = [p for p in root.iterdir() if p.is_dir()] if everything else [root / exe]
    ps = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
    cleared = 0
    for t in targets:
        if not t.exists():
            print(f"ℹ️  There is no cache for {t.name}")
            continue
        if is_exe_running(t.name, ps):
            print(f"❌ {t.name} is running: close it before deleting its cache")
            return 1
        size = dir_size(t)
        shutil.rmtree(t)
        cleared += 1
        print(f"✅ Deleted the cache of {t.name} ({_fmt(size)}). The next session will recompile shaders.")
    return 0
