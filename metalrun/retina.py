"""Wine Retina mode: Windows sees the real pixels of the display.

Without it Wine works in points: on a 13" MacBook Air the Windows desktop measures 1280x832 and GTA
V, even if settings.xml asks for 2560x1600, delivers 1280x832 frames (the size of its window).
macOS doubles every pixel to fill the 2560x1664 panel: a pixelated image with jagged edges. With
RetinaMode the desktop measures 2560x1664 and the game renders at the real resolution.

Wine requires it to be the same in every process of the prefix (consistent DPI and monitor sizes),
so it also raises the DPI to 192: Steam and the launchers keep the same size as before, but sharp.
Steam has to restart for every process to pick it up.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from metalrun import config, registry, steam

# Remembered in metalrun's configuration; `run` passes it to Steam in this variable so a change
# forces a Steam restart (every process of the prefix must agree).
CONFIG_KEY = "retina"
ENV_KEY = "METALRUN_RETINA"

MAC_DRIVER_KEY = r"Software\Wine\Mac Driver"
DESKTOP_KEY = r"Control Panel\Desktop"
RETINA_DPI = 192
NORMAL_DPI = 96


def entries(on: bool) -> List[registry.Entry]:
    return [
        (MAC_DRIVER_KEY, "RetinaMode", "y" if on else "n"),
        (DESKTOP_KEY, "LogPixels", registry.dword(RETINA_DPI if on else NORMAL_DPI)),
    ]


def configured(reg_text: str) -> Optional[bool]:
    """Whether the prefix has Retina mode enabled in user.reg; None if there is no value."""
    value = registry.parse_section(reg_text, MAC_DRIVER_KEY).get("retinamode")
    if value is None:
        return None
    return value[:1].lower() in ("y", "t", "1")


def chosen() -> bool:
    """Whether the user chose Retina mode (with `metalrun tune`)."""
    return bool(config.load().get(CONFIG_KEY, False))


def session_value() -> str:
    return "1" if chosen() else "0"


def ensure(on: bool, prefix: Optional[Path] = None) -> Optional[bool]:
    """Sets Retina mode. True if the registry changed, False if it was already set, None if it
    could not be written."""
    prefix = prefix or steam.prefix()
    if prefix is None:
        return None
    written = registry.apply(prefix, entries(on))
    if written is None:
        return None
    cfg = config.load()
    if cfg.get(CONFIG_KEY) != on:
        cfg[CONFIG_KEY] = on
        config.save(cfg)
    return bool(written)
