#!/bin/bash
set -euo pipefail

root_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$root_dir"

submit_limited() {
  local job="$1"
  while [ "$(squeue -h -u "$USER" | wc -l)" -ge 2 ]; do
    echo "Aguardando espaço na fila para $job..."
    sleep 10
  done
  sbatch "$job"
  sleep 2
}

mode="${1:-all}"
if [ "$mode" != "all" ] && [ "$mode" != "--parallel-only" ]; then
  echo "Uso: bash submeter.sh [--parallel-only]" >&2
  exit 2
fi

if [ "$mode" = "all" ]; then
  cd "$root_dir/sequencial"
  submit_limited sequencial.job
fi

cd "$root_dir/paralelo"
for job in paralelo-*.job; do
  submit_limited "$job"
done
