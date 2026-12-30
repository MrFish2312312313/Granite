#!/usr/bin/env bash
# Granite installer for Linux. Installs for the current user, without root.
#   ./granite-VERSION-linux-x64.run                     ask, then install
#   ./granite-VERSION-linux-x64.run -- --yes            install without asking
#   options: --prefix DIR   --models DIR   --yes   --uninstall
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
data=${XDG_DATA_HOME:-$HOME/.local/share}
prefix=$data/granite-app models=$data/granite/models yes=0 remove=0
bold() { printf '\033[1m%s\033[0m\n' "$*"; }
die() { printf 'Error: %s\n' "$*" >&2; exit 1; }
while [ $# -gt 0 ]; do
  case $1 in
    --prefix) prefix=${2:?--prefix needs a folder}; shift ;;
    --models) models=${2:?--models needs a folder}; shift ;;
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

bold "Granite $(cat "$here/VERSION")"
[ "$(uname -m)" = x86_64 ] || die "this package is for x86-64 PCs"
grep -qw avx2 /proc/cpuinfo || die "the processor has no AVX2"

# the engine needs glibc at least as new as the one it was linked against
need=$(cat "$here/GLIBC") have=$(getconf GNU_LIBC_VERSION | awk '{print $2}')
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

echo "Install to:    $prefix"
echo "Models folder: $models"
echo "Python packages (about 40 MB) are downloaded from pypi.org."
ask "Continue?" || exit 0
if [ -e "$prefix" ] && [ ! -f "$prefix/.granite-install" ] && [ -n "$(ls -A "$prefix")" ]; then
  die "$prefix exists and is not a Granite install"
fi

mkdir -p "$prefix" "$bin" "$apps" "$models"
touch "$prefix/.granite-install"
rm -rf -- "$prefix/granite" "$prefix/ui" "$prefix/engine" "$prefix/engine-rtx50"
cp -r "$here"/{granite,ui,engine,engine-rtx50,LICENSE,NOTICE,VERSION,granite.png} "$prefix/"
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
