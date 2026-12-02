import json
import unittest
import xml.etree.ElementTree as ET

from metalrun import tune

# Extracto con la estructura de un settings.xml real de GTA V (valores de ejemplo).
SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<Settings>
  <version value="27" />
  <configSource>SMC_AUTO</configSource>
  <graphics>
    <Tessellation value="1" />
    <GrassQuality value="2" />
    <MSAA value="4" />
    <ReflectionMSAA value="0" />
    <FXAA_Enabled value="false" />
    <TXAA_Enabled value="false" />
    <DX_Version value="2" />
    <SSAO value="1" />
    <AnisotropicFiltering value="0" />
    <MotionBlurStrength value="0.500000" />
  </graphics>
  <video>
    <ScreenWidth value="1470" />
    <ScreenHeight value="1176" />
    <RefreshRate value="0" />
    <Windowed value="1" />
    <VSync value="2" />
  </video>
  <VideoCardDescription>AMD Compatibility Mode</VideoCardDescription>
</Settings>
"""

# Salida real (recortada) de `system_profiler -json SPDisplaysDataType` en un MacBook Air M5.
PROFILER = json.dumps(
    {
        "SPDisplaysDataType": [
            {
                "sppci_model": "Apple M5",
                "spdisplays_ndrvs": [
                    {
                        "_name": "Color LCD",
                        "_spdisplays_pixels": "2940 x 1912",
                        "_spdisplays_resolution": "1470 x 956 @ 60.00Hz",
                        "spdisplays_main": "spdisplays_yes",
                        "spdisplays_pixelresolution": "spdisplays_2560x1664Retina",
                    }
                ],
            }
        ]
    }
)
AIR = tune.Display(native=(2560, 1664), desktop=(1470, 956), refresh=60)


def _root(xml):
    return ET.fromstring(xml.split("\n", 1)[1])


class DisplayTest(unittest.TestCase):
    def test_parse_macbook_air(self):
        self.assertEqual(tune.parse_display(PROFILER), AIR)

    def test_parse_failures(self):
        self.assertIsNone(tune.parse_display("no es json"))
        self.assertIsNone(tune.parse_display(json.dumps({"SPDisplaysDataType": []})))

    def test_external_main_display_without_retina_field(self):
        data = json.loads(PROFILER)
        d = data["SPDisplaysDataType"][0]["spdisplays_ndrvs"][0]
        del d["spdisplays_pixelresolution"]
        d["_spdisplays_pixels"] = "3840 x 2160"
        d["_spdisplays_resolution"] = "1920 x 1080 @ 120.00Hz"
        self.assertEqual(tune.parse_display(json.dumps(data)), tune.Display((3840, 2160), (1920, 1080), 120))


class VideoTest(unittest.TestCase):
    def test_fullscreen_native(self):
        v = tune.video_settings(AIR, tune.PANTALLA_COMPLETA, "nativa")
        self.assertEqual(v[("video", "Windowed")], "0")
        self.assertEqual((v[("video", "ScreenWidth")], v[("video", "ScreenHeight")]), ("2560", "1664"))
        self.assertEqual(v[("video", "RefreshRate")], "60")
        self.assertEqual(v[("video", "VSync")], "1")

    def test_borderless_uses_desktop_size(self):
        v = tune.video_settings(AIR, tune.PANTALLA_VENTANA, "nativa")
        self.assertEqual(v[("video", "Windowed")], "2")
        self.assertEqual((v[("video", "ScreenWidth")], v[("video", "ScreenHeight")]), ("1470", "956"))

    def test_fullscreen_below_notch(self):
        notch = tune.Display(native=(2560, 1664), desktop=(1280, 832), refresh=60, notch=True)
        v = tune.video_settings(notch, tune.PANTALLA_COMPLETA, "nativa")
        self.assertEqual((v[("video", "ScreenWidth")], v[("video", "ScreenHeight")]), ("2560", "1600"))
        v = tune.video_settings(notch, tune.PANTALLA_COMPLETA, "escritorio")
        self.assertEqual((v[("video", "ScreenWidth")], v[("video", "ScreenHeight")]), ("1280", "800"))
        # Sin bordes no hay Space propio: la ventana cubre tambien la franja del notch.
        v = tune.video_settings(notch, tune.PANTALLA_VENTANA, "nativa")
        self.assertEqual((v[("video", "ScreenWidth")], v[("video", "ScreenHeight")]), ("1280", "832"))

    def test_below_notch_other_macbooks(self):
        self.assertEqual(tune.below_notch((3024, 1964)), (3024, 1890))  # MacBook Pro 14"
        self.assertEqual(tune.below_notch((3456, 2234)), (3456, 2160))  # MacBook Pro 16"
        self.assertEqual(tune.below_notch((2880, 1864)), (2880, 1800))  # MacBook Air 15"
        self.assertEqual(tune.below_notch((1920, 1080)), (1920, 1080))  # 16:9, nada que recortar

    def test_retina_uses_full_native_resolution(self):
        notch = tune.Display(native=(2560, 1664), desktop=(1280, 832), refresh=60, notch=True)
        # Con Retina la ventana del modo debe cubrir la pantalla entera para entrar en su Space.
        for pantalla in (tune.PANTALLA_COMPLETA, tune.PANTALLA_VENTANA):
            for resolution in ("nativa", "escritorio"):
                v = tune.video_settings(notch, pantalla, resolution, retina_mode=True)
                self.assertEqual((v[("video", "ScreenWidth")], v[("video", "ScreenHeight")]), ("2560", "1664"))
                self.assertEqual(v[("video", "RefreshRate")], "60")

    def test_retina_frame_scaling_per_preset(self):
        sampling = lambda preset, retina_mode: tune.settings_for(preset, "completa", AIR, retina_mode)[
            ("graphics", "SamplingMode")
        ]
        self.assertEqual(sampling("equilibrado", True), tune.SAMPLING_HALF)
        self.assertEqual(sampling("rendimiento", True), tune.SAMPLING_HALF)
        self.assertEqual(sampling("calidad", True), tune.SAMPLING_NATIVE)
        # Sin Retina el juego ya se dibuja en puntos: sin escalado extra.
        for preset in tune.PRESETS:
            self.assertEqual(sampling(preset, False), "0")

    def test_unknown_display_keeps_resolution(self):
        v = tune.video_settings(None, tune.PANTALLA_COMPLETA, "nativa")
        self.assertNotIn(("video", "ScreenWidth"), v)
        self.assertEqual(v[("video", "Windowed")], "0")


class ApplyTest(unittest.TestCase):
    def test_changes_only_existing_nodes(self):
        new_xml, changes, missing = tune.apply_preset(SAMPLE, tune.settings_for("equilibrado", "completa", AIR))
        root = _root(new_xml)
        self.assertEqual(root.find("video/Windowed").get("value"), "0")
        self.assertEqual(root.find("video/VSync").get("value"), "1")
        self.assertEqual(root.find("video/ScreenWidth").get("value"), "2560")
        self.assertEqual(root.find("graphics/MSAA").get("value"), "0")
        self.assertEqual(root.find("graphics/AnisotropicFiltering").get("value"), "16")
        self.assertEqual(root.find("graphics/FXAA_Enabled").get("value"), "true")
        # Nodos que no existen se reportan, no se crean.
        self.assertIn("graphics/HdStreamingInFlight", missing)
        self.assertIsNone(root.find("graphics/HdStreamingInFlight"))
        self.assertEqual(root.findtext("VideoCardDescription"), "AMD Compatibility Mode")
        self.assertIn("video/Windowed: 1 -> 0", changes)

    def test_config_source_becomes_user(self):
        new_xml, changes, _ = tune.apply_preset(SAMPLE, {})
        self.assertEqual(_root(new_xml).findtext("configSource"), "SMC_USER")
        self.assertEqual(changes, ["configSource: SMC_AUTO -> SMC_USER"])

    def test_idempotent(self):
        settings = tune.settings_for("calidad", "completa", AIR)
        once, _, _ = tune.apply_preset(SAMPLE, settings)
        _, changes, _ = tune.apply_preset(once, settings)
        self.assertEqual(changes, [])

    def test_every_preset_includes_common(self):
        for name, preset in tune.PRESETS.items():
            for key, value in tune.COMMON.items():
                self.assertEqual(preset.graphics[key], value, name)

    def test_rejects_invalid_xml(self):
        with self.assertRaises(ET.ParseError):
            tune.apply_preset("<Settings>", {})


if __name__ == "__main__":
    unittest.main()
