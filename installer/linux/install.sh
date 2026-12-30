#!/usr/bin/env bash
# Granite installer for Linux. Downloads Granite and installs it for the current user, without root.
#   bash granite-linux.sh                ask, then install
#   bash granite-linux.sh --uninstall    remove Granite; models and settings stay
#   options: --prefix DIR   --models DIR   --yes   --parts DIR (use parts already downloaded)
set -euo pipefail
# scripts/package.sh fills these in: PARTS has one "name sha256 bytes" line per download
VERSION="@VERSION@" GLIBC="@GLIBC@" BASE_URL="@BASE_URL@"
PARTS="@PARTS@"
data=${XDG_DATA_HOME:-$HOME/.local/share}
prefix=$data/granite-app models=$data/granite/models yes=0 remove=0 local=
bold() { printf '\033[1m%s\033[0m\n' "$*"; }
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
while [ $# -gt 0 ]; do
  case $1 in
    --prefix) prefix=${2:?--prefix needs a folder}; shift ;;
    --models) models=${2:?--models needs a folder}; shift ;;
    --parts) local=$(cd "${2:?--parts needs a folder}" && pwd); shift ;;
    --yes|-y) yes=1 ;;
    --uninstall) remove=1 ;;
    -h|--help) sed -n '2,5p' "$0"; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
  shift
done
case $prefix in /*) ;; *) prefix=$PWD/$prefix ;; esac
case $models in /*) ;; *) models=$PWD/$models ;; esac
bin=$HOME/.local/bin apps=$data/applications
ask() { [ $yes = 1 ] && return 0; [ -t 0 ] || die "no terminal to ask on; pass --yes"; read -r -p "$1 [Y/n] " a; [[ -z $a || $a == [Yy]* ]]; }

if [ $remove = 1 ]; then
  [ -f "$prefix/.granite-install" ] || die "Granite is not installed in $prefix"
  ask "Remove Granite from $prefix? Your models and settings stay." || exit 0
  rm -rf -- "$prefix"
  rm -f -- "$bin/granite" "$apps/granite.desktop"
  echo "Removed. Models and settings are still in $data/granite."
  exit 0
fi

bold "Granite $VERSION"
[ "$(uname -m)" = x86_64 ] || die "this package is for x86-64 PCs"
grep -qw avx2 /proc/cpuinfo || die "the processor has no AVX2"

# the engine needs glibc at least as new as the one it was linked against
need=$GLIBC have=$(getconf GNU_LIBC_VERSION | awk '{print $2}')
[ "$(printf '%s\n%s\n' "$need" "$have" | sort -V | head -1)" = "$need" ] || die "glibc $have is too old; this package needs $need or newer"

smi=$(command -v nvidia-smi || echo /usr/lib/wsl/lib/nvidia-smi)
card=$("$smi" --query-gpu=compute_cap,name --format=csv,noheader 2>/dev/null | head -1 || true)
case $card in
  8.9*|12.0*) echo "Graphics card: ${card#*, }" ;;
  "") echo "Warning: no NVIDIA driver found. Granite needs an RTX 40 or RTX 50 card with driver 580 or newer." ;;
  *) echo "Warning: ${card#*, } is not supported. Granite needs an RTX 40 or RTX 50 card." ;;
esac

python=
for p in python3.14 python3.13 python3.12 python3; do
  if command -v $p >/dev/null && $p -c 'import sys, venv, ensurepip; sys.exit(not (3, 12) <= sys.version_info < (3, 15))' 2>/dev/null; then python=$(command -v $p); break; fi
done
[ -n "$python" ] || die "Python 3.12, 3.13 or 3.14 with venv is needed. On Ubuntu 24.04 or Debian 13: sudo apt install python3-venv"

case $card in 8.9*) engines=rtx40 ;; 12.0*) engines=rtx50 ;; *) engines="rtx40 rtx50" ;; esac
total=0
for part in app cublas $engines; do
  read -r _ _ size < <(grep "^$part " <<<"$PARTS")
  total=$((total + size))
done
[ -n "$local" ] || command -v curl >/dev/null || command -v wget >/dev/null || die "curl or wget is needed"

echo "Install to:    $prefix"
echo "Models folder: $models"
[ -n "$local" ] || echo "Downloads:     $((total / 1000000)) MB from ${BASE_URL%/releases/*}"
echo "               and about 40 MB of Python packages from pypi.org"
ask "Continue?" || exit 0
if [ -e "$prefix" ] && [ ! -f "$prefix/.granite-install" ] && [ -n "$(ls -A "$prefix")" ]; then
  die "$prefix exists and is not a Granite install"
fi

# everything is downloaded and checked before an existing install is touched
mkdir -p "$(dirname "$prefix")"
here=$(mktemp -d "$(dirname "$prefix")/.granite-download.XXXXXX")
trap 'rm -rf -- "$here"' EXIT
for part in app cublas $engines; do
  read -r _ sum size < <(grep "^$part " <<<"$PARTS")
  name=granite-$VERSION-linux-$part.tar.gz file=$here/$part.tar.gz
  if [ -n "$local" ]; then
    file=$local/$name
    [ -f "$file" ] || die "$file is missing"
  else
    echo "Downloading $part ($((size / 1000000)) MB)"
    if command -v curl >/dev/null; then curl -fL --retry 3 --progress-bar -o "$file" "$BASE_URL/$name"
    else wget -q --show-progress -O "$file" "$BASE_URL/$name"; fi || die "the download failed: $BASE_URL/$name"
  fi
  echo "$sum  $file" | sha256sum --check --status || die "$name is damaged or was changed; nothing was installed"
  tar -xzf "$file" -C "$here"
  [ -n "$local" ] || rm -f -- "$file"
done

mkdir -p "$prefix" "$bin" "$apps" "$models"
touch "$prefix/.granite-install"
rm -rf -- "$prefix/granite" "$prefix/ui" "$prefix/engine" "$prefix/engine-rtx50"
cp -r "$here"/granite/{granite,ui,engine,engine-rtx50,LICENSE,NOTICE,VERSION,granite.png} "$prefix/"
chmod +x "$prefix"/engine/bin/granite-engine-*
"$python" -m venv "$prefix/venv"
"$prefix/venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$prefix/engine/requirements.txt"

settings=$data/granite/settings.json
if [ ! -f "$settings" ]; then
  mkdir -p "$(dirname "$settings")"
  "$prefix/venv/bin/python" -c 'import json, sys; print(json.dumps({"models_dir": sys.argv[1]}))' "$models" > "$settings"
fi
cat > "$bin/granite" <<LAUNCH
#!/bin/sh
cd "$prefix" && exec ./venv/bin/python -m granite "\$@"
LAUNCH
chmod +x "$bin/granite"
cat > "$apps/granite.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Granite
Comment=Run large language models on this PC
Exec="$bin/granite"
Icon=$prefix/granite.png
Terminal=false
Categories=Utility;
DESKTOP
"$bin/granite" doctor || true
bold "Installed. Start it from your app menu, or run: granite"
case ":$PATH:" in *":$bin:"*) ;; *) echo "Note: $bin is not on your PATH. Until it is, run: $bin/granite" ;; esac
