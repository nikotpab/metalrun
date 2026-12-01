import tempfile
import unittest
from pathlib import Path

from metalrun import cache, status


class StatusHelpersTest(unittest.TestCase):
    def test_describe_state(self):
        self.assertEqual(status.describe_state(4), "instalado")
        self.assertEqual(status.describe_state(1026), "actualizando, necesita actualizar")
        self.assertEqual(status.describe_state(None), "desconocido")

    def test_parse_acf_number(self):
        acf = '"BytesToDownload"\t\t"124602905312"\n"BytesDownloaded"\t\t"0"'
        self.assertEqual(status.parse_acf_number(acf, "BytesToDownload"), 124602905312)
        self.assertEqual(status.parse_acf_number(acf, "BytesDownloaded"), 0)
        self.assertIsNone(status.parse_acf_number(acf, "SizeOnDisk"))

    def test_last_download_rate(self):
        log = (
            "[2026-12-01 17:28:05] Current download rate: 51.707 Mbps\n"
            "[2026-12-01 17:29:06] Current download rate: 58.752 Mbps\n"
        )
        self.assertEqual(status.last_download_rate(log), "59 Mbps (2026-12-01 17:29:06)")
        self.assertIsNone(status.last_download_rate("nada"))


class CacheTest(unittest.TestCase):
    def test_is_exe_running(self):
        ps = "C:\\Program Files (x86)\\Steam\\steam.exe -cef-disable-gpu\nC:\\Games\\GTA V\\GTA5.exe -x\n"
        self.assertTrue(cache.is_exe_running("GTA5.exe", ps))
        self.assertTrue(cache.is_exe_running("steam.exe", ps))
        self.assertFalse(cache.is_exe_running("GTA5.exe", "C:\\x\\PlayGTAV.exe\n"))

    def test_is_exe_running_path_with_dash(self):
        ps = "C:\\Juegos\\Grand Theft Auto V - Legacy\\GTA5.exe -scOfflineOnly\n"
        self.assertTrue(cache.is_exe_running("GTA5.exe", ps))
        # No confundir con un ejecutable que solo termina igual.
        self.assertFalse(cache.is_exe_running("GTA5.exe", "C:\\x\\NoGTA5.exe\n"))

    def test_entries_and_size(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "GTA5.exe").mkdir()
            (root / "GTA5.exe" / "shaders.cache").write_bytes(b"x" * 1000)
            (root / "steam.exe").mkdir()
            self.assertEqual(cache.entries(root), [("GTA5.exe", 1000), ("steam.exe", 0)])
            self.assertEqual(cache.entries(root / "no-existe"), [])


if __name__ == "__main__":
    unittest.main()
