import plistlib
import tempfile
import unittest
from pathlib import Path

from metalrun import engine


def make_framework(external: Path, version: str) -> None:
    res = external / "D3DMetal.framework" / "Versions" / "A" / "Resources"
    res.mkdir(parents=True)
    (res / "Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": version}))


def make_redist(root: Path, version: str = "4.0") -> Path:
    lib = root / "redist" / "lib"
    make_framework(lib / "external", version)
    (lib / "external" / "libd3dshared.dylib").write_bytes(b"new")
    for arch, ext in (("x86_64-unix", "so"), ("x86_64-windows", "dll")):
        d = lib / "wine" / arch
        d.mkdir(parents=True)
        (d / f"d3d11.{ext}").write_bytes(b"new")
        (d / f"d3d12core.{ext}").write_bytes(b"new")
    return lib


def make_target(root: Path, version: str = "3.0") -> Path:
    lib = root / "app" / "lib"
    make_framework(lib / "external", version)
    (lib / "external" / "D3DMetal.framework" / "viejo.txt").write_bytes(b"old")
    (lib / "external" / "libd3dshared.dylib").write_bytes(b"old")
    for arch, ext in (("x86_64-unix", "so"), ("x86_64-windows", "dll")):
        d = lib / "wine" / arch
        d.mkdir(parents=True)
        (d / f"d3d11.{ext}").write_bytes(b"old")
        (d / f"ntdll.{ext}").write_bytes(b"wine")
    return lib


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_version(self):
        make_framework(self.root / "external", "4.0")
        self.assertEqual(engine.read_d3dmetal_version(self.root / "external"), "4.0")
        self.assertIsNone(engine.read_d3dmetal_version(self.root / "no-existe"))

    def test_validate_redist(self):
        self.assertIsNotNone(engine.validate_redist(self.root))
        self.assertIsNone(engine.validate_redist(make_redist(self.root)))

    def test_plan_never_replaces_whole_wine_dir(self):
        redist = make_redist(self.root)
        target = make_target(self.root)
        replace, files = engine.plan_overlay(redist, target)
        self.assertEqual(replace, [Path("external/D3DMetal.framework"), Path("external/libd3dshared.dylib")])
        self.assertNotIn(Path("wine"), replace)
        dsts = {d.relative_to(target) for _, d in files}
        self.assertEqual(
            dsts,
            {
                Path("wine/x86_64-unix/d3d11.so"),
                Path("wine/x86_64-unix/d3d12core.so"),
                Path("wine/x86_64-windows/d3d11.dll"),
                Path("wine/x86_64-windows/d3d12core.dll"),
            },
        )

    def _apply(self, redist, target, times=1):
        app = self.root / "app"
        # apply_overlay usa wine_lib(app) y codesign; se redirigen a la estructura de prueba.
        orig = engine.wine_lib
        engine.wine_lib = lambda a=app: target
        orig_run = engine.subprocess.run

        def fake_run(cmd, *a, **kw):
            if cmd[0] == "codesign":
                return None
            return orig_run(cmd, *a, **kw)

        engine.subprocess.run = fake_run
        try:
            for _ in range(times):
                ver = engine.apply_overlay(redist, app)
        finally:
            engine.wine_lib = orig
            engine.subprocess.run = orig_run
        return ver

    def test_rerun_keeps_only_original_backup(self):
        target = make_target(self.root)
        self._apply(make_redist(self.root), target, times=2)
        backups = sorted(p.name for p in (target / engine.BACKUP_DIRNAME).iterdir())
        self.assertEqual(backups, ["d3dmetal-3.0"])
        self.assertEqual(engine.original_backup(target).name, "d3dmetal-3.0")

    def test_apply_overlay_keeps_rest_of_wine_and_backs_up(self):
        redist = make_redist(self.root)
        target = make_target(self.root)
        ver = self._apply(redist, target)

        self.assertEqual(ver, "4.0")
        self.assertEqual(engine.read_d3dmetal_version(target / "external"), "4.0")
        # El framework se reemplaza completo: no quedan archivos viejos dentro.
        self.assertFalse((target / "external/D3DMetal.framework/viejo.txt").exists())
        self.assertEqual((target / "wine/x86_64-unix/d3d11.so").read_bytes(), b"new")
        self.assertTrue((target / "wine/x86_64-unix/d3d12core.so").exists())
        # El resto de Wine queda intacto.
        self.assertEqual((target / "wine/x86_64-unix/ntdll.so").read_bytes(), b"wine")
        # Copia de seguridad de la version anterior.
        backup = target / engine.BACKUP_DIRNAME / "d3dmetal-3.0"
        self.assertEqual(engine.read_d3dmetal_version(backup / "external"), "3.0")
        self.assertEqual((backup / "wine/x86_64-unix/d3d11.so").read_bytes(), b"old")
        self.assertFalse((backup / "wine/x86_64-unix/d3d12core.so").exists())


if __name__ == "__main__":
    unittest.main()
