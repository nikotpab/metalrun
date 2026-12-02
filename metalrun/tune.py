"""`metalrun tune`: ajustes de GTA V (settings.xml) pensados para Mac con D3DMetal.

GTA V crea `Documents/Rockstar Games/GTA V/settings.xml` en el primer arranque. tune solo cambia
nodos que YA existen en ese archivo (nunca inventa nodos) y guarda una copia del original.

Criterios:
- Modo Retina de Wine (por defecto, ver retina.py). Sin el, Windows ve el escritorio en puntos
  (1280x832 en un MacBook Air de 13"): aunque settings.xml pida 2560x1600, GTA entrega cuadros del
  tamano de su ventana en puntos y macOS duplica cada pixel (dientes de sierra). Con Retina la
  ventana mide los pixeles reales y el juego, la interfaz y el texto se dibujan a esa resolucion.
- Escalado de cuadro de GTA (SamplingMode) segun el preset, medido con el benchmark del juego en
  un MacBook Air M5 a 60 FPS: `equilibrado` dibuja el mundo 3D a la mitad (los mismos pixeles que
  sin Retina, mismo rendimiento) y GTA lo agranda suave, sin bloques, con menus y HUD nitidos;
  `calidad` lo dibuja a resolucion nativa (la imagen mas nitida, pero en escenas pesadas baja de
  60 FPS).
- Pantalla completa a la resolucion nativa del panel (por defecto). Ademas tune activa para
  GTA5.exe la pantalla completa nativa de macOS (ver fullscreen.py): Space propio, sin barra de
  menu, Dock ni cursor de macOS encima, con los gestos y las demas pantallas funcionando.
  `--pantalla ventana` usa ventana sin bordes al tamano del escritorio, sin Space propio.
- Con Retina la ventana del juego tiene que cubrir la pantalla entera para entrar en su Space:
  resolucion nativa completa (2560x1664), que macOS muestra escalada debajo del notch. Sin Retina,
  en Macs con notch tune usa el modo 16:10 de esa zona (p. ej. 2560x1600).
- VSync activado: sin el, los fotogramas no van alineados al refresco de la pantalla y hay
  saltos aunque el juego vaya a 60 FPS.
- `configSource` pasa a SMC_USER: con SMC_AUTO el juego puede volver a autodetectar (con D3DMetal
  ve una "AMD Compatibility Mode" y elige ajustes de PC modesto) y pisar estos valores.
- DirectX 11, FXAA en vez de MSAA (MSAA es caro en el renderer diferido de GTA), filtrado
  anisotropico x16 (barato en GPUs de Apple), sombras suaves y sin desenfoque de movimiento.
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

Setting = Tuple[str, str]  # (seccion, nodo)
Size = Tuple[int, int]

PANTALLA_COMPLETA = "completa"
PANTALLA_VENTANA = "ventana"
PANTALLAS = (PANTALLA_COMPLETA, PANTALLA_VENTANA)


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


# SamplingMode de settings.xml (escalado de cuadro del menu de GTA): indice de
# Off, 1/2, 2/3, 3/4, 5/6, 5/4, 3/2, 7/4, 2/1, 5/2.
SAMPLING_NATIVE = "0"
SAMPLING_HALF = "1"


@dataclass(frozen=True)
class Preset:
    graphics: Dict[Setting, str]
    resolution: str  # "nativa" (pixeles del panel) o "escritorio" (puntos), sin modo Retina
    description: str
    retina_sampling: str  # escalado del mundo 3D con modo Retina


PRESETS: Dict[str, Preset] = {
    "calidad": Preset(
        _quality(2, 2, 2, 2, 2, 2, 2, 1, 2, 2, 0.6, 0.8),
        "nativa",
        "Mundo 3D a resolucion nativa y efectos altos: la imagen mas nitida; en escenas pesadas baja de 60 FPS",
        SAMPLING_NATIVE,
    ),
    "equilibrado": Preset(
        _quality(2, 1, 2, 1, 1, 1, 1, 0, 1, 1, 0.3, 0.6),
        "nativa",
        "Menus, HUD y texto a resolucion nativa, mundo 3D a la mitad y efectos medios: 60 FPS (por defecto)",
        SAMPLING_HALF,
    ),
    "rendimiento": Preset(
        _quality(1, 0, 1, 1, 0, 0, 0, 0, 0, 0, 0.0, 0.3),
        "escritorio",
        "Mundo 3D a la mitad y efectos bajos: maxima fluidez",
        SAMPLING_HALF,
    ),
}
DEFAULT_PRESET = "equilibrado"


# --- Pantalla ------------------------------------------------------------------


@dataclass(frozen=True)
class Display:
    native: Size  # pixeles reales del panel (p. ej. 2560x1664)
    desktop: Size  # escritorio en puntos, lo que ve Wine sin modo Retina (p. ej. 1470x956)
    refresh: int
    notch: bool = False  # franja de la camara arriba: la pantalla completa nativa queda debajo


def _size(text: str) -> Optional[Size]:
    m = re.search(r"(\d+)\s*x\s*(\d+)", text or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def parse_display(profiler_json: str) -> Optional[Display]:
    """Pantalla principal a partir de `system_profiler -json SPDisplaysDataType`."""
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


# Margen superior seguro de la pantalla principal (la de la barra de menu), en puntos: > 0 con notch.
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
    """Modo 16:10 al ancho completo, el que macOS ofrece debajo del notch (2560x1664 -> 2560x1600)."""
    w, h = size
    return (w, min(h, w * 10 // 16))


def video_settings(
    display: Optional[Display], pantalla: str, resolution: str, retina_mode: bool = False
) -> Dict[Setting, str]:
    v = "video"
    out: Dict[Setting, str] = {
        (v, "Windowed"): "0" if pantalla == PANTALLA_COMPLETA else "2",
        (v, "VSync"): "1",
    }
    if display is None:
        return out
    if retina_mode:
        # El escritorio de Windows mide los pixeles reales. La ventana del juego toma el tamano del
        # modo y tiene que cubrir la pantalla entera para entrar en su Space (con notch, macOS la
        # muestra escalada debajo de la camara): nada de modos 16:10.
        out[(v, "ScreenWidth")], out[(v, "ScreenHeight")] = map(str, display.native)
        out[(v, "RefreshRate")] = str(display.refresh)
        return out
    if pantalla == PANTALLA_COMPLETA and resolution == "nativa":
        w, h = display.native
    else:
        # Sin bordes, GTA usa el tamano del escritorio; en completa "escritorio" = modo en puntos.
        w, h = display.desktop
    if pantalla == PANTALLA_COMPLETA and display.notch:
        w, h = below_notch((w, h))
    out[(v, "ScreenWidth")] = str(w)
    out[(v, "ScreenHeight")] = str(h)
    out[(v, "RefreshRate")] = str(display.refresh)
    return out


# --- Funciones puras -----------------------------------------------------------


def settings_for(
    preset: str, pantalla: str, display: Optional[Display], retina_mode: bool = False
) -> Dict[Setting, str]:
    p = PRESETS[preset]
    out = {**video_settings(display, pantalla, p.resolution, retina_mode), **p.graphics}
    if retina_mode:
        out[("graphics", "SamplingMode")] = p.retina_sampling
    return out


def apply_preset(xml_text: str, preset: Dict[Setting, str]) -> Tuple[str, List[str], List[str]]:
    """Aplica `preset` a un settings.xml. Devuelve (xml nuevo, cambios, nodos inexistentes)."""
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


# --- Operaciones ---------------------------------------------------------------


def find_settings() -> Optional[Path]:
    pfx = steam.prefix()
    if pfx is None:
        return None
    users = pfx / "drive_c" / "users"
    found = sorted(users.glob(f"*/{SETTINGS_REL}")) if users.exists() else []
    return found[0] if found else None


def tune(
    preset_name: str = DEFAULT_PRESET, pantalla: str = PANTALLA_COMPLETA, dry_run: bool = False, retina_mode: bool = True
) -> int:
    if preset_name not in PRESETS:
        print(f"❌ Preset desconocido: {preset_name} (opciones: {', '.join(PRESETS)})")
        return 1
    if pantalla not in PANTALLAS:
        print(f"❌ Pantalla desconocida: {pantalla} (opciones: {', '.join(PANTALLAS)})")
        return 1
    path = find_settings()
    if path is None:
        print("❌ No existe settings.xml de GTA V todavia: abre el juego una vez (metalrun run) y cierralo.")
        return 1
    ps = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
    if cache.is_exe_running(cache.GTA_EXE, ps):
        print("❌ GTA V esta abierto: cierralo antes (el juego reescribe settings.xml al salir).")
        return 1
    display = current_display()
    if display is None:
        print("⚠️  No se pudo leer la pantalla: se deja la resolucion actual")
    elif display.notch and not retina_mode and fullscreen.engine_supports() is False:
        # Sin el parche, la "pantalla completa" cubre tambien la franja del notch.
        display = replace(display, notch=False)
    try:
        new_xml, changes, missing = apply_preset(
            path.read_text(encoding="utf-8-sig"), settings_for(preset_name, pantalla, display, retina_mode)
        )
    except ET.ParseError as e:
        print(f"❌ settings.xml no es XML valido ({e}). Borralo y abre el juego para regenerarlo.")
        return 1
    print(f"settings.xml: {path}")
    print(f"Preset: {preset_name} ({PRESETS[preset_name].description}); pantalla {pantalla}"
          f"; {'modo Retina' if retina_mode else 'sin modo Retina'}")
    for c in changes:
        print(f"  {c}")
    if missing:
        print(f"ℹ️  No existen en este archivo (se omiten): {', '.join(missing)}")
    if dry_run:
        print("(--dry-run: no se escribio nada)")
        return 0
    if not fullscreen.ensure(native=pantalla == PANTALLA_COMPLETA):
        return 1
    if not _ensure_retina(retina_mode):
        return 1
    if not changes:
        print("✅ Ya tenia estos ajustes; nada que cambiar")
        return 0
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if not backup.exists():
        shutil.copy2(path, backup)
    path.write_text(new_xml, encoding="utf-8")
    print(f"✅ Preset '{preset_name}' aplicado ({len(changes)} cambios). Original en {backup.name}")
    return 0


def _ensure_retina(on: bool) -> bool:
    changed = retina.ensure(on)
    if changed is None:
        print("❌ No se pudo escribir el modo Retina en el registro de Wine")
        return False
    if changed:
        print("✅ " + ("Modo Retina activado: Windows ve los pixeles reales de la pantalla"
                      if on else "Modo Retina desactivado"))
        if on:
            print("ℹ️  Con Retina el raton puede ir mas rapido en el juego: ajusta la sensibilidad en Ajustes > Raton")
        if steam.is_running():
            print("ℹ️  Steam tiene que reiniciarse para tomarlo: metalrun run --restart (la app de GTA V lo hace sola)")
    return True


def restore() -> int:
    path = find_settings()
    backup = path.with_name(path.name + BACKUP_SUFFIX) if path else None
    if not backup or not backup.exists():
        print("ℹ️  No hay copia del settings.xml original")
        return 0
    shutil.copy2(backup, path)
    print("✅ settings.xml original restaurado")
    return 0
