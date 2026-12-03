"""`metalrun tune`: GTA V settings (settings.xml) tuned for Macs running D3DMetal.

GTA V creates `Documents/Rockstar Games/GTA V/settings.xml` on its first launch. tune only changes
nodes that ALREADY exist in that file (it never invents nodes) and keeps a copy of the original.

Criteria:
- Wine Retina mode (default, see retina.py). Without it Windows sees the desktop in points
  (1280x832 on a 13" MacBook Air): even if settings.xml asks for 2560x1600, GTA delivers frames
  the size of its window in points and macOS doubles every pixel (jagged edges). With Retina the
  window has the real pixel size and the game, UI and text are drawn at that resolution.
- GTA frame scaling (SamplingMode) per preset, measured with the game's benchmark on a MacBook Air
  M5 at 60 FPS: `balanced` renders the 3D world at half resolution (the same pixels as without
  Retina, same performance) and GTA upscales it smoothly, without blocks, with sharp menus and HUD;
  `quality` renders it at native resolution (the sharpest image, but heavy scenes drop below
  60 FPS).
- Fullscreen at the panel's native resolution (default). tune also enables macOS native
  fullscreen for GTA5.exe (see fullscreen.py): its own Space, no menu bar, Dock or macOS cursor on
  top, with gestures and other displays still working. `--mode windowed` uses a borderless window
  the size of the desktop, without its own Space.
- With Retina the game window has to cover the whole screen to enter its Space: full native
  resolution (2560x1664), which macOS shows scaled below the notch. Without Retina, on Macs with a
  notch tune uses the 16:10 mode of that area (e.g. 2560x1600).
- VSync on: without it frames aren't aligned with the display refresh and the game stutters even
  at 60 FPS.
- `configSource` becomes SMC_USER: with SMC_AUTO the game may auto-detect again (with D3DMetal it
  sees an "AMD Compatibility Mode" GPU and picks low-end PC settings) and overwrite these values.
- DirectX 11, FXAA instead of MSAA (MSAA is expensive in GTA's deferred renderer), 16x anisotropic
  filtering (cheap on Apple GPUs), soft shadows and no motion blur.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from metalrun import cache, fullscreen, retina, steam

SETTINGS_REL = Path("Documents") / "Rockstar Games" / "GTA V" / "settings.xml"
BACKUP_SUFFIX = ".metalrun-original"
USER_CONFIG_SOURCE = "SMC_USER"

Setting = Tuple[str, str]  # (section, node)
Size = Tuple[int, int]

MODE_FULLSCREEN = "fullscreen"
MODE_WINDOWED = "windowed"
MODES = (MODE_FULLSCREEN, MODE_WINDOWED)

RESOLUTION_NATIVE = "native"  # panel pixels
RESOLUTION_DESKTOP = "desktop"  # desktop size in points


def _f(x: float) -> str:
    return f"{x:.6f}"


COMMON: Dict[Setting, str] = {
    ("graphics", "DX_Version"): "2",
    ("graphics", "MSAA"): "0",
    ("graphics", "MSAAFragments"): "0",
    ("graphics", "MSAAQuality"): "0",
    ("graphics", "ReflectionMSAA"): "0",
    ("graphics", "FXAA_Enabled"): "true",
    ("graphics", "TXAA_Enabled"): "false",
    ("graphics", "SamplingMode"): "0",
    ("graphics", "AnisotropicFiltering"): "16",
    ("graphics", "Tessellation"): "0",
    ("graphics", "UltraShadows_Enabled"): "false",
    ("graphics", "Shadow_LongShadows"): "false",
    ("graphics", "HdStreamingInFlight"): "false",
    ("graphics", "MaxLodScale"): _f(0),
    ("graphics", "MotionBlurStrength"): _f(0),
    ("graphics", "DoF"): "false",
}


def _quality(
    texture: int,
    shader: int,
    shadow: int,
    soft: int,
    reflection: int,
    water: int,
    particle: int,
    grass: int,
    ssao: int,
    postfx: int,
    distance: float,
    population: float,
) -> Dict[Setting, str]:
    g = "graphics"
    return {
        **COMMON,
        (g, "TextureQuality"): str(texture),
        (g, "ShaderQuality"): str(shader),
        (g, "ShadowQuality"): str(shadow),
        (g, "Shadow_SoftShadows"): str(soft),
        (g, "ReflectionQuality"): str(reflection),
        (g, "WaterQuality"): str(water),
        (g, "ParticleQuality"): str(particle),
        (g, "GrassQuality"): str(grass),
        (g, "SSAO"): str(ssao),
        (g, "PostFX"): str(postfx),
        (g, "LodScale"): _f(distance),
        (g, "CityDensity"): _f(population),
        (g, "PedVarietyMultiplier"): _f(population),
        (g, "VehicleVarietyMultiplier"): _f(population),
    }


# SamplingMode in settings.xml (frame scaling in GTA's menu): index into
# Off, 1/2, 2/3, 3/4, 5/6, 5/4, 3/2, 7/4, 2/1, 5/2.
SAMPLING_NATIVE = "0"
SAMPLING_HALF = "1"


@dataclass(frozen=True)
class Preset:
    graphics: Dict[Setting, str]
    resolution: str  # RESOLUTION_NATIVE or RESOLUTION_DESKTOP, without Retina mode
    description: str
    retina_sampling: str  # frame scaling of the 3D world with Retina mode


PRESETS: Dict[str, Preset] = {
    "quality": Preset(
        _quality(2, 2, 2, 2, 2, 2, 2, 1, 2, 2, 0.6, 0.8),
        RESOLUTION_NATIVE,
        "3D world at native resolution and high effects: the sharpest image; heavy scenes drop below 60 FPS",
        SAMPLING_NATIVE,
    ),
    "balanced": Preset(
        _quality(2, 1, 2, 1, 1, 1, 1, 0, 1, 1, 0.3, 0.6),
        RESOLUTION_NATIVE,
        "Menus, HUD and text at native resolution, 3D world at half and medium effects: 60 FPS (default)",
        SAMPLING_HALF,
    ),
    "performance": Preset(
        _quality(1, 0, 1, 1, 0, 0, 0, 0, 0, 0, 0.0, 0.3),
        RESOLUTION_DESKTOP,
        "3D world at half resolution and low effects: maximum smoothness",
        SAMPLING_HALF,
    ),
}
DEFAULT_PRESET = "balanced"


# --- Display ---------------------------------------------------------------------


@dataclass(frozen=True)
class Display:
    native: Size  # real panel pixels (e.g. 2560x1664)
    desktop: Size  # desktop in points, what Wine sees without Retina mode (e.g. 1470x956)
    refresh: int
    notch: bool = False  # camera housing at the top: native fullscreen stays below it


def _size(text: str) -> Optional[Size]:
    m = re.search(r"(\d+)\s*x\s*(\d+)", text or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def parse_display(profiler_json: str) -> Optional[Display]:
    """Main display from `system_profiler -json SPDisplaysDataType`."""
    try:
        data = json.loads(profiler_json)
    except ValueError:
        return None
    for gpu in data.get("SPDisplaysDataType", []):
        for d in gpu.get("spdisplays_ndrvs", []):
            if d.get("spdisplays_main") != "spdisplays_yes":
                continue
            desktop = _size(d.get("_spdisplays_resolution", ""))
            native = _size(d.get("spdisplays_pixelresolution", "")) or _size(d.get("_spdisplays_pixels", ""))
            if not desktop or not native:
                return None
            m = re.search(r"@\s*([\d.]+)\s*Hz", d.get("_spdisplays_resolution", ""))
            refresh = int(round(float(m.group(1)))) if m else 60
            return Display(native, desktop, refresh)
    return None


# Top safe-area inset of the main display (the one with the menu bar), in points: > 0 with a notch.
NOTCH_SCRIPT = 'ObjC.import("AppKit"); $.NSScreen.screens.objectAtIndex(0).safeAreaInsets.top'


def has_notch() -> bool:
    try:
        res = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", NOTCH_SCRIPT], capture_output=True, text=True, timeout=15
        )
        return res.returncode == 0 and float(res.stdout.strip() or 0) > 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def current_display() -> Optional[Display]:
    res = subprocess.run(["system_profiler", "-json", "SPDisplaysDataType"], capture_output=True, text=True)
    display = parse_display(res.stdout) if res.returncode == 0 else None
    return replace(display, notch=has_notch()) if display else None


def below_notch(size: Size) -> Size:
    """Full-width 16:10 mode, the one macOS offers below the notch (2560x1664 -> 2560x1600)."""
    w, h = size
    return (w, min(h, w * 10 // 16))


def video_settings(
    display: Optional[Display], mode: str, resolution: str, retina_mode: bool = False
) -> Dict[Setting, str]:
    v = "video"
    out: Dict[Setting, str] = {
        (v, "Windowed"): "0" if mode == MODE_FULLSCREEN else "2",
        (v, "VSync"): "1",
    }
    if display is None:
        return out
    if retina_mode:
        # The Windows desktop measures real pixels. The game window takes the size of the mode and
        # has to cover the whole screen to enter its Space (with a notch, macOS shows it scaled
        # below the camera): no 16:10 modes.
        out[(v, "ScreenWidth")], out[(v, "ScreenHeight")] = map(str, display.native)
        out[(v, "RefreshRate")] = str(display.refresh)
        return out
    if mode == MODE_FULLSCREEN and resolution == RESOLUTION_NATIVE:
        w, h = display.native
    else:
        # Borderless, GTA uses the desktop size; in fullscreen "desktop" = the mode in points.
        w, h = display.desktop
    if mode == MODE_FULLSCREEN and display.notch:
        w, h = below_notch((w, h))
    out[(v, "ScreenWidth")] = str(w)
    out[(v, "ScreenHeight")] = str(h)
    out[(v, "RefreshRate")] = str(display.refresh)
    return out


# --- Pure functions --------------------------------------------------------------


def settings_for(
    preset: str, mode: str, display: Optional[Display], retina_mode: bool = False
) -> Dict[Setting, str]:
    p = PRESETS[preset]
    out = {**video_settings(display, mode, p.resolution, retina_mode), **p.graphics}
    if retina_mode:
        out[("graphics", "SamplingMode")] = p.retina_sampling
    return out


def apply_preset(xml_text: str, preset: Dict[Setting, str]) -> Tuple[str, List[str], List[str]]:
    """Applies `preset` to a settings.xml. Returns (new xml, changes, missing nodes)."""
    root = ET.fromstring(xml_text)
    changes: List[str] = []
    missing: List[str] = []
    source = root.find("configSource")
    if source is not None and (source.text or "").strip() != USER_CONFIG_SOURCE:
        changes.append(f"configSource: {(source.text or '').strip()} -> {USER_CONFIG_SOURCE}")
        source.text = USER_CONFIG_SOURCE
    for (section, node), value in preset.items():
        el = root.find(f"{section}/{node}")
        if el is None or "value" not in el.attrib:
            missing.append(f"{section}/{node}")
            continue
        old = el.attrib["value"]
        if old != value:
            el.set("value", value)
            changes.append(f"{section}/{node}: {old} -> {value}")
    new_xml = ET.tostring(root, encoding="unicode")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + new_xml + "\n", changes, missing


# --- Operations ------------------------------------------------------------------


def find_settings() -> Optional[Path]:
    pfx = steam.prefix()
    if pfx is None:
        return None
    users = pfx / "drive_c" / "users"
    found = sorted(users.glob(f"*/{SETTINGS_REL}")) if users.exists() else []
    return found[0] if found else None


def tune(
    preset_name: str = DEFAULT_PRESET, mode: str = MODE_FULLSCREEN, dry_run: bool = False, retina_mode: bool = True
) -> int:
    if preset_name not in PRESETS:
        print(f"Error: Unknown preset: {preset_name} (choices: {', '.join(PRESETS)})")
        return 1
    if mode not in MODES:
        print(f"Error: Unknown mode: {mode} (choices: {', '.join(MODES)})")
        return 1
    path = find_settings()
    if path is None:
        print("Error: GTA V's settings.xml doesn't exist yet: launch the game once (metalrun run) and close it.")
        return 1
    ps = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
    if cache.is_exe_running(cache.GTA_EXE, ps):
        print("Error: GTA V is running: close it first (the game rewrites settings.xml when it exits).")
        return 1
    display = current_display()
    if display is None:
        print("Warning: Could not read the display: keeping the current resolution")
    elif display.notch and not retina_mode and fullscreen.engine_supports() is False:
        # Without the patch, "fullscreen" also covers the notch strip.
        display = replace(display, notch=False)
    try:
        new_xml, changes, missing = apply_preset(
            path.read_text(encoding="utf-8-sig"), settings_for(preset_name, mode, display, retina_mode)
        )
    except ET.ParseError as e:
        print(f"Error: settings.xml is not valid XML ({e}). Delete it and launch the game to regenerate it.")
        return 1
    print(f"settings.xml: {path}")
    print(
        f"Preset: {preset_name} ({PRESETS[preset_name].description}); mode {mode}"
        f"; {'Retina mode' if retina_mode else 'no Retina mode'}"
    )
    for c in changes:
        print(f"  {c}")
    if missing:
        print(f"Not present in this file (skipped): {', '.join(missing)}")
    if dry_run:
        print("(--dry-run: nothing was written)")
        return 0
    if not fullscreen.ensure(native=mode == MODE_FULLSCREEN):
        return 1
    if not _ensure_retina(retina_mode):
        return 1
    if not changes:
        print("Already had these settings; nothing to change")
        return 0
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if not backup.exists():
        shutil.copy2(path, backup)
    path.write_text(new_xml, encoding="utf-8")
    print(f"Preset '{preset_name}' applied ({len(changes)} changes). Original in {backup.name}")
    return 0


def _ensure_retina(on: bool) -> bool:
    changed = retina.ensure(on)
    if changed is None:
        print("Error: Could not write Retina mode to the Wine registry")
        return False
    if changed:
        print("Retina mode on: Windows sees the real pixels of the display" if on else "Retina mode off")
        if on:
            print("With Retina the mouse may feel faster in game: adjust the sensitivity in Settings > Mouse")
        if steam.is_running():
            print("Steam has to restart to pick it up: metalrun run --restart (the shortcut app does it)")
    return True


def restore() -> int:
    path = find_settings()
    backup = path.with_name(path.name + BACKUP_SUFFIX) if path else None
    if not backup or not backup.exists():
        print("There is no copy of the original settings.xml")
        return 0
    shutil.copy2(backup, path)
    print("Original settings.xml restored")
    return 0
