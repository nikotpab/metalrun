"""Sin depurador de Wine cuando un proceso del prefijo se cae.

Al arrancar, GTA V a veces dispara una asercion de la API de Steam: Steam abre su informador de
errores (steamerrorreporter64.exe) para guardar un volcado, y el informador se cae dentro del
dbghelp de Wine (division por cero leyendo DWARF). Wine lanza entonces su depurador
(`winedbg --auto`), que abre una consola; la consola pasa al frente y saca al juego de la pantalla
completa. El juego no necesita nada de eso: sin depurador, el proceso que se cae simplemente
termina, como en Windows sin un depurador instalado.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from metalrun import registry, steam

AEDEBUG = r"Software\Microsoft\Windows NT\CurrentVersion\AeDebug"
AEDEBUG_WOW64 = r"Software\Wow6432Node\Microsoft\Windows NT\CurrentVersion\AeDebug"

# Wine ejecuta el comando de "Debugger" al caerse un proceso; vacio no lanza nada.
ENTRIES: List[registry.Entry] = [(AEDEBUG, "Debugger", ""), (AEDEBUG_WOW64, "Debugger", "")]


def ensure(prefix: Optional[Path] = None) -> bool:
    """Desactiva el depurador automatico de Wine en el prefijo (claves de HKEY_LOCAL_MACHINE)."""
    prefix = prefix or steam.prefix()
    if prefix is None:
        return False
    return registry.apply(prefix, ENTRIES, machine=True) is not None
