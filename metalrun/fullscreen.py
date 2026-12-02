"""Pantalla completa nativa de macOS para GTA V (opcion NativeFullscreen del driver de Mac).

D3DMetal no cambia la resolucion de la pantalla: su "pantalla completa" es una ventana sin bordes
del tamano del escritorio en la que escala la imagen del juego. El driver de Mac de Wine, sin mas,
la sube sobre la barra de menu y el Dock, pero sigue siendo una ventana del escritorio. Con
CaptureDisplaysForFullscreen ademas captura las pantallas: apaga las demas pantallas y desactiva
los gestos del trackpad.

El parche `winemac-native-fullscreen` de metalrun agrega la opcion NativeFullscreen: esa ventana
entra en la pantalla completa nativa de macOS, en su propio Space, como con el boton verde de
cualquier app. Los gestos cambian de Space, las demas pantallas siguen funcionando, Cmd+Tab va y
vuelve, la barra de menu y el Dock no aparecen en los bordes y el cursor oculto del juego no llega a
las esquinas activas. En Macs con notch el juego queda debajo de la camara.

Solo para GTA5.exe: Steam y el Rockstar Games Launcher siguen como ventanas normales. Wine lee las
opciones al arrancar el proceso del juego.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from metalrun import engine, registry, steam

GAME_EXE = "GTA5.exe"
KEY = r"Software\Wine\AppDefaults" + "\\" + GAME_EXE + r"\Mac Driver"
NATIVE = "NativeFullscreen"
CAPTURE = "CaptureDisplaysForFullscreen"
# El nombre de la opcion aparece en winemac.so solo si el motor se compilo con el parche.
ENGINE_MARKER = NATIVE.encode()


def entries(native: bool) -> List[registry.Entry]:
    """Valores de registro de GTA5.exe. La captura de pantallas queda siempre desactivada."""
    return [(KEY, NATIVE, "y" if native else "n"), (KEY, CAPTURE, "n")]


def configured(reg_text: str) -> Optional[bool]:
    """Si GTA5.exe tiene la pantalla completa nativa activada en user.reg; None si no hay valor."""
    value = registry.parse_section(reg_text, KEY).get(NATIVE.lower())
    if value is None:
        return None
    return value[:1].lower() in ("y", "t", "1")


def engine_supports(lib: Optional[Path] = None) -> Optional[bool]:
    """Si el driver de Mac del motor tiene el parche; None si no se encuentra el archivo."""
    so = (lib or engine.wine_lib()) / "wine" / "x86_64-unix" / "winemac.so"
    try:
        return ENGINE_MARKER in so.read_bytes()
    except OSError:
        return None


def ensure(native: Optional[bool] = None, prefix: Optional[Path] = None, quiet: bool = False) -> bool:
    """Fija la pantalla completa de GTA V.

    Con `native=None` mantiene lo elegido con `metalrun tune --pantalla` y, si no hay nada, activa la
    pantalla completa nativa. En ambos casos quita la captura de pantallas de versiones anteriores.
    """
    prefix = prefix or steam.prefix()
    if prefix is None:
        return False
    if native is None:
        current = configured(registry.user_reg(prefix))
        native = True if current is None else current
    written = registry.apply(prefix, entries(native))
    if written is None:
        print("❌ No se pudo escribir en el registro la opcion de pantalla completa")
        return False
    if not quiet:
        if native and engine_supports() is False:
            print("⚠️  Tu motor no tiene la pantalla completa nativa: recompilalo con `metalrun engine build`")
        if written:
            if native:
                print("✅ GTA V en pantalla completa nativa de macOS (Space propio; gestos y otras pantallas siguen funcionando)")
            else:
                print("✅ GTA V en ventana sin bordes, sin pantalla completa nativa")
    return True
