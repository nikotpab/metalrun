"""Motor: Wine de Game Porting Toolkit (cask de Gcenx) + D3DMetal del GPTK del usuario.

`engine update-d3dmetal` toma D3DMetal del dmg del GPTK que el usuario descargo de Apple y lo
instala sobre el Wine del cask, guardando copia. metalrun nunca redistribuye binarios de Apple.

Detalles importantes (aprendidos probando en macOS 27):
- `lib/wine` contiene TODO Wine: solo se reemplazan las entradas que trae el redist.
- En `wine/x86_64-unix/` los `.so` de DirectX son SYMLINKS a `../../external/libd3dshared.dylib`.
  Asi `@loader_path` apunta a `external/` y se encuentra D3DMetal.framework. Si se copian como
  archivos normales, D3DMetal no carga ("Failed to dlopen D3DMetal"). Hay que preservar symlinks.
- No toda version de D3DMetal sirve con cualquier Wine (4.0b3 no funciona con el Wine 7.7 del
  cask 3.0-3). Por eso cada actualizacion se verifica con `d3d11probe` y se revierte si falla.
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
    """Un Wine instalado. `root` contiene bin/ y lib/."""

    kind: str
    root: Path
    bundle: Optional[Path] = None  # .app a re-firmar tras modificarlo (solo el cask del GPTK)

    @property
    def lib(self) -> Path:
        return self.root / "lib"

    @property
    def bin(self) -> Path:
        # Wine 7.7 (GPTK) usa wine64; Wine >= 9 en modo wow64 usa un unico `wine`.
        wine64 = self.root / "bin" / "wine64"
        return wine64 if wine64.exists() else self.root / "bin" / "wine"

    @property
    def wineserver(self) -> Path:
        return self.root / "bin" / "wineserver"

    @property
    def supports_msync(self) -> bool:
        # msync (mach ports) viene en las fuentes de CrossOver; el Wine 7.7 del cask no lo trae.
        return self.kind == KIND_CROSSOVER

    def env(self) -> dict:
        if self.kind == KIND_CROSSOVER:
            # gnutls/freetype x86_64 viven en lib/ y Wine los abre por nombre (dlopen).
            return {"DYLD_FALLBACK_LIBRARY_PATH": f"{self.lib}:/usr/lib"}
        return {}


def gptk_engine(app: Path = APP) -> Engine:
    return Engine(KIND_GPTK, app / "Contents" / "Resources" / "wine", bundle=app)


def engines_dir() -> Path:
    return config.config_dir() / "engines"


def current() -> Engine:
    """Motor activo segun la config; por defecto el cask del GPTK."""
    e = config.load().get("engine") or {}
    if e.get("kind") == KIND_CROSSOVER and e.get("root"):
        return Engine(KIND_CROSSOVER, Path(e["root"]))
    return gptk_engine()


def wine_lib() -> Path:
    return current().lib


def wine_bin() -> Path:
    return current().bin


def backup_root() -> Path:
    # Fuera del bundle: dentro romperia el sello de codesign y `brew reinstall` lo borraria.
    # Una carpeta por motor para no mezclar copias de seguridad.
    return config.config_dir() / "engine-backup" / current().kind


# --- Funciones puras / de archivos (testeables sin hardware) -------------------


def read_d3dmetal_version(external_dir: Path) -> Optional[str]:
    info = external_dir / D3DMETAL_INFO
    if not info.exists():
        return None
    with info.open("rb") as f:
        return plistlib.load(f).get("CFBundleShortVersionString")


def validate_redist(redist_lib: Path) -> Optional[str]:
    """None si el redist tiene la estructura esperada; si no, el motivo."""
    if not (redist_lib / "external" / "D3DMetal.framework").is_dir():
        return f"falta external/D3DMetal.framework en {redist_lib}"
    if not (redist_lib / "wine").is_dir():
        return f"falta wine/ en {redist_lib}"
    return None


def plan_overlay(redist_lib: Path) -> List[Path]:
    """Rutas relativas (a lib/) que se reemplazan, una por entrada del redist.

    - external/<entrada>: se reemplaza completa (framework o dylib).
    - wine/<arch>/<entrada>: se reemplaza esa entrada (archivo o symlink), nunca la carpeta.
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
    """Copia `src` a `dst` reemplazando lo que haya. Los symlinks se copian como symlinks."""
    if dst.is_symlink() or dst.exists():
        _remove(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_symlink():
        os.symlink(os.readlink(src), dst)
    elif src.is_dir():
        # ditto preserva symlinks internos (Versions/Current, etc.) y metadatos.
        subprocess.run(["ditto", str(src), str(dst)], check=True)
    else:
        shutil.copy2(src, dst)


def snapshot(lib: Path, entries: List[Path], dest: Path) -> None:
    """Guarda en `dest` el estado actual de `entries` (y cuales no existian)."""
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
    """Copia el redist sobre `lib`. Devuelve las entradas tocadas."""
    err = validate_redist(redist_lib)
    if err:
        raise RuntimeError(err)
    entries = plan_overlay(redist_lib)
    for rel in entries:
        copy_entry(redist_lib / rel, lib / rel)
    return entries


# --- Operaciones sobre la app real --------------------------------------------


def _resign() -> None:
    # Igual que el postflight del cask: re-firma ad-hoc tras modificar el bundle.
    # Los motores compilados por metalrun no son un .app firmado: no hace falta.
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
        raise RuntimeError(f"no se pudo montar {dmg.name}: {res.stderr.decode().strip()}")
    mp = storage.parse_attach_plist(res.stdout)
    if not mp:
        raise RuntimeError(f"{dmg.name} no devolvio punto de montaje")
    return mp


def _detach(mp: Path, attempts: int = 5, delay: float = 1.0) -> None:
    # El dmg interno vive dentro del externo: tras expulsar el interno, el externo puede seguir
    # ocupado un momento. `hdiutil detach` esta obsoleto desde macOS 27; se usa `diskutil eject`.
    for _ in range(attempts):
        if subprocess.run(["diskutil", "eject", str(mp)], capture_output=True).returncode == 0:
            return
        if not mp.exists():
            return
        time.sleep(delay)
    print(f"⚠️  No se pudo expulsar {mp}. Expulsalo a mano desde el Finder.")


def _verify() -> Optional[bool]:
    """Corre d3d11probe. True/False segun resultado; None si no se pudo verificar."""
    from metalrun import probe  # import tardio: probe depende de engine

    try:
        result = probe.run_probe(quiet=True)
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        # Falla del motor o del prefijo (p. ej. wineboot), no de D3DMetal: no se puede verificar.
        print(f"⚠️  No se pudo correr d3d11probe: {e}")
        return None
    if result is None:
        return None
    probe.print_result(result)
    return result.ok


def update_d3dmetal(dmg: Optional[str] = None, verify: bool = True) -> int:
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
            # Versiones viejas del GPTK traen el redist directamente en el dmg principal.
            redist = outer / "redist" / "lib"
        err = validate_redist(redist)
        if err:
            raise RuntimeError(err)
        new = read_d3dmetal_version(redist / "external")
        print(f"Instalando D3DMetal {new} desde {dmg_path.name} (actual: {before})...")
        snapshot(lib, plan_overlay(redist), pending)
        overlay(redist, lib)
        _resign()
    except (RuntimeError, subprocess.CalledProcessError, OSError) as e:
        print(f"❌ {e}")
        if pending.exists():
            restore_snapshot(lib, pending)
            _resign()
            shutil.rmtree(pending)
            print(f"↩️  Revertido a D3DMetal {before}")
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
            f"↩️  D3DMetal {new} fallo la prueba DirectX 11 con este Wine; revertido a {before}.\n"
            "    Probablemente esa version de D3DMetal requiere un Wine mas nuevo que el del cask."
        )
        return 1

    # Primera actualizacion exitosa: el snapshot pasa a ser la copia del original del cask.
    original = backups / ORIGINAL
    if original.exists():
        shutil.rmtree(pending)
    else:
        pending.rename(original)
    if ok is None:
        print("⚠️  No se pudo verificar con d3d11probe (falta mingw-w64 o almacenamiento). Corre: metalrun engine probe")
    print(f"✅ D3DMetal {new} instalado. Original guardado en {original}")
    return 0


def restore() -> int:
    lib = wine_lib()
    original = backup_root() / ORIGINAL
    if not (original / MANIFEST).exists():
        print("ℹ️  No hay copia del original: el motor ya esta como lo instalo el cask")
        return 0
    restore_snapshot(lib, original)
    _resign()
    print(f"✅ Restaurado D3DMetal {read_d3dmetal_version(lib / 'external')} original del cask")
    return 0


def status() -> int:
    wb = wine_bin()
    if not wb.exists():
        print(f"❌ Motor no instalado. Ejecuta: brew install --cask {CASK}")
        return 1
    eng = current()
    env = dict(os.environ, **eng.env())
    ver = subprocess.run([str(wb), "--version"], capture_output=True, text=True, env=env).stdout.strip()
    lib = wine_lib()
    print(f"Motor: {eng.kind} ({eng.root})")
    print(f"Wine: {ver} ({wb})")
    print(f"D3DMetal: {read_d3dmetal_version(lib / 'external') or 'no encontrado'}")
    original = backup_root() / ORIGINAL / MANIFEST
    if original.exists():
        print(f"Original guardado: D3DMetal {json.loads(original.read_text())['version'] or 'ninguno (motor sin D3DMetal)'}")
    else:
        print("Original guardado: no (motor sin modificar)")
    return 0


# --- Motor compilado desde las fuentes de CrossOver --------------------------------

BUILD_SCRIPT = Path(__file__).parent / "scripts" / "build_crossover_wine.sh"
DEFAULT_CROSSOVER_VERSION = "26.3.0"


def crossover_engine_dir(version: str) -> Path:
    return engines_dir() / f"crossover-{version}"


def build(work_dir: Optional[str], version: str = DEFAULT_CROSSOVER_VERSION, step: str = "all") -> int:
    """Compila Wine desde las fuentes de CrossOver y lo registra como motor activo."""
    if work_dir:
        work = Path(work_dir).expanduser()
    else:
        root = storage.root()
        if root is None:
            return 1
        work = root / "build"
    if " " in str(work):
        print(f"❌ La carpeta de trabajo no puede tener espacios (autoconf): {work}")
        return 1
    if not gptk_engine().lib.exists():
        print(f"❌ Hace falta el cask del GPTK (aporta las librerias x86_64): brew install --cask {CASK}")
        return 1
    print(f"Compilando Wine de CrossOver {version} en {work} (paso: {step}). Puede tardar mas de una hora...")
    res = subprocess.run(
        ["zsh", str(BUILD_SCRIPT), str(work), step],
        env=dict(os.environ, CROSSOVER_VERSION=version),
    )
    if res.returncode != 0:
        print(f"❌ El build fallo (codigo {res.returncode}). Revisa la salida de arriba.")
        return 1
    if step not in ("all", "install"):
        print(f"✅ Paso '{step}' terminado")
        return 0
    dest = crossover_engine_dir(version)
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ditto", str(work / "install"), str(dest)], check=True)
    use(KIND_CROSSOVER, version)
    print(f"✅ Wine de CrossOver {version} instalado en {dest}")
    print("   Siguiente: metalrun engine update-d3dmetal   (instala D3DMetal desde tu GPTK)")
    return 0


def use(kind: str, version: str = DEFAULT_CROSSOVER_VERSION) -> int:
    cfg = config.load()
    if kind == KIND_GPTK:
        cfg["engine"] = {"kind": KIND_GPTK}
    elif kind == KIND_CROSSOVER:
        dest = crossover_engine_dir(version)
        if not (dest / "bin").exists():
            print(f"❌ No existe {dest}. Compilalo con: metalrun engine build")
            return 1
        cfg["engine"] = {"kind": KIND_CROSSOVER, "root": str(dest), "version": version}
    else:
        print(f"❌ Motor desconocido: {kind}")
        return 1
    config.save(cfg)
    print(f"✅ Motor activo: {kind}")
    return 0
