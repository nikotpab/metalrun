# Security policy

## Reporting a vulnerability

Please report security problems **privately** through GitHub's
[private vulnerability reporting](../../security/advisories/new) for this repository, rather than
in a public issue. You will get an answer as soon as possible.

## Scope and design notes

- metalrun never asks for, stores or transmits Steam, Rockstar Games or Apple credentials. You sign
  in through the official clients' own windows.
- Downloads use HTTPS from the official sources: Valve's CDN for the Steam installer (checked for
  Valve's signature marker before running it), codeweavers.com for the Wine sources and GitHub for
  llvm-mingw.
- Apple's Game Porting Toolkit is read from the dmg you downloaded yourself.
- metalrun runs with your user's permissions and never uses `sudo`.

Reports about the security of third-party software (Wine, Steam, the game, the Rockstar Games
Launcher, Apple's tools) should go to their respective vendors.
