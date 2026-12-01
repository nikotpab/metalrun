import tempfile
import unittest
from pathlib import Path

from metalrun import steam

FAKE_SETUP = b"MZ\x90\x00" + b"\x00" * 64 + b"Nullsoft.NSIS.exehead" + b"\x00" * 16 + b"Valve Corp.1"


class SteamTest(unittest.TestCase):
    def test_accepts_valve_installer(self):
        self.assertIsNone(steam.looks_like_valve_installer(FAKE_SETUP))

    def test_rejects_non_exe(self):
        self.assertIn("ejecutable", steam.looks_like_valve_installer(b"<html>error</html>"))

    def test_rejects_non_nsis(self):
        self.assertIn("NSIS", steam.looks_like_valve_installer(b"MZ" + b"Valve Corp."))

    def test_rejects_unsigned(self):
        self.assertIn("Valve", steam.looks_like_valve_installer(b"MZ" + b"Nullsoft"))

    def test_steam_args(self):
        exe = r"C:\Program Files (x86)\Steam\steam.exe"
        self.assertEqual(steam.steam_args(), [exe, "-cef-disable-gpu", "-cef-disable-sandbox"])
        self.assertEqual(steam.steam_args(["-silent"])[-1], "-silent")
        self.assertEqual(steam.steam_args(defaults=False), [exe])

    def test_is_installed(self):
        with tempfile.TemporaryDirectory() as d:
            pfx = Path(d)
            self.assertFalse(steam.is_installed(pfx))
            sd = steam.steam_dir(pfx)
            sd.mkdir(parents=True)
            (sd / "Steam.exe").write_bytes(b"MZ")
            self.assertTrue(steam.is_installed(pfx))


if __name__ == "__main__":
    unittest.main()
