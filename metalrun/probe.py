"""`metalrun engine probe`: a real Direct3D 11 test with d3d11probe.exe.

Compiles `probe/d3d11probe.c` with mingw-w64 (if installed), runs it in a dedicated prefix and
checks:
- that the GPU did the work (it reads back a pixel painted with a known color), and
- that the backend was D3DMetal (dyld reports D3DMetal.framework loaded) and not wined3d.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional

from metalrun import config, engine, storage, wine

SRC = Path(__file__).parent / "probe" / "d3d11probe.c"
CC = "x86_64-w64-mingw32-gcc"
PREFIX_NAME = "probe"
EXE_NAME = "d3d11probe.exe"

BACKEND_D3DMETAL = "D3DMetal"
BACKEND_WINED3D = "wined3d"


@dataclass
class ProbeResult:
    exit_code: int
    data: Dict[str, str] = field(default_factory=dict)
    backend: str = "unknown"
    errors: str = ""

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and self.data.get("result") == "OK"


# --- Pure functions --------------------------------------------------------------


def parse_output(text: str) -> Dict[str, str]:
    data: Dict[str, str] = {}
    for line in text.replace("\r", "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            data[k.strip()] = v.strip()
    return data


def detect_backend(dyld_log: str) -> str:
    """Determines the backend from the output of DYLD_PRINT_LIBRARIES."""
    if "D3DMetal.framework/Versions/A/D3DMetal" in dyld_log:
        return BACKEND_D3DMETAL
    if "wined3d" in dyld_log:
        return BACKEND_WINED3D
    return "unknown"


def error_lines(stderr: str, limit: int = 5) -> str:
    keep = [
        l for l in stderr.splitlines()
        if ("err:" in l or "Assertion" in l or "D3DM" in l) and not l.startswith("dyld[")
    ]
    return "\n".join(keep[:limit])


# --- Operations ------------------------------------------------------------------


def exe_path() -> Path:
    return config.config_dir() / "bin" / EXE_NAME


def build(quiet: bool = False) -> Optional[Path]:
    exe = exe_path()
    if exe.exists() and exe.stat().st_mtime >= SRC.stat().st_mtime:
        return exe
    cc = shutil.which(CC)
    if not cc:
        if not quiet:
            print(f"Error: The {CC} compiler is missing. Install it with: brew install mingw-w64")
        return None
    exe.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        [cc, "-O2", "-s", "-Wall", "-o", str(exe), str(SRC), "-ld3d11", "-ldxgi", "-ldxguid"],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print(f"Error: d3d11probe didn't compile:\n{res.stderr.strip()}")
        return None
    return exe


def run_probe(quiet: bool = False) -> Optional[ProbeResult]:
    """Runs the test. None if requirements are missing (engine, compiler or storage)."""
    if not engine.wine_bin().exists():
        if not quiet:
            print("Error: Engine not installed. Build it with: metalrun engine build")
        return None
    exe = build(quiet)
    if exe is None:
        return None
    root = storage.root()
    if root is None:
        return None
    prefix = wine.prefix_path(root, PREFIX_NAME)
    if not quiet and not (prefix / "system.reg").exists():
        print(f"Creating the test prefix in {prefix}...")
    wine.ensure_prefix(prefix)
    target = prefix / "drive_c" / EXE_NAME
    shutil.copy2(exe, target)
    try:
        res = wine.run(
            prefix,
            ["C:\\" + EXE_NAME],
            extra_env={"DYLD_PRINT_LIBRARIES": "1"},
            cwd=prefix / "drive_c",
        )
    except subprocess.TimeoutExpired:
        wine.wineserver_kill(prefix)
        return ProbeResult(exit_code=124, errors="timeout")
    wine.wineserver_kill(prefix)
    return ProbeResult(
        exit_code=res.returncode,
        data=parse_output(res.stdout),
        backend=detect_backend(res.stderr),
        errors=error_lines(res.stderr),
    )


def print_result(r: ProbeResult) -> None:
    d = r.data
    if r.ok:
        print(f"DirectX 11 OK via {r.backend}")
        print(f"   Adapter: {d.get('adapter')} (vendor {d.get('vendor')}), feature level {d.get('feature_level')}")
        print(f"   Pixel read back from the GPU: {d.get('pixel')} (expected ~64,128,191,255)")
        print(f"   {d.get('bench_clears')} clears + readback: {d.get('bench_ms')} ms")
        if r.backend != BACKEND_D3DMETAL:
            print("Warning: The backend is not D3DMetal: performance will be much worse.")
    else:
        stage = d.get("stage", "d3d11.dll initialization" if not d else "?")
        print(f"Error: DirectX 11 failed (code {r.exit_code}, stage: {stage})")
        if r.errors:
            print("   " + r.errors.replace("\n", "\n   "))


def cmd() -> int:
    r = run_probe()
    if r is None:
        return 1
    print_result(r)
    return 0 if r.ok and r.backend == BACKEND_D3DMETAL else 1
