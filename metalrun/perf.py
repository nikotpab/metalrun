"""`metalrun perf`: summarizes the Metal Performance HUD log (`metalrun run --perf`).

With MTL_HUD_LOG_ENABLED=1 the HUD writes to the system log, roughly every second, a line
`metal-HUD: <frame>,<a>,<b><detail>`. The per-frame detail arrives redacted (`<private>`) without
admin rights, but the frame number is public: the difference between two lines divided by the time
between them gives that second's FPS. A second below ~95% of the refresh rate means at least one
frame was dropped: a stutter.
"""

from __future__ import annotations

import json
import re
import statistics
import subprocess
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional, Tuple

HUD_RE = re.compile(r"metal-HUD: (\d+),")
PREDICATE = 'eventMessage BEGINSWITH "metal-HUD:"'
# Less than this is a loading screen or the game paused, not a stutter.
LOADING_FPS = 10.0
DROP_RATIO = 0.95

Sample = Tuple[float, int]  # (epoch seconds, frame number)


def _ts(text: str) -> Optional[float]:
    for fmt in ("%Y-%m-%d %H:%M:%S.%f%z", "%Y-%m-%d %H:%M:%S%z"):
        try:
            return datetime.strptime(text, fmt).timestamp()
        except ValueError:
            continue
    return None


def parse_samples(ndjson_text: str) -> Dict[int, List[Sample]]:
    """Samples per PID from `log show --style ndjson`. Removes duplicates (the HUD writes each
    line twice, with and without a subsystem)."""
    out: Dict[int, Dict[int, float]] = {}
    for line in ndjson_text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        m = HUD_RE.search(e.get("eventMessage", ""))
        t = _ts(e.get("timestamp", ""))
        if not m or t is None:
            continue
        frames = out.setdefault(int(e.get("processID", 0)), {})
        frames.setdefault(int(m.group(1)), t)
    return {pid: sorted((t, f) for f, t in frames.items()) for pid, frames in out.items()}


def fps_series(samples: List[Sample]) -> List[float]:
    """FPS of each interval between consecutive lines (drops counter resets)."""
    series = []
    for (t0, f0), (t1, f1) in zip(samples, samples[1:]):
        if t1 > t0 and f1 >= f0:
            series.append((f1 - f0) / (t1 - t0))
    return series


@dataclass
class Summary:
    seconds: int
    loading: int
    average: float
    low1: float
    worst: float
    drops: int
    refresh: int

    @property
    def drop_pct(self) -> float:
        return 100.0 * self.drops / self.seconds if self.seconds else 0.0


def summarize(series: List[float], refresh: int = 60) -> Optional[Summary]:
    playing = [x for x in series if x >= LOADING_FPS]
    if not playing:
        return None
    ordered = sorted(playing)
    low1 = ordered[max(0, int(len(ordered) * 0.01) - 1)] if len(ordered) >= 100 else ordered[0]
    drops = sum(1 for x in playing if x < refresh * DROP_RATIO)
    return Summary(
        seconds=len(playing),
        loading=len(series) - len(playing),
        average=statistics.fmean(playing),
        low1=low1,
        worst=ordered[0],
        drops=drops,
        refresh=refresh,
    )


def _log_show(minutes: int) -> str:
    res = subprocess.run(
        ["log", "show", "--last", f"{minutes}m", "--style", "ndjson", "--predicate", PREDICATE],
        capture_output=True,
        text=True,
    )
    return res.stdout


def report(minutes: int = 15, refresh: int = 60) -> int:
    samples = parse_samples(_log_show(minutes))
    if not samples:
        print(f"ℹ️  No HUD data in the last {minutes} min. Launch with: metalrun run --perf --restart")
        return 1
    pid, data = max(samples.items(), key=lambda kv: len(kv[1]))
    s = summarize(fps_series(data), refresh)
    if s is None:
        print("ℹ️  The log only has loading screens: play for a while and check again")
        return 1
    print(f"Performance (PID {pid}, last {minutes} min, {s.seconds} s playing, {s.loading} s loading)")
    print(f"  Average FPS:    {s.average:5.1f}")
    print(f"  1% low:         {s.low1:5.1f}")
    print(f"  Worst second:   {s.worst:5.1f}")
    print(f"  Seconds with drops (<{refresh * DROP_RATIO:.0f} FPS): {s.drops} ({s.drop_pct:.1f}%)")
    if s.drop_pct < 2:
        print("✅ Smooth: almost every second at the full refresh rate")
    elif s.average >= refresh * DROP_RATIO:
        print("⚠️  At the cap but with occasional stutters (new shaders, area streaming or low memory)")
    else:
        print("⚠️  Below the refresh rate: lower the quality (metalrun tune performance) or the FPS cap")
    return 0
