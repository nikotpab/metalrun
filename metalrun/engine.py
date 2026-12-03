"""Engine: Wine (built from CrossOver sources, or the Game Porting Toolkit cask by Gcenx) plus
D3DMetal from the user's own Game Porting Toolkit.

`engine update-d3dmetal` takes D3DMetal from the GPTK dmg the user downloaded from Apple and
installs it over the engine's Wine, keeping a backup. metalrun never redistributes Apple binaries.

Important details (learned testing on macOS 27):
- `lib/wine` contains ALL of Wine: only the entries shipped in the redist are replaced.
- In `wine/x86_64-unix/` the DirectX `.so` files are SYMLINKS to `../../external/libd3dshared.dylib`.
  That way `@loader_path` points to `external/` and D3DMetal.framework is found. If they are copied
  as regular files, D3DMetal doesn't load ("Failed to dlopen D3DMetal"). Symlinks must be kept.
- Not every D3DMetal version works with every Wine (4.0b3 doesn't work with the cask's Wine 7.7,
  cask 3.0-3). That's why every update is verified with `d3d11probe` and rolled back if it fails.
"""

from __future__ import annotations

import json
import os
import plistlib
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from metalrun import config, doctor, storage

APP = Path("/Applications/Game Porting Toolkit.app")
CASK = "gcenx/wine/game-porting-toolkit"
ORIGINAL = "original"
PENDING = "pending"
MANIFEST = "manifest.json"
NESTED_DMG_GLOB = "Evaluation environment*.dmg"
D3DMETAL_INFO = Path("D3DMetal.framework/Versions/A/Resources/Info.plist")

KIND_GPTK = "gptk"
KIND_CROSSOVER = "crossover"


@dataclass(frozen=True)
class Engine:
    """An installed Wine. `root` contains bin/ and lib/."""

    kind: str
    root: Path
    bundle: Optional[Path] = None  # .app to re-sign after modifying it (GPTK cask only)

    @property
    def lib(self) -> Path:
        return self.root / "lib"

    @property
    def bin(self) -> Path:
        # Wine 7.7 (GPTK) uses wine64; Wine >= 9 in wow64 mode uses a single `wine`.
        wine64 = self.root / "bin" / "wine64"
        return wine64 if wine64.exists() else self.root / "bin" / "wine"

    @property
    def wineserver(self) -> Path:
        return self.root / "bin" / "wineserver"

    @property
    def supports_msync(self) -> bool:
        # msync (mach ports) ships in the CrossOver sources; the cask's Wine 7.7 doesn't have it.
        return self.kind == KIND_CROSSOVER

    def env(self) -> dict:
        if self.kind == KIND_CROSSOVER:
            # x86_64 gnutls/freetype live in lib/ and Wine opens them by name (dlopen).
            return {"DYLD_FALLBACK_LIBRARY_PATH": f"{self.lib}:/usr/lib"}
        return {}


def gptk_engine(app: Path = APP) -> Engine:
    return Engine(KIND_GPTK, app / "Contents" / "Resources" / "wine", bundle=app)


def engines_dir() -> Path:
    return config.config_dir() / "engines"


def current() -> Engine:
    """Active engine from the config; the GPTK cask by default."""
    e = config.load().get("engine") or {}
    if e.get("kind") == KIND_CROSSOVER and e.get("root"):
        return Engine(KIND_CROSSOVER, Path(e["root"]))
    return gptk_engine()


def wine_lib() -> Path:
    return current().lib


def wine_bin() -> Path:
    return current().bin


def backup_root() -> Path:
    # Outside the bundle: inside it would break the codesign seal and `brew reinstall` would erase it.
    # One folder per engine so backups don't get mixed.
    return config.config_dir() / "engine-backup" / current().kind


# --- Pure / file functions (testable without hardware) ----------------------------


def read_d3dmetal_version(external_dir: Path) -> Optional[str]:
    info = external_dir / D3DMETAL_INFO
    if not info.exists():
        return None
    with info.open("rb") as f:
        return plistlib.load(f).get("CFBundleShortVersionString")


def validate_redist(redist_lib: Path) -> Optional[str]:
    """None if the redist has the expected layout; otherwise the reason."""
    if not (redist_lib / "external" / "D3DMetal.framework").is_dir():
        return f"external/D3DMetal.framework is missing in {redist_lib}"
    if not (redist_lib / "wine").is_dir():
        return f"wine/ is missing in {redist_lib}"
    return None


def plan_overlay(redist_lib: Path) -> List[Path]:
    """Paths (relative to lib/) to replace, one per redist entry.

    - external/<entry>: replaced entirely (framework or dylib).
    - wine/<arch>/<entry>: that entry is replaced (file or symlink), never the folder.
    """
    entries: List[Path] = []
    for entry in sorted((redist_lib / "external").iterdir()):
        if not entry.name.startswith("."):
            entries.append(Path("external") / entry.name)
    for arch in sorted(p for p in (redist_lib / "wine").iterdir() if p.is_dir() and not p.is_symlink()):
        for entry in sorted(arch.iterdir()):
            if not entry.name.startswith("."):
                entries.append(Path("wine") / arch.name / entry.name)
    return entries


def _remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def copy_entry(src: Path, dst: Path) -> None:
    """Copies `src` to `dst`, replacing whatever is there. Symlinks are copied as symlinks."""
    if dst.is_symlink() or dst.exists():
        _remove(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_symlink():
        os.symlink(os.readlink(src), dst)
    elif src.is_dir():
        # ditto keeps internal symlinks (Versions/Current, etc.) and metadata.
        subprocess.run(["ditto", str(src), str(dst)], check=True)
    else:
        shutil.copy2(src, dst)


def snapshot(lib: Path, entries: List[Path], dest: Path) -> None:
    """Saves the current state of `entries` in `dest` (and which ones didn't exist)."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    missing: List[str] = []
    for rel in entries:
        cur = lib / rel
        if cur.is_symlink() or cur.exists():
            copy_entry(cur, dest / rel)
        else:
            missing.append(str(rel))
    manifest = {
        "version": read_d3dmetal_version(lib / "external"),
        "entries": [str(e) for e in entries],
        "missing": missing,
    }
    (dest / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n")


def restore_snapshot(lib: Path, src: Path) -> None:
    manifest = json.loads((src / MANIFEST).read_text())
    for rel in manifest["entries"]:
        if rel in manifest["missing"]:
            target = lib / rel
            if target.is_symlink() or target.exists():
                _remove(target)
        else:
            copy_entry(src / rel, lib / rel)


def overlay(redist_lib: Path, lib: Path) -> List[Path]:
    """Copies the redist over `lib`. Returns the entries it touched."""
    err = validate_redist(redist_lib)
    if err:
        raise RuntimeError(err)
    entries = plan_overlay(redist_lib)
    for rel in entries:
        copy_entry(redist_lib / rel, lib / rel)
    return entries


# --- Operations on the real app -----------------------------------------------------


def _resign() -> None:
    # Same as the cask's postflight: ad-hoc re-sign after modifying the bundle.
    # Engines built by metalrun are not a signed .app: not needed.
    bundle = current().bundle
    if bundle is not None:
        subprocess.run(["codesign", "--force", "--deep", "-s", "-", str(bundle)], check=True, capture_output=True)


def _attach_readonly(dmg: Path) -> Path:
    res = subprocess.run(
        ["hdiutil", "attach", "-readonly", "-nobrowse", "-plist", str(dmg)],
        capture_output=True,
        stdin=subprocess.DEVNULL,
    )
    if res.returncode != 0:
        raise RuntimeError(f"could not mount {dmg.name}: {res.stderr.decode().strip()}")
    mp = storage.parse_attach_plist(res.stdout)
    if not mp:
        raise RuntimeError(f"{dmg.name} returned no mount point")
    return mp


def _detach(mp: Path, attempts: int = 5, delay: float = 1.0) -> None:
    # The inner dmg lives inside the outer one: after ejecting the inner one, the outer one may stay
    # busy for a moment. `hdiutil detach` is deprecated since macOS 27; `diskutil eject` is used.
    for _ in range(attempts):
        if subprocess.run(["diskutil", "eject", str(mp)], capture_output=True).returncode == 0:
            return
        if not mp.exists():
            return
        time.sleep(delay)
    print(f"Warning: Could not eject {mp}. Eject it manually from the Finder.")


def _verify() -> Optional[bool]:
    """Runs d3d11probe. True/False by result; None if it could not be verified."""
    from metalrun import probe  # late import: probe depends on engine

    try:
        result = probe.run_probe(quiet=True)
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        # Failure of the engine or the prefix (e.g. wineboot), not of D3DMetal: can't verify.
        print(f"Warning: Could not run d3d11probe: {e}")
        return None
    if result is None:
        return None
    probe.print_result(result)
    return result.ok


def update_d3dmetal(dmg: Optional[str] = None, verify: bool = True) -> int:
    if not wine_bin().exists():
        print("Error: The engine is not installed. Build it with: metalrun engine build")
        return 1
    if dmg:
        dmg_path: Optional[Path] = Path(dmg).expanduser()
    else:
        home = Path.home()
        dmg_path = doctor.find_gptk([home / "Downloads", home / "Desktop"])
    if not dmg_path or not dmg_path.exists():
        print("Error: The Game Porting Toolkit dmg was not found. Use --dmg PATH.")
        return 1

    lib = wine_lib()
    backups = backup_root()
    pending = backups / PENDING
    before = read_d3dmetal_version(lib / "external")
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
            # Old GPTK versions ship the redist directly in the main dmg.
            redist = outer / "redist" / "lib"
        err = validate_redist(redist)
        if err:
            raise RuntimeError(err)
        new = read_d3dmetal_version(redist / "external")
        print(f"Installing D3DMetal {new} from {dmg_path.name} (current: {before})...")
        snapshot(lib, plan_overlay(redist), pending)
        overlay(redist, lib)
        _resign()
    except (RuntimeError, subprocess.CalledProcessError, OSError) as e:
        print(f"Error: {e}")
        if pending.exists():
            restore_snapshot(lib, pending)
            _resign()
            shutil.rmtree(pending)
            print(f"Rolled back to D3DMetal {before}")
        return 1
    finally:
        for mp in reversed(mounts):
            _detach(mp)

    ok = _verify() if verify else None
    if ok is False:
        restore_snapshot(lib, pending)
        _resign()
        shutil.rmtree(pending)
        print(
            f"Error: D3DMetal {new} failed the DirectX 11 test with this Wine; rolled back to {before}.\n"
            "       That D3DMetal version probably needs a newer Wine than the cask's."
        )
        return 1

    # First successful update: the snapshot becomes the copy of the engine's original.
    original = backups / ORIGINAL
    if original.exists():
        shutil.rmtree(pending)
    else:
        pending.rename(original)
    if ok is None:
        print("Warning: Could not verify with d3d11probe (mingw-w64 or storage missing). Run: metalrun engine probe")
    print(f"D3DMetal {new} installed. Original saved in {original}")
    return 0


def restore() -> int:
    lib = wine_lib()
    original = backup_root() / ORIGINAL
    if not (original / MANIFEST).exists():
        print("There is no copy of the original: the engine is already as it was installed")
        return 0
    restore_snapshot(lib, original)
    _resign()
    print(f"Restored the original D3DMetal {read_d3dmetal_version(lib / 'external')}")
    return 0


def status() -> int:
    wb = wine_bin()
    if not wb.exists():
        print("Error: Engine not installed. Build it with: metalrun engine build")
        return 1
    eng = current()
    env = dict(os.environ, **eng.env())
    ver = subprocess.run([str(wb), "--version"], capture_output=True, text=True, env=env).stdout.strip()
    lib = wine_lib()
    print(f"Engine: {eng.kind} ({eng.root})")
    print(f"Wine: {ver} ({wb})")
    print(f"D3DMetal: {read_d3dmetal_version(lib / 'external') or 'not found'}")
    original = backup_root() / ORIGINAL / MANIFEST
    if original.exists():
        print(f"Saved original: D3DMetal {json.loads(original.read_text())['version'] or 'none (engine without D3DMetal)'}")
    else:
        print("Saved original: no (unmodified engine)")
    return 0


# --- Engine built from CrossOver sources ------------------------------------------

BUILD_SCRIPT = Path(__file__).parent / "scripts" / "build_crossover_wine.sh"
DEFAULT_CROSSOVER_VERSION = "26.3.0"


def crossover_engine_dir(version: str) -> Path:
    return engines_dir() / f"crossover-{version}"


def build(work_dir: Optional[str], version: str = DEFAULT_CROSSOVER_VERSION, step: str = "all") -> int:
    """Builds Wine from CrossOver sources and registers it as the active engine."""
    if work_dir:
        work = Path(work_dir).expanduser()
    else:
        root = storage.root()
        if root is None:
            return 1
        work = root / "build"
    if " " in str(work):
        print(f"Error: The work folder can't contain spaces (autoconf): {work}")
        return 1
    if not gptk_engine().lib.exists():
        print(f"Error: The GPTK cask is required (it provides the x86_64 libraries): brew install --cask {CASK}")
        return 1
    print(f"Building CrossOver Wine {version} in {work} (step: {step}). It may take more than an hour...")
    res = subprocess.run(
        ["zsh", str(BUILD_SCRIPT), str(work), step],
        env=dict(os.environ, CROSSOVER_VERSION=version),
    )
    if res.returncode != 0:
        print(f"Error: The build failed (code {res.returncode}). Check the output above.")
        return 1
    if step not in ("all", "install"):
        print(f"Step '{step}' finished")
        return 0
    dest = crossover_engine_dir(version)
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ditto", str(work / "install"), str(dest)], check=True)
    use(KIND_CROSSOVER, version)
    print(f"CrossOver Wine {version} installed in {dest}")
    print("   Next: metalrun engine update-d3dmetal   (installs D3DMetal from your GPTK)")
    return 0


def use(kind: str, version: str = DEFAULT_CROSSOVER_VERSION) -> int:
    cfg = config.load()
    if kind == KIND_GPTK:
        cfg["engine"] = {"kind": KIND_GPTK}
    elif kind == KIND_CROSSOVER:
        dest = crossover_engine_dir(version)
        if not (dest / "bin").exists():
            print(f"Error: {dest} doesn't exist. Build it with: metalrun engine build")
            return 1
        cfg["engine"] = {"kind": KIND_CROSSOVER, "root": str(dest), "version": version}
    else:
        print(f"Error: Unknown engine: {kind}")
        return 1
    config.save(cfg)
    print(f"Active engine: {kind}")
    return 0
