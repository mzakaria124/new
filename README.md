# Muse AI Auto-Register (Cross-Platform: Windows & Linux / VM Muse)

Aplikasi Python (Playwright + Tkinter GUI & Headless CLI) untuk otomatisasi pendaftaran akun Muse AI secara ringan menggunakan `storage_state` JSON (`data/sessions/`) dan profil Gmail OTP terpisah (`profiles/gmail-main/`).

---

## Fitur Utama

- **Cross-Platform (Windows 10/11 & Linux / VM Muse)**: Mendukung mode Desktop GUI (`Muse.py`) maupun Headless / Terminal CLI (`cli_register.py`).
- **Ringan 100+ Akun**: Setiap akun Muse disimpan sebagai file JSON `storage_state` (~20–80 KB) di `data/sessions/` dan cookies standar di `data/cookies/`.
- **Gmail OTP Terpisah**: 1 profil Chromium persisten (`profiles/gmail-main/`) khusus membaca OTP Gmail agar tidak bentrok dengan sesi Muse AI.
- **Auto-Loop & Random Profile**: Generator nama Indonesia, DOB, password, dan rotasi kode referral otomatis.

---

## Quickstart: Linux / VM Muse

```bash
git clone https://github.com/mzakaria124/new.git muse-auto-register
cd muse-auto-register
chmod +x install_linux.sh run_linux.sh
./install_linux.sh
```

> **Catatan Linux Server / VM tanpa GUI**: Jika Playwright meminta library sistem Chromium, jalankan:
> ```bash
> sudo .venv/bin/python -m playwright install-deps chromium
> sudo apt-get install -y xvfb python3-tk   # opsional: xvfb untuk CLI virtual display, python3-tk untuk GUI
> ```

### Konfigurasi `.env`

Edit file `.env` (otomatis disalin dari `.env.example` saat instalasi):

```dotenv
GMAIL_EMAIL=your_gmail@gmail.com
GMAIL_PASSWORD=your_app_password
GMAIL_TOTP_SECRET=YOUR_TOTP_SECRET_OPTIONAL
MUSE_REFERRAL_CODE=YOUR_REFERRAL_CODE
```

### Menjalankan di Linux / VM Muse

1. **Setup Login Gmail 1x** (jika memakai desktop/VNC/X11):
   ```bash
   .venv/bin/python cli_register.py --setup-gmail
   ```
2. **Mode Desktop GUI (Tkinter)**:
   ```bash
   ./run_linux.sh
   ```
3. **Mode CLI / Terminal VM Muse (Headless atau via `xvfb-run`)**:
   ```bash
   # Via run_linux.sh (otomatis memakai xvfb-run jika tersedia)
   ./run_linux.sh --cli --count 5 --delay-min 10 --delay-max 20

   # Atau langsung lewat Python (headless native)
   .venv/bin/python cli_register.py --count 5 --headless --referral "CODE1,CODE2"
   ```

---

## Quickstart: Windows

```powershell
git clone https://github.com/mzakaria124/new.git muse-auto-register
cd muse-auto-register
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
copy .env.example .env
```

Jalankan GUI:
```powershell
python Muse.py
```
Atau klik dua kali `Buka_Muse.bat`, atau jalankan mode CLI:
```powershell
python cli_register.py --count 3 --delay-min 10 --delay-max 20
```

---

## Verifikasi Unit Test

```bash
python -m py_compile Muse.py app.py automation.py cli_register.py test_automation.py
python -m unittest test_automation.py -v
```
