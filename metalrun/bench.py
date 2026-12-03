"""`metalrun bench`: frame-time statistics of GTA V's built-in benchmark.

With `-benchmark -benchmarkFrameTimes` in the game's commandline.txt, GTA V runs its benchmark,
writes every frame time (FrameTimes-PassN-<date>.txt) next to its summary (Benchmark-<date>.txt) in
Documents/Rockstar Games/GTA V/Benchmarks, and closes.

The game's own summary doesn't fit a 60 FPS cap with VSync: its "under 16 ms" counter rejects frames
that are exactly on time (16.7 ms), its "under 33 ms" counter only shows that the game never fell to
30 FPS, and its average is the mean of per-frame FPS, which overweights fast frames. This module
reports, per pass and for the whole run:

- average FPS: frames / total time;
- 1% low: average FPS of the slowest 1% of frames;
- P50 / P95 / P99 frame time;
- on time: frames within one refresh interval plus 10% (timer jitter makes on-time frames alternate
  slightly above and below 16.7 ms at 60 Hz);
- missed refresh: frames longer than 1.5 refresh intervals (25 ms at 60 Hz), the judder you see.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from metalrun import steam

BENCH_REL = Path("Documents") / "Rockstar Games" / "GTA V" / "Benchmarks"
GAME_REL = Path("steamapps") / "common" / "Grand Theft Auto V"
COMMANDLINE = "commandline.txt"
BENCH_ARGS = "-benchmark -benchmarkFrameTimes"
DEFAULT_REFRESH_HZ = 60.0
ON_TIME_FACTOR = 1.10
MISSED_REFRESH_FACTOR = 1.5
FRAME_TIMES_RE = re.compile(r"^FrameTimes-Pass(\d+)-(.+)\.txt$")

HOW_TO = f"""How to run GTA V's benchmark:
  1. metalrun bench --prepare   (creates {COMMANDLINE} in the game folder with: {BENCH_ARGS})
  2. metalrun run               (the game runs its benchmark, about 5 minutes, and closes)
  3. metalrun bench             (shows the results and removes {COMMANDLINE})"""


@dataclass(frozen=True)
class FrameStats:
    frames: int
    avg_fps: float
    low1_fps: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    on_time_pct: float
    missed_pct: float


# --- Pure functions --------------------------------------------------------------


def parse_frame_times(text: str) -> List[float]:
    """Frame times in ms of a FrameTimes-PassN file (a "Frame Time(ms)" header, then one row per frame)."""
    times = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit():
            try:
                times.append(float(parts[1]))
            except ValueError:
                continue
    return times


def percentile(sorted_values: Sequence[float], p: float) -> float:
    """Percentile with linear interpolation between the closest ranks (values already sorted)."""
    k = (len(sorted_values) - 1) * p / 100
    lo = int(k)
    hi = min(lo + 1, len(sorted_values) - 1)
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (k - lo)


def frame_stats(times: Sequence[float], refresh_hz: float = DEFAULT_REFRESH_HZ) -> FrameStats:
    if not times:
        raise ValueError("no frame times")
    s = sorted(times)
    n = len(s)
    interval = 1000 / refresh_hz
    slowest = s[-max(1, n // 100):]
    return FrameStats(
        frames=n,
        avg_fps=1000 * n / sum(s),
        low1_fps=1000 * len(slowest) / sum(slowest),
        p50_ms=percentile(s, 50),
        p95_ms=percentile(s, 95),
        p99_ms=percentile(s, 99),
        on_time_pct=100 * sum(1 for t in s if t <= interval * ON_TIME_FACTOR) / n,
        missed_pct=100 * sum(1 for t in s if t > interval * MISSED_REFRESH_FACTOR) / n,
    )


def latest_run(names: Sequence[str]) -> Tuple[Optional[str], Dict[int, str]]:
    """Date stamp and FrameTimes file names (by pass) of the most recent run.

    The stamp is YY-MM-DD-HH-MM-SS, so the newest is the greatest."""
    runs: Dict[str, Dict[int, str]] = {}
    for name in names:
        m = FRAME_TIMES_RE.match(name)
        if m:
            runs.setdefault(m.group(2), {})[int(m.group(1))] = name
    if not runs:
        return None, {}
    stamp = max(runs)
    return stamp, dict(sorted(runs[stamp].items()))


def format_table(rows: Sequence[Tuple[str, FrameStats]], refresh_hz: float = DEFAULT_REFRESH_HZ) -> str:
    interval = 1000 / refresh_hz
    header = (
        f"{'':8}{'Frames':>7}{'Avg FPS':>9}{'1% low':>8}{'P50 ms':>8}{'P95 ms':>8}{'P99 ms':>8}"
        f"{'On time':>9}{'Missed':>8}"
    )
    lines = [header]
    for label, st in rows:
        lines.append(
            f"{label:8}{st.frames:>7}{st.avg_fps:>9.1f}{st.low1_fps:>8.1f}{st.p50_ms:>8.2f}{st.p95_ms:>8.2f}"
            f"{st.p99_ms:>8.2f}{st.on_time_pct:>8.1f}%{st.missed_pct:>7.2f}%"
        )
    lines.append("")
    lines.append(
        f"On time: frames within {interval * ON_TIME_FACTOR:.1f} ms (one {refresh_hz:g} Hz refresh + 10% timer jitter). "
        f"Missed: frames over {interval * MISSED_REFRESH_FACTOR:.1f} ms (a refresh was missed: judder)."
    )
    lines.append("1% low: average FPS of the slowest 1% of frames. Avg FPS: frames / total time.")
    return "\n".join(lines)


def commandline_is_ours(text: str) -> bool:
    return text.strip() == BENCH_ARGS


# --- Operations ------------------------------------------------------------------


def game_dir() -> Optional[Path]:
    pfx = steam.prefix()
    return steam.steam_dir(pfx) / GAME_REL if pfx else None


def find_benchmarks_dir() -> Optional[Path]:
    pfx = steam.prefix()
    if pfx is None:
        return None
    users = pfx / "drive_c" / "users"
    found = sorted(users.glob(f"*/{BENCH_REL}")) if users.exists() else []
    return found[0] if found else None


def prepare() -> int:
    game = game_dir()
    if game is None or not (game / "GTA5.exe").exists():
        print("Error: GTA V Legacy is not installed")
        return 1
    cmd = game / COMMANDLINE
    if cmd.exists() and not commandline_is_ours(cmd.read_text(errors="replace")):
        print(f"Error: {cmd} already has other options: add {BENCH_ARGS} to it yourself")
        return 1
    cmd.write_text(BENCH_ARGS + "\n")
    print(f"Created {cmd}")
    print("Now launch the game (metalrun run): it runs its benchmark, about 5 minutes, and closes.")
    print("Then run `metalrun bench` to see the results (it also removes commandline.txt).")
    return 0


def _cleanup_commandline(results_mtime: float) -> None:
    game = game_dir()
    cmd = game / COMMANDLINE if game else None
    if cmd is None or not cmd.exists() or not commandline_is_ours(cmd.read_text(errors="replace")):
        return
    if results_mtime > cmd.stat().st_mtime:
        cmd.unlink()
        print(f"\nRemoved {COMMANDLINE}: the next launch is a normal game.")
    else:
        print(f"\n{COMMANDLINE} is in place: launch the game (metalrun run) to run a new benchmark.")


def report(directory: Optional[Path] = None, refresh_hz: float = DEFAULT_REFRESH_HZ) -> int:
    if refresh_hz <= 0:
        print("Error: --hz must be positive")
        return 1
    directory = directory or find_benchmarks_dir()
    files = sorted(directory.glob("FrameTimes-Pass*-*.txt")) if directory and directory.is_dir() else []
    stamp, passes = latest_run([f.name for f in files])
    if not passes:
        print("Error: no GTA V benchmark results with frame times were found.\n")
        print(HOW_TO)
        return 1
    rows = []
    all_times: List[float] = []
    for number, name in passes.items():
        times = parse_frame_times((directory / name).read_text(errors="replace"))
        if times:
            rows.append((f"Pass {number}", frame_stats(times, refresh_hz)))
            all_times.extend(times)
    if not rows:
        print(f"Error: the FrameTimes files of {stamp} are empty")
        return 1
    rows.append(("All", frame_stats(all_times, refresh_hz)))
    print(f"GTA V benchmark {stamp} ({directory})\n")
    print(format_table(rows, refresh_hz))
    _cleanup_commandline(max((directory / name).stat().st_mtime for name in passes.values()))
    return 0
