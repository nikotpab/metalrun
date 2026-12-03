"""Storage for the Wine prefix and the game.

On APFS/HFS+ disks a regular folder is used. On exFAT/NTFS disks (no symlinks or Unix
permissions) an APFS sparsebundle image is created that grows with use and is mounted when
playing. The user's disk is never reformatted.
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


# --- Pure functions (testable without hardware) -----------------------------------


def needs_image(fs_type: str) -> bool:
    return (fs_type or "").lower() not in doctor.UNIX_FS


def create_cmd(bundle: Path, size_gb: int) -> List[str]:
    # Case-insensitive APFS (the default): Windows/Wine expect case-insensitive names.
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
    """Returns `bundle`'s mount point if it is already mounted according to `hdiutil info -plist`."""
    target = str(bundle.resolve())
    for img in plistlib.loads(data).get("images", []):
        path = img.get("image-path", "")
        if path and str(Path(path).resolve()) == target:
            return _mount_from_entities(img.get("system-entities", []))
    return None


# --- Operations ------------------------------------------------------------------


def _hdiutil(cmd: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True)


def mounted_at(bundle: Path) -> Optional[Path]:
    res = _hdiutil(["hdiutil", "info", "-plist"])
    if res.returncode != 0:
        return None
    return parse_info_plist(res.stdout, bundle)


def attach(bundle: Path) -> Path:
    if not bundle.exists():
        raise RuntimeError(f"{bundle} doesn't exist. Is the disk connected?")
    already = mounted_at(bundle)
    if already:
        return already
    res = _hdiutil(attach_cmd(bundle))
    if res.returncode != 0:
        raise RuntimeError(f"hdiutil attach failed: {res.stderr.decode().strip()}")
    mount = parse_attach_plist(res.stdout)
    if not mount:
        raise RuntimeError("hdiutil attach returned no mount point")
    return mount


def create(disk: str, size_gb: int = DEFAULT_SIZE_GB) -> int:
    target = Path(disk).expanduser()
    if not target.exists():
        print(f"Error: {target} doesn't exist")
        return 1
    mount = doctor.mount_point(target)
    fs_type = doctor.diskutil_info(mount).get("FilesystemType", "")
    free = shutil.disk_usage(mount).free

    if free < doctor.NEEDED_BYTES:
        print(f"Error: {mount}: {free / doctor.GIB:.0f} GB free, {doctor.NEEDED_BYTES / doctor.GIB:.0f} GB needed")
        return 1

    if not needs_image(fs_type):
        root = mount / DIR_NAME
        root.mkdir(exist_ok=True)
        config.save({**config.load(), "storage": {"mode": MODE_DIR, "root": str(root)}})
        print(f"{fs_type}: using the folder {root} (no image needed)")
        return 0

    bundle = mount / BUNDLE_NAME
    if bundle.exists():
        print(f"{bundle} already exists, reusing it")
    else:
        print(f"Creating an APFS image of up to {size_gb} GB in {bundle} (it grows with use)...")
        res = _hdiutil(create_cmd(bundle, size_gb))
        if res.returncode != 0:
            print(f"Error: hdiutil create failed: {res.stderr.decode().strip()}")
            return 1

    config.save({**config.load(), "storage": {"mode": MODE_IMAGE, "bundle": str(bundle)}})
    try:
        mp = attach(bundle)
    except RuntimeError as e:
        print(f"Error: {e}")
        return 1
    print(f"Image ready and mounted at {mp}")
    return 0


def _storage_cfg() -> Optional[dict]:
    st = config.load().get("storage")
    if not st:
        print("Error: No storage configured. Run: metalrun storage create --disk PATH")
    return st


def root() -> Optional[Path]:
    """Root folder ready to use (mounts the image if needed). None if that failed."""
    st = _storage_cfg()
    if not st:
        return None
    if st["mode"] == MODE_DIR:
        p = Path(st["root"])
        if not p.exists():
            print(f"Error: {p} doesn't exist. Is the disk connected?")
            return None
        return p
    try:
        return attach(Path(st["bundle"]))
    except RuntimeError as e:
        print(f"Error: {e}")
        return None


def mount_cmd() -> int:
    r = root()
    if r is None:
        return 1
    print(f"Mounted at {r}")
    return 0


def unmount(force: bool = False) -> int:
    st = _storage_cfg()
    if not st:
        return 1
    if st["mode"] == MODE_DIR:
        print("Folder storage: nothing to unmount")
        return 0
    mp = mounted_at(Path(st["bundle"]))
    if not mp:
        print("The image is not mounted")
        return 0
    from metalrun import wine  # late import: wine -> engine -> storage

    busy = wine.servers_under(mp)
    if busy and not force:
        # Unmounting while Wine writes to the prefix can leave the registry or downloads half-written.
        print("Error: Wine is still using the image in: " + ", ".join(busy))
        print("   Close it first with: metalrun stop   (or use --force at your own risk)")
        return 1
    res = _hdiutil(detach_cmd(mp, force))
    if res.returncode != 0:
        print(f"Error: Could not unmount ({res.stderr.decode().strip()}). Close the game/Steam or use --force")
        return 1
    print(f"Unmounted {mp}. You can eject the disk now.")
    return 0


def status() -> int:
    st = _storage_cfg()
    if not st:
        return 1
    if st["mode"] == MODE_DIR:
        p = Path(st["root"])
        print(f"Mode: folder\nPath: {p} ({'available' if p.exists() else 'NOT available'})")
        return 0
    bundle = Path(st["bundle"])
    print("Mode: APFS image")
    print(f"Image: {bundle} ({'exists' if bundle.exists() else 'NOT found: disk disconnected?'})")
    mp = mounted_at(bundle) if bundle.exists() else None
    print(f"Mounted: {mp if mp else 'no'}")
    if mp:
        u = shutil.disk_usage(mp)
        print(f"Usage: {u.used / doctor.GIB:.1f} GB used, {u.free / doctor.GIB:.0f} GB free inside the image")
    return 0
