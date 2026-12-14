#!/usr/bin/env bash
# Regenera requirements.lock (versiones exactas con hashes) a partir de requirements.txt.
# Tras cambiar requirements.txt: ./scripts/lock.sh, pasa los tests y sube los dos ficheros.
# Necesita uv (https://docs.astral.sh/uv/); solo para quien mantiene MiEV3, no para instalarlo.
set -euo pipefail
cd "$(dirname "$0")/.."
uv pip compile requirements.txt --universal --python-version 3.12 --generate-hashes --no-header \
  -o "${LOCK_OUT:-requirements.lock}" "$@"
