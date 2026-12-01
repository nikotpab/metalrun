import os
import plistlib
import tempfile
import unittest
from pathlib import Path

from metalrun import engine

LINK = "../../external/libd3dshared.dylib"


def make_framework(external: Path, version: str) -> None:
    res = external / "D3DMetal.framework" / "Versions" / "A" / "Resources"
    res.mkdir(parents=True)
    (res / "Info.plist").write_bytes(plistlib.dumps({"CFBundleShortVersionString": version}))
    # Symlink interno tipico de un framework: debe sobrevivir a la copia.
    os.symlink("A", external / "D3DMetal.framework" / "Versions" / "Current")


def make_redist(root: Path, version: str = "4.0") -> Path:
    """Estructura real del redist de Apple: los .so de DirectX son symlinks a libd3dshared."""
    lib = root / "redist" / "lib"
    make_framework(lib / "external", version)
    (lib / "external" / "libd3dshared.dylib").write_bytes(b"new")
    unix = lib / "wine" / "x86_64-unix"
    unix.mkdir(parents=True)
    os.symlink(LINK, unix / "d3d11.so")
    os.symlink(LINK, unix / "d3d12core.so")
    win = lib / "wine" / "x86_64-windows"
    win.mkdir(parents=True)
    (win / "d3d11.dll").write_bytes(b"new")
    return lib


def make_target(root: Path, version: str = "3.0") -> Path:
    lib = root / "app" / "lib"
    make_framework(lib / "external", version)
    (lib / "external" / "D3DMetal.framework" / "viejo.txt").write_bytes(b"old")
    (lib / "external" / "libd3dshared.dylib").write_bytes(b"old")
    unix = lib / "wine" / "x86_64-unix"
    unix.mkdir(parents=True)
    os.symlink(LINK, unix / "d3d11.so")
    (unix / "ntdll.so").write_bytes(b"wine")
    win = lib / "wine" / "x86_64-windows"
    win.mkdir(parents=True)
    (win / "d3d11.dll").write_bytes(b"old")
    (win / "kernel32.dll").write_bytes(b"wine")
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

    def test_plan_lists_entries_never_whole_wine_dir(self):
        plan = engine.plan_overlay(make_redist(self.root))
        self.assertEqual(
            plan,
            [
                Path("external/D3DMetal.framework"),
                Path("external/libd3dshared.dylib"),
                Path("wine/x86_64-unix/d3d11.so"),
                Path("wine/x86_64-unix/d3d12core.so"),
                Path("wine/x86_64-windows/d3d11.dll"),
            ],
        )
        self.assertNotIn(Path("wine"), plan)

    def test_overlay_preserves_symlinks(self):
        """Regresion: copiar los .so como archivos rompia la carga de D3DMetal."""
        target = make_target(self.root)
        engine.overlay(make_redist(self.root), target)
        for name in ("d3d11.so", "d3d12core.so"):
            p = target / "wine/x86_64-unix" / name
            self.assertTrue(p.is_symlink(), name)
            self.assertEqual(os.readlink(p), LINK)
        self.assertTrue((target / "external/D3DMetal.framework/Versions/Current").is_symlink())

    def test_overlay_replaces_framework_and_keeps_rest_of_wine(self):
        target = make_target(self.root)
        engine.overlay(make_redist(self.root), target)
        self.assertEqual(engine.read_d3dmetal_version(target / "external"), "4.0")
        self.assertFalse((target / "external/D3DMetal.framework/viejo.txt").exists())
        self.assertEqual((target / "wine/x86_64-windows/d3d11.dll").read_bytes(), b"new")
        self.assertEqual((target / "wine/x86_64-unix/ntdll.so").read_bytes(), b"wine")
        self.assertEqual((target / "wine/x86_64-windows/kernel32.dll").read_bytes(), b"wine")

    def test_snapshot_restore_round_trip(self):
        target = make_target(self.root)
        redist = make_redist(self.root)
        snap = self.root / "snap"
        engine.snapshot(target, engine.plan_overlay(redist), snap)
        engine.overlay(redist, target)
        engine.restore_snapshot(target, snap)

        self.assertEqual(engine.read_d3dmetal_version(target / "external"), "3.0")
        self.assertTrue((target / "external/D3DMetal.framework/viejo.txt").exists())
        self.assertEqual((target / "external/libd3dshared.dylib").read_bytes(), b"old")
        self.assertEqual((target / "wine/x86_64-windows/d3d11.dll").read_bytes(), b"old")
        d3d11 = target / "wine/x86_64-unix/d3d11.so"
        self.assertTrue(d3d11.is_symlink())
        self.assertEqual(os.readlink(d3d11), LINK)
        # d3d12core.so no existia antes: el restore la elimina.
        self.assertFalse(os.path.lexists(target / "wine/x86_64-unix/d3d12core.so"))
        self.assertEqual((target / "wine/x86_64-unix/ntdll.so").read_bytes(), b"wine")


class EngineSelectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old = os.environ.get(engine.config.CONFIG_ENV)
        os.environ[engine.config.CONFIG_ENV] = str(self.root / "cfg")

    def tearDown(self):
        if self.old is None:
            os.environ.pop(engine.config.CONFIG_ENV, None)
        else:
            os.environ[engine.config.CONFIG_ENV] = self.old
        self.tmp.cleanup()

    def test_default_is_gptk(self):
        e = engine.current()
        self.assertEqual(e.kind, engine.KIND_GPTK)
        self.assertEqual(e.bundle, engine.APP)
        self.assertEqual(e.env(), {})

    def test_bin_prefers_wine64_then_wine(self):
        bin_dir = self.root / "w" / "bin"
        bin_dir.mkdir(parents=True)
        e = engine.Engine(engine.KIND_CROSSOVER, self.root / "w")
        self.assertEqual(e.bin.name, "wine")
        (bin_dir / "wine64").write_bytes(b"")
        self.assertEqual(e.bin.name, "wine64")

    def test_use_crossover_requires_built_engine(self):
        self.assertEqual(engine.use(engine.KIND_CROSSOVER, "99.0"), 1)
        dest = engine.crossover_engine_dir("99.0")
        (dest / "bin").mkdir(parents=True)
        self.assertEqual(engine.use(engine.KIND_CROSSOVER, "99.0"), 0)
        e = engine.current()
        self.assertEqual((e.kind, e.root), (engine.KIND_CROSSOVER, dest))
        self.assertIsNone(e.bundle)
        self.assertTrue(e.env()["DYLD_FALLBACK_LIBRARY_PATH"].startswith(str(dest / "lib")))
        engine.use(engine.KIND_GPTK)
        self.assertEqual(engine.current().kind, engine.KIND_GPTK)

    def test_prefix_path_per_engine(self):
        from metalrun import wine

        root = self.root / "store"
        self.assertEqual(wine.prefix_path(root, "steam"), root / "prefixes" / "steam")
        (engine.crossover_engine_dir("99.0") / "bin").mkdir(parents=True)
        engine.use(engine.KIND_CROSSOVER, "99.0")
        self.assertEqual(wine.prefix_path(root, "steam"), root / "prefixes" / "steam-crossover")

    def test_build_rejects_work_dir_with_spaces(self):
        self.assertEqual(engine.build(str(self.root / "con espacio")), 1)


if __name__ == "__main__":
    unittest.main()
