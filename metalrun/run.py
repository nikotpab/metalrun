"""`metalrun run`: lanza el juego a traves de Steam con las opciones de D3DMetal.

El juego hereda el entorno del proceso de Steam que lo lanza, asi que las opciones se fijan al
arrancar Steam. Si Steam ya esta abierto con otras opciones, hay que reiniciarlo (--restart).
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from metalrun import cache, engine, fullscreen, retina, rockstar, steam, wine

GTA_V_LEGACY = "271590"

# StateFlags de appmanifest_*.acf.
STATE_UPDATE_REQUIRED = 2
STATE_FULLY_INSTALLED = 4

# Variables que metalrun gestiona en la sesion de Steam (las que hereda el juego).
MANAGED_KEYS = (
    retina.ENV_KEY,
    "D3DM_MAX_FPS",
    "ROSETTA_ADVERTISE_AVX",
    "D3DM_ENABLE_METALFX",
    "MTL_HUD_ENABLED",
    "MTL_HUD_LOG_ENABLED",
    "MTL_HUD_LOG_SHADER_ENABLED",
    "SteamNoOverlayUIDrawing",
    "WINEMSYNC",
)
# Argumento de GTA V: Social Club sin conexion (modo historia sin iniciar sesion en Rockstar).
OFFLINE_ARG = "-scOfflineOnly"


@dataclass(frozen=True)
class Profile:
    fps: Optional[int]
    description: str


# La pantalla del MacBook Air es de 60 Hz y no tiene ventilador: mas de 60 FPS no se ve y solo
# calienta el chip, que luego baja la frecuencia. Por eso el perfil por defecto limita a 60.
PROFILES: Dict[str, Profile] = {
    "equilibrado": Profile(60, "Tope de 60 FPS: fluido y sin estrangulamiento termico (por defecto)"),
    "rendimiento": Profile(None, "Sin tope de FPS: maximo rendimiento, mas calor y consumo"),
    "bateria": Profile(30, "Tope de 30 FPS: menos calor y mas autonomia"),
}
DEFAULT_PROFILE = "equilibrado"


# --- Funciones puras -----------------------------------------------------------


def game_env(
    fps: Optional[int] = None,
    avx: bool = False,
    metalfx: bool = False,
    hud: bool = False,
    overlay: bool = False,
    perf: bool = False,
) -> Dict[str, str]:
    """Variables documentadas en el Read Me del Game Porting Toolkit + overlay de Steam."""
    env: Dict[str, str] = {}
    if fps is not None:
        if fps < 1:
            raise ValueError("fps debe ser positivo")
        env["D3DM_MAX_FPS"] = str(fps)
    if avx:
        # Rosetta publica AVX en cpuid; no cambia lo que Rosetta traduce.
        env["ROSETTA_ADVERTISE_AVX"] = "1"
    if metalfx:
        env["D3DM_ENABLE_METALFX"] = "1"
    if hud or perf:
        # Metal Performance HUD de Apple: FPS y tiempos de frame en pantalla.
        env["MTL_HUD_ENABLED"] = "1"
    if perf:
        # El HUD escribe en el log del sistema cada fotograma y cada shader compilado
        # (`metalrun perf` lo resume). Requiere MTL_HUD_ENABLED=1.
        env["MTL_HUD_LOG_ENABLED"] = "1"
        env["MTL_HUD_LOG_SHADER_ENABLED"] = "1"
    if not overlay:
        # El overlay de Steam se inyecta en el juego: bajo Wine es fuente comun de caidas y de
        # perdida de FPS. Esta variable la respeta GameOverlayRenderer64.dll.
        env["SteamNoOverlayUIDrawing"] = "1"
    return env


def resolve_fps(profile: str, fps: Optional[int]) -> Optional[int]:
    if profile not in PROFILES:
        raise ValueError(f"perfil desconocido: {profile} (opciones: {', '.join(PROFILES)})")
    return fps if fps is not None else PROFILES[profile].fps


def env_differences(session: Optional[Dict[str, str]], desired: Dict[str, str]) -> List[str]:
    """Variables gestionadas en las que la sesion de Steam abierta difiere de lo pedido."""
    if session is None:
        return ["(Steam se abrio fuera de metalrun: opciones desconocidas)"]
    diffs = []
    for key in MANAGED_KEYS:
        if session.get(key) != desired.get(key):
            diffs.append(f"{key}: {session.get(key, '-')} -> {desired.get(key, '-')}")
    return diffs


CRASH_REPORTER_EXE = "steamerrorreporter64.exe"
AUTO_DEBUGGER = re.compile(r"^winedbg\s+--auto\b")


def leftover_crash_reporters(ps_output: str) -> List[int]:
    """PIDs del informador de errores de Steam y de winedbg que quedaron colgados.

    Al arrancar, GTA V a veces dispara una asercion de Steam: Steam abre su informador, el informador
    se cae dentro de Wine y queda en manos de winedbg (asi el juego sigue). Steam lo cuenta como
    parte del juego y, mientras exista, no deja volver a abrirlo (AppError_16). Solo se cierran con
    el juego ya cerrado. `ps_output` es la salida de `ps -axo pid,command`.
    """
    pids = []
    for line in ps_output.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[0].isdigit():
            if cache.is_exe_running(CRASH_REPORTER_EXE, parts[1]) or AUTO_DEBUGGER.match(parts[1]):
                pids.append(int(parts[0]))
    return pids


def close_leftover_crash_reporters(timeout: float = 30) -> None:
    """Cierra los informadores colgados (si el juego no esta abierto) y espera a que Steam lo note."""
    ps = subprocess.run(["ps", "-axo", "pid,command"], capture_output=True, text=True).stdout
    if cache.is_exe_running(cache.GTA_EXE, ps):
        return
    pids = leftover_crash_reporters(ps)
    if not pids:
        return
    print("Cerrando el informador de errores de Steam que quedo colgado (si no, Steam no deja abrir el juego)...")
    log = steam.steam_dir(steam.prefix()) / "logs" / "console_log.txt" if steam.prefix() else None
    before = log.read_text(errors="replace").count("Game process removed") if log and log.exists() else 0
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if log and log.exists() and log.read_text(errors="replace").count("Game process removed") > before:
            return
        time.sleep(1)


def parse_state_flags(acf_text: str) -> Optional[int]:
    m = re.search(r'"StateFlags"\s+"(\d+)"', acf_text)
    return int(m.group(1)) if m else None


def is_fully_installed(acf_text: str) -> bool:
    flags = parse_state_flags(acf_text)
    if flags is None:
        return False
    return bool(flags & STATE_FULLY_INSTALLED) and not (flags & STATE_UPDATE_REQUIRED)


# Por debajo de este % de memoria libre macOS empieza a comprimir y a usar swap: tirones.
MEMORY_FREE_WARN = 25


def memory_warnings(pressure_output: str) -> List[str]:
    """Aviso si queda poca memoria libre (salida de `memory_pressure`)."""
    m = re.search(r"memory free percentage:\s*(\d+)%", pressure_output)
    if m and int(m.group(1)) < MEMORY_FREE_WARN:
        return [
            f"Solo {m.group(1)}% de memoria libre: cierra apps pesadas (navegador, Teams, Outlook...) "
            "o el juego tendra tirones al usar swap"
        ]
    return []


def power_warnings(pmset_output: str) -> List[str]:
    """Avisos de energia a partir de `pmset -g` + `pmset -g batt`."""
    warns = []
    m = re.search(r"lowpowermode\s+(\d)", pmset_output)
    if m and m.group(1) == "1":
        warns.append("Modo de bajo consumo activado: macOS limita CPU y GPU (desactivalo en Ajustes > Bateria)")
    if "Now drawing from 'Battery Power'" in pmset_output:
        warns.append("Funcionando a bateria: conecta el cargador para el mejor rendimiento")
    return warns


# --- Operaciones ---------------------------------------------------------------


def manifest_path(app: str) -> Optional[Path]:
    pfx = steam.prefix()
    if pfx is None:
        return None
    return steam.steam_dir(pfx) / "steamapps" / f"appmanifest_{app}.acf"


def _pmset() -> str:
    out = []
    for args in (["pmset", "-g"], ["pmset", "-g", "batt"]):
        res = subprocess.run(args, capture_output=True, text=True)
        out.append(res.stdout)
    return "\n".join(out)


def _memory_pressure() -> str:
    try:
        return subprocess.run(["memory_pressure"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def default_env() -> Dict[str, str]:
    """Opciones del perfil por defecto: con ellas se abre Steam (metalrun steam) para que un
    `metalrun run` posterior no tenga que reiniciarlo."""
    return game_env(resolve_fps(DEFAULT_PROFILE, None))


def launch_args(app: str, offline: bool = False) -> List[str]:
    """Argumentos de steam.exe: lo que va tras el AppID se le pasa al juego."""
    return ["-applaunch", app] + ([OFFLINE_ARG] if offline else [])


def want_msync() -> bool:
    return engine.current().supports_msync and os.environ.get(wine.MSYNC_OPT_OUT_ENV, "1") != "0"


def run(
    app: str = GTA_V_LEGACY,
    profile: str = DEFAULT_PROFILE,
    fps: Optional[int] = None,
    avx: bool = False,
    metalfx: bool = False,
    hud: bool = False,
    overlay: bool = False,
    restart: bool = False,
    offline: bool = False,
    perf: bool = False,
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

    try:
        env = game_env(resolve_fps(profile, fps), avx, metalfx, hud, overlay, perf)
    except ValueError as e:
        print(f"❌ {e}")
        return 1
    # El modo Retina (metalrun tune) vale para todo el prefijo: si cambio, hay que reiniciar Steam.
    env[retina.ENV_KEY] = retina.session_value()

    for w in power_warnings(_pmset()) + memory_warnings(_memory_pressure()):
        print(f"⚠️  {w}")

    if app == GTA_V_LEGACY:
        if not rockstar.ensure():
            print("⚠️  No se pudo preparar el Rockstar Games Launcher; el juego puede no arrancar")
        if not fullscreen.ensure():
            print("⚠️  No se pudo activar la pantalla completa nativa; el juego funcionara igual")

    args = launch_args(app, offline)
    if steam.is_running():
        desired = dict(env, WINEMSYNC="1" if want_msync() else "0")
        diffs = env_differences(steam.load_session(), desired)
        if not diffs:
            # Misma configuracion: el segundo steam.exe solo reenvia -applaunch al que esta abierto.
            if app == GTA_V_LEGACY:
                close_leftover_crash_reporters()
            print(f"Lanzando app {app} en el Steam abierto...")
            return steam.launch(args, extra_env=env)
        if cache.is_exe_running(cache.GTA_EXE, subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout):
            print("❌ GTA V ya esta abierto: cierralo antes de cambiar opciones (reiniciar Steam lo cerraria).")
            return 1
        if not restart:
            print("⚠️  Steam ya esta abierto con otras opciones (el juego hereda las de Steam):")
            for d in diffs:
                print(f"   - {d}")
            print("   Usa --restart para reiniciarlo (las descargas en curso se pausan y Steam las retoma).")
            return 1
        print("Reiniciando Steam para aplicar las opciones...")
        steam.stop()

    print(f"Perfil: {profile} ({PROFILES[profile].description})")
    print("Opciones: " + ", ".join(f"{k}={v}" for k, v in env.items()))
    if offline:
        print(f"Social Club sin conexion ({OFFLINE_ARG})")
    print(f"Lanzando app {app} via Steam (D3DMetal)...")
    return steam.launch(args, extra_env=env)
