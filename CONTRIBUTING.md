# Contributing to metalrun

Thanks for helping! Bug reports from other Macs, fixes and documentation improvements are all
welcome.

## Scope

metalrun exists to run **GTA V Legacy in Story Mode** on Apple Silicon Macs, using only software
the user obtains legitimately. These contributions are **out of scope and will be closed**:

- Anything related to GTA Online, or to bypassing, disabling or tricking BattlEye or any other
  anti-cheat.
- Anything that circumvents DRM or copy protection, or helps run unlicensed copies of games.
- Game files, Rockstar assets (logos, artwork, screenshots), or binaries from Apple, Valve or
  CodeWeavers. The repository is source code only.

## Reporting a problem

Open an [issue](../../issues/new/choose) and include:

- Mac model, RAM and macOS version.
- The output of `./metalrun.sh status` and the exact command you ran.
- What you expected and what happened.
- If relevant, the newest log in `~/Library/Application Support/metalrun/logs`.

Before attaching logs or screenshots, remove personal information (your macOS user name in paths,
your Steam or Rockstar account names, IP addresses).

If metalrun runs (or doesn't) on a Mac other than the ones in the README's tested hardware table,
please send a [compatibility report](../../issues/new?template=compatibility_report.yml) with the
output of `./metalrun.sh bench`.

## Development setup

- Python 3.9 or later, **standard library only** (metalrun must run with the `python3` that ships
  with macOS). No third-party dependencies.
- Run the tests with `python3 -m unittest` (from the repository root). They don't need Wine, a
  GPU or the game.
- Keep logic in pure functions that take text or data and return results, and keep the code that
  touches the system (subprocess, files, Wine) thin. Add tests for the pure parts.
- User-facing messages, comments and documentation are in English.

## Wine patches

Patches live in `metalrun/scripts/patches` and `engine build` applies them to the CrossOver sources.

- One problem per patch, named `<component>-<what-it-fixes>.patch`.
- Start the file with a short description of the problem and the line
  `SPDX-License-Identifier: LGPL-2.1-or-later`; `patch` ignores text before the diff.
- Generate it with `diff -u` against pristine CrossOver sources, with `a/` and `b/` prefixes, and
  check it with `patch -p1 --dry-run`.
- Mark changed code with a `metalrun:` comment that explains why.
- Explain in the pull request how you reproduced the problem and verified the fix on a Mac.

## Pull requests

- Describe the problem, the fix and how you tested it (Mac model, macOS version, game version).
- Keep pull requests focused; update the README when behavior or commands change.
- By contributing you agree that your code is licensed under GPL-3.0 (and your Wine patches under
  LGPL-2.1-or-later).

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
