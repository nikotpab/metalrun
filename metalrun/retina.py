"""Modo Retina de Wine: Windows ve los pixeles reales de la pantalla.

Sin el, Wine trabaja en puntos: en un MacBook Air de 13" el escritorio de Windows mide 1280x832 y
GTA V, aunque settings.xml pida 2560x1600, entrega cuadros de 1280x832 (su ventana mide eso). macOS
duplica cada pixel para llenar los 2560x1664 de la pantalla: imagen pixelada, con dientes de sierra.
Con RetinaMode el escritorio mide 2560x1664 y el juego dibuja a la resolucion real.

Wine lo exige igual en todos los procesos del prefijo (DPI y tamano de monitores consistentes), asi
que tambien sube el DPI a 192: Steam y los launchers se ven del mismo tamano que antes, pero
nitidos. Hay que reiniciar Steam para que lo tomen todos los procesos.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from metalrun import config, registry, steam

# Se recuerda en la configuracion de metalrun y `run` la pasa a Steam en esta variable: si cambia,
# hay que reiniciar Steam (todos los procesos del prefijo deben coincidir).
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
    """Si el prefijo tiene el modo Retina activado en user.reg; None si no hay valor."""
    value = registry.parse_section(reg_text, MAC_DRIVER_KEY).get("retinamode")
    if value is None:
        return None
    return value[:1].lower() in ("y", "t", "1")


def chosen() -> bool:
    """Si el usuario eligio el modo Retina (con `metalrun tune`)."""
    return bool(config.load().get(CONFIG_KEY, False))


def session_value() -> str:
    return "1" if chosen() else "0"


def ensure(on: bool, prefix: Optional[Path] = None) -> Optional[bool]:
    """Fija el modo Retina. True si cambio algo en el registro, False si ya estaba, None si no se
    pudo escribir."""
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
