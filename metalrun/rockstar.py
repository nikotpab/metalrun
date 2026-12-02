"""Arreglo del Rockstar Games Launcher con D3DMetal.

El launcher (Launcher.exe 1.0.110+) dibuja su ventana con Direct2D sobre un dispositivo D3D10.1.
D3DMetal no implementa D3D10, asi que con sus d3d11/dxgi el launcher muestra "The Rockstar Games
Launcher failed to initialize!" y GTA V no arranca ("Unable to launch game").

Solucion (la misma que aplica Whisky 3.10.2, frankea/Whisky#382):
- Copiar el d3d11.dll y dxgi.dll propios de Wine (los que D3DMetal reemplazo; metalrun guarda el
  original al instalar D3DMetal) a system32 del prefijo como DLL *nativas*: se borra la marca
  "Wine builtin DLL" para que el cargador no las cambie por las de lib/wine (D3DMetal).
- Global: d3d11/dxgi = builtin, para que todo lo demas (Steam, GTA5.exe) siga en D3DMetal.
- Solo Launcher.exe: d3d11/dxgi = native,builtin (las de Wine), renderer OpenGL de wined3d
  (con Vulkan/MoltenVK el launcher se cae) y sin d3d12/nvapi.

El juego no cambia: GTA5.exe usa D3DMetal como siempre.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from metalrun import engine, steam, wine

BUILTIN_MARKER = b"Wine builtin DLL"
MARKER_OFFSET = 0x40
WINE_D3D_DLLS = ("d3d11", "dxgi")
BACKUP_SUFFIX = ".metalrun-builtin"
LAUNCHER_EXE = "Launcher.exe"

GLOBAL_KEY = r"Software\Wine\DllOverrides"
APP_KEY = r"Software\Wine\AppDefaults" + "\\" + LAUNCHER_EXE
APP_DLL_KEY = APP_KEY + r"\DllOverrides"
APP_D3D_KEY = APP_KEY + r"\Direct3D"

# (clave bajo HKCU, valor, dato). "" desactiva la DLL.
REGISTRY: List[Tuple[str, str, str]] = [
    (GLOBAL_KEY, "d3d11", "builtin"),
    (GLOBAL_KEY, "dxgi", "builtin"),
    (APP_DLL_KEY, "d3d11", "native,builtin"),
    (APP_DLL_KEY, "dxgi", "native,builtin"),
    (APP_DLL_KEY, "d3d10core", "builtin"),
    (APP_DLL_KEY, "d3d12", ""),
    (APP_DLL_KEY, "nvapi", ""),
    (APP_DLL_KEY, "nvapi64", ""),
    (APP_DLL_KEY, "nvngx", ""),
    (APP_D3D_KEY, "renderer", "gl"),
]


# --- Funciones puras -----------------------------------------------------------


def has_builtin_marker(data: bytes) -> bool:
    return data[MARKER_OFFSET : MARKER_OFFSET + len(BUILTIN_MARKER)] == BUILTIN_MARKER


def strip_builtin_marker(data: bytes) -> bytes:
    """Convierte una DLL builtin de Wine en 'nativa' para el cargador (borra la marca)."""
    if not data.startswith(b"MZ") or not has_builtin_marker(data):
        raise ValueError("no es una DLL builtin de Wine")
    out = bytearray(data)
    out[MARKER_OFFSET : MARKER_OFFSET + len(BUILTIN_MARKER)] = b"\0" * len(BUILTIN_MARKER)
    return bytes(out)


def _reg_key_header(key: str) -> str:
    return "[" + key.replace("\\", "\\\\") + "]"


def parse_reg_section(reg_text: str, key: str) -> Dict[str, str]:
    """Valores de cadena de una clave en user.reg (formato de Wine). {} si no existe."""
    header = _reg_key_header(key).lower()
    values: Dict[str, str] = {}
    inside = False
    for line in reg_text.splitlines():
        if line.startswith("["):
            inside = line.lower().split("]")[0] + "]" == header
            continue
        if inside:
            m = re.match(r'^"((?:[^"\\]|\\.)*)"="((?:[^"\\]|\\.)*)"$', line)
            if m:
                values[m.group(1).lower()] = m.group(2).replace("\\\\", "\\")
    return values


def missing_registry(reg_text: str) -> List[Tuple[str, str, str]]:
    sections: Dict[str, Dict[str, str]] = {}
    out = []
    for key, name, data in REGISTRY:
        vals = sections.setdefault(key, parse_reg_section(reg_text, key))
        if vals.get(name.lower()) != data:
            out.append((key, name, data))
    return out


def reg_file(entries: List[Tuple[str, str, str]]) -> str:
    lines = ["REGEDIT4", ""]
    current = None
    for key, name, data in entries:
        if key != current:
            if current is not None:
                lines.append("")
            lines.append("[HKEY_CURRENT_USER\\" + key + "]")
            current = key
        lines.append(f'"{name}"="{data}"')
    return "\n".join(lines) + "\n"


# --- Operaciones ---------------------------------------------------------------


def original_dir() -> Path:
    """DLL de Wine que D3DMetal reemplazo (guardadas por `engine update-d3dmetal`)."""
    return engine.backup_root() / engine.ORIGINAL / "wine" / "x86_64-windows"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def needed() -> bool:
    """Solo hace falta si el motor tiene D3DMetal (sus d3d11/dxgi no saben hacer D3D10)."""
    return all((original_dir() / f"{n}.dll").exists() for n in WINE_D3D_DLLS)


def _install_dlls(prefix: Path) -> List[str]:
    s32 = prefix / "drive_c" / "windows" / "system32"
    changed = []
    for name in WINE_D3D_DLLS:
        want = strip_builtin_marker((original_dir() / f"{name}.dll").read_bytes())
        dst = s32 / f"{name}.dll"
        if dst.exists() and _sha(dst.read_bytes()) == _sha(want):
            continue
        backup = s32 / f"{name}.dll{BACKUP_SUFFIX}"
        if dst.exists() and not backup.exists():
            shutil.copy2(dst, backup)
        tmp = dst.with_name(dst.name + ".metalrun-tmp")
        tmp.write_bytes(want)
        tmp.replace(dst)
        changed.append(name)
    return changed


def _import_registry(prefix: Path, entries: List[Tuple[str, str, str]]) -> bool:
    with tempfile.NamedTemporaryFile("w", suffix=".reg", delete=False, encoding="utf-8") as f:
        f.write(reg_file(entries))
        path = Path(f.name)
    try:
        res = wine.run(prefix, ["regedit", "/S", str(path)], timeout=120)
        return res.returncode == 0
    finally:
        path.unlink(missing_ok=True)


def ensure(prefix: Optional[Path] = None, quiet: bool = False) -> bool:
    """Aplica el arreglo si falta. Idempotente; True si quedo aplicado (o no hace falta)."""
    if not needed():
        return True
    prefix = prefix or steam.prefix()
    if prefix is None:
        return False
    changed = _install_dlls(prefix)
    user_reg = prefix / "user.reg"
    missing = missing_registry(user_reg.read_text(errors="replace") if user_reg.exists() else "")
    if missing and not _import_registry(prefix, missing):
        print("❌ No se pudo escribir el registro para el Rockstar Games Launcher")
        return False
    if (changed or missing) and not quiet:
        print("✅ Rockstar Games Launcher: Direct3D de Wine para el launcher (el juego sigue en D3DMetal)")
    return True


def undo(prefix: Optional[Path] = None) -> int:
    prefix = prefix or steam.prefix()
    if prefix is None:
        return 1
    s32 = prefix / "drive_c" / "windows" / "system32"
    for name in WINE_D3D_DLLS:
        backup = s32 / f"{name}.dll{BACKUP_SUFFIX}"
        if backup.exists():
            backup.replace(s32 / f"{name}.dll")
    lines = ["REGEDIT4", "", "[-HKEY_CURRENT_USER\\" + APP_KEY + "]", "", "[HKEY_CURRENT_USER\\" + GLOBAL_KEY + "]"]
    lines += [f'"{n}"=-' for n in WINE_D3D_DLLS]
    with tempfile.NamedTemporaryFile("w", suffix=".reg", delete=False, encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
        path = Path(f.name)
    try:
        res = wine.run(prefix, ["regedit", "/S", str(path)], timeout=120)
    finally:
        path.unlink(missing_ok=True)
    print("✅ Arreglo del Rockstar Games Launcher deshecho" if res.returncode == 0 else "❌ regedit fallo")
    return 0 if res.returncode == 0 else 1


def cmd(undo_fix: bool = False) -> int:
    if undo_fix:
        return undo()
    if not needed():
        print("ℹ️  El motor no tiene D3DMetal instalado: el launcher no necesita arreglo")
        return 0
    return 0 if ensure() else 1
