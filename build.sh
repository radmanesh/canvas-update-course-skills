#!/usr/bin/env bash
set -euo pipefail
rm -rf dist && mkdir dist

for flavor in Claude ChatGPT; do
  suffix=$(echo "$flavor" | tr '[:upper:]' '[:lower:]')
  for dir in "$flavor"/*/; do
    name=$(basename "$dir")
    (cd "$flavor" && zip -r -X "../dist/${name}-${suffix}.skill" "$name" \
      -x "*.DS_Store" "*__MACOSX*" "*__pycache__*" "*.pyc")
  done
done

ls -l dist