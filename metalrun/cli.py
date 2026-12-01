from __future__ import annotations

import argparse
from typing import List, Optional

from metalrun import __version__, doctor, storage


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="metalrun",
        description="Launcher libre para jugar GTA V (Steam) en macOS Apple Silicon con Wine + D3DMetal.",
    )
    parser.add_argument("--version", action="version", version=f"metalrun {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doctor = sub.add_parser("doctor", help="Verifica requisitos del sistema (Fase 0).")
    p_doctor.add_argument(
        "--disk",
        metavar="RUTA",
        help="Disco/carpeta destino para el prefijo y el juego. Por defecto detecta discos externos.",
    )
    p_doctor.set_defaults(func=lambda args: doctor.run(args.disk))

    p_storage = sub.add_parser("storage", help="Gestiona donde viven el prefijo de Wine y el juego.")
    st_sub = p_storage.add_subparsers(dest="storage_command", required=True)

    p_create = st_sub.add_parser(
        "create", help="Prepara el almacenamiento (imagen APFS en discos exFAT/NTFS, carpeta en APFS)."
    )
    p_create.add_argument("--disk", metavar="RUTA", required=True, help="Disco destino, p. ej. /Volumes/MiSSD")
    p_create.add_argument(
        "--size",
        metavar="GB",
        type=int,
        default=storage.DEFAULT_SIZE_GB,
        help=f"Tamano maximo de la imagen en GB (crece segun el uso). Por defecto {storage.DEFAULT_SIZE_GB}.",
    )
    p_create.set_defaults(func=lambda args: storage.create(args.disk, args.size))

    st_sub.add_parser("mount", help="Monta la imagen.").set_defaults(func=lambda args: storage.mount_cmd())

    p_unmount = st_sub.add_parser("unmount", help="Desmonta la imagen (antes de expulsar el disco).")
    p_unmount.add_argument("--force", action="store_true", help="Fuerza el desmontaje.")
    p_unmount.set_defaults(func=lambda args: storage.unmount(args.force))

    st_sub.add_parser("status", help="Muestra el estado del almacenamiento.").set_defaults(
        func=lambda args: storage.status()
    )

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
