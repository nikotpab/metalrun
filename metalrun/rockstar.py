"""Rockstar Games Launcher fix for D3DMetal.

The launcher (Launcher.exe 1.0.110+) draws its window with Direct2D on top of a D3D10.1 device.
D3DMetal doesn't implement D3D10, so with its d3d11/dxgi the launcher shows "The Rockstar Games
Launcher failed to initialize!" and GTA V doesn't start ("Unable to launch game").

Fix (the same one Whisky 3.10.2 applies, frankea/Whisky#382):
- Copy Wine's own d3d11.dll and dxgi.dll (the ones D3DMetal replaced; metalrun keeps the original
  when it installs D3DMetal) to the prefix's system32 as *native* DLLs: the "Wine builtin DLL"
  marker is erased so the loader doesn't swap them for the ones in lib/wine (D3DMetal).
- Globally: d3d11/dxgi = builtin, so everything else (Steam, GTA5.exe) stays on D3DMetal.
- Launcher.exe only: d3d11/dxgi = native,builtin (Wine's), wined3d's OpenGL renderer (with
  Vulkan/MoltenVK the launcher crashes) and no d3d12/nvapi.

The game doesn't change: GTA5.exe uses D3DMetal as always.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import List, Optional

from metalrun import engine, registry, steam
from metalrun.registry import parse_section as parse_reg_section, reg_file  # noqa: F401 (public API)

BUILTIN_MARKER = b"Wine builtin DLL"
MARKER_OFFSET = 0x40
WINE_D3D_DLLS = ("d3d11", "dxgi")
BACKUP_SUFFIX = ".metalrun-builtin"
LAUNCHER_EXE = "Launcher.exe"

GLOBAL_KEY = r"Software\Wine\DllOverrides"
APP_KEY = r"Software\Wine\AppDefaults" + "\\" + LAUNCHER_EXE
APP_DLL_KEY = APP_KEY + r"\DllOverrides"
APP_D3D_KEY = APP_KEY + r"\Direct3D"

# (key under HKCU, value, data). "" disables the DLL.
REGISTRY: List[registry.Entry] = [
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


# --- Pure functions --------------------------------------------------------------


def has_builtin_marker(data: bytes) -> bool:
    return data[MARKER_OFFSET : MARKER_OFFSET + len(BUILTIN_MARKER)] == BUILTIN_MARKER


def strip_builtin_marker(data: bytes) -> bytes:
    """Turns a Wine builtin DLL into a 'native' one for the loader (erases the marker)."""
    if not data.startswith(b"MZ") or not has_builtin_marker(data):
        raise ValueError("not a Wine builtin DLL")
    out = bytearray(data)
    out[MARKER_OFFSET : MARKER_OFFSET + len(BUILTIN_MARKER)] = b"\0" * len(BUILTIN_MARKER)
    return bytes(out)


def missing_registry(reg_text: str) -> List[registry.Entry]:
    return registry.missing(REGISTRY, reg_text)


# --- Operations ------------------------------------------------------------------


def original_dir() -> Path:
    """Wine DLLs that D3DMetal replaced (kept by `engine update-d3dmetal`)."""
    return engine.backup_root() / engine.ORIGINAL / "wine" / "x86_64-windows"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def needed() -> bool:
    """Only needed when the engine has D3DMetal (its d3d11/dxgi can't do D3D10)."""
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


def ensure(prefix: Optional[Path] = None, quiet: bool = False) -> bool:
    """Applies the fix if missing. Idempotent; True if it is applied (or not needed)."""
    if not needed():
        return True
    prefix = prefix or steam.prefix()
    if prefix is None:
        return False
    changed = _install_dlls(prefix)
    written = registry.apply(prefix, REGISTRY)
    if written is None:
        print("Error: Could not write the registry for the Rockstar Games Launcher")
        return False
    if (changed or written) and not quiet:
        print("Rockstar Games Launcher: Wine's Direct3D for the launcher (the game stays on D3DMetal)")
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
    ok = registry.import_text(prefix, "\n".join(lines) + "\n")
    print("Rockstar Games Launcher fix undone" if ok else "Error: regedit failed")
    return 0 if ok else 1


def cmd(undo_fix: bool = False) -> int:
    if undo_fix:
        return undo()
    if not needed():
        print("The engine doesn't have D3DMetal installed: the launcher doesn't need the fix")
        return 0
    return 0 if ensure() else 1
