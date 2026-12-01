import unittest

from metalrun import probe
from metalrun.probe import ProbeResult

OK_OUTPUT = (
    "probe=d3d11probe 1\r\n"
    "adapter=AMD Compatibility Mode\r\n"
    "vendor=0x1002\r\n"
    "feature_level=11_1\r\n"
    "pixel=64,127,191,255\r\n"
    "bench_clears=2000\r\n"
    "bench_ms=0.62\r\n"
    "result=OK\r\n"
)


class ProbeTest(unittest.TestCase):
    def test_parse_output(self):
        d = probe.parse_output(OK_OUTPUT)
        self.assertEqual(d["adapter"], "AMD Compatibility Mode")
        self.assertEqual(d["pixel"], "64,127,191,255")
        self.assertEqual(d["result"], "OK")

    def test_parse_value_with_equals(self):
        self.assertEqual(probe.parse_output("adapter=a=b\n")["adapter"], "a=b")

    def test_detect_backend(self):
        dyld = (
            "dyld[1]: <UUID> /x/lib/external/libd3dshared.dylib\n"
            "dyld[1]: <UUID> /x/lib/external/D3DMetal.framework/Versions/A/D3DMetal\n"
        )
        self.assertEqual(probe.detect_backend(dyld), probe.BACKEND_D3DMETAL)
        self.assertEqual(probe.detect_backend("dyld[1]: /x/wine/x86_64-unix/wined3d.so\n"), probe.BACKEND_WINED3D)
        self.assertEqual(probe.detect_backend(""), "desconocido")

    def test_ok_requires_exit_zero_and_result(self):
        self.assertTrue(ProbeResult(0, probe.parse_output(OK_OUTPUT)).ok)
        self.assertFalse(ProbeResult(1, probe.parse_output(OK_OUTPUT)).ok)
        self.assertFalse(ProbeResult(0, {"result": "FAIL"}).ok)
        self.assertFalse(ProbeResult(66, {}).ok)

    def test_error_lines_skip_dyld_noise(self):
        stderr = (
            "dyld[1]: <UUID> /x/D3DMetal\n"
            '0024:err:module:LdrInitializeThunk "d3d11.dll" failed to initialize, aborting\n'
            "Assertion failed: (GFXTHandle && \"Failed to dlopen D3DMetal\")\n"
        )
        lines = probe.error_lines(stderr).splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("d3d11.dll", lines[0])


if __name__ == "__main__":
    unittest.main()
