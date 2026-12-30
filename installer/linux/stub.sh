#!/usr/bin/env bash
# Self-extracting Granite installer. Everything after the marker line is a .tar.gz.
set -euo pipefail
[ "${1:-}" != -- ] || shift
line=$(awk '/^__GRANITE_PAYLOAD__$/ { print NR + 1; exit }' "$0")
tmp=$(mktemp -d "${TMPDIR:-/tmp}/granite.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
echo "Unpacking..."
tail -n "+$line" "$0" | tar -xz -C "$tmp"
bash "$tmp/granite/install.sh" "$@"
exit 0
__GRANITE_PAYLOAD__
