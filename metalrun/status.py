"""`metalrun status`: resumen de solo lectura (no monta la imagen ni arranca Wine)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from metalrun import cache, config, engine, run, steam, storage, wine

GIB = 1024**3

STATE_BITS = [
    (1024, "actualizando"),
    (2, "necesita actualizar"),
    (4, "instalado"),
    (512, "en cola"),
    (256, "descarga pausada/programada"),
]


def describe_state(flags: Optional[int]) -> str:
    if flags is None:
        return "desconocido"
    parts = [name for bit, name in STATE_BITS if flags & bit]
    return ", ".join(parts) if parts else f"StateFlags={flags}"


def parse_acf_number(acf_text: str, key: str) -> Optional[int]:
    m = re.search(r'"' + re.escape(key) + r'"\s+"(\d+)"', acf_text)
    return int(m.group(1)) if m else None


def last_download_rate(content_log: str) -> Optional[str]:
    rates = re.findall(r"\[([0-9-]+ [0-9:]+)\] Current download rate: ([0-9.]+) Mbps", content_log)
    return f"{float(rates[-1][1]):.0f} Mbps ({rates[-1][0]})" if rates else None


def _line(ok: Optional[bool], label: str, detail: str) -> None:
    icon = {True: "✅", False: "❌", None: "ℹ️ "}[ok]
    print(f"{icon} {label}: {detail}")


def _root_without_mounting() -> Optional[Path]:
    st = config.load().get("storage")
    if not st:
        return None
    if st["mode"] == storage.MODE_DIR:
        p = Path(st["root"])
        return p if p.exists() else None
    bundle = Path(st["bundle"])
    return storage.mounted_at(bundle) if bundle.exists() else None


def _du_bytes(path: Path) -> Optional[int]:
    if not path.exists():
        return None
    res = subprocess.run(["du", "-sk", str(path)], capture_output=True, text=True)
    try:
        return int(res.stdout.split()[0]) * 1024
    except (IndexError, ValueError):
        return None


def show() -> int:
    print("metalrun status\n")

    # Almacenamiento
    root = _root_without_mounting()
    if root is None:
        _line(False, "Almacenamiento", "no montado o sin configurar (metalrun storage mount)")
    else:
        u = shutil.disk_usage(root)
        _line(True, "Almacenamiento", f"{root} ({u.used / GIB:.0f} GB usados, {u.free / GIB:.0f} GB libres)")

    # Motor
    eng = engine.current()
    if eng.bin.exists():
        env = dict(os.environ, **eng.env())
        ver = subprocess.run([str(eng.bin), "--version"], capture_output=True, text=True, env=env).stdout.strip()
        d3dm = engine.read_d3dmetal_version(eng.lib / "external") or "no instalado"
        msync = "si" if eng.supports_msync else "no"
        _line(True, "Motor", f"{eng.kind} - {ver}, D3DMetal {d3dm}, msync soportado: {msync}")
    else:
        _line(False, "Motor", f"{eng.kind} no instalado")

    # Steam
    pfx = wine.prefix_path(root, steam.PREFIX_NAME) if root else None
    if pfx is None or not steam.is_installed(pfx):
        _line(False, "Steam", "no instalado (metalrun init)")
    else:
        running = steam.is_running()
        detail = "abierto" if running else "cerrado"
        srv = wine.server_msync(pfx)
        if srv is not None:
            detail += f", msync {'activo' if srv else 'inactivo'}"
            if not srv and eng.supports_msync:
                detail += " (reinicia Steam con metalrun para activarlo)"
        session = steam.load_session()
        if session:
            opts = {k: v for k, v in session.items() if k in run.MANAGED_KEYS}
            detail += f", opciones: {opts or 'ninguna'}"
        _line(True, "Steam", detail)

        # Juego
        acf = steam.steam_dir(pfx) / "steamapps" / f"appmanifest_{run.GTA_V_LEGACY}.acf"
        if not acf.exists():
            _line(False, "GTA V Legacy", "no instalado (instalalo desde Steam)")
        else:
            text = acf.read_text(errors="replace")
            flags = run.parse_state_flags(text)
            to_dl = parse_acf_number(text, "BytesToDownload") or 0
            detail = describe_state(flags)
            if flags is not None and flags & 1024 and to_dl:
                dl_dir = steam.steam_dir(pfx) / "steamapps" / "downloading" / run.GTA_V_LEGACY
                done = _du_bytes(dl_dir) or parse_acf_number(text, "BytesDownloaded") or 0
                detail += f", ~{done / GIB:.0f} de {to_dl / GIB:.0f} GB"
                log = steam.steam_dir(pfx) / "logs" / "content_log.txt"
                if log.exists():
                    rate = last_download_rate(log.read_text(errors="replace")[-20000:])
                    if rate:
                        detail += f", velocidad {rate}"
            _line(run.is_fully_installed(text), "GTA V Legacy", detail)

    # Cache de shaders
    croot = cache.cache_root()
    gta_cache = (croot / cache.GTA_EXE) if croot else None
    if gta_cache and gta_cache.exists():
        _line(None, "Cache de shaders GTA5.exe", f"{cache.dir_size(gta_cache) / 1048576:.0f} MB")

    # Energia
    warns = run.power_warnings(run._pmset())
    if warns:
        for w in warns:
            _line(False, "Energia", w)
    else:
        _line(True, "Energia", "conectado y sin modo de bajo consumo")
    return 0
