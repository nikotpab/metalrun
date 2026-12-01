"""Utilidades para ejecutar Wine en un prefijo de metalrun."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from metalrun import engine

PREFIXES_DIR = "prefixes"
# Sin Mono ni Gecko: evita ventanas de instalacion al crear prefijos.
DEFAULT_DLL_OVERRIDES = "mscoree,mshtml=d"


def prefix_path(root: Path, name: str) -> Path:
    return root / PREFIXES_DIR / name


def wine_env(prefix: Path, extra: Optional[Dict[str, str]] = None, debug: str = "-all") -> Dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "WINEPREFIX": str(prefix),
            "WINEDEBUG": debug,
            "WINEDLLOVERRIDES": DEFAULT_DLL_OVERRIDES,
        }
    )
    if extra:
        env.update(extra)
    return env


def wineserver_kill(prefix: Path) -> None:
    server = engine.wine_bin().parent / "wineserver"
    subprocess.run([str(server), "-k"], env=wine_env(prefix), capture_output=True)


def wineserver_wait(prefix: Path, timeout: int = 300) -> None:
    """Espera a que terminen todos los procesos de Wine del prefijo."""
    server = engine.wine_bin().parent / "wineserver"
    subprocess.run([str(server), "-w"], env=wine_env(prefix), capture_output=True, timeout=timeout)


def ensure_prefix(prefix: Path, timeout: int = 300) -> None:
    """Crea el prefijo si no existe (wineboot --init)."""
    if (prefix / "system.reg").exists():
        return
    prefix.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [str(engine.wine_bin()), "wineboot", "--init"],
        env=wine_env(prefix),
        capture_output=True,
        timeout=timeout,
    )
    wineserver_kill(prefix)
    if res.returncode != 0 or not (prefix / "system.reg").exists():
        raise RuntimeError(f"wineboot fallo (codigo {res.returncode})")


def run(
    prefix: Path,
    args: List[str],
    extra_env: Optional[Dict[str, str]] = None,
    timeout: int = 120,
    cwd: Optional[Path] = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(engine.wine_bin())] + args,
        env=wine_env(prefix, extra_env),
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        cwd=str(cwd) if cwd else None,
    )
