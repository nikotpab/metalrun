"""`metalrun run`: lanza el juego a traves de Steam con las opciones de D3DMetal.

El juego hereda el entorno del proceso de Steam que lo lanza, asi que las variables de D3DMetal
se fijan al arrancar Steam. Si Steam ya esta abierto sin ellas, hay que reiniciarlo (--restart).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Optional

from metalrun import steam

GTA_V_LEGACY = "271590"

# StateFlags de appmanifest_*.acf.
STATE_UPDATE_REQUIRED = 2
STATE_FULLY_INSTALLED = 4


# --- Funciones puras -----------------------------------------------------------


def game_env(fps: Optional[int] = None, avx: bool = False, metalfx: bool = False) -> Dict[str, str]:
    """Variables de entorno documentadas en el Read Me del Game Porting Toolkit."""
    env: Dict[str, str] = {}
    if fps:
        if fps < 1:
            raise ValueError("fps debe ser positivo")
        env["D3DM_MAX_FPS"] = str(fps)
    if avx:
        # Rosetta publica AVX en cpuid; no cambia lo que Rosetta traduce.
        env["ROSETTA_ADVERTISE_AVX"] = "1"
    if metalfx:
        env["D3DM_ENABLE_METALFX"] = "1"
    return env


def parse_state_flags(acf_text: str) -> Optional[int]:
    m = re.search(r'"StateFlags"\s+"(\d+)"', acf_text)
    return int(m.group(1)) if m else None


def is_fully_installed(acf_text: str) -> bool:
    flags = parse_state_flags(acf_text)
    if flags is None:
        return False
    return bool(flags & STATE_FULLY_INSTALLED) and not (flags & STATE_UPDATE_REQUIRED)


# --- Operaciones ---------------------------------------------------------------


def manifest_path(app: str) -> Optional[Path]:
    pfx = steam.prefix()
    if pfx is None:
        return None
    return steam.steam_dir(pfx) / "steamapps" / f"appmanifest_{app}.acf"


def run(
    app: str = GTA_V_LEGACY,
    fps: Optional[int] = None,
    avx: bool = False,
    metalfx: bool = False,
    restart: bool = False,
) -> int:
    acf = manifest_path(app)
    if acf is None:
        return 1
    if not acf.exists():
        print(f"❌ La app {app} no esta instalada en Steam. Instalala desde: metalrun steam")
        return 1
    if not is_fully_installed(acf.read_text(errors="replace")):
        print(f"❌ La app {app} todavia no termina de instalarse (o necesita actualizacion). Revisa Steam.")
        return 1

    env = game_env(fps, avx, metalfx)
    if steam.is_running():
        if env and not restart:
            print("⚠️  Steam ya esta abierto: las opciones de D3DMetal solo aplican si se reinicia.")
            print("   Usa --restart (pausa descargas en curso; Steam las retoma solo).")
            return 1
        if restart:
            print("Reiniciando Steam para aplicar las opciones...")
            steam.stop()
        else:
            # Steam ya abierto y sin opciones: el segundo steam.exe solo reenvia -applaunch.
            return steam.launch(["-applaunch", app], extra_env=env)

    if env:
        print("Opciones: " + ", ".join(f"{k}={v}" for k, v in env.items()))
    print(f"Lanzando app {app} via Steam (D3DMetal)...")
    return steam.launch(["-applaunch", app], extra_env=env)
