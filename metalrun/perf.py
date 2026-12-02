"""`metalrun perf`: resume el registro del Metal Performance HUD (`metalrun run --perf`).

Con MTL_HUD_LOG_ENABLED=1 el HUD escribe en el log del sistema, aproximadamente cada segundo, una
linea `metal-HUD: <fotograma>,<a>,<b><detalle>`. El detalle por fotograma llega redactado
(`<private>`) sin permisos de administrador, pero el numero de fotograma es publico: la diferencia
entre dos lineas dividida por el tiempo entre ellas da los FPS de ese segundo. Un segundo por debajo
del ~95 % del refresco significa que hubo al menos un fotograma perdido: un tiron.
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
# Menos de esto es una pantalla de carga o el juego en pausa, no un tiron.
LOADING_FPS = 10.0
DROP_RATIO = 0.95

Sample = Tuple[float, int]  # (segundos epoch, numero de fotograma)


def _ts(text: str) -> Optional[float]:
    for fmt in ("%Y-%m-%d %H:%M:%S.%f%z", "%Y-%m-%d %H:%M:%S%z"):
        try:
            return datetime.strptime(text, fmt).timestamp()
        except ValueError:
            continue
    return None


def parse_samples(ndjson_text: str) -> Dict[int, List[Sample]]:
    """Muestras por PID a partir de `log show --style ndjson`. Quita duplicados (el HUD escribe
    cada linea dos veces, con y sin subsistema)."""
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
    """FPS de cada intervalo entre lineas consecutivas (descarta reinicios del contador)."""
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
        print(f"ℹ️  No hay datos del HUD en los ultimos {minutes} min. Lanza con: metalrun run --perf --restart")
        return 1
    pid, data = max(samples.items(), key=lambda kv: len(kv[1]))
    s = summarize(fps_series(data), refresh)
    if s is None:
        print("ℹ️  Solo hay pantallas de carga en el registro: juega un rato y vuelve a mirar")
        return 1
    print(f"Rendimiento (PID {pid}, ultimos {minutes} min, {s.seconds} s jugando, {s.loading} s de carga)")
    print(f"  FPS medio:      {s.average:5.1f}")
    print(f"  1% bajo:        {s.low1:5.1f}")
    print(f"  Peor segundo:   {s.worst:5.1f}")
    print(f"  Segundos con caidas (<{refresh * DROP_RATIO:.0f} FPS): {s.drops} ({s.drop_pct:.1f}%)")
    if s.drop_pct < 2:
        print("✅ Fluido: casi todos los segundos a tope de refresco")
    elif s.average >= refresh * DROP_RATIO:
        print("⚠️  Va a tope pero con tirones sueltos (shaders nuevos, carga de zonas o falta de memoria)")
    else:
        print("⚠️  No llega al refresco: baja calidad (metalrun tune rendimiento) o el tope de FPS")
    return 0
