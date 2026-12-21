#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "[1/4] Membuat virtual environment (.venv)..."
python3 -m venv .venv

echo "[2/4] Menginstall dependencies Python (requirements.txt)..."
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt

echo "[3/4] Menginstall Playwright Chromium..."
.venv/bin/python -m playwright install chromium

echo "[4/4] Memastikan file .env tersedia..."
if [[ ! -f ".env" && -f ".env.example" ]]; then
    cp .env.example .env
    echo "File .env dibuat dari .env.example — silakan isi GMAIL_EMAIL & konfigurasi Anda."
fi

chmod +x run_linux.sh 2>/dev/null || true

echo ""
echo "Instalasi selesai!"
echo "Tips Linux VM / Server:"
echo "  - Jika Chromium gagal start karena library OS belum lengkap, jalankan:"
echo "      sudo .venv/bin/python -m playwright install-deps chromium"
echo "  - Untuk mode CLI di server tanpa GUI:"
echo "      ./run_linux.sh --cli --count 5"
echo "  - Untuk mode Desktop GUI (membutuhkan python3-tk):"
echo "      ./run_linux.sh"
