from __future__ import annotations

import argparse
from pathlib import Path
from typing import List, Optional

from metalrun import (
    __version__,
    bench,
    cache,
    doctor,
    engine,
    perf,
    probe,
    rockstar,
    run,
    shortcut,
    status,
    steam,
    storage,
    tune,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="metalrun",
        description="Free, open-source launcher to play GTA V (Steam) on Apple Silicon Macs with Wine + D3DMetal.",
    )
    parser.add_argument("--version", action="version", version=f"metalrun {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doctor = sub.add_parser("doctor", help="Checks the system requirements.")
    p_doctor.add_argument(
        "--disk",
        metavar="PATH",
        help="Target disk/folder for the prefix and the game. External disks are detected by default.",
    )
    p_doctor.set_defaults(func=lambda args: doctor.run(args.disk))

    p_storage = sub.add_parser("storage", help="Manages where the Wine prefix and the game live.")
    st_sub = p_storage.add_subparsers(dest="storage_command", required=True)

    p_create = st_sub.add_parser(
        "create", help="Prepares the storage (APFS image on exFAT/NTFS disks, a folder on APFS)."
    )
    p_create.add_argument("--disk", metavar="PATH", required=True, help="Target disk, e.g. /Volumes/MySSD")
    p_create.add_argument(
        "--size",
        metavar="GB",
        type=int,
        default=storage.DEFAULT_SIZE_GB,
        help=f"Maximum image size in GB (it grows with use). Default {storage.DEFAULT_SIZE_GB}.",
    )
    p_create.set_defaults(func=lambda args: storage.create(args.disk, args.size))

    st_sub.add_parser("mount", help="Mounts the image.").set_defaults(func=lambda args: storage.mount_cmd())

    p_unmount = st_sub.add_parser("unmount", help="Unmounts the image (before ejecting the disk).")
    p_unmount.add_argument("--force", action="store_true", help="Forces the unmount.")
    p_unmount.set_defaults(func=lambda args: storage.unmount(args.force))

    st_sub.add_parser("status", help="Shows the storage status.").set_defaults(func=lambda args: storage.status())

    sub.add_parser(
        "init", help="Creates the prefix and installs Steam for Windows (Valve's official installer)."
    ).set_defaults(func=lambda args: steam.init())
    p_steam = sub.add_parser("steam", help="Opens Steam to sign in and install the game.")
    p_steam.add_argument(
        "--no-default-args",
        action="store_true",
        help=f"Don't pass {' '.join(steam.DEFAULT_ARGS)} (needed so the UI doesn't crash).",
    )
    p_steam.add_argument("steam_args", nargs="*", metavar="ARG", help="Extra arguments for steam.exe (after --).")
    p_steam.set_defaults(
        func=lambda args: steam.launch(args.steam_args, not args.no_default_args, extra_env=run.default_env())
    )
    sub.add_parser("stop", help="Closes Steam and every Wine process of the prefix.").set_defaults(
        func=lambda args: steam.stop()
    )

    p_run = sub.add_parser("run", help="Launches GTA V (or another Steam app) with D3DMetal.")
    p_run.add_argument("--app", default=run.GTA_V_LEGACY, help="Steam AppID (GTA V Legacy by default).")
    p_run.add_argument(
        "--profile",
        choices=list(run.PROFILES),
        default=run.DEFAULT_PROFILE,
        help="; ".join(f"{k}: {v.description}" for k, v in run.PROFILES.items()),
    )
    p_run.add_argument("--fps", type=int, metavar="N", help="FPS cap (D3DM_MAX_FPS); overrides the profile's.")
    p_run.add_argument("--hud", action="store_true", help="Shows FPS and frame times (Metal HUD).")
    p_run.add_argument("--overlay", action="store_true", help="Keeps the Steam overlay enabled in game.")
    p_run.add_argument("--avx", action="store_true", help="Advertises AVX to the game (ROSETTA_ADVERTISE_AVX=1).")
    p_run.add_argument(
        "--metalfx", action="store_true", help="DLSS -> MetalFX where possible (D3DM_ENABLE_METALFX=1)."
    )
    p_run.add_argument("--restart", action="store_true", help="Restarts Steam if it is open with other options.")
    p_run.add_argument(
        "--perf", action="store_true", help="HUD + FPS and shader logging to the system log (see: metalrun perf)."
    )
    p_run.add_argument(
        "--offline", action="store_true", help="Offline Social Club (-scOfflineOnly): Story Mode without signing in."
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

    p_perf = sub.add_parser("perf", help="Summarizes FPS and stutters of the last session launched with run --perf.")
    p_perf.add_argument("--minutes", type=int, default=15, help="Log window to analyze (default 15).")
    p_perf.set_defaults(func=lambda args: perf.report(args.minutes))

    p_bench = sub.add_parser(
        "bench",
        help="Frame-time statistics of GTA V's built-in benchmark (average, 1%% low, P95/P99, missed refreshes).",
        description="Frame-time statistics of GTA V's built-in benchmark.",
        epilog=bench.HOW_TO,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p_bench.add_argument(
        "--prepare", action="store_true", help="Makes the next launch run the benchmark (creates commandline.txt)."
    )
    p_bench.add_argument(
        "--dir", type=Path, metavar="PATH", help="Folder with the results (default: the game's Benchmarks folder)."
    )
    p_bench.add_argument("--hz", type=float, default=60, help="Refresh rate of the display (default 60).")
    p_bench.set_defaults(func=lambda args: bench.prepare() if args.prepare else bench.report(args.dir, args.hz))

    p_rgl = sub.add_parser(
        "rockstar", help="Fixes the Rockstar Games Launcher for D3DMetal (metalrun run applies it automatically)."
    )
    p_rgl.add_argument("--undo", action="store_true", help="Undoes the fix.")
    p_rgl.set_defaults(func=lambda args: rockstar.cmd(args.undo))

    sub.add_parser("status", help="Status of storage, engine, Steam, game and power.").set_defaults(
        func=lambda args: status.show()
    )

    p_cache = sub.add_parser("cache", help="D3DMetal shader cache (delete it if a game stops launching).")
    c_sub = p_cache.add_subparsers(dest="cache_command", required=True)
    c_sub.add_parser("list", help="Lists the cache per executable.").set_defaults(func=lambda args: cache.list_cmd())
    p_clear = c_sub.add_parser("clear", help="Deletes the cache of one executable (GTA5.exe by default).")
    p_clear.add_argument("exe", nargs="?", default=cache.GTA_EXE)
    p_clear.add_argument("--all", action="store_true", help="Deletes the cache of every executable.")
    p_clear.set_defaults(func=lambda args: cache.clear(args.exe, args.all))

    p_tune = sub.add_parser("tune", help="Tunes GTA V's settings.xml for Macs (after launching the game once).")
    p_tune.add_argument(
        "preset",
        nargs="?",
        choices=list(tune.PRESETS),
        default=tune.DEFAULT_PRESET,
        help="; ".join(f"{k}: {v.description}" for k, v in tune.PRESETS.items()),
    )
    p_tune.add_argument(
        "--mode",
        choices=list(tune.MODES),
        default=tune.MODE_FULLSCREEN,
        help="fullscreen: macOS native fullscreen at native resolution (default); windowed: borderless window.",
    )
    p_tune.add_argument(
        "--no-retina",
        action="store_true",
        help="Don't enable Wine Retina mode: the game renders in points and macOS doubles it (pixelated).",
    )
    p_tune.add_argument("--dry-run", action="store_true", help="Shows the changes without writing them.")
    p_tune.add_argument("--restore", action="store_true", help="Goes back to the original settings.xml.")
    p_tune.set_defaults(
        func=lambda args: tune.restore()
        if args.restore
        else tune.tune(args.preset, args.mode, args.dry_run, not args.no_retina)
    )

    p_sc = sub.add_parser("shortcut", help="Creates an .app in ~/Applications that opens the game with metalrun run.")
    p_sc.add_argument("--name", default=shortcut.DEFAULT_NAME, help="App name.")
    p_sc.add_argument(
        "run_args", nargs="*", metavar="ARG", help="Options for run (after --). Default: --restart"
    )
    p_sc.set_defaults(func=lambda args: shortcut.create(args.name, args.run_args or ["--restart"]))

    p_engine = sub.add_parser("engine", help="Manages the engine (Wine + D3DMetal).")
    en_sub = p_engine.add_subparsers(dest="engine_command", required=True)
    en_sub.add_parser("status", help="Shows the Wine and D3DMetal versions.").set_defaults(
        func=lambda args: engine.status()
    )
    p_upd = en_sub.add_parser(
        "update-d3dmetal", help="Installs D3DMetal from your Game Porting Toolkit dmg (keeps a backup)."
    )
    p_upd.add_argument("--dmg", metavar="PATH", help="Path to the dmg. Searches Downloads/Desktop by default.")
    p_upd.add_argument("--no-verify", action="store_true", help="Don't run the DirectX 11 test after installing.")
    p_upd.set_defaults(func=lambda args: engine.update_d3dmetal(args.dmg, verify=not args.no_verify))
    en_sub.add_parser("restore", help="Restores the engine's original D3DMetal.").set_defaults(
        func=lambda args: engine.restore()
    )
    en_sub.add_parser(
        "probe", help="Real DirectX 11 test (compiles and runs d3d11probe.exe; requires mingw-w64)."
    ).set_defaults(func=lambda args: probe.cmd())

    p_build = en_sub.add_parser(
        "build", help="Builds Wine from the CrossOver sources (needed for Steam + D3DMetal)."
    )
    p_build.add_argument(
        "--work-dir", metavar="PATH", help="Work folder without spaces. Default <storage>/build."
    )
    p_build.add_argument(
        "--version", default=engine.DEFAULT_CROSSOVER_VERSION, help="Version of the CrossOver sources."
    )
    p_build.add_argument(
        "--step",
        choices=["all", "download", "configure", "make", "install"],
        default="all",
        help="Runs only one build step.",
    )
    p_build.set_defaults(func=lambda args: engine.build(args.work_dir, args.version, args.step))

    p_use = en_sub.add_parser("use", help="Chooses the active engine.")
    p_use.add_argument("kind", choices=[engine.KIND_GPTK, engine.KIND_CROSSOVER])
    p_use.add_argument("--version", default=engine.DEFAULT_CROSSOVER_VERSION)
    p_use.set_defaults(func=lambda args: engine.use(args.kind, args.version))

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)
