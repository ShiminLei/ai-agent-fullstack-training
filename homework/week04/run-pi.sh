#!/usr/bin/env bash
set -euo pipefail

homework_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
project_dir="$(cd -- "${1:-$homework_dir/login_demo}" && pwd -P)"
if [[ $# -gt 0 ]]; then
  shift
fi
extension="$homework_dir/node_modules/pi-okf-memory/src/pi/index.ts"
if [[ ! -f "$extension" ]]; then
  printf '请先在 %s 运行 npm ci --ignore-scripts\n' "$homework_dir" >&2
  exit 1
fi

cd -- "$project_dir"
export OKF_MEMORY_ROOT="$project_dir/.pi/okf-memory"
exec pi --no-extensions -e "$extension" "$@"
