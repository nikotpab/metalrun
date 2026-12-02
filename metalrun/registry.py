"""Registro de Wine visto desde macOS: leer `user.reg` y aplicar cambios con `regedit`."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from metalrun import wine

# (clave bajo HKEY_CURRENT_USER, nombre del valor, dato). El dato es una cadena
# ("" es valido, p. ej. DLL desactivada) o un DWORD escrito con dword().
Entry = Tuple[str, str, str]

_STRING_VALUE = re.compile(r'^"((?:[^"\\]|\\.)*)"="((?:[^"\\]|\\.)*)"$')
_DWORD_VALUE = re.compile(r'^"((?:[^"\\]|\\.)*)"=dword:([0-9a-fA-F]{8})$')


def dword(value: int) -> str:
    """Dato DWORD para una Entry, con el formato de user.reg (p. ej. dword:000000c0)."""
    return f"dword:{value:08x}"


def _key_header(key: str) -> str:
    return "[" + key.replace("\\", "\\\\") + "]"


def parse_section(reg_text: str, key: str) -> Dict[str, str]:
    """Valores (cadenas y DWORD) de una clave en user.reg (formato de Wine). {} si no existe."""
    header = _key_header(key).lower()
    values: Dict[str, str] = {}
    inside = False
    for line in reg_text.splitlines():
        if line.startswith("["):
            inside = line.lower().split("]")[0] + "]" == header
            continue
        if inside:
            m = _STRING_VALUE.match(line)
            if m:
                values[m.group(1).lower()] = m.group(2).replace("\\\\", "\\")
            else:
                m = _DWORD_VALUE.match(line)
                if m:
                    values[m.group(1).lower()] = "dword:" + m.group(2).lower()
    return values


def missing(entries: List[Entry], reg_text: str) -> List[Entry]:
    """Entradas de `entries` que user.reg no tiene con ese dato."""
    sections: Dict[str, Dict[str, str]] = {}
    out = []
    for key, name, data in entries:
        vals = sections.setdefault(key, parse_section(reg_text, key))
        if vals.get(name.lower()) != data:
            out.append((key, name, data))
    return out


def reg_file(entries: List[Entry]) -> str:
    lines = ["REGEDIT4", ""]
    current = None
    for key, name, data in entries:
        if key != current:
            if current is not None:
                lines.append("")
            lines.append("[HKEY_CURRENT_USER\\" + key + "]")
            current = key
        lines.append(f'"{name}"={data}' if data.startswith("dword:") else f'"{name}"="{data}"')
    return "\n".join(lines) + "\n"


def user_reg(prefix: Path) -> str:
    path = prefix / "user.reg"
    return path.read_text(errors="replace") if path.exists() else ""


def import_text(prefix: Path, text: str) -> bool:
    """Importa un .reg (texto REGEDIT4) en el prefijo con `regedit /S`."""
    with tempfile.NamedTemporaryFile("w", suffix=".reg", delete=False, encoding="utf-8") as f:
        f.write(text)
        path = Path(f.name)
    try:
        return wine.run(prefix, ["regedit", "/S", str(path)], timeout=120).returncode == 0
    finally:
        path.unlink(missing_ok=True)


def apply(prefix: Path, entries: List[Entry]) -> Optional[List[Entry]]:
    """Escribe las entradas que falten. Devuelve las que escribio, o None si regedit fallo."""
    todo = missing(entries, user_reg(prefix))
    if todo and not import_text(prefix, reg_file(todo)):
        return None
    return todo
