"""The Wine registry seen from macOS: read `user.reg` and apply changes with `regedit`."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from metalrun import wine

# (key under HKEY_CURRENT_USER, value name, data). The data is a string ("" is valid, e.g. a
# disabled DLL) or a DWORD written with dword().
Entry = Tuple[str, str, str]

_STRING_VALUE = re.compile(r'^"((?:[^"\\]|\\.)*)"="((?:[^"\\]|\\.)*)"$')
_DWORD_VALUE = re.compile(r'^"((?:[^"\\]|\\.)*)"=dword:([0-9a-fA-F]{8})$')


def dword(value: int) -> str:
    """DWORD data for an Entry, in user.reg format (e.g. dword:000000c0)."""
    return f"dword:{value:08x}"


def _key_header(key: str) -> str:
    return "[" + key.replace("\\", "\\\\") + "]"


def parse_section(reg_text: str, key: str) -> Dict[str, str]:
    """Values (strings and DWORDs) of a key in user.reg (Wine's format). {} if it doesn't exist."""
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
    """Entries of `entries` that user.reg doesn't have with that data."""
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
    """Imports a .reg (REGEDIT4 text) into the prefix with `regedit /S`."""
    with tempfile.NamedTemporaryFile("w", suffix=".reg", delete=False, encoding="utf-8") as f:
        f.write(text)
        path = Path(f.name)
    try:
        return wine.run(prefix, ["regedit", "/S", str(path)], timeout=120).returncode == 0
    finally:
        path.unlink(missing_ok=True)


def apply(prefix: Path, entries: List[Entry]) -> Optional[List[Entry]]:
    """Writes the missing entries. Returns the ones it wrote, or None if regedit failed."""
    todo = missing(entries, user_reg(prefix))
    if todo and not import_text(prefix, reg_file(todo)):
        return None
    return todo
