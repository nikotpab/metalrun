"""Almacenamiento del prefijo de Wine y del juego.

En discos APFS/HFS+ se usa una carpeta normal. En discos exFAT/NTFS (sin symlinks ni
permisos Unix) se crea una imagen APFS sparsebundle que crece segun el uso y se monta
al jugar. Nunca se reformatea el disco del usuario.
"""

from __future__ import annotations

import plistlib
import shutil
import subprocess
from pathlib import Path
from typing import List, Optional

from metalrun import config, doctor

VOLNAME = "metalrun"
BUNDLE_NAME = "metalrun.sparsebundle"
DIR_NAME = "metalrun"
DEFAULT_SIZE_GB = 250

MODE_IMAGE = "image"
MODE_DIR = "dir"


# --- Funciones puras (testeables sin hardware) ---------------------------------


def needs_image(fs_type: str) -> bool:
    return (fs_type or "").lower() not in doctor.UNIX_FS


def create_cmd(bundle: Path, size_gb: int) -> List[str]:
    # APFS case-insensitive (por defecto): Windows/Wine esperan nombres sin distinguir mayusculas.
    return [
        "hdiutil", "create",
        "-size", f"{size_gb}g",
        "-type", "SPARSEBUNDLE",
        "-fs", "APFS",
        "-volname", VOLNAME,
        "-quiet",
        str(bundle),
    ]


def attach_cmd(bundle: Path) -> List[str]:
    return ["hdiutil", "attach", "-plist", str(bundle)]


def detach_cmd(mount: Path, force: bool = False) -> List[str]:
    cmd = ["hdiutil", "detach", str(mount)]
    if force:
        cmd.append("-force")
    return cmd


def _mount_from_entities(entities: list) -> Optional[Path]:
    for ent in entities or []:
        mp = ent.get("mount-point")
        if mp:
            return Path(mp)
    return None


def parse_attach_plist(data: bytes) -> Optional[Path]:
    return _mount_from_entities(plistlib.loads(data).get("system-entities", []))


def parse_info_plist(data: bytes, bundle: Path) -> Optional[Path]:
    """Devuelve el punto de montaje de `bundle` si ya esta montado segun `hdiutil info -plist`."""
    target = str(bundle.resolve())
    for img in plistlib.loads(data).get("images", []):
        path = img.get("image-path", "")
        if path and str(Path(path).resolve()) == target:
            return _mount_from_entities(img.get("system-entities", []))
    return None


# --- Operaciones -------------------------------------------------------------


def _hdiutil(cmd: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True)


def mounted_at(bundle: Path) -> Optional[Path]:
    res = _hdiutil(["hdiutil", "info", "-plist"])
    if res.returncode != 0:
        return None
    return parse_info_plist(res.stdout, bundle)


def attach(bundle: Path) -> Path:
    if not bundle.exists():
        raise RuntimeError(f"No existe {bundle}. Esta conectado el disco?")
    already = mounted_at(bundle)
    if already:
        return already
    res = _hdiutil(attach_cmd(bundle))
    if res.returncode != 0:
        raise RuntimeError(f"hdiutil attach fallo: {res.stderr.decode().strip()}")
    mount = parse_attach_plist(res.stdout)
    if not mount:
        raise RuntimeError("hdiutil attach no devolvio punto de montaje")
    return mount


def create(disk: str, size_gb: int = DEFAULT_SIZE_GB) -> int:
    target = Path(disk).expanduser()
    if not target.exists():
        print(f"❌ {target} no existe")
        return 1
    mount = doctor.mount_point(target)
    fs_type = doctor.diskutil_info(mount).get("FilesystemType", "")
    free = shutil.disk_usage(mount).free

    if free < doctor.NEEDED_BYTES:
        print(f"❌ {mount}: {free / doctor.GIB:.0f} GB libres, se necesitan {doctor.NEEDED_BYTES / doctor.GIB:.0f} GB")
        return 1

    if not needs_image(fs_type):
        root = mount / DIR_NAME
        root.mkdir(exist_ok=True)
        config.save({**config.load(), "storage": {"mode": MODE_DIR, "root": str(root)}})
        print(f"✅ {fs_type}: se usa la carpeta {root} (no hace falta imagen)")
        return 0

    bundle = mount / BUNDLE_NAME
    if bundle.exists():
        print(f"ℹ️  Ya existe {bundle}, se reutiliza")
    else:
        print(f"Creando imagen APFS de hasta {size_gb} GB en {bundle} (crece segun el uso)...")
        res = _hdiutil(create_cmd(bundle, size_gb))
        if res.returncode != 0:
            print(f"❌ hdiutil create fallo: {res.stderr.decode().strip()}")
            return 1

    config.save({**config.load(), "storage": {"mode": MODE_IMAGE, "bundle": str(bundle)}})
    try:
        mp = attach(bundle)
    except RuntimeError as e:
        print(f"❌ {e}")
        return 1
    print(f"✅ Imagen lista y montada en {mp}")
    return 0


def _storage_cfg() -> Optional[dict]:
    st = config.load().get("storage")
    if not st:
        print("❌ No hay almacenamiento configurado. Ejecuta: metalrun storage create --disk RUTA")
    return st


def root() -> Optional[Path]:
    """Carpeta raiz lista para usar (monta la imagen si hace falta). None si no se pudo."""
    st = _storage_cfg()
    if not st:
        return None
    if st["mode"] == MODE_DIR:
        p = Path(st["root"])
        if not p.exists():
            print(f"❌ No existe {p}. Esta conectado el disco?")
            return None
        return p
    try:
        return attach(Path(st["bundle"]))
    except RuntimeError as e:
        print(f"❌ {e}")
        return None


def mount_cmd() -> int:
    r = root()
    if r is None:
        return 1
    print(f"✅ Montado en {r}")
    return 0


def unmount(force: bool = False) -> int:
    st = _storage_cfg()
    if not st:
        return 1
    if st["mode"] == MODE_DIR:
        print("ℹ️  Almacenamiento en carpeta: no hay nada que desmontar")
        return 0
    mp = mounted_at(Path(st["bundle"]))
    if not mp:
        print("ℹ️  La imagen no esta montada")
        return 0
    from metalrun import wine  # import tardio: wine -> engine -> storage

    busy = wine.servers_under(mp)
    if busy and not force:
        # Desmontar con Wine escribiendo en el prefijo puede dejar el registro o descargas a medias.
        print("❌ Wine sigue usando la imagen en: " + ", ".join(busy))
        print("   Cierra primero con: metalrun stop   (o usa --force bajo tu responsabilidad)")
        return 1
    res = _hdiutil(detach_cmd(mp, force))
    if res.returncode != 0:
        print(f"❌ No se pudo desmontar ({res.stderr.decode().strip()}). Cierra el juego/Steam o usa --force")
        return 1
    print(f"✅ Desmontado {mp}. Ya puedes expulsar el disco.")
    return 0


def status() -> int:
    st = _storage_cfg()
    if not st:
        return 1
    if st["mode"] == MODE_DIR:
        p = Path(st["root"])
        print(f"Modo: carpeta\nRuta: {p} ({'disponible' if p.exists() else 'NO disponible'})")
        return 0
    bundle = Path(st["bundle"])
    print("Modo: imagen APFS")
    print(f"Imagen: {bundle} ({'existe' if bundle.exists() else 'NO encontrada: disco desconectado?'})")
    mp = mounted_at(bundle) if bundle.exists() else None
    print(f"Montada: {mp if mp else 'no'}")
    if mp:
        u = shutil.disk_usage(mp)
        print(f"Uso: {u.used / doctor.GIB:.1f} GB usados, {u.free / doctor.GIB:.0f} GB libres dentro de la imagen")
    return 0
