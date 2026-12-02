import tempfile
import unittest
from pathlib import Path
from unittest import mock

from metalrun import debugger, registry

# system.reg de un prefijo recien creado: Wine lanza winedbg al caerse un proceso.
SYSTEM_REG = """WINE REGISTRY Version 2
;; All keys relative to REGISTRY\\\\Machine

[Software\\\\Microsoft\\\\Windows NT\\\\CurrentVersion\\\\AeDebug] 1796155376
#time=1dd81cef4c1c4be
"Auto"="1"
"Debugger"="winedbg --auto %ld %ld"

[Software\\\\Wow6432Node\\\\Microsoft\\\\Windows NT\\\\CurrentVersion\\\\AeDebug] 1796155377
#time=1dd81cef5e2f854
"Auto"="1"
"Debugger"="winedbg --auto %ld %ld"
"""


class DebuggerTest(unittest.TestCase):
    def test_fresh_prefix_needs_both_keys(self):
        self.assertEqual(registry.missing(debugger.ENTRIES, SYSTEM_REG), debugger.ENTRIES)

    def test_disabled_prefix_needs_nothing(self):
        text = SYSTEM_REG.replace('"Debugger"="winedbg --auto %ld %ld"', '"Debugger"=""')
        self.assertEqual(registry.missing(debugger.ENTRIES, text), [])

    def test_reg_file_targets_local_machine(self):
        text = registry.reg_file(debugger.ENTRIES, "HKEY_LOCAL_MACHINE")
        self.assertIn("[HKEY_LOCAL_MACHINE\\Software\\Microsoft\\Windows NT\\CurrentVersion\\AeDebug]", text)
        self.assertIn("[HKEY_LOCAL_MACHINE\\Software\\Wow6432Node\\Microsoft\\Windows NT\\CurrentVersion\\AeDebug]", text)
        self.assertEqual(text.count('"Debugger"=""'), 2)
        self.assertNotIn("HKEY_CURRENT_USER", text)

    def test_apply_machine_reads_system_reg(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp)
            (prefix / "system.reg").write_text(SYSTEM_REG)
            (prefix / "user.reg").write_text("WINE REGISTRY Version 2\n")
            with mock.patch.object(registry, "import_text", return_value=True) as imp:
                self.assertEqual(registry.apply(prefix, debugger.ENTRIES, machine=True), debugger.ENTRIES)
            imp.assert_called_once()
            self.assertIn("[HKEY_LOCAL_MACHINE\\", imp.call_args[0][1])

            (prefix / "system.reg").write_text(SYSTEM_REG.replace("winedbg --auto %ld %ld", ""))
            with mock.patch.object(registry, "import_text") as imp:
                self.assertEqual(registry.apply(prefix, debugger.ENTRIES, machine=True), [])
            imp.assert_not_called()

    def test_ensure_without_prefix(self):
        with mock.patch.object(debugger.steam, "prefix", return_value=None):
            self.assertFalse(debugger.ensure())


if __name__ == "__main__":
    unittest.main()
