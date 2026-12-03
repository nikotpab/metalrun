"""Steam for Windows inside a metalrun prefix.

`metalrun init` creates the `prefixes/steam` prefix, downloads Valve's official installer and runs
it silently. `metalrun steam` opens the client (the user signs in and downloads the game from
there). metalrun never handles Steam credentials.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional

from metalrun import config, engine, storage, wine

SETUP_URL = "https://cdn.akamai.steamstatic.com/client/installer/SteamSetup.exe"
PREFIX_NAME = "steam"
STEAM_DIR_WIN = r"C:\Program Files (x86)\Steam"
STEAM_EXE_WIN = STEAM_DIR_WIN + r"\steam.exe"
# steamwebhelper's GPU process (CEF) crashes on Wine/macOS (c0000005; after 3 restarts Steam turns
# its UI off). With these official client flags the UI renders in software and is stable.
DEFAULT_ARGS = ["-cef-disable-gpu", "-cef-disable-sandbox"]
# The installer must carry a valid Authenticode signature from this organization (checked with
# osslsigncode against macOS's root certificates, including the timestamp and revocation).
VALVE_ORGANIZATION = "Valve Corp."
OSSLSIGNCODE = "osslsigncode"
SYSTEM_ROOTS = "/System/Library/Keychains/SystemRootCertificates.keychain"


def steam_dir(prefix: Path) -> Path:
    return prefix / "drive_c" / "Program Files (x86)" / "Steam"


def is_installed(prefix: Path) -> bool:
    return (steam_dir(prefix) / "steam.exe").exists() or (steam_dir(prefix) / "Steam.exe").exists()


# --- Pure functions --------------------------------------------------------------


def looks_like_valve_installer(data: bytes) -> Optional[str]:
    """Quick checks before the signature: None if `data` looks like the installer (a Windows
    executable built with NSIS); otherwise the reason."""
    if not data.startswith(b"MZ"):
        return "not a Windows executable"
    if b"Nullsoft" not in data:
        return "not an NSIS installer"
    return None


def split_dn(dn: str) -> Dict[str, str]:
    """Attributes of a distinguished name as osslsigncode prints it ("CN=Valve Corp.,O=...")."""
    attrs: Dict[str, str] = {}
    for part in re.split(r"(?<!\\),", dn):
        key, sep, value = part.partition("=")
        if sep:
            attrs[key.strip()] = value.strip().replace("\\,", ",")
    return attrs


def signer_subject(verify_output: str) -> Optional[str]:
    """Subject of the certificate that made the primary signature, from `osslsigncode verify`.

    The first "Subject:" after "Signer's certificate:" is that certificate; the timestamp and chain
    certificates come later."""
    m = re.search(r"Signer's certificate:.*?Subject:[ \t]*([^\n]+)", verify_output, re.S)
    return m.group(1).strip() if m else None


def signature_problem(returncode: int, verify_output: str, organization: str = VALVE_ORGANIZATION) -> Optional[str]:
    """None if osslsigncode verified a signature made by `organization`; otherwise the reason."""
    if "No signature found" in verify_output:
        return "it isn't signed"
    if returncode != 0 or not re.search(r"^Succeeded\s*$", verify_output, re.M):
        if "MISMATCH" in verify_output:
            return "it was modified after being signed"
        return "its Authenticode signature didn't verify"
    subject = signer_subject(verify_output)
    if subject is None:
        return "the signer could not be read"
    signer = split_dn(subject).get("O")
    if signer != organization:
        return f"it is signed by {signer or subject}, not {organization}"
    return None


def steam_args(extra: Optional[List[str]] = None, defaults: bool = True) -> List[str]:
    return [STEAM_EXE_WIN] + (DEFAULT_ARGS if defaults else []) + list(extra or [])


# --- Operations ------------------------------------------------------------------


def verify_signature(path: Path) -> Optional[str]:
    """Verifies the Authenticode signature of `path` with osslsigncode against macOS's root
    certificates: file digest, certificate chain, timestamp and revocation. None if it is a valid
    signature from Valve; otherwise the reason."""
    tool = shutil.which(OSSLSIGNCODE)
    if tool is None:
        return "osslsigncode is missing to verify its signature (brew install osslsigncode)"
    roots = subprocess.run(["security", "find-certificate", "-a", "-p", SYSTEM_ROOTS], capture_output=True, text=True)
    if roots.returncode != 0 or "BEGIN CERTIFICATE" not in roots.stdout:
        return "macOS's root certificates could not be read"
    with tempfile.TemporaryDirectory() as tmp:
        ca = Path(tmp) / "roots.pem"
        ca.write_text(roots.stdout)
        cmd = [tool, "verify", "-in", str(path), "-CAfile", str(ca), "-TSA-CAfile", str(ca)]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return "the signature check timed out (it downloads revocation lists): try again"
    return signature_problem(res.returncode, res.stdout + res.stderr)


def download_setup(dest: Path, url: str = SETUP_URL) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310 (fixed https URL from Valve)
        data = resp.read()
    reason = looks_like_valve_installer(data)
    if reason:
        raise RuntimeError(f"SteamSetup.exe download rejected: {reason}")
    partial = dest.with_name(dest.name + ".part")
    partial.write_bytes(data)
    reason = verify_signature(partial)
    if reason:
        partial.unlink()
        raise RuntimeError(f"SteamSetup.exe download rejected: {reason}")
    partial.replace(dest)
    print(
        f"   SteamSetup.exe: {len(data) // 1024} KB, signed by {VALVE_ORGANIZATION}, "
        f"sha256 {hashlib.sha256(data).hexdigest()[:16]}..."
    )
    return dest


def prefix() -> Optional[Path]:
    root = storage.root()
    return wine.prefix_path(root, PREFIX_NAME) if root else None


def init() -> int:
    if not engine.wine_bin().exists():
        print("Error: Engine not installed. Build it with: metalrun engine build")
        return 1
    pfx = prefix()
    if pfx is None:
        return 1
    if not (pfx / "system.reg").exists():
        print(f"Creating prefix in {pfx}...")
    wine.ensure_prefix(pfx)
    if is_installed(pfx):
        print(f"Steam is already installed in {steam_dir(pfx)}")
        return 0
    print("Downloading the official Steam installer...")
    try:
        setup = download_setup(config.config_dir() / "downloads" / "SteamSetup.exe")
    except (OSError, RuntimeError) as e:
        print(f"Error: {e}")
        return 1
    print("Installing Steam (silent)...")
    res = wine.run(pfx, [str(setup), "/S"], timeout=300)
    wine.wineserver_wait(pfx)
    if res.returncode != 0 or not is_installed(pfx):
        print(f"Error: The installer exited with code {res.returncode} and Steam was not installed")
        return 1
    print(f"Steam installed in {steam_dir(pfx)}")
    print("   Next: metalrun steam   (opens Steam to sign in and install the game)")
    return 0


LOGS_KEEP = 10
SESSION_FILE = "steam-session.json"
WINEDEBUG_ENV = "METALRUN_WINEDEBUG"


def logs_dir() -> Path:
    d = config.config_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_to_delete(names: List[str], keep: int = LOGS_KEEP) -> List[str]:
    """Old Steam logs to delete (names carry the date, so sort order = age)."""
    logs = sorted(n for n in names if n.startswith("steam-") and n.endswith(".log"))
    return logs[:-keep] if keep > 0 and len(logs) > keep else ([] if keep > 0 else logs)


def _rotate_logs() -> None:
    d = logs_dir()
    for name in logs_to_delete([p.name for p in d.iterdir()]):
        (d / name).unlink(missing_ok=True)


# --- Session: the options the running Steam was opened with ------------------------
# Games inherit steam.exe's environment, and on macOS the environment of a Wine process can't be
# read with ps: metalrun records it when it launches Steam.


def _session_path() -> Path:
    return config.config_dir() / SESSION_FILE


def save_session(env: Dict[str, str]) -> None:
    path = _session_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"env": env, "started": time.time()}, indent=2) + "\n")


def load_session() -> Optional[Dict[str, str]]:
    """Environment the current Steam was opened with, or None if there is no known session."""
    path = _session_path()
    if not path.exists() or not is_running():
        return None
    try:
        return dict(json.loads(path.read_text()).get("env", {}))
    except (ValueError, OSError):
        return None


def clear_session() -> None:
    _session_path().unlink(missing_ok=True)


def launch(
    extra: Optional[List[str]] = None, defaults: bool = True, extra_env: Optional[Dict[str, str]] = None
) -> int:
    """Opens the Steam client in the background and returns right away.

    Games launched by Steam inherit `extra_env` (D3DMetal variables, etc.).
    """
    pfx = prefix()
    if pfx is None:
        return 1
    if not is_installed(pfx):
        print("Error: Steam is not installed. Run: metalrun init")
        return 1
    starting = not is_running()
    _rotate_logs()
    log = logs_dir() / f"steam-{time.strftime('%Y%m%d-%H%M%S')}.log"
    env = wine.wine_env(pfx, extra_env, debug=os.environ.get(WINEDEBUG_ENV, "-all"))
    with log.open("w") as fh:
        subprocess.Popen(
            [str(engine.wine_bin())] + steam_args(extra, defaults),
            env=env,
            cwd=str(steam_dir(pfx)),
            stdout=fh,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
    if starting:
        # Only the first steam.exe sets the environment; later ones just forward commands.
        save_session({**(extra_env or {}), "WINEMSYNC": env["WINEMSYNC"]})
    print(f"Steam is starting. Log: {log}")
    return 0


def is_running() -> bool:
    """True if a Wine Steam client is running."""
    out = subprocess.run(["ps", "-axo", "command"], capture_output=True, text=True).stdout
    return any(l.lower().startswith("c:\\program files (x86)\\steam\\steam.exe") for l in out.splitlines())


def stop(timeout: int = 60) -> int:
    """Closes Steam cleanly (steam.exe -shutdown) and, if it doesn't exit, kills the prefix."""
    pfx = prefix()
    if pfx is None:
        return 1
    if is_running() and is_installed(pfx):
        print("Closing Steam (waiting for it to save downloads and settings)...")
        try:
            subprocess.run(
                [str(engine.wine_bin()), STEAM_EXE_WIN, "-shutdown"],
                env=wine.wine_env(pfx),
                cwd=str(steam_dir(pfx)),
                capture_output=True,
                timeout=60,
            )
        except subprocess.TimeoutExpired:
            pass  # forced below if the processes don't exit
    if not wine.wineserver_wait(pfx, timeout=timeout):
        print(f"Warning: Steam didn't exit within {timeout} s: forcing it to close")
        wine.wineserver_kill(pfx)
    clear_session()
    print("Steam and the Wine processes of the steam prefix stopped")
    return 0
