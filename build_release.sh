#!/usr/bin/env bash
set -euo pipefail

project_dir=$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
manifest="$project_dir/custom_components/bayrol_poolmanager/manifest.json"
version=$(awk -F '"' '/"version"/ { print $4; exit }' "$manifest")

if [[ -z "$version" ]]; then
  echo "Could not determine integration version" >&2
  exit 1
fi

archive=${1:-"$project_dir/dist/bayrol_poolmanager-$version.tar.gz"}
mkdir -p "$(dirname -- "$archive")"

tar \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  -czf "$archive" \
  -C "$project_dir/custom_components" \
  bayrol_poolmanager

if tar -tzf "$archive" | grep -Eq '(^|/)(__pycache__|[^/]+[.]pyc)(/|$)'; then
  echo "Release archive unexpectedly contains Python cache files" >&2
  exit 1
fi

sha256sum "$archive"
