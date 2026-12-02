import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from metalrun import config, registry, retina

# user.reg de un prefijo sin modo Retina (DPI de Windows por defecto).
USER_REG = """WINE REGISTRY Version 2

[Control Panel\\\\Desktop] 1796155376
"DragFullWindows"="0"
"LogPixels"=dword:00000060

[Software\\\\Wine\\\\Mac Driver] 1796155508
"AllowSetGamma"=dword:00000000
"""


class RegistryDwordTest(unittest.TestCase):
    def test_parse_dword(self):
        values = registry.parse_section(USER_REG, r"Software\Wine\Mac Driver")
        self.assertEqual(values["allowsetgamma"], "dword:00000000")
        self.assertEqual(registry.parse_section(USER_REG, r"Control Panel\Desktop")["logpixels"], "dword:00000060")

    def test_dword_format(self):
        self.assertEqual(registry.dword(192), "dword:000000c0")
        self.assertEqual(registry.dword(96), "dword:00000060")

    def test_reg_file_writes_dword_unquoted(self):
        text = registry.reg_file([(r"Control Panel\Desktop", "LogPixels", registry.dword(192))])
        self.assertIn('"LogPixels"=dword:000000c0', text)
        self.assertNotIn('"dword:', text)


class RetinaTest(unittest.TestCase):
    def test_off_prefix_needs_both_values(self):
        self.assertIsNone(retina.configured(USER_REG))
        self.assertEqual(
            registry.missing(retina.entries(True), USER_REG),
            [(retina.MAC_DRIVER_KEY, "RetinaMode", "y"), (retina.DESKTOP_KEY, "LogPixels", "dword:000000c0")],
        )
        # Apagado: falta solo marcar RetinaMode=n; el DPI ya es el normal.
        self.assertEqual(registry.missing(retina.entries(False), USER_REG), [(retina.MAC_DRIVER_KEY, "RetinaMode", "n")])

    def test_on_prefix(self):
        text = USER_REG.replace('"LogPixels"=dword:00000060', '"LogPixels"=dword:000000c0').replace(
            '"AllowSetGamma"=dword:00000000', '"AllowSetGamma"=dword:00000000\n"RetinaMode"="y"'
        )
        self.assertTrue(retina.configured(text))
        self.assertEqual(registry.missing(retina.entries(True), text), [])


class RetinaChoiceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {config.CONFIG_ENV: self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_default_off(self):
        self.assertFalse(retina.chosen())
        self.assertEqual(retina.session_value(), "0")

    def test_ensure_remembers_choice(self):
        prefix = Path(self.tmp.name)
        with mock.patch.object(registry, "apply", return_value=retina.entries(True)):
            self.assertTrue(retina.ensure(True, prefix))
        self.assertTrue(retina.chosen())
        self.assertEqual(retina.session_value(), "1")
        with mock.patch.object(registry, "apply", return_value=[]):
            self.assertFalse(retina.ensure(False, prefix))
        self.assertFalse(retina.chosen())

    def test_registry_failure(self):
        with mock.patch.object(registry, "apply", return_value=None):
            self.assertIsNone(retina.ensure(True, Path(self.tmp.name)))
        self.assertFalse(retina.chosen())


if __name__ == "__main__":
    unittest.main()
