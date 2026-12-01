import unittest
import xml.etree.ElementTree as ET

from metalrun import tune

# Extracto con la estructura de un settings.xml real de GTA V (valores de ejemplo).
SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<Settings>
  <version value="27" />
  <configSource>SMC_USER</configSource>
  <graphics>
    <Tessellation value="1" />
    <GrassQuality value="2" />
    <MSAA value="4" />
    <ReflectionMSAA value="0" />
    <FXAA_Enabled value="false" />
    <TXAA_Enabled value="false" />
    <DX_Version value="2" />
    <SSAO value="1" />
    <MotionBlurStrength value="0.500000" />
  </graphics>
  <video>
    <ScreenWidth value="1470" />
    <ScreenHeight value="956" />
    <Windowed value="0" />
    <VSync value="1" />
  </video>
  <VideoCardDescription>AMD Compatibility Mode</VideoCardDescription>
</Settings>
"""


class TuneTest(unittest.TestCase):
    def test_changes_only_existing_nodes(self):
        new_xml, changes, missing = tune.apply_preset(SAMPLE, tune.PRESETS["equilibrado"])
        root = ET.fromstring(new_xml.split("\n", 1)[1])
        self.assertEqual(root.find("video/Windowed").get("value"), "2")
        self.assertEqual(root.find("video/VSync").get("value"), "0")
        self.assertEqual(root.find("graphics/MSAA").get("value"), "0")
        self.assertEqual(root.find("graphics/GrassQuality").get("value"), "0")
        self.assertEqual(root.find("graphics/FXAA_Enabled").get("value"), "true")
        # Nodos que no existen se reportan, no se crean.
        self.assertIn("graphics/HdStreamingInFlight", missing)
        self.assertIsNone(root.find("graphics/HdStreamingInFlight"))
        # Lo que no toca el preset queda igual (resolucion, descripcion de la GPU).
        self.assertEqual(root.find("video/ScreenWidth").get("value"), "1470")
        self.assertEqual(root.findtext("VideoCardDescription"), "AMD Compatibility Mode")
        self.assertIn("video/Windowed: 0 -> 2", changes)

    def test_idempotent(self):
        once, _, _ = tune.apply_preset(SAMPLE, tune.PRESETS["equilibrado"])
        _, changes, _ = tune.apply_preset(once, tune.PRESETS["equilibrado"])
        self.assertEqual(changes, [])

    def test_performance_preset_is_superset(self):
        for key, value in tune.COMMON.items():
            self.assertEqual(tune.PRESETS["rendimiento"][key], value)

    def test_rejects_invalid_xml(self):
        with self.assertRaises(ET.ParseError):
            tune.apply_preset("<Settings>", tune.PRESETS["equilibrado"])


if __name__ == "__main__":
    unittest.main()
