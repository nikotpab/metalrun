import tempfile
import unittest
from pathlib import Path

from metalrun import fullscreen, registry

# Prefijo de una version anterior de metalrun: captura de pantallas y sin pantalla completa nativa.
OLD_USER_REG = """WINE REGISTRY Version 2

[Software\\\\Wine\\\\AppDefaults\\\\GTA5.exe\\\\Mac Driver] 1796179236
#time=1dd820682f01178
"CaptureDisplaysForFullscreen"="y"

[Software\\\\Wine\\\\Mac Driver] 1796155508
"AllowSetGamma"=dword:00000000
"""

USER_REG = """WINE REGISTRY Version 2

[Software\\\\Wine\\\\AppDefaults\\\\GTA5.exe\\\\Mac Driver] 1796179236
"CaptureDisplaysForFullscreen"="n"
"NativeFullscreen"="y"
"""


class FullscreenTest(unittest.TestCase):
    def test_key_is_per_game(self):
        self.assertEqual(fullscreen.KEY, r"Software\Wine\AppDefaults\GTA5.exe\Mac Driver")

    def test_configured(self):
        self.assertTrue(fullscreen.configured(USER_REG))
        self.assertFalse(fullscreen.configured(USER_REG.replace('"NativeFullscreen"="y"', '"NativeFullscreen"="n"')))
        self.assertIsNone(fullscreen.configured(OLD_USER_REG))
        self.assertIsNone(fullscreen.configured("WINE REGISTRY Version 2\n"))

    def test_old_prefix_drops_display_capture(self):
        self.assertEqual(
            registry.missing(fullscreen.entries(True), OLD_USER_REG),
            [(fullscreen.KEY, "NativeFullscreen", "y"), (fullscreen.KEY, "CaptureDisplaysForFullscreen", "n")],
        )

    def test_entries_and_missing(self):
        self.assertEqual(registry.missing(fullscreen.entries(True), USER_REG), [])
        self.assertEqual(
            registry.missing(fullscreen.entries(False), USER_REG),
            [(fullscreen.KEY, "NativeFullscreen", "n")],
        )

    def test_reg_file(self):
        text = registry.reg_file(fullscreen.entries(True))
        self.assertIn("[HKEY_CURRENT_USER\\Software\\Wine\\AppDefaults\\GTA5.exe\\Mac Driver]", text)
        self.assertIn('"NativeFullscreen"="y"', text)
        self.assertIn('"CaptureDisplaysForFullscreen"="n"', text)

    def test_engine_supports(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp)
            self.assertIsNone(fullscreen.engine_supports(lib))
            so = lib / "wine" / "x86_64-unix" / "winemac.so"
            so.parent.mkdir(parents=True)
            so.write_bytes(b"\x00CaptureDisplaysForFullscreen\x00")
            self.assertFalse(fullscreen.engine_supports(lib))
            so.write_bytes(b"\x00CaptureDisplaysForFullscreen\x00NativeFullscreen\x00")
            self.assertTrue(fullscreen.engine_supports(lib))


if __name__ == "__main__":
    unittest.main()
