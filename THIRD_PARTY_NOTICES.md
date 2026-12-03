# Third-party notices

metalrun's repository contains only its own source code (GPL-3.0) and patches to Wine
(LGPL-2.1-or-later). It does **not** include or redistribute any of the components below. Each is
downloaded by you, or by metalrun on your behalf from its official source, onto your own Mac, and
stays under its own license.

| Component | Author | License | How metalrun uses it |
|---|---|---|---|
| Wine (CrossOver 26.3.0 source release) | The Wine project and CodeWeavers | LGPL-2.1-or-later | `engine build` downloads the sources from codeweavers.com, applies the patches in `metalrun/scripts/patches` and builds them on your Mac |
| metalrun's Wine patches | metalrun contributors | LGPL-2.1-or-later | Applied to the Wine sources above |
| llvm-mingw | Martin Storsjö and contributors | Apache-2.0 with LLVM exception | Toolchain downloaded from GitHub by `engine build` to compile Wine's Windows modules |
| Game Porting Toolkit / D3DMetal | Apple Inc. | Apple's license for the Game Porting Toolkit | You download the dmg with your Apple ID; `engine update-d3dmetal` copies D3DMetal from it into the engine on your Mac. Never redistributed |
| `game-porting-toolkit` Homebrew cask | Gcenx and contributors | Its own license and those of the libraries it ships | Provides x86_64 libraries (gnutls, freetype, ...) and MoltenVK (Apache-2.0) used to build and run the engine on your Mac |
| Homebrew packages (bison, flex, gnutls, nettle, freetype, mingw-w64, osslsigncode) | Their respective projects | Their respective licenses | Build-time tools and headers; osslsigncode verifies the signature of Steam's installer |
| Steam client for Windows | Valve Corporation | Steam Subscriber Agreement | `init` downloads Valve's official installer from Valve's CDN |
| Grand Theft Auto V and the Rockstar Games Launcher | Rockstar Games / Take-Two Interactive | Their EULAs | Installed by you through Steam. metalrun never modifies the game files |

## Credits

- The Rockstar Games Launcher fix (Wine's own Direct3D for the launcher only) follows the approach
  of [Whisky](https://github.com/Whisky-App/Whisky) (frankea/Whisky#382).
- Thanks to CodeWeavers for publishing CrossOver's Wine sources, to Apple for the Game Porting
  Toolkit and to Gcenx for packaging it in Homebrew.
