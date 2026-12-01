import os
import tempfile
import time
import unittest
from pathlib import Path

from metalrun import doctor
from metalrun.doctor import FAIL, OK, WARN, Check

GIB = doctor.GIB


class EvaluateVolumeTest(unittest.TestCase):
    def statuses(self, checks):
        return {c.name.split(": ")[1]: c.status for c in checks}

    def test_apfs_with_space_is_ok(self):
        s = self.statuses(doctor.evaluate_volume("ssd", "apfs", "USB", 500 * GIB))
        self.assertEqual(s, {"espacio": OK, "formato": OK, "conexion": OK})

    def test_exfat_warns_and_suggests_sparsebundle(self):
        checks = doctor.evaluate_volume("ssd", "exfat", "USB", 700 * GIB)
        fmt = next(c for c in checks if c.name.endswith("formato"))
        self.assertEqual(fmt.status, WARN)
        self.assertIn("sparsebundle", fmt.hint)

    def test_not_enough_space_fails(self):
        s = self.statuses(doctor.evaluate_volume("ssd", "apfs", "USB", 100 * GIB))
        self.assertEqual(s["espacio"], FAIL)

    def test_exact_needed_space_is_ok(self):
        s = self.statuses(doctor.evaluate_volume("ssd", "apfs", "USB", doctor.NEEDED_BYTES))
        self.assertEqual(s["espacio"], OK)

    def test_unknown_fs_warns(self):
        s = self.statuses(doctor.evaluate_volume("ssd", "", "", 500 * GIB))
        self.assertEqual(s["formato"], WARN)


class FindGptkTest(unittest.TestCase):
    def test_none_when_missing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(doctor.find_gptk([Path(d), Path(d) / "no-existe"]))

    def test_picks_most_recent(self):
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / "Game_Porting_Toolkit_3.0.dmg"
            new = Path(d) / "Game_Porting_Toolkit_4.0_beta_3.dmg"
            old.write_bytes(b"x")
            new.write_bytes(b"x")
            past = time.time() - 3600
            os.utime(old, (past, past))
            self.assertEqual(doctor.find_gptk([Path(d)]), new)

    def test_ignores_other_dmgs(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "Steam.dmg").write_bytes(b"x")
            self.assertIsNone(doctor.find_gptk([Path(d)]))


class OutputTest(unittest.TestCase):
    def test_exit_code(self):
        self.assertEqual(doctor.exit_code([Check("a", OK, ""), Check("b", WARN, "")]), 0)
        self.assertEqual(doctor.exit_code([Check("a", OK, ""), Check("b", FAIL, "")]), 1)

    def test_hint_shown_only_when_not_ok(self):
        self.assertNotIn("->", doctor.format_check(Check("a", OK, "bien", "pista")))
        self.assertIn("-> pista", doctor.format_check(Check("a", WARN, "ojo", "pista")))

    def test_mount_point_of_subdir(self):
        self.assertEqual(doctor.mount_point(Path("/usr/bin")), Path("/"))


if __name__ == "__main__":
    unittest.main()
