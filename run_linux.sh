#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [[ ! -d ".venv" ]]; then
    echo "ERROR: .venv belum ditemukan. Jalankan ./install_linux.sh terlebih dahulu." >&2
    exit 1
fi

# shellcheck disable=SC1091
source .venv/bin/activate

if [[ "${1:-}" == "--cli" ]]; then
    shift
    if [[ -z "${DISPLAY:-}" ]] && command -v xvfb-run >/dev/null 2>&1; then
        exec xvfb-run -a python cli_register.py "$@"
    else
        exec python cli_register.py "$@"
    fi
fi

exec python Muse.py "$@"
