import unittest

from metalrun import run

ACF_INSTALLED = '''"AppState"
{
	"appid"		"271590"
	"StateFlags"		"4"
	"installdir"		"Grand Theft Auto V"
}
'''


class RunTest(unittest.TestCase):
    def test_game_env_defaults_empty(self):
        self.assertEqual(run.game_env(), {})

    def test_game_env_all_options(self):
        env = run.game_env(fps=60, avx=True, metalfx=True)
        self.assertEqual(
            env, {"D3DM_MAX_FPS": "60", "ROSETTA_ADVERTISE_AVX": "1", "D3DM_ENABLE_METALFX": "1"}
        )

    def test_game_env_rejects_bad_fps(self):
        with self.assertRaises(ValueError):
            run.game_env(fps=-5)

    def test_parse_state_flags(self):
        self.assertEqual(run.parse_state_flags(ACF_INSTALLED), 4)
        self.assertIsNone(run.parse_state_flags("{}"))

    def test_fully_installed(self):
        self.assertTrue(run.is_fully_installed(ACF_INSTALLED))
        # 1026 = Update Required (2) + Update Running (1024): descargando, no jugable.
        self.assertFalse(run.is_fully_installed(ACF_INSTALLED.replace('"4"', '"1026"')))
        # 6 = Fully Installed (4) + Update Required (2): necesita actualizar.
        self.assertFalse(run.is_fully_installed(ACF_INSTALLED.replace('"4"', '"6"')))
        self.assertFalse(run.is_fully_installed("sin flags"))


if __name__ == "__main__":
    unittest.main()
