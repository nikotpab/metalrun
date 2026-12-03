"""`metalrun doctor`: requirements check."""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

OK, WARN, FAIL = "ok", "warn", "fail"
TAGS = {OK: "[ ok ]", WARN: "[warn]", FAIL: "[FAIL]"}

GIB = 1024**3
# GTA V Legacy ~110 GB + Steam + Wine prefix + room for updates.
NEEDED_BYTES = 130 * GIB

# File systems without symlinks/Unix permissions: Wine doesn't work well on top of them.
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


# --- System checks -----------------------------------------------------------------


def check_apple_silicon() -> Check:
    # sysctl rather than platform.machine(): under Rosetta the latter returns x86_64.
    res = _run(["sysctl", "-n", "hw.optional.arm64"])
    if res.returncode == 0 and res.stdout.strip() == "1":
        chip = _run(["sysctl", "-n", "machdep.cpu.brand_string"]).stdout.strip()
        mem = _run(["sysctl", "-n", "hw.memsize"]).stdout.strip()
        mem_gb = int(mem) // GIB if mem.isdigit() else "?"
        return Check("Apple Silicon", OK, f"{chip}, {mem_gb} GB RAM")
    return Check("Apple Silicon", FAIL, "Not an Apple Silicon Mac", "D3DMetal requires Apple Silicon.")


def check_rosetta() -> Check:
    res = _run(["arch", "-x86_64", "/usr/bin/true"])
    if res.returncode == 0:
        return Check("Rosetta 2", OK, "Installed")
    return Check(
        "Rosetta 2", FAIL, "Not installed", "Install it with: softwareupdate --install-rosetta --agree-to-license"
    )


def check_clt() -> Check:
    res = _run(["xcode-select", "-p"])
    if res.returncode == 0:
        return Check("Xcode CLT", OK, res.stdout.strip())
    return Check("Xcode CLT", FAIL, "Not installed", "Install it with: xcode-select --install")


def check_homebrew() -> Check:
    brew = shutil.which("brew")
    if brew:
        return Check("Homebrew", OK, brew)
    return Check("Homebrew", WARN, "Not found", "Needed to install the build dependencies: https://brew.sh")


def check_mingw() -> Check:
    cc = shutil.which("x86_64-w64-mingw32-gcc")
    if cc:
        return Check("mingw-w64", OK, cc)
    return Check(
        "mingw-w64", WARN, "Not found (optional)", "Needed for `engine probe`: brew install mingw-w64"
    )


def check_osslsigncode() -> Check:
    tool = shutil.which("osslsigncode")
    if tool:
        return Check("osslsigncode", OK, tool)
    return Check(
        "osslsigncode",
        WARN,
        "Not found",
        "Needed by `metalrun init` to verify the signature of Steam's installer: brew install osslsigncode",
    )


def find_gptk(search_dirs: Iterable[Path]) -> Optional[Path]:
    """Returns the most recent GPTK .dmg (by modification date) or None."""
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
        "Game_Porting_Toolkit*.dmg not found",
        "Download it with your Apple ID at https://developer.apple.com/download/all/ (search for 'Game Porting Toolkit').",
    )


# --- Disk checks -------------------------------------------------------------------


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
    """Evaluates a target volume. Pure function: testable without hardware."""
    checks: List[Check] = []
    fs = (fs_type or "").lower()
    free_gb = free_bytes / GIB

    if free_bytes >= needed:
        checks.append(Check(f"{label}: space", OK, f"{free_gb:.0f} GB free"))
    else:
        checks.append(
            Check(
                f"{label}: space",
                FAIL,
                f"{free_gb:.0f} GB free, {needed / GIB:.0f} GB needed",
                "Free up space or pick another disk with --disk.",
            )
        )

    if fs in UNIX_FS:
        checks.append(Check(f"{label}: format", OK, fs_type))
    elif fs in NON_UNIX_FS:
        checks.append(
            Check(
                f"{label}: format",
                WARN,
                f"{fs_type}: no symlinks or Unix permissions",
                "metalrun will create an APFS image (metalrun.sparsebundle) on the disk. Nothing is erased.",
            )
        )
    else:
        checks.append(Check(f"{label}: format", WARN, f"{fs_type or 'unknown'}: untested"))

    checks.append(Check(f"{label}: connection", OK, protocol or "unknown"))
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
            return [Check("Target disk", FAIL, f"{path} doesn't exist")]
        return check_disk(path)

    externals = list_external_volumes()
    if not externals:
        return [
            Check(
                "External disk",
                FAIL,
                "No external disks mounted",
                "Connect the SSD (ideally directly to the Mac) or pass --disk PATH.",
            )
        ]
    checks: List[Check] = []
    for v in externals:
        checks.extend(check_disk(v))
    return checks


# --- Output ------------------------------------------------------------------------


def format_check(c: Check) -> str:
    line = f"{TAGS[c.status]} {c.name}: {c.detail}"
    if c.hint and c.status != OK:
        line += f"\n       -> {c.hint}"
    return line


def exit_code(checks: Iterable[Check]) -> int:
    return 1 if any(c.status == FAIL for c in checks) else 0


def run(disk: Optional[str] = None) -> int:
    checks = [
        check_apple_silicon(),
        check_rosetta(),
        check_clt(),
        check_homebrew(),
        check_mingw(),
        check_osslsigncode(),
        check_gptk(),
    ]
    checks.extend(check_disks(disk))

    print("metalrun doctor - requirements\n")
    for c in checks:
        print(format_check(c))

    code = exit_code(checks)
    fails = sum(c.status == FAIL for c in checks)
    warns = sum(c.status == WARN for c in checks)
    print()
    if code == 0:
        print(f"Ready ({warns} warning(s)). Next: metalrun storage create --disk PATH")
    else:
        print(f"Missing requirements: {fails} error(s), {warns} warning(s).")
    return code
