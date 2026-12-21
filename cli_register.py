#!/usr/bin/env python3
"""
cli_register.py — Lightweight Headless / Terminal CLI entrypoint for Linux VM Muse & Windows.

Works even on minimal Linux servers without `python3-tk` installed.
Usage examples:
  python3 cli_register.py --count 5 --delay-min 10 --delay-max 20
  python3 cli_register.py --count 5 --headless --referral "CODE1,CODE2"
  xvfb-run -a python3 cli_register.py --count 5
"""

from __future__ import annotations

import argparse
import random
import re
import string
import sys
import time
from datetime import datetime
from pathlib import Path

from automation import (
    BASE_DIR,
    DEFAULT_GMAIL_PROFILE_DIR,
    AutomationConfig,
    open_profile_for_setup,
    run_automation,
)

# Import helpers from Muse.py when tkinter is available; fallback cleanly on headless Linux without python3-tk.
try:
    from Muse import (
        generate_random_account_profile,
        load_local_env,
        pick_referral_code,
    )
except Exception:
    _FIRST_NAMES_ID = [
        "Adi", "Agus", "Andi", "Arif", "Bagas", "Bayu", "Bima", "Budi", "Cahyo", "Dani",
        "Dedi", "Dimas", "Dwi", "Eko", "Fajar", "Farhan", "Feri", "Gilang", "Hadi", "Hendra",
        "Ilham", "Indra", "Irfan", "Joko", "Kurniawan", "Lukman", "Maulana", "Nugroho", "Putra", "Rafi",
        "Rahmat", "Raka", "Rendy", "Reza", "Rian", "Rizky", "Satria", "Sigit", "Teguh", "Wahyu",
        "Ayu", "Citra", "Dewi", "Dian", "Eka", "Fitri", "Indah", "Intan", "Kartika", "Lestari",
        "Maya", "Melati", "Nadia", "Nisa", "Putri", "Rahma", "Ratna", "Rina", "Sari", "Wulan",
    ]
    _LAST_NAMES_ID = [
        "Pratama", "Saputra", "Wijaya", "Kusuma", "Santoso", "Hidayat", "Nugraha", "Permana", "Ramadhan", "Setiawan",
        "Siregar", "Nasution", "Harahap", "Lubis", "Hakim", "Fauzi", "Mahendra", "Purnomo", "Gunawan", "Susanto",
        "Wibowo", "Utama", "Kurnia", "Pangestu", "Suryadi", "Firmansyah", "Hartono", "Suharto", "Widodo", "Yulianto",
        "Anggraini", "Puspita", "Maharani", "Sari", "Safitri", "Handayani", "Wulandari", "Rahmawati", "Ningsih", "Astuti",
    ]

    def load_local_env(env_path: Path | None = None) -> dict[str, str]:
        target = env_path or (BASE_DIR / ".env")
        values: dict[str, str] = {}
        if not target.exists():
            return values
        for raw_line in target.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            values[key.strip()] = val.strip().strip('"').strip("'")
        return values

    def pick_referral_code(raw_codes: str) -> str:
        codes = [c.strip().upper() for c in re.split(r"[,;\s]+", (raw_codes or "").strip()) if c.strip()]
        if not codes:
            return ""
        return codes[0] if len(codes) == 1 else random.choice(codes)

    def generate_random_account_profile() -> dict[str, str]:
        first = random.choice(_FIRST_NAMES_ID).capitalize()
        last = random.choice(_LAST_NAMES_ID).capitalize()
        full_name = f"{first} {last}"
        current_year = datetime.now().year
        dob = f"{random.randint(current_year - 45, current_year - 21):04d}-{random.randint(1, 12):02d}-{random.randint(1, 28):02d}"
        prefix = "".join(random.choices(string.ascii_lowercase, k=3))
        digits = "".join(random.choices(string.digits, k=3))
        password = f"{prefix.capitalize()}{digits}Muse@26!"
        email = f"{first.lower()}.{last.lower()}{random.randint(10, 999)}@supplieronlineshop.web.id"
        return {
            "name": full_name,
            "dob": dob,
            "password": password,
            "contact_email": email,
        }


def _log(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Muse AI Auto-Register CLI (Windows & Linux / VM Muse)"
    )
    parser.add_argument(
        "--count",
        type=int,
        default=1,
        help="Jumlah akun yang akan didaftarkan (0 = unlimited loop, default: 1).",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Jalankan Chromium dalam mode headless (cocok untuk VM Linux tanpa X11).",
    )
    parser.add_argument(
        "--delay-min",
        type=int,
        default=10,
        help="Jeda minimal antar akun dalam detik (default: 10).",
    )
    parser.add_argument(
        "--delay-max",
        type=int,
        default=20,
        help="Jeda maksimal antar akun dalam detik (default: 20).",
    )
    parser.add_argument(
        "--referral",
        type=str,
        default="",
        help="Kode referral (pisahkan dengan koma untuk rotasi acak; default dari .env MUSE_REFERRAL_CODE).",
    )
    parser.add_argument(
        "--muse-url",
        type=str,
        default="https://muse.ai",
        help="URL Muse AI (default: https://muse.ai).",
    )
    parser.add_argument(
        "--env",
        type=str,
        default="",
        help="Path opsional ke file .env (default: .env di direktori aplikasi).",
    )
    parser.add_argument(
        "--setup-gmail",
        action="store_true",
        help="Buka profil Chrome Gmail persisten untuk login Gmail 1x lalu keluar.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.setup_gmail:
        open_profile_for_setup(profile_dir=DEFAULT_GMAIL_PROFILE_DIR, log=_log)
        return 0

    env_path = Path(args.env) if args.env else (BASE_DIR / ".env")
    env = load_local_env(env_path)

    gmail_email = env.get("GMAIL_EMAIL", "").strip()
    gmail_password = env.get("GMAIL_PASSWORD", "").strip()
    totp_secret = env.get("GMAIL_TOTP_SECRET", "").strip()
    referral_pool = (args.referral or env.get("MUSE_REFERRAL_CODE", "")).strip()

    if not gmail_email or gmail_email == "your_gmail@gmail.com":
        _log("ERROR: GMAIL_EMAIL belum dikonfigurasi di .env. Edit .env terlebih dahulu.")
        return 1

    delay_min = max(1, args.delay_min)
    delay_max = max(delay_min, args.delay_max)
    target_count = max(0, args.count)

    _log(
        f"Memulai Muse CLI Register | target={'unlimited' if target_count == 0 else target_count} "
        f"| headless={args.headless} | delay={delay_min}-{delay_max}s"
    )

    attempt = 0
    success_count = 0
    try:
        while target_count == 0 or attempt < target_count:
            attempt += 1
            profile = generate_random_account_profile()
            ref_code = pick_referral_code(referral_pool)

            _log(
                f"=== Akun #{attempt} | Nama: {profile['name']} | DOB: {profile['dob']} "
                f"| Contact: {profile['contact_email']} | Ref: {ref_code or '-'} ==="
            )

            cfg = AutomationConfig(
                gmail_email=gmail_email,
                gmail_password=gmail_password,
                totp_secret=totp_secret,
                muse_name=profile["name"],
                muse_dob=profile["dob"],
                muse_password=profile["password"],
                referral_code=ref_code,
                contact_email=profile["contact_email"],
                muse_url=args.muse_url,
                gmail_profile_dir=DEFAULT_GMAIL_PROFILE_DIR,
                keep_browser_open=False,
                auto_close_on_success=True,
                headless=args.headless,
            )

            result = run_automation(cfg, log=_log)
            _log(f"Hasil Akun #{attempt}: {result}")
            if result == "SUCCESS":
                success_count += 1

            if target_count == 0 or attempt < target_count:
                wait_sec = random.randint(delay_min, delay_max)
                _log(f"Menunggu {wait_sec} detik sebelum akun berikutnya...")
                time.sleep(wait_sec)
    except KeyboardInterrupt:
        _log("Dihentikan oleh pengguna (Ctrl+C).")

    _log(f"Selesai! Total dijalankan: {attempt}, Sukses: {success_count}.")
    return 0 if success_count > 0 or attempt == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
