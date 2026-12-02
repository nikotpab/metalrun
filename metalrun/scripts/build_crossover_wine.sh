#!/bin/zsh
# Compila Wine desde las fuentes de CrossOver (LGPL, publicadas por CodeWeavers) para macOS
# Apple Silicon (x86_64 via Rosetta 2), en modo wow64 (i386 + x86_64).
#
# Por que CrossOver y no Wine de WineHQ: D3DMetal (Game Porting Toolkit de Apple) necesita el
# simbolo `macdrv_functions` que solo exporta el winemac.drv de CrossOver.
#
# Dependencias:
# - x86_64 (gnutls, freetype, ...): copiadas del Game Porting Toolkit.app (cask gcenx) instalado.
# - headers y herramientas nativas: Homebrew arm64 (gnutls, nettle, freetype, bison, flex).
# - PE (Windows): llvm-mingw (descargado si falta).
#
# Uso: build_crossover_wine.sh <WORK_DIR> [download|configure|make|install|all]
#   WORK_DIR sin espacios (limite de autoconf). Variables: CROSSOVER_VERSION, LLVM_MINGW_VERSION.
#
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

B=${1:?Uso: build_crossover_wine.sh <WORK_DIR> [download|configure|make|install|all]}
STEP=${2:-all}
CROSSOVER_VERSION=${CROSSOVER_VERSION:-26.3.0}
LLVM_MINGW_VERSION=${LLVM_MINGW_VERSION:-20261117}

if [[ $B == *" "* ]]; then
  echo "WORK_DIR no puede tener espacios (autoconf): $B" >&2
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

step() { [[ $STEP == all || $STEP == $1 ]]; }

if step download; then
  mkdir -p $B/dl/crossover $B/dl/llvm-mingw $B/src $B/tools
  [[ -f $CO_TGZ ]] || curl -fL --proto '=https' -o $CO_TGZ \
    "https://media.codeweavers.com/pub/crossover/source/crossover-sources-$CROSSOVER_VERSION.tar.gz"
  [[ -f $LM_TXZ ]] || curl -fL --proto '=https' -o $LM_TXZ \
    "https://github.com/mstorsjo/llvm-mingw/releases/download/$LLVM_MINGW_VERSION/$LM_NAME.tar.xz"
  [[ -d $SRC ]] || tar -xzf $CO_TGZ -C $B/src
  [[ -d $B/tools/$LM_NAME ]] || tar -xJf $LM_TXZ -C $B/tools
fi

# Parches de metalrun sobre las fuentes de CrossOver (idempotente: se saltan los ya aplicados).
if [[ -d $SRC ]]; then
  for p in ${0:A:h}/patches/*.patch(N); do
    if patch -d $SRC -p1 -N --dry-run -s < $p >/dev/null 2>&1; then
      echo "Aplicando ${p:t}"
      patch -d $SRC -p1 -N -s < $p
    fi
  done
fi

# Dependencias x86_64 copiadas del cask del GPTK.
if [[ ! -d $DEPS/lib ]]; then
  if [[ ! -d $GPTK_LIB ]]; then
    echo "Falta $GPTK_LIB (brew install --cask gcenx/wine/game-porting-toolkit)" >&2
    exit 1
  fi
  mkdir -p $DEPS/lib
  cp -a "$GPTK_LIB"/*.dylib $DEPS/lib/
  # Sus install names son solo "libX.dylib" (sin ruta); el configure de Wine extrae el SONAME
  # buscando ".../libX.N.dylib" en `otool -L` y sin "/" deja la linea entera (SONAME roto ->
  # bcrypt sin gnutls). Se les pone @rpath/<archivo> y se re-firman ad-hoc.
  for f in $DEPS/lib/*.dylib; do
    [[ -L $f ]] && continue
    install_name_tool -id "@rpath/${f:t}" "$f" 2>/dev/null
    codesign -f -s - "$f" 2>/dev/null
  done
fi

# Orden del PATH: /usr/bin antes que llvm-mingw (su `clang` sin prefijo taparia al de Apple y no
# encontraria el SDK de macOS), y llvm-mingw antes que /opt/homebrew/bin (el mingw-w64 GCC de
# Homebrew no entiende flags de clang como -fms-hotpatch).
export PATH="$(brew --prefix bison)/bin:$(brew --prefix flex)/bin:/usr/bin:/bin:/usr/sbin:/sbin:$B/tools/$LM_NAME/bin:/opt/homebrew/bin"
# Evita que pkg-config entregue librerias arm64 de Homebrew a un build x86_64.
export PKG_CONFIG_LIBDIR=/nonexistent
export CC="/usr/bin/clang -arch x86_64" CXX="/usr/bin/clang++ -arch x86_64"
# CrossOver (CW HACK 25909 en win32u/vulkan.c) usa SONAME_LIBVULKAN sin condicion; con
# --without-vulkan no se define. Se define igual: si MoltenVK no esta, dlopen falla y Wine sigue sin Vulkan.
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
  # Sin gnutls, bcrypt queda como stub y Steam/juegos fallan en TLS: abortar.
  for lib in GNUTLS FREETYPE; do
    if ! grep -qE "SONAME_LIB$lib \"lib[a-z]+\.[0-9]+\.dylib\"" include/config.h; then
      echo "configure no detecto lib${(L)lib} correctamente (SONAME_LIB$lib)" >&2
      exit 1
    fi
  done
fi

if step make; then
  # CFLAGS por linea de comando: pisa el valor guardado en el Makefile por configure.
  make -j"$(sysctl -n hw.ncpu)" CFLAGS="$CFLAGS"
  # Verificacion: las librerias de importacion deben ser de llvm-dlltool. Con el dlltool de GNU
  # (p. ej. mingw-w64 de Homebrew antes en el PATH) lld convierte los DELAYIMPORTS en imports
  # normales, ucrtbase queda en un ciclo con user32 y wineboot se cae en wininet.
  readobj=$(command -v llvm-readobj)
  if ! $readobj --coff-imports dlls/ucrtbase/x86_64-windows/ucrtbase.dll | grep -q "DelayImport"; then
    echo "ucrtbase.dll sin imports diferidos: import libs generadas con un dlltool incorrecto" >&2
    exit 1
  fi
fi

if step install; then
  make install-lib
  # Dependencias x86_64 junto a Wine (se cargan via DYLD_FALLBACK_LIBRARY_PATH).
  cp -a $DEPS/lib/*.dylib $PREFIX/lib/
  # MoltenVK x86_64 del cask (Apache-2.0): winevulkan lo abre por nombre. Sin el, el Social Club
  # del Rockstar Games Launcher registra un error de Vulkan al iniciar.
  MVK="$GPTK_LIB/GStreamer.framework/Versions/1.0/lib/libMoltenVK.dylib"
  [[ -f $MVK ]] && cp "$MVK" $PREFIX/lib/
fi
