# metalrun

[![Tests](https://github.com/nikotpab/metalrun/actions/workflows/tests.yml/badge.svg)](https://github.com/nikotpab/metalrun/actions/workflows/tests.yml)
[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)
![Platform: macOS on Apple Silicon](https://img.shields.io/badge/platform-macOS%20%7C%20Apple%20Silicon-lightgrey)

**metalrun** is a free, open-source command-line tool that lets you play **Grand Theft Auto V
Legacy** (Steam) in **Story Mode** on Apple Silicon Macs. It builds and drives a Wine engine
(compiled from the open-source CrossOver sources) together with **D3DMetal**, the DirectX-to-Metal
translation layer from Apple's Game Porting Toolkit, and the official Steam client for Windows.

> [!IMPORTANT]
> **Unofficial project.** metalrun is not affiliated with, endorsed by or sponsored by Rockstar
> Games, Take-Two Interactive, Valve, Apple or CodeWeavers.
>
> - **Story Mode only.** GTA Online requires the BattlEye anti-cheat, which does not run under
>   Wine. metalrun does not support GTA Online and will **never** try to bypass, disable or
>   interfere with any anti-cheat or DRM.
> - **Nothing is redistributed.** You need your own legitimately purchased copy of the game on
>   Steam, and your own download of the Game Porting Toolkit from Apple. The repository contains
>   only source code: no game files, no Rockstar assets and no Apple or Valve binaries.
> - The game files are never modified. metalrun only edits your graphics preferences
>   (`settings.xml`) and the Wine configuration on your Mac.

## Contents

- [What you get](#what-you-get)
- [Tested hardware](#tested-hardware)
- [Requirements](#requirements)
- [Installation](#installation)
- [Everyday use](#everyday-use)
- [Command reference](#command-reference)
- [How it works](#how-it-works)
- [Performance and image quality](#performance-and-image-quality)
- [Troubleshooting](#troubleshooting)
- [FAQ](#faq)
- [Development](#development)
- [Legal](#legal)
- [License](#license)

## What you get

- **One CLI for the whole setup:** requirement checks, storage on an external SSD, building the
  engine, installing Steam, launching the game, tuning its settings and measuring performance.
- **Real macOS fullscreen:** the game gets its own Space like any Mac app. Trackpad gestures,
  Cmd+Tab and your other displays keep working, the menu bar and Dock stay hidden and the macOS
  cursor never shows on top of the game. On MacBooks with a notch the game sits below the camera,
  scaled without distortion.
- **Sharp image:** Wine's Retina mode renders the game at the panel's real resolution instead of
  doubling every pixel. GTA's own frame scaling keeps it at 60 FPS.
- **Stability fixes for macOS,** shipped as small, documented Wine patches: Steam's UI, the
  Rockstar Games Launcher, a deadlock that froze the game on a black screen, and more
  ([list](#wine-patches)).
- **External SSD friendly:** on exFAT/NTFS disks metalrun creates an APFS disk image, so Wine gets
  the symlinks and permissions it needs. Your disk is never reformatted.
- **No credentials:** you sign in to Steam and Rockstar Games in their own windows. metalrun never
  sees or stores your passwords.
- **Python standard library only:** it runs with the `python3` that ships with macOS.

## Tested hardware

| Mac | macOS | Storage | Result |
|---|---|---|---|
| MacBook Air M5, 16 GB | 27.2 | External SSD over USB 3.1 (exFAT, APFS image) | GTA V Legacy 1.0.3889, Story Mode at 60 FPS (`tune balanced`), native fullscreen below the notch |

This is the only Mac tested so far. D3DMetal runs on every Apple Silicon Mac, so M1 to M4 Macs are
expected to work, but how well (and whether 8 GB of RAM is enough) is unverified. If you try it,
please send a [compatibility report](../../issues/new?template=compatibility_report.yml) with the
output of `metalrun bench`: it is the quickest way to fill this table.

## Requirements

- A Mac with **Apple Silicon** (M1 or later, which D3DMetal requires; so far only tested on an M5,
  see [Tested hardware](#tested-hardware)). 16 GB of RAM recommended.
- A macOS version supported by the Game Porting Toolkit release you download (see Apple's notes).
- **Rosetta 2** and the **Xcode Command Line Tools**.
- **[Homebrew](https://brew.sh)** (to install the build dependencies).
- The **Game Porting Toolkit** `.dmg`, downloaded by you with your Apple ID from
  <https://developer.apple.com/download/all/> (search for "Game Porting Toolkit"; a free Apple
  developer account is enough). You accept Apple's license when you download it.
- **GTA V Legacy** purchased on Steam (AppID 271590), plus a Rockstar Games account for the
  Rockstar Games Launcher.
- About **130 GB** free, on the internal disk or a fast external SSD.

`./metalrun.sh doctor` checks all of this for you.

## Installation

metalrun runs straight from the repository; there is nothing to install. Every step is
idempotent, so you can re-run any of them.

**1. Get metalrun and check your Mac**

```sh
git clone https://github.com/nikotpab/metalrun.git
cd metalrun
./metalrun.sh doctor                         # add --disk /Volumes/MySSD to check a specific disk
```

**2. Choose where the game lives** (about 130 GB)

```sh
./metalrun.sh storage create --disk /Volumes/MySSD
```

On APFS disks this is a plain folder; on exFAT/NTFS disks it is a growable APFS image
(`metalrun.sparsebundle`).

**3. Build the engine** (once, about an hour)

```sh
brew tap gcenx/wine
brew trust --cask gcenx/wine/game-porting-toolkit
brew install --cask gcenx/wine/game-porting-toolkit   # provides the x86_64 libraries for the build
brew install bison flex gnutls freetype mingw-w64 osslsigncode   # build tools, headers, signature checks
./metalrun.sh engine build                             # Wine from the CrossOver sources + metalrun's patches
./metalrun.sh engine update-d3dmetal                   # D3DMetal from YOUR Game Porting Toolkit dmg
./metalrun.sh engine probe                             # real DirectX 11 test on your GPU
```

**4. Install Steam and the game**

```sh
./metalrun.sh init     # creates the Wine prefix and installs Steam from Valve's official installer
./metalrun.sh steam    # sign in to Steam and install Grand Theft Auto V Legacy
```

**5. First launch**

```sh
./metalrun.sh run
```

The Rockstar Games Launcher opens first: sign in with your Rockstar Games account. For Story Mode,
turn off BattlEye in the launcher (Settings > My installed games > Grand Theft Auto V Legacy); this
is Rockstar's own option for playing Story Mode only. Let the game reach its main menu once so it
creates its settings file, then quit the game.

**6. Tune the settings and play**

```sh
./metalrun.sh tune             # Retina mode, native fullscreen and Mac-friendly graphics settings
./metalrun.sh run --restart    # restarts Steam so every process picks up Retina mode
./metalrun.sh shortcut         # optional: creates ~/Applications/metalrun.app for the Dock
```

## Everyday use

```sh
./metalrun.sh run                 # launch the game (or open the shortcut app)
./metalrun.sh stop                # close Steam and every Wine process
./metalrun.sh storage unmount     # before ejecting the external disk
./metalrun.sh status              # disk, engine, Steam, game and power at a glance
```

If a window opens behind other apps, click it (macOS only lets the app you are using bring windows
to the front).

## Command reference

| Command | What it does |
|---|---|
| `doctor [--disk PATH]` | Checks Apple Silicon, Rosetta 2, the Xcode tools, Homebrew, mingw-w64, osslsigncode, the Game Porting Toolkit dmg and the target disk |
| `storage create --disk PATH [--size GB]` | Sets up storage: a folder on APFS, or an APFS image on exFAT/NTFS disks |
| `storage mount` / `unmount [--force]` / `status` | Mounts, unmounts (refuses while Wine is using it) or describes the storage |
| `engine build [--version V] [--step STEP]` | Builds Wine from the CrossOver sources with metalrun's patches and makes it the active engine |
| `engine update-d3dmetal [--dmg PATH]` | Installs D3DMetal from your Game Porting Toolkit dmg, verifies it with a DirectX 11 test and rolls back on failure |
| `engine probe` / `status` / `restore` / `use KIND` | DirectX 11 test, versions, restore the original D3DMetal, switch engines |
| `init` | Creates the Wine prefix and installs Steam from Valve's official installer, after verifying its Authenticode signature (signed by Valve Corp., timestamped, not revoked) |
| `steam` | Opens the Steam client |
| `run [--profile P] [--fps N] [--hud] [--perf] [--offline] [--restart]` | Launches GTA V through Steam (see the profiles below) |
| `tune [quality\|balanced\|performance] [--mode fullscreen\|windowed] [--no-retina] [--dry-run] [--restore]` | Tunes `settings.xml`, Retina mode and fullscreen; keeps a copy of the original |
| `perf [--minutes N]` | Summarizes FPS and stutters of a session launched with `run --perf` |
| `bench [--prepare] [--dir PATH] [--hz N]` | Frame-time statistics of GTA V's built-in benchmark: average, 1% low, P95/P99, on-time and missed-refresh frames |
| `status` | Read-only summary (doesn't mount anything or start Wine) |
| `cache list` / `cache clear [EXE] [--all]` | D3DMetal's shader cache (clear it if a game stops launching) |
| `rockstar [--undo]` | Rockstar Games Launcher fix (`run` applies it automatically) |
| `shortcut [--name NAME]` | Creates an app in `~/Applications` that runs `metalrun run --restart` |
| `stop` | Closes Steam cleanly and stops every Wine process of the prefix |

`run` profiles:

| Profile | FPS cap | Use |
|---|---|---|
| `balanced` (default) | 60 | Smooth on 60 Hz displays without heating a fanless Mac |
| `performance` | none | Maximum FPS, more heat and power |
| `battery` | 30 | Longer battery life |

The game inherits its options from the Steam process that launches it, so `run` asks for `--restart`
when Steam is already open with different options (downloads pause and resume on their own).

## How it works

```
metalrun (Python CLI)
 ├─ storage   folder or APFS sparsebundle on your disk: Wine prefix + Steam library
 ├─ engine    Wine 11 built from CrossOver 26.3.0 sources + metalrun patches
 │            + D3DMetal copied from YOUR Game Porting Toolkit (DirectX 11/12 -> Metal)
 └─ run       Steam for Windows (official client) -> Rockstar Games Launcher -> GTA5.exe
              options passed through Steam's environment (D3DMetal FPS cap, HUD, msync...)
```

- **Why build Wine:** D3DMetal needs the `macdrv_functions` export that only CrossOver's Mac driver
  has, and the Wine 7.7 in the Game Porting Toolkit cask can't run the current 64-bit Steam client.
  metalrun builds CrossOver's LGPL sources with llvm-mingw and the cask's x86_64 libraries.
- **Steam** runs its UI in software rendering (`-cef-disable-gpu -cef-disable-sandbox`), the only
  stable mode under Wine on macOS.
- **Rockstar Games Launcher:** it draws with Direct2D on D3D10, which D3DMetal doesn't implement,
  so the launcher (only) uses Wine's own Direct3D. The game keeps using D3DMetal.
- **Native fullscreen:** a per-app Mac driver option (`NativeFullscreen`, added by a metalrun patch)
  makes the game's fullscreen window enter a macOS fullscreen Space.
- **Retina mode:** Wine's `RetinaMode` plus 192 DPI, so Windows sees the panel's real pixels and
  Steam and the launchers keep their size.
- **msync:** CrossOver's mach-port synchronization, about 3x faster than the default (measured
  event ping-pong: 19.5 µs -> 6.6 µs). `METALRUN_MSYNC=0` turns it off.
- **Verified downloads:** the Wine sources and llvm-mingw are checked against pinned SHA-256 hashes,
  and Steam's installer must carry a valid Authenticode signature from Valve (see
  [SECURITY.md](SECURITY.md)).

### Wine patches

All patches live in [`metalrun/scripts/patches`](metalrun/scripts/patches) and are applied by
`engine build`. Each one starts with a description of the problem it fixes. They modify Wine and
are licensed like Wine, under LGPL-2.1-or-later.

| Patch | Problem on macOS |
|---|---|
| `dbghelp-dwarf-division-by-zero` | Steam's crash reporter divided by zero while reading the debug info of Wine's own DLLs and froze; the game, waiting for it, hung forever when you quit |
| `kernelbase-cef-in-process-gpu` | Steam's UI is black and the Rockstar Games Launcher window is invisible: CEF's GPU process composites into another process's window |
| `kernelbase-hide-auto-debugger` | When Steam's crash reporter crashes (GTA V triggers a Steam assertion at startup), Wine's debugger console came to the front and took the game out of fullscreen |
| `ntdll-querydirectoryobject-boolean-macos` | `GetLogicalDrives` looped forever (Steam's Storage page, the launcher stuck on its logo): Apple's clang reads a BOOLEAN argument as 32 bits |
| `ntdll-recvmsg-tos-macos` | macOS labels the TOS byte of received UDP packets differently, so Wine dropped it and Steam's networking code asserted inside the game, starting its crash reporter |
| `server-udp-connect-port0-macos` | macOS rejects UDP `connect()` to port 0; Steam couldn't find its local IP and never connected |
| `winemac-d3dmetal-destroy-deadlock` | The game froze on a black screen: a lock-order deadlock between destroying a window and presenting a frame |
| `winemac-native-fullscreen` | D3DMetal's "fullscreen" is a borderless window over the desktop, and capturing the displays turns the others off and disables gestures. Adds native fullscreen in its own Space, scaled below the notch |

## Performance and image quality

Measured with GTA V's built-in benchmark on a MacBook Air M5 (16 GB, 60 Hz panel), `balanced`
graphics, 60 FPS cap, VSync on, one run per configuration. The numbers are computed with
`metalrun bench` from the time of every frame of the heaviest pass (the final flight and drive
through the city, about 6,000 to 7,000 frames):

| Rendering | Average FPS | 1% low | Frame time P95 / P99 | On time | Missed refresh | Image |
|---|---|---|---|---|---|---|
| Without Retina mode (Wine in points) | 58.7 | 16.4 | 17.3 / 18.0 ms | 99.2% | 0.32% | 1280x832 doubled by macOS: jagged, pixelated text |
| **Retina, 3D at 1/2 (`tune balanced`, default)** | **59.8** | **38.5** | **17.3 / 18.1 ms** | **99.4%** | **0.07%** | Menus, HUD and text at full resolution; 3D upscaled smoothly by the game |
| Retina, 3D at 3/4 | 51.0 | 15.3 | 30.9 / 44.0 ms | 59.8% | 12.0% | Sharper 3D |
| Retina, 3D at native resolution (`tune quality`) | 48.0 | 18.8 | 34.5 / 44.6 ms | 55.4% | 21.3% | Sharpest |

How to read it:

- **Average FPS** is frames divided by total time. GTA's own summary averages the FPS of each frame,
  which overstates it (60.1 instead of 59.8 for the default).
- **1% low** is the average FPS of the slowest 1% of frames, so one long hitch weighs a lot: the run
  without Retina mode had a single 1.9-second hitch, which explains its 16.4.
- **On time** counts frames within 18.3 ms: one 60 Hz refresh (16.7 ms) plus 10% for timer jitter.
  With VSync, frames that are on time measure slightly above or below 16.7 ms (the median is
  16.65 ms), so a strict 16.7 ms cut would count about 45% of them as late. GTA's own counters don't
  fit a 60 FPS cap either: "under 16 ms" rejects frames that are exactly on time, and "under 33 ms"
  only shows that the game never fell to 30 FPS.
- **Missed refresh** counts frames over 25 ms (1.5 refreshes): the previous frame was shown twice,
  which you see as judder.
- One run per configuration on one Mac: small differences, especially in the 1% low, can be noise.

To measure your own Mac: `metalrun bench --prepare`, then `metalrun run` (the game runs its
benchmark, about 5 minutes, and closes), then `metalrun bench`.

Other defaults and why:

| Setting | Default | Why |
|---|---|---|
| FPS cap | 60 (`run --profile balanced`) | More than 60 can't be seen on a 60 Hz panel and makes a fanless Mac throttle |
| VSync | on | Without it frames aren't aligned with the refresh and you get judder even at 60 FPS |
| Steam overlay in game | off | A common source of crashes and FPS loss under Wine (`run --overlay` keeps it) |
| DirectX | 11 | DX10/10.1 paths are not supported by D3DMetal |
| Anti-aliasing | FXAA | MSAA is expensive in GTA's deferred renderer |
| Anisotropic filtering | 16x | Nearly free on Apple GPUs |

`tune quality` and `tune performance` trade image quality and FPS in either direction. During normal
play, `run --perf` and `perf` summarize a real session.

## Troubleshooting

| Symptom | What to do |
|---|---|
| A game window opened behind other apps | Click it: macOS only lets the app you are using bring windows to the front |
| `run` says Steam is open with other options | `./metalrun.sh run --restart` (the shortcut app always does this) |
| The game hangs when you quit | Engines built before the `dbghelp` and `ntdll` TOS patches: rebuild it with `./metalrun.sh engine build`. To close a hung game: `./metalrun.sh stop` |
| The game doesn't launch and Steam logs `AppError_16` | A Steam crash reporter from the previous session is still running (engines built before those patches). `run` closes it when the game isn't running; otherwise `./metalrun.sh stop` |
| "The Rockstar Games Launcher failed to initialize" | `./metalrun.sh rockstar` (`run` already applies it) |
| The launcher won't let you sign in | `./metalrun.sh run --offline` (`-scOfflineOnly`: Story Mode without Social Club sign-in) |
| BattlEye warning | Only GTA Online needs it and it doesn't work under Wine. For Story Mode, turn BattlEye off in the Rockstar Games Launcher settings |
| Jagged or pixelated image, or no fullscreen | `./metalrun.sh tune` and then `./metalrun.sh run --restart` |
| The game isn't in macOS fullscreen (menu bar or Dock visible) | Make sure the game window is active (click it). `tune --mode fullscreen` restores the option; it needs the engine built with the patches (`engine build`) |
| The camera feels faster than before | With Retina mode the mouse counts in pixels: lower the sensitivity in the game's mouse settings |
| Low FPS | Plug in the charger and turn off Low Power Mode (`status` warns about both); try `tune performance` |
| Stutters | The first sessions compile shaders and it gets better. Close memory-hungry apps (`run` warns when memory is low). Measure with `run --perf` + `perf` |
| The game stopped launching after an update | `./metalrun.sh cache clear` (as the Game Porting Toolkit Read Me recommends) |
| Ejecting the SSD fails | `./metalrun.sh stop`, then `./metalrun.sh storage unmount` |

## FAQ

**Does GTA Online work?** No, and it won't. GTA Online requires BattlEye, which doesn't run under
Wine, and metalrun will never try to work around an anti-cheat.

**Is this safe for my account?** metalrun doesn't modify game files, inject code into the game or
touch any anti-cheat; it runs the unmodified game through a compatibility layer for Story Mode.
Use it at your own risk, as with any unofficial software, and follow Rockstar's and Valve's terms.

**What about GTA V Enhanced (DirectX 12)?** Not supported yet.

**Intel Macs?** No. D3DMetal requires Apple Silicon.

**Why not CrossOver or Whisky?** metalrun is free and open source, targets this one game end to
end and fixes macOS-specific problems (fullscreen, notch, Retina, the launcher). CrossOver is a
great commercial product; metalrun builds on CodeWeavers' open-source Wine sources.

**Where are my files?** The prefix and the Steam library live in the storage you chose. metalrun's
own configuration, logs and engine live in `~/Library/Application Support/metalrun`.

## Development

```sh
python3 -m unittest      # Python 3.9+, no dependencies
```

The code is plain Python (standard library only) with pure functions separated from the parts that
touch the system, so most logic is tested without a Mac GPU or Wine. See
[CONTRIBUTING.md](CONTRIBUTING.md) for the guidelines, including what kinds of contributions are
out of scope (anything related to GTA Online, anti-cheat or DRM).

## Legal

- metalrun is an independent project and is **not affiliated with, endorsed by or sponsored by**
  Rockstar Games, Take-Two Interactive, Valve, Apple or CodeWeavers.
- "Grand Theft Auto", "GTA", "Rockstar Games" and their logos are trademarks of Take-Two
  Interactive Software. "Steam" is a trademark of Valve Corporation. "Apple", "Mac", "Metal" and
  "Rosetta" are trademarks of Apple Inc. "CrossOver" is a trademark of CodeWeavers. They are used
  here only to describe compatibility.
- metalrun does not distribute any game files, assets or code from Rockstar Games, nor any binary
  from Apple, Valve or CodeWeavers. You need your own legitimate copy of the game, and you download
  the Game Porting Toolkit yourself under Apple's license.
- metalrun does not circumvent, disable or interfere with copy protection, DRM or anti-cheat
  systems, and is intended for single-player Story Mode only.
- You are responsible for complying with the terms of service and license agreements of the
  software you run with it.
- Rights holders with any concern can open an issue or contact the maintainer through GitHub; it
  will be addressed promptly.

Third-party components and their licenses: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## License

metalrun is licensed under the [GNU General Public License v3.0](LICENSE). The Wine patches in
`metalrun/scripts/patches` are licensed under LGPL-2.1-or-later, like the Wine code they modify.
