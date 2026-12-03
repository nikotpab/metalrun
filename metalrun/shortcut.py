"""`metalrun shortcut`: creates an .app (Dock/Spotlight/Launchpad) that runs `metalrun run`.

The app is an AppleScript applet compiled with osacompile: it runs metalrun and, if that fails,
shows the error message in a dialog instead of failing silently.
"""

from __future__ import annotations

import shlex
import subprocess
from pathlib import Path
from typing import List

ENTRY = Path(__file__).resolve().parent.parent / "metalrun.sh"
DEFAULT_NAME = "metalrun"


def applescript_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def build_script(entry: Path, run_args: List[str]) -> str:
    cmd = " ".join([shlex.quote(str(entry)), "run"] + [shlex.quote(a) for a in run_args]) + " 2>&1"
    return (
        "try\n"
        f"    do shell script {applescript_string(cmd)}\n"
        "on error errMsg\n"
        '    display dialog errMsg with title "metalrun" buttons {"OK"} default button "OK" with icon caution\n'
        "end try\n"
    )


def create(name: str = DEFAULT_NAME, run_args: List[str] = (), dest: Path = Path.home() / "Applications") -> int:
    if not ENTRY.exists():
        print(f"Error: {ENTRY} was not found")
        return 1
    if "/" in name:
        print("Error: The name can't contain '/'")
        return 1
    dest.mkdir(parents=True, exist_ok=True)
    app = dest / f"{name}.app"
    res = subprocess.run(
        ["osacompile", "-o", str(app), "-e", build_script(ENTRY, list(run_args))],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        print(f"Error: osacompile failed: {res.stderr.strip()}")
        return 1
    print(f"Created {app}")
    print("   Drag it to the Dock or open it from Spotlight. If something fails, it shows the error in a dialog.")
    return 0
