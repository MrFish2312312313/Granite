#!/usr/bin/env bash
# Make dist/granite-VERSION-linux-x64.run: scripts/package.sh BIN_DIR OUT_DIR
#   BIN_DIR holds granite-engine-sm89 and granite-engine-sm120 (scripts/build-engine.sh)
#   CUBLAS_DIR holds libcublas.so.13 and libcublasLt.so.13 (default: the build tools' pip package)
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
bin=${1:?BIN_DIR} out=${2:?OUT_DIR}
cublas=${CUBLAS_DIR:-$(echo "${GRANITE_TOOLS:-$HOME/granite-build}"/venv/lib/python3*/site-packages/nvidia/cu13/lib)}
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$root/granite/__init__.py" | tr -d '\r')
stage=$(mktemp -d) && trap 'rm -rf -- "$stage"' EXIT
app=$stage/granite
mkdir -p "$app/engine/bin" "$out"
cp -r "$root"/{granite,ui,LICENSE,NOTICE} "$app/"
cp "$root/assets/granite.png" "$app/"
for e in engine engine-rtx50; do
  mkdir -p "$app/$e/tools"
  cp -r "$root/$e"/{serve,data,requirements.txt,LICENSE,THIRD_PARTY_LICENSES} "$app/$e/"
  cp "$root/$e"/tools/*.py "$app/$e/tools/"
  rm -rf "$app/$e/serve/tests" "$app/$e/data/bench"
done
# both engine programs sit in engine/bin, beside the one copy of cuBLAS they share
cp "$bin"/granite-engine-sm{89,120} "$app/engine/bin/"
cp -L "$cublas"/libcublas.so.13 "$cublas"/libcublasLt.so.13 "$app/engine/bin/"
strip "$app"/engine/bin/granite-engine-*
cp "$root/installer/linux/install.sh" "$app/"
find "$app" -name __pycache__ -prune -exec rm -rf {} +
# a checkout made on Windows may hold CRLF, which breaks shell and Python shebang files
find "$app" -type f \( -name '*.sh' -o -name '*.py' -o -name '*.txt' -o -name LICENSE -o -name NOTICE \) -exec sed -i 's/\r$//' {} +
echo "$version" > "$app/VERSION"
objdump -T "$app"/engine/bin/granite-engine-* | grep -o 'GLIBC_[0-9.]*' | sort -Vu | tail -1 | cut -d_ -f2 > "$app/GLIBC"
file=$out/granite-$version-linux-x64.run
{ sed 's/\r$//' "$root/installer/linux/stub.sh"; tar -C "$stage" -cz granite; } > "$file"
chmod +x "$file"
ls -lh "$file"; echo "needs glibc $(cat "$app/GLIBC")"
