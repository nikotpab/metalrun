import os
import plistlib
import tempfile
import unittest
from pathlib import Path

from metalrun import config, storage


class PureTest(unittest.TestCase):
    def test_needs_image(self):
        self.assertTrue(storage.needs_image("exfat"))
        self.assertTrue(storage.needs_image("ntfs"))
        self.assertTrue(storage.needs_image(""))
        self.assertFalse(storage.needs_image("apfs"))
        self.assertFalse(storage.needs_image("APFS"))
        self.assertFalse(storage.needs_image("hfs"))

    def test_create_cmd_is_apfs_sparsebundle(self):
        cmd = storage.create_cmd(Path("/Volumes/ssd con espacio/metalrun.sparsebundle"), 250)
        self.assertEqual(cmd[:2], ["hdiutil", "create"])
        self.assertIn("SPARSEBUNDLE", cmd)
        self.assertEqual(cmd[cmd.index("-fs") + 1], "APFS")
        self.assertEqual(cmd[cmd.index("-size") + 1], "250g")
        # La ruta con espacios va como un solo argumento.
        self.assertEqual(cmd[-1], "/Volumes/ssd con espacio/metalrun.sparsebundle")

    def test_detach_cmd_force(self):
        self.assertNotIn("-force", storage.detach_cmd(Path("/Volumes/metalrun")))
        self.assertIn("-force", storage.detach_cmd(Path("/Volumes/metalrun"), force=True))

    def test_parse_attach_plist(self):
        data = plistlib.dumps(
            {
                "system-entities": [
                    {"dev-entry": "/dev/disk9", "content-hint": "GUID_partition_scheme"},
                    {"dev-entry": "/dev/disk9s1"},
                    {"dev-entry": "/dev/disk10s1", "mount-point": "/Volumes/metalrun"},
                ]
            }
        )
        self.assertEqual(storage.parse_attach_plist(data), Path("/Volumes/metalrun"))

    def test_parse_attach_plist_without_mount(self):
        self.assertIsNone(storage.parse_attach_plist(plistlib.dumps({"system-entities": [{}]})))

    def test_parse_info_plist_finds_bundle(self):
        with tempfile.TemporaryDirectory() as d:
            bundle = Path(d) / "metalrun.sparsebundle"
            bundle.mkdir()
            other = Path(d) / "otro.dmg"
            data = plistlib.dumps(
                {
                    "images": [
                        {"image-path": str(other), "system-entities": [{"mount-point": "/Volumes/Otro"}]},
                        {"image-path": str(bundle), "system-entities": [{"mount-point": "/Volumes/metalrun"}]},
                    ]
                }
            )
            self.assertEqual(storage.parse_info_plist(data, bundle), Path("/Volumes/metalrun"))

    def test_parse_info_plist_not_mounted(self):
        data = plistlib.dumps({"images": []})
        self.assertIsNone(storage.parse_info_plist(data, Path("/no/existe.sparsebundle")))


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.environ.get(config.CONFIG_ENV)
        os.environ[config.CONFIG_ENV] = self.tmp.name

    def tearDown(self):
        if self.old is None:
            os.environ.pop(config.CONFIG_ENV, None)
        else:
            os.environ[config.CONFIG_ENV] = self.old
        self.tmp.cleanup()

    def test_empty_when_missing(self):
        self.assertEqual(config.load(), {})

    def test_round_trip(self):
        cfg = {"storage": {"mode": "image", "bundle": "/Volumes/ssd ñ/metalrun.sparsebundle"}}
        config.save(cfg)
        self.assertEqual(config.load(), cfg)


if __name__ == "__main__":
    unittest.main()
