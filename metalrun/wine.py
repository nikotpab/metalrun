"""Utilidades para ejecutar Wine en un prefijo de metalrun."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from metalrun import engine

PREFIXES_DIR = "prefixes"
# Sin Mono ni Gecko: evita ventanas de instalacion al crear prefijos.
DEFAULT_DLL_OVERRIDES = "mscoree,mshtml=d"
# METALRUN_MSYNC=0 desactiva msync (sincronizacion por mach ports del Wine de CrossOver).
MSYNC_OPT_OUT_ENV = "METALRUN_MSYNC"


def prefix_path(root: Path, name: str) -> Path:
    """Prefijo `name` del motor activo.

    Cada motor usa sus propios prefijos: un Wine nuevo actualiza (sin vuelta atras) un prefijo
    creado por uno viejo. Los del GPTK conservan el nombre sin sufijo por compatibilidad.
    """
    kind = engine.current().kind
    suffix = "" if kind == engine.KIND_GPTK else f"-{kind}"
    return root / PREFIXES_DIR / f"{name}{suffix}"


# --- Procesos de Wine en ejecucion ----------------------------------------------


def _ps_with_env() -> str:
    """`ps` con entorno: en macOS solo se ve el de procesos propios (wineserver incluido)."""
    res = subprocess.run(["ps", "-axwwE", "-o", "pid=,command="], capture_output=True, text=True)
    return res.stdout if res.returncode == 0 else ""


def _prefix_token(prefix: Path) -> "re.Pattern[str]":
    # WINEPREFIX=<ruta> seguido de espacio o fin: no confundir .../steam con .../steam-crossover.
    return re.compile(r"(?:^|\s)WINEPREFIX=" + re.escape(str(prefix)) + r"(?=\s|$)")


def parse_server_msync(ps_output: str, prefix: Path) -> Optional[bool]:
    """Modo msync del wineserver de `prefix` segun la salida de `ps -E`; None si no corre."""
    token = _prefix_token(prefix)
    for line in ps_output.splitlines():
        if "bin/wineserver" not in line or not token.search(line):
            continue
        m = re.search(r"(?:^|\s)WINEMSYNC=(\S*)", line)
        return bool(m and m.group(1).isdigit() and int(m.group(1)))
    return None


def parse_servers_under(ps_output: str, root: Path) -> List[str]:
    """Prefijos (bajo `root`) que tienen un wineserver corriendo."""
    pat = re.compile(r"(?:^|\s)WINEPREFIX=(" + re.escape(str(root).rstrip("/")) + r"/[^\s]*)")
    found = []
    for line in ps_output.splitlines():
        if "bin/wineserver" not in line:
            continue
        m = pat.search(line)
        if m:
            found.append(m.group(1))
    return found


def server_msync(prefix: Path) -> Optional[bool]:
    return parse_server_msync(_ps_with_env(), prefix)


def servers_under(root: Path) -> List[str]:
    return parse_servers_under(_ps_with_env(), root)


def msync_enabled(prefix: Path) -> bool:
    """Si los procesos de `prefix` deben usar msync.

    Todos los procesos de un prefijo tienen que coincidir con su wineserver: si se mezclan, Wine
    aborta ("Server is running with WINEMSYNC but this process is not"). Si ya hay un wineserver,
    manda su modo; si no, se usa msync cuando el motor lo soporta (salvo METALRUN_MSYNC=0).
    """
    running = server_msync(prefix)
    if running is not None:
        return running
    return engine.current().supports_msync and os.environ.get(MSYNC_OPT_OUT_ENV, "1") != "0"


def wine_env(prefix: Path, extra: Optional[Dict[str, str]] = None, debug: str = "-all") -> Dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "WINEPREFIX": str(prefix),
            "WINEDEBUG": debug,
            "WINEDLLOVERRIDES": DEFAULT_DLL_OVERRIDES,
            "WINEMSYNC": "1" if msync_enabled(prefix) else "0",
        }
    )
    env.update(engine.current().env())
    if extra:
        env.update(extra)
    return env


def wineserver_kill(prefix: Path) -> None:
    subprocess.run([str(engine.current().wineserver), "-k"], env=wine_env(prefix), capture_output=True)


def wineserver_wait(prefix: Path, timeout: int = 300) -> bool:
    """Espera a que terminen todos los procesos de Wine del prefijo. False si vence el plazo."""
    try:
        subprocess.run(
            [str(engine.current().wineserver), "-w"], env=wine_env(prefix), capture_output=True, timeout=timeout
        )
        return True
    except subprocess.TimeoutExpired:
        return False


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
    # Esperar (no matar) para que el wineserver guarde el registro al salir.
    if not wineserver_wait(prefix, timeout=60):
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
