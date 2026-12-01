"""Steam para Windows dentro de un prefijo de metalrun.

`metalrun init` crea el prefijo `prefixes/steam`, descarga el instalador oficial de Valve y lo
instala en modo silencioso. `metalrun steam` abre el cliente (el usuario inicia sesion y descarga
el juego desde ahi). metalrun nunca maneja credenciales de Steam.
"""

from __future__ import annotations

import hashlib
import json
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


LOGS_KEEP = 10
SESSION_FILE = "steam-session.json"
WINEDEBUG_ENV = "METALRUN_WINEDEBUG"


def logs_dir() -> Path:
    d = config.config_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_to_delete(names: List[str], keep: int = LOGS_KEEP) -> List[str]:
    """Logs viejos de Steam a borrar (los nombres llevan fecha, asi que orden = antiguedad)."""
    logs = sorted(n for n in names if n.startswith("steam-") and n.endswith(".log"))
    return logs[:-keep] if keep > 0 and len(logs) > keep else ([] if keep > 0 else logs)


def _rotate_logs() -> None:
    d = logs_dir()
    for name in logs_to_delete([p.name for p in d.iterdir()]):
        (d / name).unlink(missing_ok=True)


# --- Sesion: con que opciones se abrio el Steam que esta corriendo ------------------
# Los juegos heredan el entorno de steam.exe, y en macOS no se puede leer el entorno de un
# proceso de Wine con ps: metalrun lo anota al lanzar Steam.


def _session_path() -> Path:
    return config.config_dir() / SESSION_FILE


def save_session(env: Dict[str, str]) -> None:
    path = _session_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"env": env, "started": time.time()}, indent=2) + "\n")


def load_session() -> Optional[Dict[str, str]]:
    """Entorno con que se abrio el Steam actual, o None si no hay sesion conocida."""
    path = _session_path()
    if not path.exists() or not is_running():
        return None
    try:
        return dict(json.loads(path.read_text()).get("env", {}))
    except (ValueError, OSError):
        return None


def clear_session() -> None:
    _session_path().unlink(missing_ok=True)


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
    starting = not is_running()
    _rotate_logs()
    log = logs_dir() / f"steam-{time.strftime('%Y%m%d-%H%M%S')}.log"
    env = wine.wine_env(pfx, extra_env, debug=os.environ.get(WINEDEBUG_ENV, "-all"))
    with log.open("w") as fh:
        subprocess.Popen(
            [str(engine.wine_bin())] + steam_args(extra, defaults),
            env=env,
            cwd=str(steam_dir(pfx)),
            stdout=fh,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    if starting:
        # Solo el primer steam.exe fija el entorno; los siguientes solo reenvian ordenes.
        save_session({**(extra_env or {}), "WINEMSYNC": env["WINEMSYNC"]})
    print(f"✅ Steam abriendose. Log: {log}")
    return 0


def is_running() -> bool:
    """True si hay un cliente de Steam de Wine corriendo."""
    out = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
    return any(l.lower().startswith("c:\\program files (x86)\\steam\\steam.exe") for l in out.splitlines())


def stop(timeout: int = 60) -> int:
    """Cierra Steam de forma ordenada (steam.exe -shutdown) y, si no termina, mata el prefijo."""
    pfx = prefix()
    if pfx is None:
        return 1
    if is_running() and is_installed(pfx):
        print("Cerrando Steam (esperando a que guarde descargas y configuracion)...")
        try:
            subprocess.run(
                [str(engine.wine_bin()), STEAM_EXE_WIN, "-shutdown"],
                env=wine.wine_env(pfx),
                cwd=str(steam_dir(pfx)),
                capture_output=True,
                timeout=60,
            )
        except subprocess.TimeoutExpired:
            pass  # se fuerza abajo si los procesos no terminan
    if not wine.wineserver_wait(pfx, timeout=timeout):
        print(f"⚠️  Steam no termino en {timeout} s: forzando cierre")
        wine.wineserver_kill(pfx)
    clear_session()
    print("✅ Steam y los procesos de Wine del prefijo steam detenidos")
    return 0
