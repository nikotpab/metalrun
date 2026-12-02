import unittest

from metalrun import rockstar

BUILTIN = b"MZ" + b"\0" * (rockstar.MARKER_OFFSET - 2) + rockstar.BUILTIN_MARKER + b"\0" * 64

USER_REG_OK = """WINE REGISTRY Version 2
;; All keys relative to \\\\User\\\\S-1-5-21

[Software\\\\Wine\\\\AppDefaults\\\\Launcher.exe\\\\Direct3D] 1796155373
#time=1dd81cef34352ce
"renderer"="gl"

[Software\\\\Wine\\\\AppDefaults\\\\Launcher.exe\\\\DllOverrides] 1796155373
"d3d10core"="builtin"
"d3d11"="native,builtin"
"d3d12"=""
"dxgi"="native,builtin"
"nvapi"=""
"nvapi64"=""
"nvngx"=""

[Software\\\\Wine\\\\DllOverrides] 1796155373
#time=1dd81cef34352ce
"d3d11"="builtin"
"dxgi"="builtin"
"mscoree"=""
"""


class MarkerTest(unittest.TestCase):
    def test_strip_removes_marker_only(self):
        out = rockstar.strip_builtin_marker(BUILTIN)
        self.assertFalse(rockstar.has_builtin_marker(out))
        self.assertEqual(len(out), len(BUILTIN))
        self.assertTrue(out.startswith(b"MZ"))
        self.assertEqual(out[rockstar.MARKER_OFFSET + 16 :], BUILTIN[rockstar.MARKER_OFFSET + 16 :])

    def test_rejects_native_dll(self):
        with self.assertRaises(ValueError):
            rockstar.strip_builtin_marker(rockstar.strip_builtin_marker(BUILTIN))
        with self.assertRaises(ValueError):
            rockstar.strip_builtin_marker(b"not a pe file at all" * 10)


class RegistryTest(unittest.TestCase):
    def test_parse_section(self):
        vals = rockstar.parse_reg_section(USER_REG_OK, rockstar.APP_DLL_KEY)
        self.assertEqual(vals["d3d11"], "native,builtin")
        self.assertEqual(vals["nvapi64"], "")
        self.assertEqual(rockstar.parse_reg_section(USER_REG_OK, r"Software\Nada"), {})

    def test_complete_registry_has_nothing_missing(self):
        self.assertEqual(rockstar.missing_registry(USER_REG_OK), [])

    def test_empty_registry_needs_everything(self):
        self.assertEqual(rockstar.missing_registry(""), rockstar.REGISTRY)

    def test_global_override_keeps_game_on_d3dmetal(self):
        # Without a global d3d11=builtin, GTA5.exe would also load the native DLL from system32.
        reg = USER_REG_OK.replace('"d3d11"="builtin"\n', "")
        self.assertEqual(rockstar.missing_registry(reg), [(rockstar.GLOBAL_KEY, "d3d11", "builtin")])

    def test_reg_file_format(self):
        text = rockstar.reg_file(rockstar.REGISTRY)
        self.assertTrue(text.startswith("REGEDIT4\n"))
        self.assertIn("[HKEY_CURRENT_USER\\Software\\Wine\\AppDefaults\\Launcher.exe\\Direct3D]", text)
        self.assertIn('"renderer"="gl"', text)
        self.assertIn('"nvapi64"=""', text)


if __name__ == "__main__":
    unittest.main()
