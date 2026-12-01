"""`metalrun doctor`: verificacion de requisitos (Fase 0)."""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

OK, WARN, FAIL = "ok", "warn", "fail"
ICONS = {OK: "✅", WARN: "⚠️ ", FAIL: "❌"}

GIB = 1024**3
# GTA V Legacy ~110 GB + Steam + prefijo de Wine + margen para updates.
NEEDED_BYTES = 130 * GIB

# Sistemas de archivos sin symlinks/permisos Unix: Wine no funciona bien encima.
NON_UNIX_FS = {"exfat", "msdos", "ntfs", "fat32"}
UNIX_FS = {"apfs", "hfs"}

GPTK_GLOB = "Game_Porting_Toolkit*.dmg"


@dataclass
class Check:
    name: str
    status: str
    detail: str
    hint: str = ""


def _run(cmd: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


# --- Checks del sistema -------------------------------------------------------


def check_apple_silicon() -> Check:
    # Se usa sysctl y no platform.machine(): bajo Rosetta este ultimo devuelve x86_64.
    res = _run(["sysctl", "-n", "hw.optional.arm64"])
    if res.returncode == 0 and res.stdout.strip() == "1":
        chip = _run(["sysctl", "-n", "machdep.cpu.brand_string"]).stdout.strip()
        mem = _run(["sysctl", "-n", "hw.memsize"]).stdout.strip()
        mem_gb = int(mem) // GIB if mem.isdigit() else "?"
        return Check("Apple Silicon", OK, f"{chip}, {mem_gb} GB RAM")
    return Check("Apple Silicon", FAIL, "No es un Mac Apple Silicon", "D3DMetal requiere Apple Silicon.")


def check_rosetta() -> Check:
    res = _run(["arch", "-x86_64", "/usr/bin/true"])
    if res.returncode == 0:
        return Check("Rosetta 2", OK, "Instalado")
    return Check(
        "Rosetta 2", FAIL, "No instalado", "Instalar con: softwareupdate --install-rosetta --agree-to-license"
    )


def check_clt() -> Check:
    res = _run(["xcode-select", "-p"])
    if res.returncode == 0:
        return Check("Xcode CLT", OK, res.stdout.strip())
    return Check("Xcode CLT", FAIL, "No instalado", "Instalar con: xcode-select --install")


def check_homebrew() -> Check:
    brew = shutil.which("brew")
    if brew:
        return Check("Homebrew", OK, brew)
    return Check("Homebrew", WARN, "No encontrado", "Se usara para instalar Wine en la Fase 1: https://brew.sh")


def check_mingw() -> Check:
    cc = shutil.which("x86_64-w64-mingw32-gcc")
    if cc:
        return Check("mingw-w64", OK, cc)
    return Check(
        "mingw-w64", WARN, "No encontrado (opcional)", "Necesario para `engine probe`: brew install mingw-w64"
    )


def find_gptk(search_dirs: Iterable[Path]) -> Optional[Path]:
    """Devuelve el .dmg de GPTK mas reciente (por fecha de modificacion) o None."""
    found: List[Path] = []
    for d in search_dirs:
        if d.is_dir():
            found.extend(p for p in d.glob(GPTK_GLOB) if p.is_file())
    if not found:
        return None
    return max(found, key=lambda p: p.stat().st_mtime)


def check_gptk(search_dirs: Optional[Iterable[Path]] = None) -> Check:
    home = Path.home()
    dirs = list(search_dirs) if search_dirs is not None else [home / "Downloads", home / "Desktop"]
    dmg = find_gptk(dirs)
    if dmg:
        size_mb = dmg.stat().st_size // (1024 * 1024)
        return Check("Game Porting Toolkit", OK, f"{dmg} ({size_mb} MB)")
    return Check(
        "Game Porting Toolkit",
        FAIL,
        "No se encontro Game_Porting_Toolkit*.dmg",
        "Descargarlo con tu Apple ID en https://developer.apple.com/download/all/ (buscar 'Game Porting Toolkit').",
    )


# --- Checks de disco ----------------------------------------------------------


def mount_point(path: Path) -> Path:
    p = path.resolve()
    while not os.path.ismount(p):
        p = p.parent
    return p


def diskutil_info(mount: Path) -> dict:
    res = subprocess.run(["diskutil", "info", "-plist", str(mount)], capture_output=True)
    if res.returncode != 0:
        return {}
    return plistlib.loads(res.stdout)


def list_external_volumes(volumes_dir: Path = Path("/Volumes")) -> List[Path]:
    out = []
    for v in sorted(volumes_dir.iterdir()):
        if not os.path.ismount(v):
            continue
        info = diskutil_info(v)
        if info.get("Internal") is False and info.get("BusProtocol") != "Disk Image":
            out.append(v)
    return out


def evaluate_volume(
    label: str, fs_type: str, protocol: str, free_bytes: int, needed: int = NEEDED_BYTES
) -> List[Check]:
    """Evalua un volumen destino. Funcion pura: testeable sin hardware."""
    checks: List[Check] = []
    fs = (fs_type or "").lower()
    free_gb = free_bytes / GIB

    if free_bytes >= needed:
        checks.append(Check(f"{label}: espacio", OK, f"{free_gb:.0f} GB libres"))
    else:
        checks.append(
            Check(
                f"{label}: espacio",
                FAIL,
                f"{free_gb:.0f} GB libres, se necesitan {needed / GIB:.0f} GB",
                "Liberar espacio o elegir otro disco con --disk.",
            )
        )

    if fs in UNIX_FS:
        checks.append(Check(f"{label}: formato", OK, fs_type))
    elif fs in NON_UNIX_FS:
        checks.append(
            Check(
                f"{label}: formato",
                WARN,
                f"{fs_type}: sin symlinks ni permisos Unix",
                "metalrun creara una imagen APFS (metalrun.sparsebundle) dentro del disco. No se borra nada.",
            )
        )
    else:
        checks.append(Check(f"{label}: formato", WARN, f"{fs_type or 'desconocido'}: no probado"))

    checks.append(Check(f"{label}: conexion", OK, protocol or "desconocida"))
    return checks


def check_disk(path: Path) -> List[Check]:
    mount = mount_point(path)
    info = diskutil_info(mount)
    free = shutil.disk_usage(mount).free
    return evaluate_volume(
        label=str(mount),
        fs_type=info.get("FilesystemType", ""),
        protocol=info.get("BusProtocol", ""),
        free_bytes=free,
    )


def check_disks(disk: Optional[str]) -> List[Check]:
    if disk:
        path = Path(disk).expanduser()
        if not path.exists():
            return [Check("Disco destino", FAIL, f"{path} no existe")]
        return check_disk(path)

    externals = list_external_volumes()
    if not externals:
        return [
            Check(
                "Disco externo",
                FAIL,
                "No hay discos externos montados",
                "Conectar el SSD (idealmente directo al Mac) o pasar --disk RUTA.",
            )
        ]
    checks: List[Check] = []
    for v in externals:
        checks.extend(check_disk(v))
    return checks


# --- Salida -------------------------------------------------------------------


def format_check(c: Check) -> str:
    line = f"{ICONS[c.status]} {c.name}: {c.detail}"
    if c.hint and c.status != OK:
        line += f"\n     -> {c.hint}"
    return line


def exit_code(checks: Iterable[Check]) -> int:
    return 1 if any(c.status == FAIL for c in checks) else 0


def run(disk: Optional[str] = None) -> int:
    checks = [check_apple_silicon(), check_rosetta(), check_clt(), check_homebrew(), check_mingw(), check_gptk()]
    checks.extend(check_disks(disk))

    print("metalrun doctor - Fase 0\n")
    for c in checks:
        print(format_check(c))

    code = exit_code(checks)
    fails = sum(c.status == FAIL for c in checks)
    warns = sum(c.status == WARN for c in checks)
    print()
    if code == 0:
        print(f"Listo para la Fase 1 ({warns} advertencia(s)).")
    else:
        print(f"Faltan requisitos: {fails} error(es), {warns} advertencia(s).")
    return code
