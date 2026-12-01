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
    """Prefijo `name` del motor activo.

    Cada motor usa sus propios prefijos: un Wine nuevo actualiza (sin vuelta atras) un prefijo
    creado por uno viejo. Los del GPTK conservan el nombre sin sufijo por compatibilidad.
    """
    kind = engine.current().kind
    suffix = "" if kind == engine.KIND_GPTK else f"-{kind}"
    return root / PREFIXES_DIR / f"{name}{suffix}"


def wine_env(prefix: Path, extra: Optional[Dict[str, str]] = None, debug: str = "-all") -> Dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "WINEPREFIX": str(prefix),
            "WINEDEBUG": debug,
            "WINEDLLOVERRIDES": DEFAULT_DLL_OVERRIDES,
        }
    )
    env.update(engine.current().env())
    if extra:
        env.update(extra)
    return env


def wineserver_kill(prefix: Path) -> None:
    subprocess.run([str(engine.current().wineserver), "-k"], env=wine_env(prefix), capture_output=True)


def wineserver_wait(prefix: Path, timeout: int = 300) -> None:
    """Espera a que terminen todos los procesos de Wine del prefijo."""
    subprocess.run([str(engine.current().wineserver), "-w"], env=wine_env(prefix), capture_output=True, timeout=timeout)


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
