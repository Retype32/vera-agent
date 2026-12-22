#!/usr/bin/env bash
# Download RealHiTBench (real tables and questions, CC BY-NC 4.0) for `vera eval-tables`.
# Vera itself opens no connection, which is why this is a script and not a command of it.
# Keep the folder out of the repository: the licence does not allow it to be passed on here.
set -euo pipefail

folder="${1:?usage: scripts/fetch-realhitbench.sh FOLDER}"
# A fixed version of the dataset, so that a score can be repeated.
revision="68ca8e50950dc0704c53968ff9a4a0456b585e96"
base="https://huggingface.co/datasets/spzy/RealHiTBench"

mkdir -p "$folder/tables"
curl -fsSL "$base/resolve/$revision/QA_final.json" -o "$folder/QA_final.json"
curl -fsSL "https://huggingface.co/api/datasets/spzy/RealHiTBench/tree/$revision/tables?limit=1000" |
  grep -oE '"path":"tables/[A-Za-z0-9_-]+\.xlsx"' | cut -d'"' -f4 |
  while read -r path; do echo "$base/resolve/$revision/$path"; done |
  (cd "$folder/tables" && xargs -P 8 -n 20 curl -fsSL --remote-name-all)
echo "$(find "$folder/tables" -name '*.xlsx' | wc -l) tables in $folder"
