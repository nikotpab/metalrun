import json
import unittest

from metalrun import perf


def _line(ts, frame, pid=100, subsystem=""):
    return json.dumps(
        {
            "timestamp": ts,
            "processID": pid,
            "subsystem": subsystem,
            "eventMessage": f"metal-HUD: {frame},697.19,1621.74<private>",
        }
    )


class ParseTest(unittest.TestCase):
    def test_dedupes_double_lines(self):
        text = "\n".join(
            [
                _line("2026-12-01 21:26:16.607000-0500", 794),
                _line("2026-12-01 21:26:16.608000-0500", 794, subsystem="com.apple.metal.hud"),
                _line("2026-12-01 21:26:17.624000-0500", 855),
                "no es json",
            ]
        )
        samples = perf.parse_samples(text)
        self.assertEqual([f for _, f in samples[100]], [794, 855])

    def test_fps_series(self):
        series = perf.fps_series([(0.0, 0), (1.0, 60), (2.0, 115), (3.0, 10)])
        self.assertEqual(series, [60.0, 55.0])  # el reinicio del contador se descarta


class SummaryTest(unittest.TestCase):
    def test_smooth(self):
        s = perf.summarize([60.0] * 120 + [59.0] * 10)
        self.assertEqual(s.drops, 0)
        self.assertAlmostEqual(s.average, (60 * 120 + 59 * 10) / 130)

    def test_stutter_and_loading(self):
        s = perf.summarize([2.0, 3.0] + [60.0] * 95 + [50.0] * 5)
        self.assertEqual(s.loading, 2)
        self.assertEqual(s.drops, 5)
        self.assertEqual(s.worst, 50.0)
        self.assertAlmostEqual(s.drop_pct, 5.0)

    def test_only_loading(self):
        self.assertIsNone(perf.summarize([1.0, 2.0]))


if __name__ == "__main__":
    unittest.main()
