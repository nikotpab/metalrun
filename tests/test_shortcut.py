import unittest
from pathlib import Path

from metalrun import shortcut


class ShortcutTest(unittest.TestCase):
    def test_script_quotes_paths_with_spaces(self):
        s = shortcut.build_script(Path("/Users/a b/metal run/metalrun.sh"), ["--profile", "bateria"])
        self.assertIn("'/Users/a b/metal run/metalrun.sh' run --profile bateria 2>&1", s)
        self.assertIn("display dialog errMsg", s)

    def test_applescript_string_escapes(self):
        self.assertEqual(shortcut.applescript_string('a "b" \\c'), '"a \\"b\\" \\\\c"')


if __name__ == "__main__":
    unittest.main()
