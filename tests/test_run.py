import unittest

from metalrun import run

ACF_INSTALLED = '''"AppState"
{
	"appid"		"271590"
	"StateFlags"		"4"
	"installdir"		"Grand Theft Auto V"
}
'''

PMSET_AC = " lowpowermode         0\nNow drawing from 'AC Power'\n"
PMSET_BAD = " lowpowermode         1\nNow drawing from 'Battery Power'\n"


class GameEnvTest(unittest.TestCase):
    def test_defaults_disable_overlay_only(self):
        self.assertEqual(run.game_env(), {"SteamNoOverlayUIDrawing": "1"})

    def test_overlay_kept_when_requested(self):
        self.assertEqual(run.game_env(overlay=True), {})

    def test_all_options(self):
        env = run.game_env(fps=60, avx=True, metalfx=True, hud=True)
        self.assertEqual(
            env,
            {
                "D3DM_MAX_FPS": "60",
                "ROSETTA_ADVERTISE_AVX": "1",
                "D3DM_ENABLE_METALFX": "1",
                "MTL_HUD_ENABLED": "1",
                "SteamNoOverlayUIDrawing": "1",
            },
        )

    def test_rejects_bad_fps(self):
        with self.assertRaises(ValueError):
            run.game_env(fps=-5)


class PerfEnvTest(unittest.TestCase):
    def test_perf_enables_hud_logging(self):
        env = run.game_env(perf=True)
        self.assertEqual(env["MTL_HUD_ENABLED"], "1")
        self.assertEqual(env["MTL_HUD_LOG_ENABLED"], "1")
        self.assertEqual(env["MTL_HUD_LOG_SHADER_ENABLED"], "1")

    def test_perf_change_requires_restart(self):
        base = dict(run.game_env(fps=60), WINEMSYNC="1")
        diffs = run.env_differences(base, dict(run.game_env(fps=60, perf=True), WINEMSYNC="1"))
        self.assertIn("MTL_HUD_LOG_ENABLED: - -> 1", diffs)


class MemoryTest(unittest.TestCase):
    def test_low_memory_warns(self):
        self.assertEqual(len(run.memory_warnings("System-wide memory free percentage: 12%")), 1)

    def test_enough_memory(self):
        self.assertEqual(run.memory_warnings("System-wide memory free percentage: 67%"), [])
        self.assertEqual(run.memory_warnings(""), [])


class ProfileTest(unittest.TestCase):
    def test_default_profile_caps_to_60(self):
        self.assertEqual(run.resolve_fps(run.DEFAULT_PROFILE, None), 60)

    def test_explicit_fps_overrides_profile(self):
        self.assertEqual(run.resolve_fps("bateria", 45), 45)

    def test_performance_has_no_cap(self):
        self.assertIsNone(run.resolve_fps("rendimiento", None))

    def test_unknown_profile(self):
        with self.assertRaises(ValueError):
            run.resolve_fps("turbo", None)


class SessionDiffTest(unittest.TestCase):
    def test_same_env_no_diffs(self):
        env = dict(run.game_env(fps=60), WINEMSYNC="1")
        self.assertEqual(run.env_differences(dict(env), env), [])

    def test_msync_change_requires_restart(self):
        env = run.game_env(fps=60)
        diffs = run.env_differences(dict(env, WINEMSYNC="0"), dict(env, WINEMSYNC="1"))
        self.assertEqual(diffs, ["WINEMSYNC: 0 -> 1"])

    def test_detects_changed_and_missing(self):
        diffs = run.env_differences({"D3DM_MAX_FPS": "30"}, run.game_env(fps=60))
        self.assertTrue(any(d.startswith("D3DM_MAX_FPS: 30 -> 60") for d in diffs))
        self.assertTrue(any(d.startswith("SteamNoOverlayUIDrawing: - -> 1") for d in diffs))

    def test_retina_change_requires_restart(self):
        env = dict(run.game_env(fps=60), WINEMSYNC="1")
        diffs = run.env_differences(dict(env, METALRUN_RETINA="0"), dict(env, METALRUN_RETINA="1"))
        self.assertEqual(len(diffs), 1)
        self.assertIn("METALRUN_RETINA", diffs[0])
        # Una sesion de Steam anterior a esta opcion no la tiene: tambien hay que reiniciar.
        self.assertEqual(len(run.env_differences(env, dict(env, METALRUN_RETINA="1"))), 1)

    def test_leftover_crash_reporters(self):
        ps = """  PID COMMAND
46620 C:\\Program Files (x86)\\Steam\\steam.exe -cef-disable-gpu
85547 C:\\Program Files (x86)\\Steam\\steamerrorreporter64.exe -pid=2684
85552 winedbg --auto 3060 528
85554 C:\\windows\\system32\\conhost.exe --server 0x30
90001 /bin/zsh -c grep winedbg --auto
"""
        self.assertEqual(run.leftover_crash_reporters(ps), [85547, 85552])
        self.assertEqual(run.leftover_crash_reporters("  PID COMMAND\n46620 steam.exe\n"), [])

    def test_unknown_session_requires_restart(self):
        self.assertEqual(len(run.env_differences(None, {})), 1)


class ManifestTest(unittest.TestCase):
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


class DefaultEnvTest(unittest.TestCase):
    def test_default_env_matches_default_run(self):
        # Steam abierto con default_env() no debe exigir reinicio para un run por defecto.
        desired = run.game_env(run.resolve_fps(run.DEFAULT_PROFILE, None))
        self.assertEqual(run.default_env(), desired)
        session = dict(run.default_env(), WINEMSYNC="1")
        self.assertEqual(run.env_differences(session, dict(desired, WINEMSYNC="1")), [])


class LaunchArgsTest(unittest.TestCase):
    def test_default(self):
        self.assertEqual(run.launch_args("271590"), ["-applaunch", "271590"])

    def test_offline_goes_after_appid(self):
        self.assertEqual(run.launch_args("271590", offline=True), ["-applaunch", "271590", "-scOfflineOnly"])


class PowerTest(unittest.TestCase):
    def test_ac_power_no_warnings(self):
        self.assertEqual(run.power_warnings(PMSET_AC), [])

    def test_low_power_and_battery_warn(self):
        warns = run.power_warnings(PMSET_BAD)
        self.assertEqual(len(warns), 2)


if __name__ == "__main__":
    unittest.main()
