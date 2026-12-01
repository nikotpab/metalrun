"""`metalrun tune`: ajustes de GTA V (settings.xml) pensados para Mac con D3DMetal.

GTA V crea `Documents/Rockstar Games/GTA V/settings.xml` en el primer arranque. tune solo cambia
nodos que YA existen en ese archivo (nunca inventa nodos) y guarda una copia del original.

Criterios:
- Ventana sin bordes (Windowed=2): en macOS la ventana la compone el sistema, asi que no hay
  tearing aunque VSync este apagado, y cambiar de app con Cmd+Tab no reconfigura la pantalla.
- VSync apagado: el tope de FPS lo pone metalrun run (D3DM_MAX_FPS) sin la latencia del VSync.
- DirectX 11, sin MSAA (FXAA en su lugar), sin teselacion y hierba en Normal: son los ajustes que
  mas cuestan en GPU con poca mejora visual.
"""

from __future__ import annotations

import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from metalrun import cache, steam

SETTINGS_REL = Path("Documents") / "Rockstar Games" / "GTA V" / "settings.xml"
BACKUP_SUFFIX = ".metalrun-original"

Setting = Tuple[str, str]  # (seccion, nodo)

COMMON: Dict[Setting, str] = {
    ("video", "Windowed"): "2",
    ("video", "VSync"): "0",
    ("graphics", "DX_Version"): "2",
    ("graphics", "MSAA"): "0",
    ("graphics", "ReflectionMSAA"): "0",
    ("graphics", "FXAA_Enabled"): "true",
    ("graphics", "TXAA_Enabled"): "false",
    ("graphics", "Tessellation"): "0",
    ("graphics", "GrassQuality"): "0",
    ("graphics", "UltraShadows_Enabled"): "false",
    ("graphics", "Shadow_LongShadows"): "false",
    ("graphics", "HdStreamingInFlight"): "false",
    ("graphics", "MaxLodScale"): "0.000000",
    ("graphics", "MotionBlurStrength"): "0.000000",
}

PRESETS: Dict[str, Dict[Setting, str]] = {
    "equilibrado": dict(COMMON),
    "rendimiento": {
        **COMMON,
        ("graphics", "SSAO"): "0",
        ("graphics", "PostFX"): "0",
        ("graphics", "ReflectionQuality"): "0",
        ("graphics", "WaterQuality"): "0",
        ("graphics", "ParticleQuality"): "0",
        ("graphics", "Shadow_SoftShadows"): "0",
        ("graphics", "AnisotropicFiltering"): "4",
    },
}
DEFAULT_PRESET = "equilibrado"


# --- Funciones puras -----------------------------------------------------------


def apply_preset(xml_text: str, preset: Dict[Setting, str]) -> Tuple[str, List[str], List[str]]:
    """Aplica `preset` a un settings.xml. Devuelve (xml nuevo, cambios, nodos inexistentes)."""
    root = ET.fromstring(xml_text)
    changes: List[str] = []
    missing: List[str] = []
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


def tune(preset_name: str = DEFAULT_PRESET, dry_run: bool = False) -> int:
    if preset_name not in PRESETS:
        print(f"❌ Preset desconocido: {preset_name} (opciones: {', '.join(PRESETS)})")
        return 1
    path = find_settings()
    if path is None:
        print("❌ No existe settings.xml de GTA V todavia: abre el juego una vez (metalrun run) y cierralo.")
        return 1
    ps = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
    if cache.is_exe_running(cache.GTA_EXE, ps):
        print("❌ GTA V esta abierto: cierralo antes (el juego reescribe settings.xml al salir).")
        return 1
    try:
        new_xml, changes, missing = apply_preset(path.read_text(encoding="utf-8-sig"), PRESETS[preset_name])
    except ET.ParseError as e:
        print(f"❌ settings.xml no es XML valido ({e}). Borralo y abre el juego para regenerarlo.")
        return 1
    print(f"settings.xml: {path}")
    for c in changes:
        print(f"  {c}")
    if missing:
        print(f"ℹ️  No existen en este archivo (se omiten): {', '.join(missing)}")
    if not changes:
        print("✅ Ya tenia estos ajustes; nada que cambiar")
        return 0
    if dry_run:
        print("(--dry-run: no se escribio nada)")
        return 0
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if not backup.exists():
        shutil.copy2(path, backup)
    path.write_text(new_xml, encoding="utf-8")
    print(f"✅ Preset '{preset_name}' aplicado ({len(changes)} cambios). Original en {backup.name}")
    return 0


def restore() -> int:
    path = find_settings()
    backup = path.with_name(path.name + BACKUP_SUFFIX) if path else None
    if not backup or not backup.exists():
        print("ℹ️  No hay copia del settings.xml original")
        return 0
    shutil.copy2(backup, path)
    print("✅ settings.xml original restaurado")
    return 0
