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
import sys
import time
from datetime import datetime
from pathlib import Path

from automation import (
    BASE_DIR,
    DEFAULT_DOMAIN_OTP_PROFILE_DIR,
    DEFAULT_GMAIL_PROFILE_DIR,
    GMAIL_POOL_STATUS_ACTIVE,
    GMAIL_POOL_STATUS_BLOCKED,
    AutomationConfig,
    generate_random_account_profile,
    load_local_env,
    mark_gmail_pool_status,
    open_domain_otp_profile_for_setup,
    open_profile_for_setup,
    pick_random_active_gmail,
    pick_referral_code,
    resolve_gmail_pool_profile_path,
    run_automation,
)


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
    parser.add_argument(
        "--setup-domain-otp",
        action="store_true",
        help="Buka profil Chrome OTP Email Domain terpisah (profiles/domain-otp/) untuk login 1x lalu keluar.",
    )
    parser.add_argument(
        "--use-gmail-pool",
        action="store_true",
        help="Gunakan Pool Gmail dengan rotasi random (1 Gmail = 1 profil Chromium terpisah).",
    )
    parser.add_argument(
        "--domain-otp-url",
        type=str,
        default="",
        help="URL webmail untuk OTP email domain (override DOMAIN_OTP_URL di .env).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    env_path = Path(args.env) if args.env else (BASE_DIR / ".env")
    env = load_local_env(env_path)
    domain_otp_url = (args.domain_otp_url or env.get("DOMAIN_OTP_URL", "")).strip()

    if args.setup_gmail:
        open_profile_for_setup(profile_dir=DEFAULT_GMAIL_PROFILE_DIR, log=_log)
        return 0

    if args.setup_domain_otp:
        open_domain_otp_profile_for_setup(
            profile_dir=DEFAULT_DOMAIN_OTP_PROFILE_DIR,
            url=domain_otp_url,
            log=_log,
        )
        return 0

    gmail_email = env.get("GMAIL_EMAIL", "").strip()
    gmail_password = env.get("GMAIL_PASSWORD", "").strip()
    totp_secret = env.get("GMAIL_TOTP_SECRET", "").strip()
    referral_pool = (args.referral or env.get("MUSE_REFERRAL_CODE", "")).strip()

    if args.use_gmail_pool:
        if not pick_random_active_gmail():
            _log("ERROR: Pool Gmail kosong atau semua akun ditandai gagal/diblokir.")
            return 1
    elif not gmail_email or gmail_email == "your_gmail@gmail.com":
        _log("ERROR: GMAIL_EMAIL belum dikonfigurasi di .env. Edit .env terlebih dahulu.")
        return 1

    delay_min = max(1, args.delay_min)
    delay_max = max(delay_min, args.delay_max)
    target_count = max(0, args.count)

    _log(
        f"Memulai Muse CLI Register | target={'unlimited' if target_count == 0 else target_count} "
        f"| headless={args.headless} | pool={args.use_gmail_pool} | delay={delay_min}-{delay_max}s"
    )

    attempt = 0
    success_count = 0
    last_pool_email = ""
    try:
        while target_count == 0 or attempt < target_count:
            attempt += 1
            active_gmail_email = gmail_email
            active_gmail_password = gmail_password
            active_totp_secret = totp_secret
            active_gmail_profile_dir = DEFAULT_GMAIL_PROFILE_DIR
            selected_pool_entry = None

            if args.use_gmail_pool:
                exclude_set = {last_pool_email} if last_pool_email else None
                selected_pool_entry = pick_random_active_gmail(exclude_emails=exclude_set)
                if selected_pool_entry is None:
                    selected_pool_entry = pick_random_active_gmail()
                if selected_pool_entry is None:
                    _log("PERINGATAN: Semua akun di Pool Gmail sudah habis / diblokir. Proses dihentikan.")
                    break
                active_gmail_email = str(selected_pool_entry["email"])
                active_gmail_password = str(selected_pool_entry.get("password") or gmail_password)
                active_totp_secret = str(selected_pool_entry.get("totp_secret") or totp_secret)
                active_gmail_profile_dir = resolve_gmail_pool_profile_path(selected_pool_entry)
                last_pool_email = active_gmail_email
                _log(f"[Pool Gmail] Terpilih secara acak: {active_gmail_email} (profil: {active_gmail_profile_dir})")

            profile = generate_random_account_profile(env_path=env_path)
            ref_code = pick_referral_code(referral_pool)

            _log(
                f"=== Akun #{attempt} | Nama: {profile['name']} | DOB: {profile['dob']} "
                f"| Contact: {profile['contact_email']} | Ref: {ref_code or '-'} ==="
            )

            cfg = AutomationConfig(
                gmail_email=active_gmail_email,
                gmail_password=active_gmail_password,
                totp_secret=active_totp_secret,
                muse_name=profile["name"],
                muse_dob=profile["dob"],
                muse_password=profile["password"],
                referral_code=ref_code,
                contact_email=profile["contact_email"],
                muse_url=args.muse_url,
                gmail_profile_dir=active_gmail_profile_dir,
                domain_otp_profile_dir=DEFAULT_DOMAIN_OTP_PROFILE_DIR,
                domain_otp_url=domain_otp_url,
                keep_browser_open=False,
                auto_close_on_success=True,
                headless=args.headless,
            )

            result = run_automation(cfg, log=_log)
            _log(f"Hasil Akun #{attempt}: {result}")
            if selected_pool_entry is not None:
                if result == "SUCCESS":
                    mark_gmail_pool_status(
                        active_gmail_email,
                        GMAIL_POOL_STATUS_ACTIVE,
                        increment_success=True,
                    )
                else:
                    mark_gmail_pool_status(
                        active_gmail_email,
                        GMAIL_POOL_STATUS_BLOCKED,
                        reason=result,
                        increment_fail=True,
                    )
                    _log(f"[Pool Gmail] {active_gmail_email} DITANDAI GAGAL/DIBLOKIR ({result}). Proses dihentikan.")
                    break

            if result == "SUCCESS":
                success_count += 1
            else:
                _log("PERINGATAN: Pembuatan akun gagal — proses dihentikan agar aman.")
                break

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
