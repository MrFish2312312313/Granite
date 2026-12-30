#!/usr/bin/env bash
# Make the Linux release: scripts/package.sh BIN_DIR OUT_DIR
#   OUT_DIR/granite-linux.sh       the small installer to give people
#   OUT_DIR/parts/*.tar.gz         upload these to the release tagged vVERSION (the installer knows their checksums)
#   BIN_DIR holds granite-engine-sm89 and granite-engine-sm120 (scripts/build-engine.sh)
#   CUBLAS_DIR holds libcublas.so.13 and libcublasLt.so.13 (default: the build tools' pip package)
#   BASE_URL   where the parts will be, to test against another server
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
bin=${1:?BIN_DIR} out=${2:?OUT_DIR}
cublas=${CUBLAS_DIR:-$(echo "${GRANITE_TOOLS:-$HOME/granite-build}"/venv/lib/python3*/site-packages/nvidia/cu13/lib)}
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$root/granite/__init__.py" | tr -d '\r')
base=${BASE_URL:-https://github.com/MrFish2312312313/Granite/releases/download/v$version}
stage=$(mktemp -d) && trap 'rm -rf -- "$stage"' EXIT
app=$stage/app/granite
mkdir -p "$app" "$stage"/{cublas,rtx40,rtx50}/granite/engine/bin "$out/parts"
cp -r "$root"/{granite,ui,LICENSE,NOTICE} "$app/"
cp "$root/assets/granite.png" "$app/"
for e in engine engine-rtx50; do
  mkdir -p "$app/$e/tools"
  cp -r "$root/$e"/{serve,data,requirements.txt,LICENSE,THIRD_PARTY_LICENSES} "$app/$e/"
  cp "$root/$e"/tools/*.py "$app/$e/tools/"
  rm -rf "$app/$e/serve/tests" "$app/$e/data/bench"
done
find "$app" -name __pycache__ -prune -exec rm -rf {} +
# a checkout made on Windows may hold CRLF, which breaks shell and Python shebang files
find "$app" -type f \( -name '*.sh' -o -name '*.py' -o -name '*.txt' -o -name LICENSE -o -name NOTICE \) -exec sed -i 's/\r$//' {} +
echo "$version" > "$app/VERSION"
# both engine programs go to engine/bin, beside the one copy of cuBLAS they share
cp "$bin/granite-engine-sm89" "$stage/rtx40/granite/engine/bin/"
cp "$bin/granite-engine-sm120" "$stage/rtx50/granite/engine/bin/"
strip "$stage"/rtx?0/granite/engine/bin/*
# the compiler writes source paths into the engines for error messages: blank the account name, keeping the length
me=$(basename "$HOME")
LC_ALL=C sed -i "s#/home/$me/#/home/${me//?/x}/#g" "$stage"/rtx?0/granite/engine/bin/*
cp -L "$cublas"/libcublas.so.13 "$cublas"/libcublasLt.so.13 "$stage/cublas/granite/engine/bin/"
glibc=$(objdump -T "$stage"/rtx?0/granite/engine/bin/* | grep -o 'GLIBC_[0-9.]*' | sort -Vu | tail -1 | cut -d_ -f2)

pids=()
for part in app cublas rtx40 rtx50; do
  tar --owner=0 --group=0 --numeric-owner -C "$stage/$part" -czf "$out/parts/granite-$version-linux-$part.tar.gz" granite & pids+=($!)
done
for p in "${pids[@]}"; do wait "$p"; done
parts=
for part in app cublas rtx40 rtx50; do
  file=$out/parts/granite-$version-linux-$part.tar.gz
  parts+="$part $(sha256sum "$file" | cut -d' ' -f1) $(stat -c %s "$file")"$'\n'
done
text=$(tr -d '\r' < "$root/installer/linux/install.sh")
text=${text/@VERSION@/$version} text=${text/@GLIBC@/$glibc} text=${text/@BASE_URL@/$base} text=${text/@PARTS@/${parts%$'\n'}}
printf '%s\n' "$text" > "$out/granite-linux.sh"
chmod +x "$out/granite-linux.sh"
bash -n "$out/granite-linux.sh"
ls -lh "$out/granite-linux.sh" "$out"/parts/*linux*; echo "needs glibc $glibc"
