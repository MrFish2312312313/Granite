#!/usr/bin/env bash
# Build the Linux engine for one GPU generation: scripts/build-engine.sh 89|120 [SOURCE_DIR]
#   GRANITE_TOOLS  folder with gcc/ (GCC 13) and venv/ (the CUDA 13.5 pip packages, cmake, ninja);
#                  see docs/building.md. Default: ~/granite-build
#   MODELS         architectures to build, separated by semicolons
#   JOBS           parallel compiles (default: half the cores)
set -euo pipefail
cc=${1:?"usage: build-engine.sh 89|120 [SOURCE_DIR]"}
case $cc in 120) tree=engine-rtx50 ;; *) tree=engine ;; esac
src=$(cd "${2:-$(dirname "$0")/../$tree}" && pwd)
tools=${GRANITE_TOOLS:-$HOME/granite-build}
site=$(echo "$tools"/venv/lib/python3*/site-packages)
cuda=$site/nvidia/cu13
# only Linux folders: under WSL the Windows PATH makes every program lookup cross into /mnt/c, which takes minutes
export PATH="$tools/venv/bin:$tools/gcc/bin:/usr/local/bin:/usr/bin:/bin"
cxx=$(ls "$tools"/gcc/bin/*-linux-gnu-g++ | head -1); cc_host=${cxx%g++}gcc

# the wheels ship sonames only, and thrust/cub one level down
for l in cudart cublas cublasLt nvrtc; do
  [ -e "$cuda/lib/lib$l.so" ] || { v=$(ls "$cuda/lib" | grep -E "^lib$l\.so\.[0-9]+$" | head -1); [ -z "$v" ] || ln -s "$v" "$cuda/lib/lib$l.so"; }
done
for h in thrust cub cuda; do
  [ -e "$cuda/include/$h" ] || [ ! -d "$cuda/include/cccl/$h" ] || ln -s "cccl/$h" "$cuda/include/$h"
done

build=${BUILD_DIR:-$tools/build-sm$cc}
cmake -S "$src" -B "$build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_CUDA_ARCHITECTURES="$cc" \
  -DBASALT_MODELS="${MODELS:-qwen4exp;qwen35;mistral5;museglimmer}" -DBASALT_PYTHON_ENV=OFF -DCMAKE_C_COMPILER="$cc_host" -DCMAKE_CXX_COMPILER="$cxx" \
  -DCMAKE_CUDA_COMPILER="$cuda/bin/nvcc" -DCMAKE_CUDA_HOST_COMPILER="$cxx" -DCUDAToolkit_ROOT="$cuda" \
  -DCMAKE_EXE_LINKER_FLAGS="-static-libstdc++ -static-libgcc -Wl,-rpath,\$ORIGIN" -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON
cmake --build "$build" --target basalt -j "${JOBS:-$(( ($(nproc) + 1) / 2 ))}"
out=${OUT_DIR:-$src/bin}
mkdir -p "$out"
cp "$src/bin/basalt" "$out/granite-engine-sm$cc" && rm "$src/bin/basalt"
ls -lh "$out/granite-engine-sm$cc"
