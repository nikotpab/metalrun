import unittest
from pathlib import Path

from metalrun import wine

WS = "/Users/x/Library/Application Support/metalrun/engines/crossover-26.3.0/lib/wine/../../bin/wineserver"
PS = f"""  101 /usr/sbin/cfprefsd agent HOME=/Users/x
  202 {WS} WINEPREFIX=/Volumes/metalrun/prefixes/steam-crossover WINEDEBUG=-all WINEMSYNC=0 HOME=/Users/x
  303 {WS} WINEPREFIX=/Volumes/metalrun/prefixes/probe-crossover WINEMSYNC=1 HOME=/Users/x
  404 C:\\Program Files (x86)\\Steam\\steam.exe -cef-disable-gpu
"""


class ServerParseTest(unittest.TestCase):
    def test_msync_mode_per_prefix(self):
        self.assertFalse(wine.parse_server_msync(PS, Path("/Volumes/metalrun/prefixes/steam-crossover")))
        self.assertTrue(wine.parse_server_msync(PS, Path("/Volumes/metalrun/prefixes/probe-crossover")))

    def test_no_server(self):
        self.assertIsNone(wine.parse_server_msync(PS, Path("/Volumes/metalrun/prefixes/otro")))

    def test_prefix_boundary(self):
        # .../steam no debe coincidir con .../steam-crossover
        self.assertIsNone(wine.parse_server_msync(PS, Path("/Volumes/metalrun/prefixes/steam")))

    def test_server_without_msync_var_is_off(self):
        ps = f"  9 {WS} WINEPREFIX=/p/a HOME=/Users/x\n"
        self.assertFalse(wine.parse_server_msync(ps, Path("/p/a")))

    def test_servers_under_root(self):
        found = wine.parse_servers_under(PS, Path("/Volumes/metalrun"))
        self.assertEqual(
            found,
            ["/Volumes/metalrun/prefixes/steam-crossover", "/Volumes/metalrun/prefixes/probe-crossover"],
        )
        self.assertEqual(wine.parse_servers_under(PS, Path("/Volumes/otro")), [])


if __name__ == "__main__":
    unittest.main()
