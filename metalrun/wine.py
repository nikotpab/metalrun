"""Helpers to run Wine in a metalrun prefix."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from metalrun import engine

PREFIXES_DIR = "prefixes"
# No Mono or Gecko: avoids installer windows when creating prefixes.
DEFAULT_DLL_OVERRIDES = "mscoree,mshtml=d"
# METALRUN_MSYNC=0 disables msync (mach-port synchronization in CrossOver's Wine).
MSYNC_OPT_OUT_ENV = "METALRUN_MSYNC"


def prefix_path(root: Path, name: str) -> Path:
    """Prefix `name` of the active engine.

    Each engine uses its own prefixes: a newer Wine upgrades (irreversibly) a prefix created by an
    older one. The GPTK ones keep the name without a suffix for compatibility.
    """
    kind = engine.current().kind
    suffix = "" if kind == engine.KIND_GPTK else f"-{kind}"
    return root / PREFIXES_DIR / f"{name}{suffix}"


# --- Running Wine processes ------------------------------------------------------


def _ps_with_env() -> str:
    """`ps` with environment: on macOS only our own processes show it (wineserver included)."""
    res = subprocess.run(["ps", "-axwwE", "-o", "pid=,command="], capture_output=True, text=True)
    return res.stdout if res.returncode == 0 else ""


def _prefix_token(prefix: Path) -> "re.Pattern[str]":
    # WINEPREFIX=<path> followed by a space or the end: don't confuse .../steam with .../steam-crossover.
    return re.compile(r"(?:^|\s)WINEPREFIX=" + re.escape(str(prefix)) + r"(?=\s|$)")


def parse_server_msync(ps_output: str, prefix: Path) -> Optional[bool]:
    """msync mode of `prefix`'s wineserver from the output of `ps -E`; None if it isn't running."""
    token = _prefix_token(prefix)
    for line in ps_output.splitlines():
        if "bin/wineserver" not in line or not token.search(line):
            continue
        m = re.search(r"(?:^|\s)WINEMSYNC=(\S*)", line)
        return bool(m and m.group(1).isdigit() and int(m.group(1)))
    return None


def parse_servers_under(ps_output: str, root: Path) -> List[str]:
    """Prefixes (under `root`) that have a wineserver running."""
    pat = re.compile(r"(?:^|\s)WINEPREFIX=(" + re.escape(str(root).rstrip("/")) + r"/[^\s]*)")
    found = []
    for line in ps_output.splitlines():
        if "bin/wineserver" not in line:
            continue
        m = pat.search(line)
        if m:
            found.append(m.group(1))
    return found


def server_msync(prefix: Path) -> Optional[bool]:
    return parse_server_msync(_ps_with_env(), prefix)


def servers_under(root: Path) -> List[str]:
    return parse_servers_under(_ps_with_env(), root)


def msync_enabled(prefix: Path) -> bool:
    """Whether the processes of `prefix` must use msync.

    Every process of a prefix must match its wineserver: if they are mixed, Wine aborts ("Server is
    running with WINEMSYNC but this process is not"). If a wineserver is already running, its mode
    wins; otherwise msync is used when the engine supports it (unless METALRUN_MSYNC=0).
    """
    running = server_msync(prefix)
    if running is not None:
        return running
    return engine.current().supports_msync and os.environ.get(MSYNC_OPT_OUT_ENV, "1") != "0"


def wine_env(prefix: Path, extra: Optional[Dict[str, str]] = None, debug: str = "-all") -> Dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "WINEPREFIX": str(prefix),
            "WINEDEBUG": debug,
            "WINEDLLOVERRIDES": DEFAULT_DLL_OVERRIDES,
            "WINEMSYNC": "1" if msync_enabled(prefix) else "0",
        }
    )
    env.update(engine.current().env())
    if extra:
        env.update(extra)
    return env


def wineserver_kill(prefix: Path) -> None:
    subprocess.run([str(engine.current().wineserver), "-k"], env=wine_env(prefix), capture_output=True)


def wineserver_wait(prefix: Path, timeout: int = 300) -> bool:
    """Waits for every Wine process of the prefix to exit. False on timeout."""
    try:
        subprocess.run(
            [str(engine.current().wineserver), "-w"], env=wine_env(prefix), capture_output=True, timeout=timeout
        )
        return True
    except subprocess.TimeoutExpired:
        return False


def ensure_prefix(prefix: Path, timeout: int = 300) -> None:
    """Creates the prefix if it doesn't exist (wineboot --init)."""
    if (prefix / "system.reg").exists():
        return
    prefix.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [str(engine.wine_bin()), "wineboot", "--init"],
        env=wine_env(prefix),
        capture_output=True,
        timeout=timeout,
    )
    # Wait (not kill) so the wineserver saves the registry when it exits.
    if not wineserver_wait(prefix, timeout=60):
        wineserver_kill(prefix)
    if res.returncode != 0 or not (prefix / "system.reg").exists():
        raise RuntimeError(f"wineboot failed (code {res.returncode})")


def run(
    prefix: Path,
    args: List[str],
    extra_env: Optional[Dict[str, str]] = None,
    timeout: int = 120,
    cwd: Optional[Path] = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(engine.wine_bin())] + args,
        env=wine_env(prefix, extra_env),
        capture_output=True,
        text=True,
        errors="replace",
        timeout=timeout,
        cwd=str(cwd) if cwd else None,
    )
