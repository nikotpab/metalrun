"""macOS native fullscreen for GTA V (NativeFullscreen option of the Mac driver).

D3DMetal doesn't change the display mode: its "fullscreen" is a borderless window the size of the
desktop in which it scales the game's image. On its own, Wine's Mac driver raises that window above
the menu bar and the Dock, but it is still a desktop window. CaptureDisplaysForFullscreen also
captures the displays: it turns the other displays off and disables trackpad gestures.

metalrun's `winemac-native-fullscreen` patch adds the NativeFullscreen option: that window enters
macOS native fullscreen, in its own Space, like the green button of any app. Gestures switch Spaces,
other displays keep working, Cmd+Tab goes back and forth, the menu bar and Dock don't appear at the
edges and the game's hidden cursor stays away from hot corners. On Macs with a notch the game sits
below the camera.

GTA5.exe only: Steam and the Rockstar Games Launcher remain normal windows. Wine reads the options
when the game process starts.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from metalrun import engine, registry, steam

GAME_EXE = "GTA5.exe"
KEY = r"Software\Wine\AppDefaults" + "\\" + GAME_EXE + r"\Mac Driver"
NATIVE = "NativeFullscreen"
CAPTURE = "CaptureDisplaysForFullscreen"
# The option name only appears in winemac.so if the engine was built with the patch.
ENGINE_MARKER = NATIVE.encode()


def entries(native: bool) -> List[registry.Entry]:
    """Registry values for GTA5.exe. Display capture always stays off."""
    return [(KEY, NATIVE, "y" if native else "n"), (KEY, CAPTURE, "n")]


def configured(reg_text: str) -> Optional[bool]:
    """Whether GTA5.exe has native fullscreen enabled in user.reg; None if there is no value."""
    value = registry.parse_section(reg_text, KEY).get(NATIVE.lower())
    if value is None:
        return None
    return value[:1].lower() in ("y", "t", "1")


def engine_supports(lib: Optional[Path] = None) -> Optional[bool]:
    """Whether the engine's Mac driver has the patch; None if the file can't be found."""
    so = (lib or engine.wine_lib()) / "wine" / "x86_64-unix" / "winemac.so"
    try:
        return ENGINE_MARKER in so.read_bytes()
    except OSError:
        return None


def ensure(native: Optional[bool] = None, prefix: Optional[Path] = None, quiet: bool = False) -> bool:
    """Sets GTA V's fullscreen behavior.

    With `native=None` it keeps what was chosen with `metalrun tune --mode` and, if nothing was
    chosen, enables native fullscreen. In both cases it removes display capture left by older
    versions.
    """
    prefix = prefix or steam.prefix()
    if prefix is None:
        return False
    if native is None:
        current = configured(registry.user_reg(prefix))
        native = True if current is None else current
    written = registry.apply(prefix, entries(native))
    if written is None:
        print("Error: Could not write the fullscreen option to the registry")
        return False
    if not quiet:
        if native and engine_supports() is False:
            print("Warning: Your engine doesn't have native fullscreen: rebuild it with `metalrun engine build`")
        if written:
            if native:
                print("GTA V in macOS native fullscreen (its own Space; gestures and other displays keep working)")
            else:
                print("GTA V in a borderless window, without native fullscreen")
    return True
