#!/bin/zsh
# Builds Wine from the CrossOver sources (LGPL, published by CodeWeavers) for Apple Silicon Macs
# (x86_64 through Rosetta 2), in wow64 mode (i386 + x86_64).
#
# Why CrossOver and not WineHQ's Wine: D3DMetal (Apple's Game Porting Toolkit) needs the
# `macdrv_functions` symbol that only CrossOver's winemac.drv exports.
#
# Dependencies:
# - x86_64 (gnutls, freetype, ...): copied from the installed Game Porting Toolkit.app (gcenx cask).
# - Native headers and tools: arm64 Homebrew (gnutls, nettle, freetype, bison, flex).
# - PE (Windows): llvm-mingw (downloaded if missing).
#
# Usage: build_crossover_wine.sh <WORK_DIR> [download|configure|make|install|all]
#   WORK_DIR without spaces (autoconf limitation). Variables: CROSSOVER_VERSION, LLVM_MINGW_VERSION.
#
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

B=${1:?Usage: build_crossover_wine.sh <WORK_DIR> [download|configure|make|install|all]}
STEP=${2:-all}
CROSSOVER_VERSION=${CROSSOVER_VERSION:-26.3.0}
LLVM_MINGW_VERSION=${LLVM_MINGW_VERSION:-20261117}

if [[ $B == *" "* ]]; then
  echo "WORK_DIR can't contain spaces (autoconf): $B" >&2
  exit 2
fi

SRC=$B/src/sources/wine
OUT=$B/wine-build
DEPS=$B/deps
PREFIX=${PREFIX:-$B/install}
GPTK_LIB="/Applications/Game Porting Toolkit.app/Contents/Resources/wine/lib"
CO_TGZ=$B/dl/crossover/crossover-sources-$CROSSOVER_VERSION.tar.gz
LM_NAME=llvm-mingw-$LLVM_MINGW_VERSION-ucrt-macos-universal
LM_TXZ=$B/dl/llvm-mingw/$LM_NAME.tar.xz
# SHA-256 of the pinned downloads, checked before extracting them. If you change a version, set the
# matching hash too (CO_SHA256 / LM_SHA256): with the default ones the build stops.
# - llvm-mingw: the same digest GitHub publishes for the release asset.
# - CodeWeavers publishes no checksums or signatures for its source tarballs: this is the hash of
#   the tarball metalrun was developed and tested with (trust on first use).
CO_SHA256=${CO_SHA256:-ac99c8ca4b3848f3e81784135f023df266b61c2345726ea55a50b3e030dd6872}
LM_SHA256=${LM_SHA256:-98d340bbb8d46b09ad6886ffba88bd9d5415e131c316de48e6bd7647377446aa}

step() { [[ $STEP == all || $STEP == $1 ]]; }

# Stops the build if a download doesn't have the expected SHA-256 (corrupted or tampered with).
check_sha256() {
  local actual=$(shasum -a 256 "$1" | cut -d' ' -f1)
  if [[ $actual != "$2" ]]; then
    echo "SHA-256 mismatch for ${1:t}:" >&2
    echo "  expected $2" >&2
    echo "  got      $actual" >&2
    echo "Delete the file to download it again. For another version, set CO_SHA256 or LM_SHA256." >&2
    exit 1
  fi
}

if step download; then
  mkdir -p $B/dl/crossover $B/dl/llvm-mingw $B/src $B/tools
  [[ -f $CO_TGZ ]] || curl -fL --proto '=https' -o $CO_TGZ \
    "https://media.codeweavers.com/pub/crossover/source/crossover-sources-$CROSSOVER_VERSION.tar.gz"
  [[ -f $LM_TXZ ]] || curl -fL --proto '=https' -o $LM_TXZ \
    "https://github.com/mstorsjo/llvm-mingw/releases/download/$LLVM_MINGW_VERSION/$LM_NAME.tar.xz"
  check_sha256 $CO_TGZ $CO_SHA256
  check_sha256 $LM_TXZ $LM_SHA256
  [[ -d $SRC ]] || tar -xzf $CO_TGZ -C $B/src
  [[ -d $B/tools/$LM_NAME ]] || tar -xJf $LM_TXZ -C $B/tools
fi

# metalrun patches on top of the CrossOver sources (idempotent: already applied ones are skipped).
if [[ -d $SRC ]]; then
  for p in ${0:A:h}/patches/*.patch(N); do
    if patch -d $SRC -p1 -N --dry-run -s < $p >/dev/null 2>&1; then
      echo "Applying ${p:t}"
      patch -d $SRC -p1 -N -s < $p
    fi
  done
fi

# x86_64 dependencies copied from the GPTK cask.
if [[ ! -d $DEPS/lib ]]; then
  if [[ ! -d $GPTK_LIB ]]; then
    echo "$GPTK_LIB is missing (brew install --cask gcenx/wine/game-porting-toolkit)" >&2
    exit 1
  fi
  mkdir -p $DEPS/lib
  cp -a "$GPTK_LIB"/*.dylib $DEPS/lib/
  # Their install names are just "libX.dylib" (no path); Wine's configure extracts the SONAME by
  # looking for ".../libX.N.dylib" in `otool -L` and without a "/" it keeps the whole line (broken
  # SONAME -> bcrypt without gnutls). They get @rpath/<file> and an ad-hoc re-sign.
  for f in $DEPS/lib/*.dylib; do
    [[ -L $f ]] && continue
    install_name_tool -id "@rpath/${f:t}" "$f" 2>/dev/null
    codesign -f -s - "$f" 2>/dev/null
  done
fi

# PATH order: /usr/bin before llvm-mingw (its unprefixed `clang` would shadow Apple's and wouldn't
# find the macOS SDK), and llvm-mingw before /opt/homebrew/bin (Homebrew's mingw-w64 GCC doesn't
# understand clang flags like -fms-hotpatch).
export PATH="$(brew --prefix bison)/bin:$(brew --prefix flex)/bin:/usr/bin:/bin:/usr/sbin:/sbin:$B/tools/$LM_NAME/bin:/opt/homebrew/bin"
# Keeps pkg-config from handing Homebrew's arm64 libraries to an x86_64 build.
export PKG_CONFIG_LIBDIR=/nonexistent
export CC="/usr/bin/clang -arch x86_64" CXX="/usr/bin/clang++ -arch x86_64"
# CrossOver (CW HACK 25909 in win32u/vulkan.c) uses SONAME_LIBVULKAN unconditionally; with
# --without-vulkan it isn't defined. It is defined anyway: without MoltenVK, dlopen fails and Wine goes on without Vulkan.
export CFLAGS='-O2 -g0 -DSONAME_LIBVULKAN=\"libMoltenVK.dylib\"' CXXFLAGS="-O2 -g0"
export LDFLAGS="-L$DEPS/lib -Wl,-rpath,$DEPS/lib -Wl,-headerpad_max_install_names"
export GNUTLS_CFLAGS="-I$(brew --prefix gnutls)/include -I$(brew --prefix nettle)/include"
export GNUTLS_LIBS="-L$DEPS/lib -lgnutls"
export FREETYPE_CFLAGS="-I$(brew --prefix freetype)/include/freetype2"
export FREETYPE_LIBS="-L$DEPS/lib -lfreetype"
export x86_64_CC=x86_64-w64-mingw32-clang i386_CC=i686-w64-mingw32-clang

mkdir -p $OUT
cd $OUT

if step configure; then
  $SRC/configure \
    --prefix=$PREFIX \
    --host=x86_64-apple-darwin \
    --enable-archs=i386,x86_64 \
    --with-mingw \
    --without-x --without-cups --without-gstreamer --without-krb5 --without-sane \
    --without-gphoto --without-pcap --without-oss --without-capi --without-v4l2 \
    --without-usb --without-dbus --without-netapi --without-pcsclite --without-inotify \
    --without-gettext --without-vulkan --without-sdl --without-ffmpeg \
    --disable-tests
  # Without gnutls, bcrypt is a stub and Steam/games fail at TLS: abort.
  for lib in GNUTLS FREETYPE; do
    if ! grep -qE "SONAME_LIB$lib \"lib[a-z]+\.[0-9]+\.dylib\"" include/config.h; then
      echo "configure didn't detect lib${(L)lib} correctly (SONAME_LIB$lib)" >&2
      exit 1
    fi
  done
fi

if step make; then
  # CFLAGS on the command line: overrides the value configure stored in the Makefile.
  make -j"$(sysctl -n hw.ncpu)" CFLAGS="$CFLAGS"
  # Check: the import libraries must come from llvm-dlltool. With GNU's dlltool (e.g. Homebrew's
  # mingw-w64 earlier in the PATH) lld turns DELAYIMPORTS into regular imports, ucrtbase ends up in
  # a cycle with user32 and wineboot crashes in wininet.
  readobj=$(command -v llvm-readobj)
  if ! $readobj --coff-imports dlls/ucrtbase/x86_64-windows/ucrtbase.dll | grep -q "DelayImport"; then
    echo "ucrtbase.dll has no delayed imports: import libs were generated with the wrong dlltool" >&2
    exit 1
  fi
fi

if step install; then
  make install-lib
  # x86_64 dependencies next to Wine (loaded through DYLD_FALLBACK_LIBRARY_PATH).
  cp -a $DEPS/lib/*.dylib $PREFIX/lib/
  # x86_64 MoltenVK from the cask (Apache-2.0): winevulkan opens it by name. Without it, the Social
  # Club of the Rockstar Games Launcher logs a Vulkan error at startup.
  MVK="$GPTK_LIB/GStreamer.framework/Versions/1.0/lib/libMoltenVK.dylib"
  [[ -f $MVK ]] && cp "$MVK" $PREFIX/lib/
fi
