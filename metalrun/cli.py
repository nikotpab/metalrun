from __future__ import annotations

import argparse
from typing import List, Optional

from metalrun import __version__, cache, doctor, engine, perf, probe, rockstar, run, shortcut, status, steam, storage, tune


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

    sub.add_parser(
        "init", help="Crea el prefijo e instala Steam para Windows (instalador oficial de Valve)."
    ).set_defaults(func=lambda args: steam.init())
    p_steam = sub.add_parser("steam", help="Abre Steam para iniciar sesion e instalar el juego.")
    p_steam.add_argument(
        "--no-default-args",
        action="store_true",
        help=f"No pasar {' '.join(steam.DEFAULT_ARGS)} (necesarios para que la UI no se caiga).",
    )
    p_steam.add_argument("steam_args", nargs="*", metavar="ARG", help="Argumentos extra para steam.exe (tras --).")
    p_steam.set_defaults(
        func=lambda args: steam.launch(args.steam_args, not args.no_default_args, extra_env=run.default_env())
    )
    sub.add_parser("stop", help="Cierra Steam y todo proceso de Wine del prefijo.").set_defaults(
        func=lambda args: steam.stop()
    )

    p_run = sub.add_parser("run", help="Lanza GTA V (u otra app de Steam) con D3DMetal.")
    p_run.add_argument("--app", default=run.GTA_V_LEGACY, help="AppID de Steam (por defecto GTA V Legacy).")
    p_run.add_argument(
        "--profile",
        choices=list(run.PROFILES),
        default=run.DEFAULT_PROFILE,
        help="; ".join(f"{k}: {v.description}" for k, v in run.PROFILES.items()),
    )
    p_run.add_argument("--fps", type=int, metavar="N", help="Tope de FPS (D3DM_MAX_FPS); pisa al del perfil.")
    p_run.add_argument("--hud", action="store_true", help="Muestra FPS y tiempos de frame (Metal HUD).")
    p_run.add_argument("--overlay", action="store_true", help="Deja activo el overlay de Steam en el juego.")
    p_run.add_argument("--avx", action="store_true", help="Publica AVX al juego (ROSETTA_ADVERTISE_AVX=1).")
    p_run.add_argument("--metalfx", action="store_true", help="DLSS -> MetalFX donde se pueda (D3DM_ENABLE_METALFX=1).")
    p_run.add_argument("--restart", action="store_true", help="Reinicia Steam si esta abierto con otras opciones.")
    p_run.add_argument(
        "--perf", action="store_true", help="HUD + registro de FPS y shaders en el log del sistema (ver: metalrun perf)."
    )
    p_run.add_argument(
        "--offline", action="store_true", help="Social Club sin conexion (-scOfflineOnly): modo historia sin login."
    )
    p_run.set_defaults(
        func=lambda args: run.run(
            args.app,
            args.profile,
            args.fps,
            args.avx,
            args.metalfx,
            args.hud,
            args.overlay,
            args.restart,
            args.offline,
            args.perf,
        )
    )

    p_perf = sub.add_parser("perf", help="Resume FPS y tirones de la ultima partida lanzada con run --perf.")
    p_perf.add_argument("--minutos", type=int, default=15, help="Ventana de log a analizar (por defecto 15).")
    p_perf.set_defaults(func=lambda args: perf.report(args.minutos))

    p_rgl = sub.add_parser(
        "rockstar", help="Arregla el Rockstar Games Launcher con D3DMetal (metalrun run lo aplica solo)."
    )
    p_rgl.add_argument("--undo", action="store_true", help="Deshace el arreglo.")
    p_rgl.set_defaults(func=lambda args: rockstar.cmd(args.undo))

    sub.add_parser(
        "status", help="Estado de almacenamiento, motor, Steam, juego y energia."
    ).set_defaults(func=lambda args: status.show())

    p_cache = sub.add_parser("cache", help="Cache de shaders de D3DMetal (borrarla si un juego deja de arrancar).")
    c_sub = p_cache.add_subparsers(dest="cache_command", required=True)
    c_sub.add_parser("list", help="Lista la cache por ejecutable.").set_defaults(func=lambda args: cache.list_cmd())
    p_clear = c_sub.add_parser("clear", help="Borra la cache de un ejecutable (por defecto GTA5.exe).")
    p_clear.add_argument("exe", nargs="?", default=cache.GTA_EXE)
    p_clear.add_argument("--all", action="store_true", help="Borra la cache de todos los ejecutables.")
    p_clear.set_defaults(func=lambda args: cache.clear(args.exe, args.all))

    p_tune = sub.add_parser("tune", help="Ajusta settings.xml de GTA V para Mac (tras abrir el juego una vez).")
    p_tune.add_argument(
        "preset",
        nargs="?",
        choices=list(tune.PRESETS),
        default=tune.DEFAULT_PRESET,
        help="; ".join(f"{k}: {v.description}" for k, v in tune.PRESETS.items()),
    )
    p_tune.add_argument(
        "--pantalla",
        choices=list(tune.PANTALLAS),
        default=tune.PANTALLA_COMPLETA,
        help="completa: pantalla completa nativa de macOS a resolucion nativa (por defecto); ventana: sin bordes.",
    )
    p_tune.add_argument(
        "--sin-retina",
        action="store_true",
        help="No activa el modo Retina de Wine: el juego se dibuja en puntos y macOS lo duplica (pixelado).",
    )
    p_tune.add_argument("--dry-run", action="store_true", help="Muestra los cambios sin escribir.")
    p_tune.add_argument("--restore", action="store_true", help="Vuelve al settings.xml original.")
    p_tune.set_defaults(
        func=lambda args: tune.restore()
        if args.restore
        else tune.tune(args.preset, args.pantalla, args.dry_run, not args.sin_retina)
    )

    p_sc = sub.add_parser("shortcut", help="Crea una .app en ~/Applications que abre el juego con metalrun run.")
    p_sc.add_argument("--name", default=shortcut.DEFAULT_NAME, help="Nombre de la app.")
    p_sc.add_argument(
        "run_args", nargs="*", metavar="ARG", help="Opciones para run (tras --). Por defecto: --restart"
    )
    p_sc.set_defaults(func=lambda args: shortcut.create(args.name, args.run_args or ["--restart"]))

    p_engine = sub.add_parser("engine", help="Gestiona el motor (Wine + D3DMetal).")
    en_sub = p_engine.add_subparsers(dest="engine_command", required=True)
    en_sub.add_parser("status", help="Muestra versiones de Wine y D3DMetal.").set_defaults(
        func=lambda args: engine.status()
    )
    p_upd = en_sub.add_parser(
        "update-d3dmetal", help="Instala D3DMetal desde tu dmg del Game Porting Toolkit (guarda copia)."
    )
    p_upd.add_argument("--dmg", metavar="RUTA", help="Ruta al dmg. Por defecto busca en Descargas/Escritorio.")
    p_upd.add_argument(
        "--no-verify", action="store_true", help="No correr la prueba DirectX 11 despues de instalar."
    )
    p_upd.set_defaults(func=lambda args: engine.update_d3dmetal(args.dmg, verify=not args.no_verify))
    en_sub.add_parser("restore", help="Restaura el D3DMetal original del cask.").set_defaults(
        func=lambda args: engine.restore()
    )
    en_sub.add_parser(
        "probe", help="Prueba real de DirectX 11 (compila y ejecuta d3d11probe.exe; requiere mingw-w64)."
    ).set_defaults(func=lambda args: probe.cmd())

    p_build = en_sub.add_parser(
        "build", help="Compila Wine desde las fuentes de CrossOver (necesario para Steam + D3DMetal)."
    )
    p_build.add_argument(
        "--work-dir", metavar="RUTA", help="Carpeta de trabajo sin espacios. Por defecto <almacenamiento>/build."
    )
    p_build.add_argument(
        "--version", default=engine.DEFAULT_CROSSOVER_VERSION, help="Version de las fuentes de CrossOver."
    )
    p_build.add_argument(
        "--step",
        choices=["all", "download", "configure", "make", "install"],
        default="all",
        help="Ejecuta solo un paso del build.",
    )
    p_build.set_defaults(func=lambda args: engine.build(args.work_dir, args.version, args.step))

    p_use = en_sub.add_parser("use", help="Elige el motor activo.")
    p_use.add_argument("kind", choices=[engine.KIND_GPTK, engine.KIND_CROSSOVER])
    p_use.add_argument("--version", default=engine.DEFAULT_CROSSOVER_VERSION)
    p_use.set_defaults(func=lambda args: engine.use(args.kind, args.version))

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
