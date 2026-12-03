"""`metalrun status`: read-only summary (doesn't mount the image or start Wine)."""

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
    (1024, "updating"),
    (2, "needs an update"),
    (4, "installed"),
    (512, "queued"),
    (256, "download paused/scheduled"),
]


def describe_state(flags: Optional[int]) -> str:
    if flags is None:
        return "unknown"
    parts = [name for bit, name in STATE_BITS if flags & bit]
    return ", ".join(parts) if parts else f"StateFlags={flags}"


def parse_acf_number(acf_text: str, key: str) -> Optional[int]:
    m = re.search(r'"' + re.escape(key) + r'"\s+"(\d+)"', acf_text)
    return int(m.group(1)) if m else None


def last_download_rate(content_log: str) -> Optional[str]:
    rates = re.findall(r"\[([0-9-]+ [0-9:]+)\] Current download rate: ([0-9.]+) Mbps", content_log)
    return f"{float(rates[-1][1]):.0f} Mbps ({rates[-1][0]})" if rates else None


def _line(ok: Optional[bool], label: str, detail: str) -> None:
    tag = {True: "[ ok ]", False: "[warn]", None: "[info]"}[ok]
    print(f"{tag} {label}: {detail}")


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

    # Storage
    root = _root_without_mounting()
    if root is None:
        _line(False, "Storage", "not mounted or not configured (metalrun storage mount)")
    else:
        u = shutil.disk_usage(root)
        _line(True, "Storage", f"{root} ({u.used / GIB:.0f} GB used, {u.free / GIB:.0f} GB free)")

    # Engine
    eng = engine.current()
    if eng.bin.exists():
        env = dict(os.environ, **eng.env())
        ver = subprocess.run([str(eng.bin), "--version"], capture_output=True, text=True, env=env).stdout.strip()
        d3dm = engine.read_d3dmetal_version(eng.lib / "external") or "not installed"
        msync = "yes" if eng.supports_msync else "no"
        _line(True, "Engine", f"{eng.kind} - {ver}, D3DMetal {d3dm}, msync supported: {msync}")
    else:
        _line(False, "Engine", f"{eng.kind} not installed")

    # Steam
    pfx = wine.prefix_path(root, steam.PREFIX_NAME) if root else None
    if pfx is None or not steam.is_installed(pfx):
        _line(False, "Steam", "not installed (metalrun init)")
    else:
        running = steam.is_running()
        detail = "running" if running else "closed"
        srv = wine.server_msync(pfx)
        if srv is not None:
            detail += f", msync {'on' if srv else 'off'}"
            if not srv and eng.supports_msync:
                detail += " (restart Steam with metalrun to enable it)"
        session = steam.load_session()
        if session:
            opts = {k: v for k, v in session.items() if k in run.MANAGED_KEYS}
            detail += f", options: {opts or 'none'}"
        _line(True, "Steam", detail)

        # Game
        acf = steam.steam_dir(pfx) / "steamapps" / f"appmanifest_{run.GTA_V_LEGACY}.acf"
        if not acf.exists():
            _line(False, "GTA V Legacy", "not installed (install it from Steam)")
        else:
            text = acf.read_text(errors="replace")
            flags = run.parse_state_flags(text)
            to_dl = parse_acf_number(text, "BytesToDownload") or 0
            detail = describe_state(flags)
            if flags is not None and flags & 1024 and to_dl:
                dl_dir = steam.steam_dir(pfx) / "steamapps" / "downloading" / run.GTA_V_LEGACY
                done = _du_bytes(dl_dir) or parse_acf_number(text, "BytesDownloaded") or 0
                detail += f", ~{done / GIB:.0f} of {to_dl / GIB:.0f} GB"
                log = steam.steam_dir(pfx) / "logs" / "content_log.txt"
                if log.exists():
                    rate = last_download_rate(log.read_text(errors="replace")[-20000:])
                    if rate:
                        detail += f", speed {rate}"
            _line(run.is_fully_installed(text), "GTA V Legacy", detail)

    # Shader cache
    croot = cache.cache_root()
    gta_cache = (croot / cache.GTA_EXE) if croot else None
    if gta_cache and gta_cache.exists():
        _line(None, "GTA5.exe shader cache", f"{cache.dir_size(gta_cache) / 1048576:.0f} MB")

    # Power
    warns = run.power_warnings(run._pmset())
    if warns:
        for w in warns:
            _line(False, "Power", w)
    else:
        _line(True, "Power", "plugged in and Low Power Mode off")
    return 0
