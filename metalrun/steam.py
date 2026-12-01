"""Steam para Windows dentro de un prefijo de metalrun.

`metalrun init` crea el prefijo `prefixes/steam`, descarga el instalador oficial de Valve y lo
instala en modo silencioso. `metalrun steam` abre el cliente (el usuario inicia sesion y descarga
el juego desde ahi). metalrun nunca maneja credenciales de Steam.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

from metalrun import config, engine, storage, wine

SETUP_URL = "https://cdn.akamai.steamstatic.com/client/installer/SteamSetup.exe"
PREFIX_NAME = "steam"
STEAM_DIR_WIN = r"C:\Program Files (x86)\Steam"
STEAM_EXE_WIN = STEAM_DIR_WIN + r"\steam.exe"
# El proceso GPU de steamwebhelper (CEF) se cae en Wine/macOS (c0000005, 3 reinicios y Steam
# apaga la UI). Con estos flags oficiales del cliente la UI renderiza por software y es estable.
DEFAULT_ARGS = ["-cef-disable-gpu", "-cef-disable-sandbox"]
# Marca que deben tener los instaladores de Valve (certificado Authenticode embebido).
VALVE_MARKER = b"Valve Corp."


def steam_dir(prefix: Path) -> Path:
    return prefix / "drive_c" / "Program Files (x86)" / "Steam"


def is_installed(prefix: Path) -> bool:
    return (steam_dir(prefix) / "steam.exe").exists() or (steam_dir(prefix) / "Steam.exe").exists()


# --- Funciones puras -----------------------------------------------------------


def looks_like_valve_installer(data: bytes) -> Optional[str]:
    """None si `data` parece el instalador oficial; si no, el motivo."""
    if not data.startswith(b"MZ"):
        return "no es un ejecutable de Windows"
    if b"Nullsoft" not in data:
        return "no es un instalador NSIS"
    if VALVE_MARKER not in data:
        return "no trae el certificado de Valve"
    return None


def steam_args(extra: Optional[List[str]] = None, defaults: bool = True) -> List[str]:
    return [STEAM_EXE_WIN] + (DEFAULT_ARGS if defaults else []) + list(extra or [])


# --- Operaciones ---------------------------------------------------------------


def download_setup(dest: Path, url: str = SETUP_URL) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310 (URL fija https de Valve)
        data = resp.read()
    reason = looks_like_valve_installer(data)
    if reason:
        raise RuntimeError(f"Descarga de SteamSetup.exe rechazada: {reason}")
    dest.write_bytes(data)
    print(f"   SteamSetup.exe: {len(data) // 1024} KB, sha256 {hashlib.sha256(data).hexdigest()[:16]}...")
    return dest


def prefix() -> Optional[Path]:
    root = storage.root()
    return wine.prefix_path(root, PREFIX_NAME) if root else None


def init() -> int:
    if not engine.wine_bin().exists():
        print(f"❌ Motor no instalado. Ejecuta: brew install --cask {engine.CASK}")
        return 1
    pfx = prefix()
    if pfx is None:
        return 1
    if not (pfx / "system.reg").exists():
        print(f"Creando prefijo en {pfx}...")
    wine.ensure_prefix(pfx)
    if is_installed(pfx):
        print(f"✅ Steam ya esta instalado en {steam_dir(pfx)}")
        return 0
    print("Descargando instalador oficial de Steam...")
    try:
        setup = download_setup(config.config_dir() / "downloads" / "SteamSetup.exe")
    except (OSError, RuntimeError) as e:
        print(f"❌ {e}")
        return 1
    print("Instalando Steam (silencioso)...")
    res = wine.run(pfx, [str(setup), "/S"], timeout=300)
    wine.wineserver_wait(pfx)
    if res.returncode != 0 or not is_installed(pfx):
        print(f"❌ El instalador termino con codigo {res.returncode} y Steam no quedo instalado")
        return 1
    print(f"✅ Steam instalado en {steam_dir(pfx)}")
    print("   Siguiente: metalrun steam   (abre Steam para iniciar sesion e instalar el juego)")
    return 0


def logs_dir() -> Path:
    d = config.config_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def launch(
    extra: Optional[List[str]] = None, defaults: bool = True, extra_env: Optional[Dict[str, str]] = None
) -> int:
    """Abre el cliente de Steam en segundo plano y devuelve enseguida.

    `extra_env` se hereda en los juegos que lance Steam (variables de D3DMetal, etc.).
    """
    pfx = prefix()
    if pfx is None:
        return 1
    if not is_installed(pfx):
        print("❌ Steam no esta instalado. Ejecuta: metalrun init")
        return 1
    log = logs_dir() / f"steam-{time.strftime('%Y%m%d-%H%M%S')}.log"
    with log.open("w") as fh:
        subprocess.Popen(
            [str(engine.wine_bin())] + steam_args(extra, defaults),
            env=wine.wine_env(pfx, extra_env, debug=os.environ.get("METALRUN_WINEDEBUG", "-all")),
            cwd=str(steam_dir(pfx)),
            stdout=fh,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    print(f"✅ Steam abriendose. Log: {log}")
    return 0


def is_running() -> bool:
    """True si hay un cliente de Steam de Wine corriendo."""
    out = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
    return any(l.startswith("C:\\Program Files (x86)\\Steam\\steam.exe") for l in out.splitlines())


def stop() -> int:
    pfx = prefix()
    if pfx is None:
        return 1
    wine.wineserver_kill(pfx)
    print("✅ Procesos de Wine del prefijo steam detenidos")
    return 0
