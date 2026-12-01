"""`metalrun cache`: cache de shaders de D3DMetal.

D3DMetal guarda los shaders traducidos en $(getconf DARWIN_USER_CACHE_DIR)/d3dm/<ejecutable>/.
El Read Me del Game Porting Toolkit recomienda borrarla si un juego deja de arrancar sin haber
cambiado nada. La primera partida tras borrarla tendra tirones mientras se recompilan shaders.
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
    """True si hay un proceso de Wine cuyo ejecutable es `exe` (sin distinguir mayusculas).

    Busca `\\<exe>` seguido de espacio o fin de linea: no corta en " -" porque la ruta del juego
    puede tener " - " en un nombre de carpeta.
    """
    pat = re.compile(r"(?:^|\\)" + re.escape(exe) + r"(?=\s|$)", re.IGNORECASE)
    return any(pat.search(line.strip()) for line in ps_output.splitlines())


def _fmt(n: int) -> str:
    return f"{n / 1048576:.1f} MB"


def list_cmd() -> int:
    root = cache_root()
    items = entries(root) if root else []
    if not items:
        print("ℹ️  No hay cache de shaders de D3DMetal todavia")
        return 0
    print(f"Cache de D3DMetal en {root}:")
    for name, size in items:
        print(f"  {name:28s} {_fmt(size)}")
    return 0


def clear(exe: Optional[str] = GTA_EXE, everything: bool = False) -> int:
    root = cache_root()
    if root is None or not root.is_dir():
        print("ℹ️  No hay cache de shaders de D3DMetal")
        return 0
    targets = [p for p in root.iterdir() if p.is_dir()] if everything else [root / exe]
    ps = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
    cleared = 0
    for t in targets:
        if not t.exists():
            print(f"ℹ️  No hay cache para {t.name}")
            continue
        if is_exe_running(t.name, ps):
            print(f"❌ {t.name} esta corriendo: cierralo antes de borrar su cache")
            return 1
        size = dir_size(t)
        shutil.rmtree(t)
        cleared += 1
        print(f"✅ Borrada la cache de {t.name} ({_fmt(size)}). La proxima partida recompilara shaders.")
    return 0
