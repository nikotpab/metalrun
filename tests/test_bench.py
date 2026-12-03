import unittest

from metalrun import bench

FRAME_TIMES = "Frame\tTime(ms)\n0\t17.164\n1\t16.535\n2\t16.317\nnot a row\n3\t16.808\n"


class BenchTest(unittest.TestCase):
    def test_parse_frame_times_skips_header_and_junk(self):
        self.assertEqual(bench.parse_frame_times(FRAME_TIMES), [17.164, 16.535, 16.317, 16.808])

    def test_percentile_interpolates(self):
        values = [1.0, 2.0, 3.0, 4.0]
        self.assertEqual(bench.percentile(values, 0), 1.0)
        self.assertEqual(bench.percentile(values, 50), 2.5)
        self.assertEqual(bench.percentile(values, 100), 4.0)

    def test_frame_stats_at_60_hz(self):
        times = [16.6] * 97 + [20.0, 33.3, 50.0]
        st = bench.frame_stats(times)
        self.assertEqual(st.frames, 100)
        self.assertAlmostEqual(st.avg_fps, 1000 * 100 / sum(times))
        self.assertAlmostEqual(st.low1_fps, 20.0)  # the slowest 1% is the 50 ms frame
        self.assertAlmostEqual(st.on_time_pct, 97.0)  # within 18.3 ms
        self.assertAlmostEqual(st.missed_pct, 2.0)  # over 25 ms
        self.assertAlmostEqual(st.p50_ms, 16.6)

    def test_frame_stats_uses_the_refresh_rate(self):
        st = bench.frame_stats([8.3] * 9 + [12.0], refresh_hz=120)
        self.assertAlmostEqual(st.on_time_pct, 90.0)
        self.assertAlmostEqual(st.missed_pct, 0.0)

    def test_frame_stats_needs_frames(self):
        with self.assertRaises(ValueError):
            bench.frame_stats([])

    def test_latest_run_picks_newest_stamp(self):
        names = [
            "FrameTimes-Pass1-26-12-02-15-49-51.txt",
            "FrameTimes-Pass0-26-12-02-16-33-47.txt",
            "FrameTimes-Pass1-26-12-02-16-33-47.txt",
            "Benchmark-26-12-02-16-33-47.txt",
            "FrameTimes-Pass0-26-12-02-15-49-51.txt",
        ]
        stamp, passes = bench.latest_run(names)
        self.assertEqual(stamp, "26-12-02-16-33-47")
        self.assertEqual(list(passes), [0, 1])
        self.assertEqual(passes[1], "FrameTimes-Pass1-26-12-02-16-33-47.txt")

    def test_latest_run_without_files(self):
        self.assertEqual(bench.latest_run(["Benchmark-26-12-02-16-33-47.txt"]), (None, {}))

    def test_format_table_explains_thresholds(self):
        table = bench.format_table([("Pass 0", bench.frame_stats([16.6] * 100))])
        self.assertIn("Pass 0", table)
        self.assertIn("18.3 ms", table)
        self.assertIn("25.0 ms", table)

    def test_commandline_is_ours_only_when_exact(self):
        self.assertTrue(bench.commandline_is_ours("-benchmark -benchmarkFrameTimes\n"))
        self.assertFalse(bench.commandline_is_ours("-benchmark -benchmarkFrameTimes -windowed"))
        self.assertFalse(bench.commandline_is_ours(""))


if __name__ == "__main__":
    unittest.main()
