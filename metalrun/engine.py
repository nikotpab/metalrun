"""Motor: Wine de Game Porting Toolkit (cask de Gcenx) + D3DMetal del GPTK del usuario.

El cask de Homebrew trae una version de D3DMetal que puede ser vieja. `engine update-d3dmetal`
toma las librerias del dmg del GPTK que el usuario descargo de Apple y las instala encima,
guardando copia de lo reemplazado. metalrun nunca redistribuye binarios de Apple.

Ojo: `lib/wine` contiene TODO Wine, no solo DirectX. Por eso aqui se sobrescriben solo los
archivos que trae el redist de Apple, nunca la carpeta completa.
"""

from __future__ import annotations

import plistlib
import shutil
import subprocess
import time
from pathlib import Path
from typing import List, Optional, Tuple

from metalrun import doctor, storage

APP = Path("/Applications/Game Porting Toolkit.app")
CASK = "gcenx/wine/game-porting-toolkit"
BACKUP_DIRNAME = ".metalrun-backup"
NESTED_DMG_GLOB = "Evaluation environment*.dmg"
D3DMETAL_INFO = Path("D3DMetal.framework/Versions/A/Resources/Info.plist")


def wine_lib(app: Path = APP) -> Path:
    return app / "Contents" / "Resources" / "wine" / "lib"


def wine_bin(app: Path = APP) -> Path:
    return app / "Contents" / "Resources" / "wine" / "bin" / "wine64"


# --- Funciones puras ----------------------------------------------------------


def read_d3dmetal_version(external_dir: Path) -> Optional[str]:
    info = external_dir / D3DMETAL_INFO
    if not info.exists():
        return None
    with info.open("rb") as f:
        return plistlib.load(f).get("CFBundleShortVersionString")


def plan_overlay(redist_lib: Path, target_lib: Path) -> Tuple[List[Path], List[Tuple[Path, Path]]]:
    """Calcula que reemplazar.

    Devuelve (dirs_a_reemplazar, archivos_a_copiar):
    - Cada entrada de redist/lib/external reemplaza completa su par en target/external.
    - Cada archivo de redist/lib/wine/<arch>/ se copia encima de target/wine/<arch>/,
      sin tocar el resto de Wine.
    """
    replace: List[Path] = []
    files: List[Tuple[Path, Path]] = []
    ext = redist_lib / "external"
    for entry in sorted(ext.iterdir()):
        if entry.name.startswith("."):
            continue
        replace.append(Path("external") / entry.name)
    wine = redist_lib / "wine"
    for arch in sorted(p for p in wine.iterdir() if p.is_dir()):
        for f in sorted(arch.iterdir()):
            if f.is_file() and not f.name.startswith("."):
                rel = Path("wine") / arch.name / f.name
                files.append((f, target_lib / rel))
    return replace, files


def validate_redist(redist_lib: Path) -> Optional[str]:
    """None si el redist tiene la estructura esperada; si no, el motivo."""
    if not (redist_lib / "external" / "D3DMetal.framework").is_dir():
        return f"falta external/D3DMetal.framework en {redist_lib}"
    if not (redist_lib / "wine").is_dir():
        return f"falta wine/ en {redist_lib}"
    return None


# --- Operaciones ---------------------------------------------------------------


def original_backup(lib: Path) -> Optional[Path]:
    root = lib / BACKUP_DIRNAME
    backups = [p for p in root.glob("d3dmetal-*") if p.is_dir()] if root.exists() else []
    return min(backups, key=lambda p: p.stat().st_mtime) if backups else None


def _ditto(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ditto", str(src), str(dst)], check=True)


def _attach_readonly(dmg: Path) -> Path:
    res = subprocess.run(
        ["hdiutil", "attach", "-readonly", "-nobrowse", "-plist", str(dmg)],
        capture_output=True,
        stdin=subprocess.DEVNULL,
    )
    if res.returncode != 0:
        raise RuntimeError(f"no se pudo montar {dmg.name}: {res.stderr.decode().strip()}")
    mp = storage.parse_attach_plist(res.stdout)
    if not mp:
        raise RuntimeError(f"{dmg.name} no devolvio punto de montaje")
    return mp


def _detach(mp: Path, attempts: int = 5, delay: float = 1.0) -> None:
    # El dmg interno vive dentro del externo: tras expulsar el interno, el externo puede seguir
    # ocupado un momento. `hdiutil detach` esta obsoleto desde macOS 27; se usa `diskutil eject`.
    for i in range(attempts):
        if subprocess.run(["diskutil", "eject", str(mp)], capture_output=True).returncode == 0:
            return
        if not mp.exists():
            return
        time.sleep(delay)
    print(f"⚠️  No se pudo expulsar {mp}. Expulsalo a mano desde el Finder.")


def apply_overlay(redist_lib: Path, app: Path = APP) -> str:
    """Instala D3DMetal desde `redist_lib` en la app. Devuelve la version instalada."""
    err = validate_redist(redist_lib)
    if err:
        raise RuntimeError(err)
    lib = wine_lib(app)
    old_ver = read_d3dmetal_version(lib / "external") or "desconocida"
    new_ver = read_d3dmetal_version(redist_lib / "external") or "desconocida"
    replace, files = plan_overlay(redist_lib, lib)

    # Copia de seguridad solo la primera vez: conserva siempre la version original del cask,
    # aunque se reinstale o se actualice varias veces.
    backup = lib / BACKUP_DIRNAME / f"d3dmetal-{old_ver}"
    if original_backup(lib) is None:
        for rel in replace:
            if (lib / rel).exists():
                _ditto(lib / rel, backup / rel)
        for _, dst in files:
            if dst.exists():
                _ditto(dst, backup / dst.relative_to(lib))

    for rel in replace:
        dst = lib / rel
        if dst.is_dir():
            shutil.rmtree(dst)
        elif dst.exists():
            dst.unlink()
        _ditto(redist_lib / rel, dst)
    for src, dst in files:
        _ditto(src, dst)

    # Igual que el postflight del cask: re-firma ad-hoc tras modificar el bundle.
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", str(app)], check=True, capture_output=True)
    return new_ver


def update_d3dmetal(dmg: Optional[str] = None) -> int:
    if not wine_bin().exists():
        print(f"❌ No esta instalado el motor. Ejecuta: brew install --cask {CASK}")
        return 1
    if dmg:
        dmg_path: Optional[Path] = Path(dmg).expanduser()
    else:
        home = Path.home()
        dmg_path = doctor.find_gptk([home / "Downloads", home / "Desktop"])
    if not dmg_path or not dmg_path.exists():
        print("❌ No se encontro el dmg del Game Porting Toolkit. Usa --dmg RUTA.")
        return 1

    mounts: List[Path] = []
    try:
        outer = _attach_readonly(dmg_path)
        mounts.append(outer)
        nested = sorted(outer.glob(NESTED_DMG_GLOB))
        if nested:
            inner = _attach_readonly(nested[-1])
            mounts.append(inner)
            redist = inner / "redist" / "lib"
        else:
            # Versiones viejas del GPTK traen el redist directamente en el dmg principal.
            redist = outer / "redist" / "lib"
        before = read_d3dmetal_version(wine_lib() / "external")
        print(f"Instalando D3DMetal desde {dmg_path.name} (actual: {before})...")
        ver = apply_overlay(redist)
    except (RuntimeError, subprocess.CalledProcessError) as e:
        print(f"❌ {e}")
        return 1
    finally:
        for mp in reversed(mounts):
            _detach(mp)
    print(f"✅ D3DMetal {ver} instalado. Copia de la version anterior en {wine_lib() / BACKUP_DIRNAME}")
    return 0


def restore() -> int:
    lib = wine_lib()
    backup = original_backup(lib)
    if backup is None:
        print("ℹ️  No hay copia de seguridad que restaurar")
        return 0
    for item in sorted(backup.rglob("*")):
        rel = item.relative_to(backup)
        # Directorios de primer nivel bajo external/ se restauran completos.
        if len(rel.parts) == 2 and rel.parts[0] == "external":
            dst = lib / rel
            if dst.is_dir():
                shutil.rmtree(dst)
            elif dst.exists():
                dst.unlink()
            _ditto(item, dst)
        elif rel.parts[0] == "wine" and item.is_file():
            _ditto(item, lib / rel)
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", str(APP)], check=True, capture_output=True)
    print(f"✅ Restaurado D3DMetal desde {backup.name}")
    return 0


def status() -> int:
    wb = wine_bin()
    if not wb.exists():
        print(f"❌ Motor no instalado. Ejecuta: brew install --cask {CASK}")
        return 1
    ver = subprocess.run([str(wb), "--version"], capture_output=True, text=True).stdout.strip()
    print(f"Wine: {ver} ({wb})")
    print(f"D3DMetal: {read_d3dmetal_version(wine_lib() / 'external') or 'no encontrado'}")
    root = wine_lib() / BACKUP_DIRNAME
    backups = [p.name for p in sorted(root.glob('d3dmetal-*'))] if root.exists() else []
    print(f"Copias de seguridad: {', '.join(backups) if backups else 'ninguna'}")
    return 0
