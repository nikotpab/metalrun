from __future__ import annotations

import argparse
from typing import List, Optional

from gtamac import __version__, doctor


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gtamac",
        description="Launcher personal de GTA V para macOS Apple Silicon (Wine + D3DMetal).",
    )
    parser.add_argument("--version", action="version", version=f"gtamac {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doctor = sub.add_parser("doctor", help="Verifica requisitos del sistema (Fase 0).")
    p_doctor.add_argument(
        "--disk",
        metavar="RUTA",
        help="Disco/carpeta destino para el prefijo y el juego. Por defecto detecta discos externos.",
    )
    p_doctor.set_defaults(func=lambda args: doctor.run(args.disk))

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
