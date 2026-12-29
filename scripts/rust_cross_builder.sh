#!/usr/bin/env bash
# Build a dependency-only extension. Downloads are opt-in. Docker sees only
# the checked toolchains and wrappers, never a source checkout or a home.
set -euo pipefail
source "$(dirname "$0")/rust_scratch.sh"
umask 077
[[ $(id -u) != 0 ]] || exit 1
fetch=0
if [[ ${1:-} == --fetch ]]; then fetch=1; shift; fi
[[ $# == 1 ]] || { echo "usage: $0 [--fetch] ARCHIVE_CACHE" >&2; exit 2; }
base=codex-rc-rust-builder:1.101.0
[[ $(docker image inspect --format '{{.Id}}' "$base") == sha256:9972c2f76f80ba852e2500af519e2095a92c3c384acb5606a237b852cc31fff4 ]]
mkdir -p "$1"
cache=$(realpath -e "$1")
work=$(mktemp -d)
trap 'rm -r -- "$work"' EXIT
mkdir -p "$cache/deb"
cd "$work"
# The outer temporary directory remains private. Compiler files inside
# the image must be usable by an arbitrary non-root builder UID.
umask 022
mkdir -p context/zig context/target context/mingw
# Rust channel 2026-12-24, Zig 0.14.1 download index, Ubuntu jammy
# universe binary-amd64 Packages checked against its signed InRelease.
while read -r digest name url; do
  archive="$cache/$name"
  if [[ ! -e $archive && $fetch == 1 ]]; then
    curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 --max-time 240 "$url" -o "$work/download"
    echo "$digest  download" | sha256sum -c -
    mv -n "$work/download" "$archive"
  fi
  [[ -f $archive && ! -L $archive ]]
  echo "$digest  $archive" | sha256sum -c -
  case "$name" in
    deb/*.deb) dpkg-deb -x "$archive" context/mingw ;;
    zig.tar.xz) tar -xJf "$archive" -C context/zig --strip-components=1 ;;
    *.tar.xz)
      t=${name%.tar.xz}
      tar -xJf "$archive" --strip-components=2 -C context/target "rust-std-1.101.0-$t/rust-std-$t/lib" ;;
    *) exit 1 ;;
  esac
done <<'ARCHIVES'
7122678529507c84881fe191fa2be6d28014b9cbf73723853d161680bffe2b0d aarch64-apple-darwin.tar.xz https://static.rust-lang.org/dist/2026-12-24/rust-std-1.101.0-aarch64-apple-darwin.tar.xz
5ea6ae34ad54afa4a0c1a754777b1158672b4dba4e6f903f50c8e4d4616b306d x86_64-pc-windows-gnu.tar.xz https://static.rust-lang.org/dist/2026-12-24/rust-std-1.101.0-x86_64-pc-windows-gnu.tar.xz
24aeeec8af16c381934a6cd7d95c807a8cb2cf7df9fa40d359aa884195c4716c zig.tar.xz https://ziglang.org/download/0.14.1/zig-x86_64-linux-0.14.1.tar.xz
499e24490c602d9c7c38889eb9ea0c3bb2f07bc9f2102b56726848c4949ca176 deb/binutils-mingw-w64-x86-64.deb https://archive.ubuntu.com/ubuntu/pool/universe/b/binutils-mingw-w64/binutils-mingw-w64-x86-64_2.38-3ubuntu1+9build1_amd64.deb
4ce674630cd658924ecdc50d6a9379da9ea0a28d5017709b579cb766eb42bb58 deb/gcc-mingw-w64-base.deb https://archive.ubuntu.com/ubuntu/pool/universe/g/gcc-mingw-w64/gcc-mingw-w64-base_10.3.0-14ubuntu1+24.3_amd64.deb
801e7fcdd2d0ccab285ae8176705f5d03192dfc9c67559eeb6ed51f8e9bee19b deb/gcc-mingw-w64-x86-64-posix.deb https://archive.ubuntu.com/ubuntu/pool/universe/g/gcc-mingw-w64/gcc-mingw-w64-x86-64-posix_10.3.0-14ubuntu1+24.3_amd64.deb
86632d0e35a49f253f060b287e3d281efa80bac7e2a8e6899c66601e50d0c703 deb/gcc-mingw-w64-x86-64-posix-runtime.deb https://archive.ubuntu.com/ubuntu/pool/universe/g/gcc-mingw-w64/gcc-mingw-w64-x86-64-posix-runtime_10.3.0-14ubuntu1+24.3_amd64.deb
2d017884de1556e5183f849b758042b9cfcbf3f4f7b1d441fb696d222aa0514c deb/mingw-w64-common.deb https://archive.ubuntu.com/ubuntu/pool/universe/m/mingw-w64/mingw-w64-common_8.0.0-1_all.deb
755ead5b4c96b13ea1ffba83dc52ac47bd827ebe5c0be1e7a461bbc85377b322 deb/mingw-w64-x86-64-dev.deb https://archive.ubuntu.com/ubuntu/pool/universe/m/mingw-w64/mingw-w64-x86-64-dev_8.0.0-1_all.deb
ARCHIVES
ln -s x86_64-w64-mingw32-gcc-posix context/mingw/usr/bin/x86_64-w64-mingw32-gcc
cd context
cat > mac-cc <<'LINKER'
#!/bin/bash
set -eu
args=()
for arg in "$@"; do
    case "$arg" in
        --target=arm64-apple-*|--target=aarch64-apple-*) continue ;;
        -liconv) continue ;; # No iconv in Zig. Keep undefined symbols fatal.
        *) args+=("$arg") ;;
    esac
done
exec /opt/zig/zig cc -target aarch64-macos.13.0 "${args[@]}"
LINKER
cat > mac-ar <<'ARCHIVER'
#!/bin/sh
exec /opt/zig/zig ar "$@"
ARCHIVER
chmod 755 mac-cc mac-ar
cat > Dockerfile <<'DOCKER'
FROM codex-rc-rust-builder:1.101.0
COPY target/lib/ /opt/rust/lib/
COPY mingw/usr/ /usr/
COPY zig/ /opt/zig/
COPY mac-cc mac-ar /usr/local/bin/
RUN x86_64-w64-mingw32-gcc --version && /opt/zig/zig version && \
    rustc -V | grep -F 'rustc 1.101.0 '
ENV MACOSX_DEPLOYMENT_TARGET=13.0 \
    CC_aarch64_apple_darwin=mac-cc AR_aarch64_apple_darwin=mac-ar \
    CARGO_TARGET_AARCH64_APPLE_DARWIN_LINKER=mac-cc \
    CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER=x86_64-w64-mingw32-gcc \
    CFLAGS_x86_64_pc_windows_gnu="-D_WIN32_WINNT=0x0A00" \
    ZIG_GLOBAL_CACHE_DIR=/work/t/zig-global ZIG_LOCAL_CACHE_DIR=/work/t/zig-local
DOCKER
docker build --pull=false --network none -t codex-rc-rust-builder:1.101.0-cross .
docker image inspect --format '{{.Id}}' codex-rc-rust-builder:1.101.0-cross
