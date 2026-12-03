# Security policy

## Reporting a vulnerability

Please report security problems **privately** through GitHub's
[private vulnerability reporting](../../security/advisories/new) for this repository, rather than
in a public issue. You will get an answer as soon as possible.

## Scope and design notes

- metalrun never asks for, stores or transmits Steam, Rockstar Games or Apple credentials. You sign
  in through the official clients' own windows.
- Downloads use HTTPS from the official sources and are verified before they are used:
  - Steam's installer (Valve's CDN): its Authenticode signature is verified with osslsigncode
    against macOS's root certificates (file digest, certificate chain, timestamp and revocation),
    and the signer must be Valve Corp. Anything else is deleted without running it.
  - llvm-mingw (GitHub): pinned SHA-256, the same digest GitHub publishes for the release asset.
  - CrossOver's Wine sources (codeweavers.com): pinned SHA-256. CodeWeavers publishes no checksums or
    signatures, so the pinned hash is the one of the tarball metalrun was developed and tested with
    (trust on first use).
- Apple's Game Porting Toolkit is read from the dmg you downloaded yourself.
- metalrun runs with your user's permissions and never uses `sudo`.

Reports about the security of third-party software (Wine, Steam, the game, the Rockstar Games
Launcher, Apple's tools) should go to their respective vendors.
