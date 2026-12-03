# Changelog

## 0.1.0 (unreleased)

First public version.

- `doctor`, `storage`, `engine`, `init`, `steam`, `stop`, `run`, `tune`, `perf`, `status`, `cache`,
  `rockstar` and `shortcut` commands.
- Wine 11 built from the CrossOver 26.3.0 sources with metalrun's patches, plus D3DMetal from the
  user's own Game Porting Toolkit.
- GTA V Legacy Story Mode at 60 FPS on a MacBook Air M5: macOS native fullscreen (own Space,
  notch-aware), Wine Retina mode with GTA frame scaling, msync.
- Fixes for Steam's UI and connection, the Rockstar Games Launcher, a black-screen deadlock,
  Steam's crash reporter stealing focus, and the game hanging when you quit (a Steam assertion on
  macOS plus a crash in Wine's dbghelp).
- Plain-text CLI output: `[ ok ]`, `[warn]`, `[FAIL]`, `Error:` and `Warning:` instead of emojis.
