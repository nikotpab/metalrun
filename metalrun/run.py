"""`metalrun run`: launches the game through Steam with D3DMetal options.

The game inherits the environment of the Steam process that launches it, so the options are set
when Steam starts. If Steam is already open with different options it has to be restarted
(--restart).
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

# StateFlags of appmanifest_*.acf.
STATE_UPDATE_REQUIRED = 2
STATE_FULLY_INSTALLED = 4

# Variables metalrun manages in the Steam session (the ones the game inherits).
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
# GTA V argument: offline Social Club (Story Mode without signing in to Rockstar).
OFFLINE_ARG = "-scOfflineOnly"


@dataclass(frozen=True)
class Profile:
    fps: Optional[int]
    description: str


# The MacBook Air display runs at 60 Hz and the machine has no fan: more than 60 FPS can't be seen
# and only heats the chip, which then lowers its clocks. That's why the default profile caps at 60.
PROFILES: Dict[str, Profile] = {
    "balanced": Profile(60, "60 FPS cap: smooth and no thermal throttling (default)"),
    "performance": Profile(None, "No FPS cap: maximum performance, more heat and power draw"),
    "battery": Profile(30, "30 FPS cap: less heat and longer battery life"),
}
DEFAULT_PROFILE = "balanced"


# --- Pure functions --------------------------------------------------------------


def game_env(
    fps: Optional[int] = None,
    avx: bool = False,
    metalfx: bool = False,
    hud: bool = False,
    overlay: bool = False,
    perf: bool = False,
) -> Dict[str, str]:
    """Variables documented in the Game Porting Toolkit Read Me, plus the Steam overlay."""
    env: Dict[str, str] = {}
    if fps is not None:
        if fps < 1:
            raise ValueError("fps must be positive")
        env["D3DM_MAX_FPS"] = str(fps)
    if avx:
        # Rosetta advertises AVX in cpuid; it doesn't change what Rosetta translates.
        env["ROSETTA_ADVERTISE_AVX"] = "1"
    if metalfx:
        env["D3DM_ENABLE_METALFX"] = "1"
    if hud or perf:
        # Apple's Metal Performance HUD: FPS and frame times on screen.
        env["MTL_HUD_ENABLED"] = "1"
    if perf:
        # The HUD writes every frame and every compiled shader to the system log
        # (`metalrun perf` summarizes it). Requires MTL_HUD_ENABLED=1.
        env["MTL_HUD_LOG_ENABLED"] = "1"
        env["MTL_HUD_LOG_SHADER_ENABLED"] = "1"
    if not overlay:
        # The Steam overlay is injected into the game: under Wine it is a common source of crashes
        # and FPS loss. GameOverlayRenderer64.dll honors this variable.
        env["SteamNoOverlayUIDrawing"] = "1"
    return env


def resolve_fps(profile: str, fps: Optional[int]) -> Optional[int]:
    if profile not in PROFILES:
        raise ValueError(f"unknown profile: {profile} (choices: {', '.join(PROFILES)})")
    return fps if fps is not None else PROFILES[profile].fps


def env_differences(session: Optional[Dict[str, str]], desired: Dict[str, str]) -> List[str]:
    """Managed variables where the running Steam session differs from what was requested."""
    if session is None:
        return ["(Steam was opened outside metalrun: unknown options)"]
    diffs = []
    for key in MANAGED_KEYS:
        if session.get(key) != desired.get(key):
            diffs.append(f"{key}: {session.get(key, '-')} -> {desired.get(key, '-')}")
    return diffs


CRASH_REPORTER_EXE = "steamerrorreporter64.exe"
AUTO_DEBUGGER = re.compile(r"^winedbg\s+--auto\b")


def leftover_crash_reporters(ps_output: str) -> List[int]:
    """PIDs of Steam's crash reporter and of winedbg left hanging.

    With engines built before the dbghelp and ntdll TOS patches, Steam's networking code asserts
    inside GTA V: Steam opens its crash reporter, the reporter crashes inside Wine and stays in
    winedbg's hands. Steam counts it as part of the game and, while it exists, refuses to launch
    it again (AppError_16). They are only closed once the game is closed. `ps_output` is the output
    of `ps -axo pid,command`.
    """
    pids = []
    for line in ps_output.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[0].isdigit():
            if cache.is_exe_running(CRASH_REPORTER_EXE, parts[1]) or AUTO_DEBUGGER.match(parts[1]):
                pids.append(int(parts[0]))
    return pids


def close_leftover_crash_reporters(timeout: float = 30) -> None:
    """Closes hanging crash reporters (if the game isn't running) and waits for Steam to notice."""
    ps = subprocess.run(["ps", "-axo", "pid,command"], capture_output=True, text=True).stdout
    if cache.is_exe_running(cache.GTA_EXE, ps):
        return
    pids = leftover_crash_reporters(ps)
    if not pids:
        return
    print("Closing Steam's crash reporter left hanging (otherwise Steam won't launch the game)...")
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


# Below this % of free memory macOS starts compressing and swapping: stutters.
MEMORY_FREE_WARN = 25


def memory_warnings(pressure_output: str) -> List[str]:
    """Warning when little memory is free (output of `memory_pressure`)."""
    m = re.search(r"memory free percentage:\s*(\d+)%", pressure_output)
    if m and int(m.group(1)) < MEMORY_FREE_WARN:
        return [
            f"Only {m.group(1)}% of memory is free: close heavy apps (browser, Teams, Outlook...) "
            "or the game will stutter when it swaps"
        ]
    return []


def power_warnings(pmset_output: str) -> List[str]:
    """Power warnings from `pmset -g` + `pmset -g batt`."""
    warns = []
    m = re.search(r"lowpowermode\s+(\d)", pmset_output)
    if m and m.group(1) == "1":
        warns.append("Low Power Mode is on: macOS limits CPU and GPU (turn it off in Settings > Battery)")
    if "Now drawing from 'Battery Power'" in pmset_output:
        warns.append("Running on battery: plug in the charger for the best performance")
    return warns


# --- Operations ------------------------------------------------------------------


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
    """Options of the default profile: Steam is opened with them (metalrun steam) so that a later
    `metalrun run` doesn't have to restart it."""
    return game_env(resolve_fps(DEFAULT_PROFILE, None))


def launch_args(app: str, offline: bool = False) -> List[str]:
    """steam.exe arguments: whatever follows the AppID is passed to the game."""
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
        print(f"Error: App {app} is not installed in Steam. Install it from: metalrun steam")
        return 1
    if not is_fully_installed(acf.read_text(errors="replace")):
        print(f"Error: App {app} hasn't finished installing (or needs an update). Check Steam.")
        return 1

    try:
        env = game_env(resolve_fps(profile, fps), avx, metalfx, hud, overlay, perf)
    except ValueError as e:
        print(f"Error: {e}")
        return 1
    # Retina mode (metalrun tune) applies to the whole prefix: if it changed, Steam must restart.
    env[retina.ENV_KEY] = retina.session_value()

    for w in power_warnings(_pmset()) + memory_warnings(_memory_pressure()):
        print(f"Warning: {w}")

    if app == GTA_V_LEGACY:
        if not rockstar.ensure():
            print("Warning: Could not prepare the Rockstar Games Launcher; the game may not start")
        if not fullscreen.ensure():
            print("Warning: Could not enable native fullscreen; the game will still run")

    args = launch_args(app, offline)
    if steam.is_running():
        desired = dict(env, WINEMSYNC="1" if want_msync() else "0")
        diffs = env_differences(steam.load_session(), desired)
        if not diffs:
            # Same configuration: the second steam.exe just forwards -applaunch to the running one.
            if app == GTA_V_LEGACY:
                close_leftover_crash_reporters()
            print(f"Launching app {app} in the running Steam...")
            return steam.launch(args, extra_env=env)
        if cache.is_exe_running(cache.GTA_EXE, subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout):
            print("Error: GTA V is already running: close it before changing options (restarting Steam would close it).")
            return 1
        if not restart:
            print("Warning: Steam is already open with different options (the game inherits Steam's):")
            for d in diffs:
                print(f"   - {d}")
            print("   Use --restart to restart it (downloads in progress pause and Steam resumes them).")
            return 1
        print("Restarting Steam to apply the options...")
        steam.stop()

    print(f"Profile: {profile} ({PROFILES[profile].description})")
    print("Options: " + ", ".join(f"{k}={v}" for k, v in env.items()))
    if offline:
        print(f"Offline Social Club ({OFFLINE_ARG})")
    print(f"Launching app {app} through Steam (D3DMetal)...")
    return steam.launch(args, extra_env=env)
