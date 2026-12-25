"""
Muse AI Auto-Register Automation Engine (Playwright Sync API — Lightweight 100+ Accounts).

Architecture:
  - Gmail OTP uses 1 single persistent Chrome profile (`profiles/gmail-main/`) so Gmail stays
    logged in permanently, completely isolated from Muse AI sessions.
  - Muse AI accounts use ultra-lightweight Playwright `storage_state` JSON files
    (`data/sessions/muse-001.json`, ~20-80 KB each) instead of heavy Chrome profile folders,
    so 100+ accounts use only a few MB of disk and zero Chrome bloat.
  - Account metadata (custom name/label, credit status, notes, email, session file) is tracked
    in `data/accounts_registry.json` and mirrored to `data/muse_accounts.md`.

Flow:
  Fase 1: Muse AI signup -> Gmail OTP (separate profile) -> Finish creating your account -> Waiting List
  Fase 2: HMA VPN manual (Japan) or optional vpn1click extension -> Refresh Muse AI
  Fase 3: Disclosure -> Settings -> Referral -> Meta Account -> Contact Info -> Add Email -> Verify (Gmail OTP) -> Delete old Gmail
  Fase 4: Save lightweight storage_state JSON + register account in accounts_registry.json & muse_accounts.md
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import random
import re
import secrets
import shutil
import string
import subprocess
import sys
import threading
import time
import traceback
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

import pyotp
from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright


def get_app_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = get_app_base_dir()
PROFILES_DIR = BASE_DIR / "profiles"
DEFAULT_GMAIL_PROFILE_DIR = PROFILES_DIR / "gmail-main"
GMAIL_POOL_DIR = PROFILES_DIR / "gmail-pool"
DEFAULT_DOMAIN_OTP_PROFILE_DIR = PROFILES_DIR / "domain-otp"
DEFAULT_PROFILE_DIR = DEFAULT_GMAIL_PROFILE_DIR  # backward-compatible alias
DATA_DIR = BASE_DIR / "data"
SESSIONS_DIR = DATA_DIR / "sessions"
COOKIES_DIR = DATA_DIR / "cookies"
REGISTRY_FILE = DATA_DIR / "accounts_registry.json"
GMAIL_POOL_FILE = DATA_DIR / "gmail_pool.json"
ACCOUNTS_FILE = DATA_DIR / "muse_accounts.md"
DEFAULT_VPN_EXT_ID = "pphgdbgldlmicfdkhondlafkiomnelnk"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

GMAIL_POOL_STATUS_ACTIVE = "active"
GMAIL_POOL_STATUS_BLOCKED = "blocked"

CREDIT_STATUS_ACTIVE = "Aktif (Bisa Generate)"
CREDIT_STATUS_EXHAUSTED = "Kredit Habis"
CREDIT_STATUS_HOLD = "Limit / Hold"
CREDIT_STATUS_ERROR = "Error"
CREDIT_STATUS_OPTIONS = [
    CREDIT_STATUS_ACTIVE,
    CREDIT_STATUS_EXHAUSTED,
    CREDIT_STATUS_HOLD,
    CREDIT_STATUS_ERROR,
]

ALLOWED_COOKIE_DOMAIN_SUFFIXES = ("muse.ai", "meta.com", "facebook.com")

FIRST_NAMES_ID = [
    "Adi", "Agus", "Andi", "Arif", "Bagas", "Bayu", "Bima", "Budi", "Cahyo", "Dani",
    "Dedi", "Dimas", "Dwi", "Eko", "Fajar", "Farhan", "Feri", "Gilang", "Hadi", "Hendra",
    "Ilham", "Indra", "Irfan", "Joko", "Kurniawan", "Lukman", "Maulana", "Nugroho", "Putra", "Rafi",
    "Rahmat", "Raka", "Rendy", "Reza", "Rian", "Rizky", "Satria", "Sigit", "Teguh", "Wahyu",
    "Ayu", "Citra", "Dewi", "Dian", "Eka", "Fitri", "Indah", "Intan", "Kartika", "Lestari",
    "Maya", "Melati", "Nadia", "Nisa", "Putri", "Rahma", "Ratna", "Rina", "Sari", "Wulan",
]

LAST_NAMES_ID = [
    "Pratama", "Saputra", "Wijaya", "Kusuma", "Santoso", "Hidayat", "Nugraha", "Permana", "Ramadhan", "Setiawan",
    "Siregar", "Nasution", "Harahap", "Lubis", "Hakim", "Fauzi", "Mahendra", "Purnomo", "Gunawan", "Susanto",
    "Wibowo", "Utama", "Kurnia", "Pangestu", "Suryadi", "Firmansyah", "Hartono", "Suharto", "Widodo", "Yulianto",
    "Anggraini", "Puspita", "Maharani", "Sari", "Safitri", "Handayani", "Wulandari", "Rahmawati", "Ningsih", "Astuti",
]

_PASSWORD_SYMBOLS = "!@#$%^&*-_"
_SYS_RNG = secrets.SystemRandom()


def load_local_env(env_path: Optional[Path] = None) -> dict[str, str]:
    """Parse key=value pairs from local .env file without external dependencies."""
    target = env_path or (get_app_base_dir() / ".env")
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
    """Parse one or more referral codes (comma/semicolon/whitespace separated) and pick one at random."""
    codes = [c.strip().upper() for c in re.split(r"[,;\s]+", (raw_codes or "").strip()) if c.strip()]
    if not codes:
        return ""
    if len(codes) == 1:
        return codes[0]
    return secrets.choice(codes)


def generate_strong_password(length: int = 16) -> str:
    """Generate a cryptographically strong random password with mixed character classes."""
    target_len = max(16, int(length))
    required = [
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.digits),
        secrets.choice(_PASSWORD_SYMBOLS),
    ]
    alphabet = string.ascii_uppercase + string.ascii_lowercase + string.digits + _PASSWORD_SYMBOLS
    chars = required + [secrets.choice(alphabet) for _ in range(target_len - len(required))]
    _SYS_RNG.shuffle(chars)
    return "".join(chars)


def generate_random_account_profile(
    contact_domain: Optional[str] = None,
    env_path: Optional[Path] = None,
) -> dict[str, str]:
    """Generate a fresh random Indonesian name, adult DOB, strong password, and contact email."""
    first = secrets.choice(FIRST_NAMES_ID).capitalize()
    last = secrets.choice(LAST_NAMES_ID).capitalize()
    full_name = f"{first} {last}"

    current_year = datetime.now().year
    birth_year = _SYS_RNG.randint(current_year - 45, current_year - 21)
    birth_month = _SYS_RNG.randint(1, 12)
    birth_day = _SYS_RNG.randint(1, 28)
    dob = f"{birth_year:04d}-{birth_month:02d}-{birth_day:02d}"

    password = generate_strong_password(16)

    domain_raw = (contact_domain or "").strip().lstrip("@")
    if not domain_raw:
        domain_raw = os.environ.get("CONTACT_EMAIL_DOMAIN", "").strip().lstrip("@")
    if not domain_raw:
        domain_raw = load_local_env(env_path).get("CONTACT_EMAIL_DOMAIN", "").strip().lstrip("@")
    domain = domain_raw or "example.com"

    email_num = _SYS_RNG.randint(10, 999)
    email = f"{first.lower()}.{last.lower()}{email_num}@{domain}"
    return {
        "name": full_name,
        "dob": dob,
        "password": password,
        "contact_email": email,
    }


def _is_allowed_cookie_domain(domain: str) -> bool:
    """Return True iff cookie `domain` belongs to an allowed Muse/Meta suffix."""
    host = (domain or "").strip().lower().lstrip(".")
    if not host:
        return False
    return any(host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_COOKIE_DOMAIN_SUFFIXES)


@dataclass
class AutomationConfig:
    gmail_email: str
    gmail_password: str
    totp_secret: str
    muse_name: str
    muse_dob: str
    muse_password: str
    referral_code: str = ""
    contact_email: str = ""
    muse_email: str = ""
    vpn_extension_id: str = ""
    vpn_extension_path: str = ""
    muse_url: str = "https://muse.ai"
    gmail_profile_dir: Path = DEFAULT_GMAIL_PROFILE_DIR
    domain_otp_profile_dir: Path = DEFAULT_DOMAIN_OTP_PROFILE_DIR
    domain_otp_url: str = ""
    profile_dir: Optional[Path] = None  # backward-compatible alias for gmail_profile_dir
    keep_browser_open: bool = True
    auto_close_on_success: bool = False
    headless: bool = False

    def __post_init__(self) -> None:
        if self.profile_dir is not None and self.gmail_profile_dir == DEFAULT_GMAIL_PROFILE_DIR:
            self.gmail_profile_dir = Path(self.profile_dir)
        else:
            self.gmail_profile_dir = Path(self.gmail_profile_dir)
            self.profile_dir = self.gmail_profile_dir
        self.domain_otp_profile_dir = Path(self.domain_otp_profile_dir)


# ---------------------------------------------------------------------------
# Gmail Pool Manager (Separate Chromium Profile per Gmail + Random Rotation)
# ---------------------------------------------------------------------------


def gmail_email_to_slug(email: str) -> str:
    """Convert a Gmail address into a safe, deterministic folder name."""
    cleaned = (email or "").strip().lower()
    if not cleaned:
        return "gmail-default"
    slug = re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_")
    if not slug:
        slug = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:12]
    return slug[:64]


def get_gmail_pool_profile_dir(email: str, pool_root: Optional[Path] = None) -> Path:
    """Return the dedicated Chromium profile folder for a pooled Gmail account."""
    root = Path(pool_root) if pool_root is not None else GMAIL_POOL_DIR
    return root / gmail_email_to_slug(email)


def load_gmail_pool(pool_file: Optional[Path] = None) -> list[dict[str, Any]]:
    """Load the Gmail pool list from JSON storage."""
    target = Path(pool_file) if pool_file is not None else GMAIL_POOL_FILE
    if not target.exists():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict) and str(x.get("email", "")).strip()]
    except Exception:
        pass
    return []


def save_gmail_pool(entries: list[dict[str, Any]], pool_file: Optional[Path] = None) -> None:
    """Persist the Gmail pool list atomically as UTF-8 JSON."""
    target = Path(pool_file) if pool_file is not None else GMAIL_POOL_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(target)


def _next_gmail_pool_id(entries: list[dict[str, Any]]) -> str:
    max_num = 0
    for rec in entries:
        rid = str(rec.get("id", ""))
        m = re.search(r"(\d+)$", rid)
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"gmail-{max_num + 1:03d}"


def upsert_gmail_pool_entry(
    email: str,
    password: str = "",
    totp_secret: str = "",
    pool_file: Optional[Path] = None,
    pool_root: Optional[Path] = None,
) -> dict[str, Any]:
    """Add a new Gmail account (with its own Chromium profile folder) or update an existing one."""
    cleaned_email = (email or "").strip().lower()
    if not cleaned_email or "@" not in cleaned_email:
        raise ValueError("Alamat Gmail tidak valid.")

    entries = load_gmail_pool(pool_file=pool_file)
    profile_path = get_gmail_pool_profile_dir(cleaned_email, pool_root=pool_root)
    rel_profile = _format_rel_path(profile_path)
    if rel_profile == "-" or not rel_profile:
        rel_profile = str(profile_path)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    for rec in entries:
        if str(rec.get("email", "")).strip().lower() == cleaned_email:
            if password:
                rec["password"] = password
            if totp_secret:
                rec["totp_secret"] = totp_secret.strip()
            rec.setdefault("profile_dir", rel_profile)
            rec.setdefault("status", GMAIL_POOL_STATUS_ACTIVE)
            rec.setdefault("fail_reason", "")
            rec.setdefault("fail_count", 0)
            rec.setdefault("success_count", 0)
            rec.setdefault("last_used_at", "")
            save_gmail_pool(entries, pool_file=pool_file)
            return rec

    entry: dict[str, Any] = {
        "id": _next_gmail_pool_id(entries),
        "email": cleaned_email,
        "password": password or "",
        "totp_secret": (totp_secret or "").strip(),
        "profile_dir": rel_profile,
        "status": GMAIL_POOL_STATUS_ACTIVE,
        "fail_reason": "",
        "fail_count": 0,
        "success_count": 0,
        "last_used_at": "",
        "created_at": now_str,
    }
    entries.append(entry)
    save_gmail_pool(entries, pool_file=pool_file)
    return entry


def resolve_gmail_pool_profile_path(entry: dict[str, Any]) -> Path:
    """Resolve an entry's stored `profile_dir` into an absolute Path."""
    raw = str(entry.get("profile_dir", "")).strip()
    if raw:
        p = Path(raw)
        if not p.is_absolute():
            p = BASE_DIR / p
        return p
    return get_gmail_pool_profile_dir(str(entry.get("email", "")))


def delete_gmail_pool_entry(
    email_or_id: str,
    pool_file: Optional[Path] = None,
) -> bool:
    """Remove a Gmail entry from the pool JSON without deleting its Chromium profile folder."""
    needle = (email_or_id or "").strip().lower()
    if not needle:
        return False
    entries = load_gmail_pool(pool_file=pool_file)
    kept = [
        rec for rec in entries
        if str(rec.get("id", "")).strip().lower() != needle
        and str(rec.get("email", "")).strip().lower() != needle
    ]
    if len(kept) == len(entries):
        return False
    save_gmail_pool(kept, pool_file=pool_file)
    return True


def mark_gmail_pool_status(
    email_or_id: str,
    status: str,
    reason: str = "",
    pool_file: Optional[Path] = None,
    increment_success: bool = False,
    increment_fail: bool = False,
) -> Optional[dict[str, Any]]:
    """Update a pooled Gmail's status (`active`/`blocked`), reason, counters, and timestamp."""
    needle = (email_or_id or "").strip().lower()
    if not needle:
        return None
    norm_status = GMAIL_POOL_STATUS_BLOCKED if status == GMAIL_POOL_STATUS_BLOCKED else GMAIL_POOL_STATUS_ACTIVE
    entries = load_gmail_pool(pool_file=pool_file)
    target: Optional[dict[str, Any]] = None
    for rec in entries:
        if (
            str(rec.get("id", "")).strip().lower() == needle
            or str(rec.get("email", "")).strip().lower() == needle
        ):
            target = rec
            break
    if target is None:
        return None

    target["status"] = norm_status
    target["fail_reason"] = (reason or "").strip()[:240] if norm_status == GMAIL_POOL_STATUS_BLOCKED else ""
    target["last_used_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if increment_success:
        target["success_count"] = int(target.get("success_count", 0) or 0) + 1
    if increment_fail:
        target["fail_count"] = int(target.get("fail_count", 0) or 0) + 1
    save_gmail_pool(entries, pool_file=pool_file)
    return target


def pick_random_active_gmail(
    pool_file: Optional[Path] = None,
    exclude_emails: Optional[set[str]] = None,
) -> Optional[dict[str, Any]]:
    """Randomly pick one active Gmail account from the pool, skipping blocked or excluded ones."""
    excluded = {str(e).strip().lower() for e in (exclude_emails or set()) if str(e).strip()}
    entries = load_gmail_pool(pool_file=pool_file)
    candidates = [
        rec for rec in entries
        if str(rec.get("status", GMAIL_POOL_STATUS_ACTIVE)).strip().lower() == GMAIL_POOL_STATUS_ACTIVE
        and str(rec.get("email", "")).strip().lower() not in excluded
    ]
    if not candidates:
        return None
    return _SYS_RNG.choice(candidates)


# ---------------------------------------------------------------------------
# Lightweight Account Registry (JSON) for 100+ Muse Accounts
# ---------------------------------------------------------------------------


def _format_rel_path(path: Optional[Path]) -> str:
    if not path:
        return "-"
    try:
        return str(path.resolve().relative_to(BASE_DIR.resolve())).replace("\\", "/")
    except Exception:
        return str(path).replace("\\", "/")


def load_accounts_registry(registry_file: Optional[Path] = None) -> list[dict[str, Any]]:
    """Load saved Muse account records from JSON registry; fail hard + backup on corruption."""
    target = registry_file or REGISTRY_FILE
    if not target.exists():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError(f"Root JSON bukan list (ditemukan: {type(data).__name__})")
        return [item for item in data if isinstance(item, dict)]
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        backup_path = target.with_name(
            f"{target.stem}.corrupt.{datetime.now().strftime('%Y%m%d_%H%M%S')}.bak"
        )
        try:
            shutil.copy2(target, backup_path)
        except Exception:
            pass
        raise RuntimeError(
            f"Registry korup di {target}. Backup disimpan ke {backup_path}: {exc}"
        ) from exc


def save_accounts_registry(records: list[dict[str, Any]], registry_file: Optional[Path] = None) -> None:
    """Persist Muse account records atomically to JSON registry."""
    target = registry_file or REGISTRY_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(target)


def _next_account_id(records: list[dict[str, Any]]) -> tuple[str, int]:
    """Return next monotonic `(account_id, number)` like `('muse-001', 1)`."""
    max_num = 0
    for rec in records:
        rec_id = str(rec.get("id", ""))
        m = re.match(r"^muse-(\d+)$", rec_id)
        if m:
            max_num = max(max_num, int(m.group(1)))
    next_num = max_num + 1
    return f"muse-{next_num:03d}", next_num


def register_muse_account(
    config: AutomationConfig,
    session_file: Path,
    credit_status: str = CREDIT_STATUS_ACTIVE,
    notes: str = "",
    registry_file: Optional[Path] = None,
    account_id: Optional[str] = None,
    label: Optional[str] = None,
    cookies_file: Optional[Path] = None,
) -> dict[str, Any]:
    """Register a new Muse account into `accounts_registry.json` and return the created record."""
    records = load_accounts_registry(registry_file)
    if account_id:
        num_match = re.search(r"(\d+)$", account_id)
        num = int(num_match.group(1)) if num_match else len(records) + 1
        acc_id = account_id
    else:
        acc_id, num = _next_account_id(records)

    final_label = label or f"Muse #{num:03d} - {config.muse_name or 'Account'}"
    email_display = config.contact_email or config.gmail_email
    record: dict[str, Any] = {
        "id": acc_id,
        "label": final_label,
        "credit_status": credit_status,
        "email": email_display,
        "gmail_source": config.gmail_email,
        "password": "[REDACTED]" if config.muse_password else "",
        "muse_name": config.muse_name,
        "muse_dob": config.muse_dob,
        "referral_code": config.referral_code or "",
        "session_file": _format_rel_path(session_file),
        "cookies_file": _format_rel_path(cookies_file) if cookies_file else "",
        "reload_date": "",
        "notes": notes,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    records.append(record)
    save_accounts_registry(records, registry_file)
    return record


def update_account_entry(
    account_id: str,
    label: Optional[str] = None,
    credit_status: Optional[str] = None,
    notes: Optional[str] = None,
    reload_date: Optional[str] = None,
    registry_file: Optional[Path] = None,
) -> bool:
    """Update an existing account's label, credit status, reload_date, and/or notes in `accounts_registry.json`."""
    records = load_accounts_registry(registry_file)
    updated = False
    for rec in records:
        if rec.get("id") == account_id:
            if label is not None and label.strip():
                rec["label"] = label.strip()
            if credit_status is not None and credit_status.strip():
                rec["credit_status"] = credit_status.strip()
            if notes is not None:
                rec["notes"] = notes.strip()
            if reload_date is not None:
                rec["reload_date"] = reload_date.strip()
            updated = True
            break
    if updated:
        save_accounts_registry(records, registry_file)
    return updated


def _unlink_record_session(rec: dict[str, Any], allowed_root: Optional[Path] = None) -> None:
    """Safely delete the session JSON and exported cookies JSON referenced by a registry record."""
    root = (allowed_root or DATA_DIR).resolve()
    for key in ("session_file", "cookies_file"):
        rel = str(rec.get(key, "")).strip()
        if not rel or rel == "-":
            continue
        p = Path(rel)
        if not p.is_absolute():
            p = (BASE_DIR / p).resolve()
        else:
            p = p.resolve()
        try:
            if not p.is_relative_to(root):
                continue
            if p.exists() and p.is_file():
                p.unlink()
        except Exception:
            pass


def delete_account_entry(
    account_id: str,
    delete_session_file: bool = True,
    registry_file: Optional[Path] = None,
) -> bool:
    """Delete a single account from `accounts_registry.json` and optionally remove its session JSON."""
    records = load_accounts_registry(registry_file)
    kept: list[dict[str, Any]] = []
    removed: Optional[dict[str, Any]] = None
    for rec in records:
        if rec.get("id") == account_id and removed is None:
            removed = rec
        else:
            kept.append(rec)
    if removed is None:
        return False
    save_accounts_registry(kept, registry_file)
    if delete_session_file:
        allowed_root = registry_file.resolve().parent if registry_file else DATA_DIR.resolve()
        _unlink_record_session(removed, allowed_root=allowed_root)
    return True


def delete_error_accounts(
    delete_session_files: bool = True,
    registry_file: Optional[Path] = None,
) -> int:
    """Delete all accounts whose `credit_status` starts with 'Error' (case-insensitive)."""
    records = load_accounts_registry(registry_file)
    kept: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    for rec in records:
        st = str(rec.get("credit_status", "")).strip().lower()
        if st.startswith("error"):
            removed.append(rec)
        else:
            kept.append(rec)
    if not removed:
        return 0
    save_accounts_registry(kept, registry_file)
    if delete_session_files:
        allowed_root = registry_file.resolve().parent if registry_file else DATA_DIR.resolve()
        for rec in removed:
            _unlink_record_session(rec, allowed_root=allowed_root)
    return len(removed)


def renumber_accounts_registry(
    registry_file: Optional[Path] = None,
    sessions_dir: Optional[Path] = None,
    cookies_dir: Optional[Path] = None,
) -> list[dict[str, Any]]:
    """
    Renumber all registry accounts sequentially to `muse-001`..`muse-NNN` (`Muse #001`..`Muse #NNN`)
    using a collision-safe 2-phase rename for session and cookie JSON files, with automatic backup.
    """
    target = registry_file or REGISTRY_FILE
    records = load_accounts_registry(target)
    if not records:
        return []

    if target.exists():
        backup_path = target.with_name(
            f"{target.stem}.before_renumber.{datetime.now().strftime('%Y%m%d_%H%M%S')}.bak"
        )
        shutil.copy2(target, backup_path)

    allowed_root = target.resolve().parent if registry_file else DATA_DIR.resolve()
    target_sessions_dir = (
        sessions_dir or (allowed_root / "sessions" if registry_file else SESSIONS_DIR)
    ).resolve()
    target_cookies_dir = (
        cookies_dir or (allowed_root / "cookies" if registry_file else COOKIES_DIR)
    ).resolve()

    def _resolve_safe_existing(raw_rel: str) -> Optional[Path]:
        if not raw_rel or raw_rel == "-":
            return None
        p = Path(raw_rel)
        if not p.is_absolute():
            p = (BASE_DIR / p).resolve()
        else:
            p = p.resolve()
        try:
            if not p.is_relative_to(allowed_root):
                return None
            if p.exists() and p.is_file():
                return p
        except Exception:
            return None
        return None

    rename_plan: list[tuple[Path, Path, Path]] = []
    seen_srcs: set[Path] = set()

    for idx, rec in enumerate(records, start=1):
        new_id = f"muse-{idx:03d}"
        rec["id"] = new_id

        old_label = str(rec.get("label", "")).strip()
        if not old_label:
            rec["label"] = f"Muse #{idx:03d}"
        elif re.match(r"^Muse\s*#\d+", old_label, flags=re.IGNORECASE):
            rec["label"] = re.sub(
                r"^Muse\s*#\d+",
                f"Muse #{idx:03d}",
                old_label,
                count=1,
                flags=re.IGNORECASE,
            )

        for key, dest_dir, suffix in (
            ("session_file", target_sessions_dir, ".json"),
            ("cookies_file", target_cookies_dir, "_cookies.json"),
        ):
            raw_rel = str(rec.get(key, "")).strip()
            src = _resolve_safe_existing(raw_rel)
            if src is None:
                continue
            dest = (dest_dir / f"{new_id}{suffix}").resolve()
            if not dest.is_relative_to(allowed_root):
                continue
            if src != dest and src not in seen_srcs:
                tmp = src.with_name(f"._renum_tmp_{idx}_{src.name}")
                rename_plan.append((src, tmp, dest))
                seen_srcs.add(src)
            rec[key] = _format_rel_path(dest)

    # Phase A: move all sources to collision-free temporary names
    for src, tmp, _dest in rename_plan:
        src.replace(tmp)

    # Phase B: move all temporaries to their final sequential destinations
    for _src, tmp, dest in rename_plan:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp.replace(dest)

    save_accounts_registry(records, target)
    return records


def _resolve_session_path(
    account_id_or_path: str | Path,
    registry_file: Optional[Path] = None,
) -> tuple[Path, str]:
    """Resolve an account ID or file path to `(absolute_session_path, display_label)`."""
    raw = str(account_id_or_path).strip()
    records = load_accounts_registry(registry_file)
    for rec in records:
        if rec.get("id") == raw:
            rel = str(rec.get("session_file", "")).strip()
            p = Path(rel)
            if not p.is_absolute():
                p = BASE_DIR / p
            return p, str(rec.get("label") or raw)

    p = Path(raw)
    if not p.is_absolute():
        p = BASE_DIR / p
    return p, p.stem


def export_cookies_json(storage_state_path: Path, cookies_out_path: Path) -> Path:
    """
    Extract and normalize cookies from a Playwright `storage_state` JSON into a standard
    cookie-array JSON file compatible with Cookie-Editor, browser managers, Playwright,
    and external Muse management apps.
    """
    raw_data = json.loads(storage_state_path.read_text(encoding="utf-8"))
    if isinstance(raw_data, dict):
        raw_cookies = raw_data.get("cookies", [])
    elif isinstance(raw_data, list):
        raw_cookies = raw_data
    else:
        raw_cookies = []

    same_site_map = {
        "none": "None",
        "no_restriction": "None",
        "lax": "Lax",
        "strict": "Strict",
    }

    normalized: list[dict[str, Any]] = []
    for c in raw_cookies:
        if not isinstance(c, dict):
            continue
        name = str(c.get("name", ""))
        if not name:
            continue
        expires_raw = c.get("expires", c.get("expirationDate", -1))
        try:
            expires_num = float(expires_raw)
        except Exception:
            expires_num = -1.0
        is_session = expires_num <= 0

        same_site_raw = str(c.get("sameSite", "Lax") or "Lax")
        same_site = same_site_map.get(same_site_raw.lower(), "Lax")

        entry: dict[str, Any] = {
            "name": name,
            "value": str(c.get("value", "")),
            "domain": str(c.get("domain", "")),
            "path": str(c.get("path", "/") or "/"),
            "httpOnly": bool(c.get("httpOnly", False)),
            "secure": bool(c.get("secure", False)),
            "sameSite": same_site,
            "session": is_session,
        }
        if not is_session:
            entry["expirationDate"] = expires_num
            entry["expires"] = expires_num
        else:
            entry["expires"] = -1
        normalized.append(entry)

    cookies_out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = cookies_out_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(normalized, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(cookies_out_path)
    return cookies_out_path


def _export_cookies_safely(
    session_file: Path,
    cookies_file: Path,
    log: Callable[[str], None] = print,
) -> bool:
    """Export cookies JSON from `session_file` if it exists; never raises."""
    if not session_file.exists():
        return False
    try:
        export_cookies_json(session_file, cookies_file)
        return True
    except Exception as exc:
        log(f"Info: Gagal mengekspor cookies JSON ({cookies_file.name}): {exc}")
        return False


def import_cookies_json_account(
    label: str,
    raw_cookies_json: str,
    email: str = "",
    notes: str = "",
    registry_file: Optional[Path] = None,
    sessions_dir: Optional[Path] = None,
    cookies_dir: Optional[Path] = None,
) -> dict[str, Any]:
    """
    Import a Muse AI account from a standard Cookie-Editor / Playwright JSON array
    or a full Playwright `storage_state` JSON object (`{"cookies": [...], "origins": [...]}`).
    Writes both `data/sessions/<id>.json` and `data/cookies/<id>_cookies.json`, and
    registers the account in `accounts_registry.json` as Active.
    """
    text = (raw_cookies_json or "").strip()
    if not text:
        raise ValueError("Cookies JSON tidak boleh kosong.")
    try:
        parsed = json.loads(text)
    except Exception as exc:
        raise ValueError(f"Format JSON tidak valid: {exc}") from exc

    origins: list[Any] = []
    if isinstance(parsed, dict):
        raw_cookies = parsed.get("cookies", [])
        if isinstance(parsed.get("origins"), list):
            origins = parsed["origins"]
    elif isinstance(parsed, list):
        raw_cookies = parsed
    else:
        raise ValueError("JSON harus berupa array cookies [...] atau objek storage_state {'cookies': [...]}.")

    if not isinstance(raw_cookies, list) or not raw_cookies:
        raise ValueError("Tidak ada data cookie yang ditemukan dalam JSON.")

    same_site_map = {
        "none": "None",
        "no_restriction": "None",
        "lax": "Lax",
        "strict": "Strict",
    }

    pw_cookies: list[dict[str, Any]] = []
    for c in raw_cookies:
        if not isinstance(c, dict):
            continue
        name = str(c.get("name", "")).strip()
        domain = str(c.get("domain", "")).strip()
        if not name or not domain or not _is_allowed_cookie_domain(domain):
            continue
        expires_raw = c.get("expires", c.get("expirationDate", -1))
        try:
            expires_num = float(expires_raw)
        except Exception:
            expires_num = -1.0
        if expires_num <= 0:
            expires_num = -1

        same_site_raw = str(c.get("sameSite", "Lax") or "Lax")
        same_site = same_site_map.get(same_site_raw.lower(), "Lax")

        pw_cookies.append(
            {
                "name": name,
                "value": str(c.get("value", "")),
                "domain": domain,
                "path": str(c.get("path", "/") or "/"),
                "expires": expires_num,
                "httpOnly": bool(c.get("httpOnly", False)),
                "secure": bool(c.get("secure", False)),
                "sameSite": same_site,
            }
        )

    if not pw_cookies:
        raise ValueError(
            "Tidak ada cookie domain Muse/Meta yang valid (hanya muse.ai, meta.com, facebook.com yang diizinkan)."
        )

    records = load_accounts_registry(registry_file)
    account_id, num = _next_account_id(records)
    final_label = (label or "").strip() or f"Muse #{num:03d} - Imported"

    target_sessions_dir = sessions_dir or SESSIONS_DIR
    target_cookies_dir = cookies_dir or COOKIES_DIR
    target_sessions_dir.mkdir(parents=True, exist_ok=True)
    target_cookies_dir.mkdir(parents=True, exist_ok=True)

    session_file = target_sessions_dir / f"{account_id}.json"
    cookies_file = target_cookies_dir / f"{account_id}_cookies.json"

    storage_state = {"cookies": pw_cookies, "origins": origins}
    tmp_sess = session_file.with_suffix(".json.tmp")
    tmp_sess.write_text(json.dumps(storage_state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp_sess.replace(session_file)

    export_cookies_json(session_file, cookies_file)

    cfg = AutomationConfig(
        gmail_email="",
        gmail_password="",
        totp_secret="",
        muse_name=final_label,
        muse_dob="",
        muse_password="",
        contact_email=(email or "").strip(),
    )
    return register_muse_account(
        cfg,
        session_file=session_file,
        credit_status=CREDIT_STATUS_ACTIVE,
        notes=(notes or "").strip(),
        registry_file=registry_file,
        account_id=account_id,
        label=final_label,
        cookies_file=cookies_file,
    )


DEFAULT_BULK_IMPORT_SKIP_KEYWORDS = ("akun muse 3", "aditya")


def create_manual_login_account(
    label: str = "",
    email: str = "",
    notes: str = "",
    sessions_dir: Optional[Path] = None,
    cookies_dir: Optional[Path] = None,
    registry_file: Optional[Path] = None,
) -> dict[str, Any]:
    """Create a Muse account entry with an empty session file ready for manual re-login in Playwright."""
    sess_dir = Path(sessions_dir) if sessions_dir is not None else SESSIONS_DIR
    cook_dir = Path(cookies_dir) if cookies_dir is not None else COOKIES_DIR
    sess_dir.mkdir(parents=True, exist_ok=True)
    cook_dir.mkdir(parents=True, exist_ok=True)

    records = load_accounts_registry(registry_file=registry_file)
    account_id, num = _next_account_id(records)
    final_label = (label or "").strip() or f"Muse #{num:03d} - Import Chrome"
    session_file = sess_dir / f"{account_id}.json"
    cookies_file = cook_dir / f"{account_id}_cookies.json"

    empty_state = {"cookies": [], "origins": []}
    session_file.write_text(json.dumps(empty_state, indent=2), encoding="utf-8")
    cookies_file.write_text("[]", encoding="utf-8")

    cfg = AutomationConfig(
        gmail_email=(email or "").strip(),
        gmail_password="",
        totp_secret="",
        muse_name=final_label,
        muse_dob="",
        muse_password="",
        contact_email=(email or "").strip(),
    )
    return register_muse_account(
        cfg,
        session_file=session_file,
        credit_status=CREDIT_STATUS_ACTIVE,
        notes=(notes or "Login manual dari Chrome").strip(),
        account_id=account_id,
        label=final_label,
        cookies_file=cookies_file,
        registry_file=registry_file,
    )


def _extract_hatch_sess_hash(cookies_list: list[Any]) -> str:
    """Return SHA-256 hex digest of the `hatch_sess` cookie value if present, else empty string."""
    if not isinstance(cookies_list, list):
        return ""
    for c in cookies_list:
        if not isinstance(c, dict):
            continue
        if str(c.get("name", "")).strip() == "hatch_sess":
            val = str(c.get("value", "")).strip()
            if val:
                return hashlib.sha256(val.encode("utf-8")).hexdigest()
    return ""


def bulk_import_cookies_folder(
    folder_path: Path | str,
    registry_file: Optional[Path] = None,
    sessions_dir: Optional[Path] = None,
    cookies_dir: Optional[Path] = None,
    skip_keywords: Optional[list[str] | tuple[str, ...]] = None,
) -> dict[str, Any]:
    """
    Scan `folder_path` for `*.json` cookie files (both Cookie-Editor / Playwright single-account
    files and multi-account bulk bundle JSONs), deduplicate by `hatch_sess` hash against existing
    registry records and within the batch, skip excluded keywords, auto-tag exhausted accounts,
    and import all valid new accounts cleanly.
    """
    folder = Path(folder_path)
    if not folder.exists() or not folder.is_dir():
        raise FileNotFoundError(f"Folder import tidak ditemukan: {folder}")

    seen_hashes: set[str] = set()
    for rec in load_accounts_registry(registry_file):
        for key in ("session_file", "cookies_file"):
            raw_rel = str(rec.get(key, "")).strip()
            if not raw_rel or raw_rel == "-":
                continue
            p = Path(raw_rel)
            if not p.is_absolute():
                p = BASE_DIR / p
            if not (p.exists() and p.is_file()):
                continue
            try:
                existing_data = json.loads(p.read_text(encoding="utf-8"))
                existing_cookies = (
                    existing_data.get("cookies", [])
                    if isinstance(existing_data, dict)
                    else (existing_data if isinstance(existing_data, list) else [])
                )
                h = _extract_hatch_sess_hash(existing_cookies)
                if h:
                    seen_hashes.add(h)
                    break
            except Exception:
                continue

    keywords = [
        str(k).strip().lower()
        for k in (skip_keywords if skip_keywords is not None else DEFAULT_BULK_IMPORT_SKIP_KEYWORDS)
        if str(k).strip()
    ]

    imported: list[dict[str, Any]] = []
    skipped_duplicates: list[dict[str, Any]] = []
    skipped_excluded: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for json_file in sorted(p for p in folder.glob("*.json") if p.is_file()):
        try:
            parsed = json.loads(json_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            errors.append({"source": json_file.name, "error": str(exc)})
            continue

        candidates: list[tuple[str, Any, list[Any], str]] = []
        if isinstance(parsed, dict) and isinstance(parsed.get("accounts"), list):
            for idx, entry in enumerate(parsed["accounts"], start=1):
                if not isinstance(entry, dict):
                    continue
                entry_label = str(entry.get("label") or "").strip() or f"{json_file.stem} #{idx}"
                entry_cookies = entry.get("cookies", [])
                if not isinstance(entry_cookies, list):
                    entry_cookies = []
                candidates.append((entry_label, entry_cookies, entry_cookies, json_file.name))
        elif isinstance(parsed, dict):
            single_label = json_file.stem.replace("_cookies", "").replace("_", " ").strip() or json_file.stem
            single_cookies = parsed.get("cookies", []) if isinstance(parsed.get("cookies"), list) else []
            candidates.append((single_label, parsed, single_cookies, json_file.name))
        elif isinstance(parsed, list):
            single_label = json_file.stem.replace("_cookies", "").replace("_", " ").strip() or json_file.stem
            candidates.append((single_label, parsed, parsed, json_file.name))
        else:
            errors.append({"source": json_file.name, "error": "Format JSON tidak didukung."})
            continue

        for item_label, item_payload_obj, item_cookies_list, source_name in candidates:
            label_lower = item_label.lower()
            source_lower = source_name.lower()
            if any(kw in label_lower or kw in source_lower for kw in keywords):
                skipped_excluded.append(
                    {"source": source_name, "label": item_label, "reason": "excluded"}
                )
                continue

            h = _extract_hatch_sess_hash(item_cookies_list)
            if h and h in seen_hashes:
                skipped_duplicates.append(
                    {"source": source_name, "label": item_label, "reason": "duplicate_hatch_sess"}
                )
                continue

            lower_hint = f"{source_lower} {label_lower}"
            if any(tok in lower_hint for tok in ("abis", "habis", "gak bisa generate")):
                target_status = CREDIT_STATUS_EXHAUSTED
            else:
                target_status = CREDIT_STATUS_ACTIVE

            try:
                rec = import_cookies_json_account(
                    label=item_label,
                    raw_cookies_json=json.dumps(item_payload_obj),
                    notes="Imported via Bulk Folder",
                    registry_file=registry_file,
                    sessions_dir=sessions_dir,
                    cookies_dir=cookies_dir,
                )
                if target_status != CREDIT_STATUS_ACTIVE:
                    update_account_entry(
                        rec["id"],
                        credit_status=target_status,
                        registry_file=registry_file,
                    )
                    rec["credit_status"] = target_status
                if h:
                    seen_hashes.add(h)
                imported.append(
                    {
                        "id": rec["id"],
                        "label": rec["label"],
                        "credit_status": rec["credit_status"],
                        "source": source_name,
                    }
                )
            except (ValueError, json.JSONDecodeError, OSError) as exc:
                errors.append({"source": source_name, "error": str(exc)})

    return {
        "imported": imported,
        "skipped_duplicates": skipped_duplicates,
        "skipped_excluded": skipped_excluded,
        "errors": errors,
    }


def _save_storage_state_safely(context: Any, session_file: Path, log: Callable[[str], None] = print) -> bool:
    """Save Playwright context cookies & localStorage to a compact JSON file (~20-80 KB)."""
    try:
        session_file.parent.mkdir(parents=True, exist_ok=True)
        context.storage_state(path=str(session_file))
        return True
    except Exception as exc:
        log(f"Info: Gagal menyimpan session JSON ({session_file.name}): {exc}")
        return False


def _inject_window_label(page: Any, label: str) -> None:
    """Prefix the browser tab/window title once with `[label]` (zero observers/timers to avoid flicker)."""
    if not label:
        return
    tag = f"[{label}] "
    script = f"""
    (() => {{
        const tag = {json.dumps(tag)};
        if (!document.title.startsWith(tag)) {{
            document.title = tag + (document.title || 'Muse AI');
        }}
    }})();
    """
    try:
        page.evaluate(script)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# General Helpers
# ---------------------------------------------------------------------------


def get_totp_code(secret: str, min_remaining: int = 5) -> str:
    """Generate TOTP code, waiting if remaining validity is below min_remaining seconds."""
    cleaned = re.sub(r"\s+", "", secret).upper()
    totp = pyotp.TOTP(cleaned)
    remaining = 30 - (int(time.time()) % 30)
    if remaining < min_remaining:
        time.sleep(remaining + 1)
    return totp.now()


def parse_xy_coord(raw: str) -> Optional[tuple[int, int]]:
    """Parse a screen coordinate string like '1234,567' into `(x, y)` integers."""
    if not raw:
        return None
    m = re.match(r"^\s*(-?\d+)\s*,\s*(-?\d+)\s*$", str(raw))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def get_cursor_pos() -> tuple[int, int]:
    """Return the current Windows mouse cursor `(x, y)` using pure stdlib `ctypes.windll.user32`."""
    if sys.platform != "win32" or os.name != "nt":
        return (0, 0)
    pt = _POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def _bring_window_to_front(title_hint: str) -> bool:
    """Bring the first visible Windows window whose title contains `title_hint` to the foreground."""
    if sys.platform != "win32" or os.name != "nt" or not title_hint:
        return False
    user32 = ctypes.windll.user32
    hint_lower = title_hint.strip().lower()
    matched_hwnd: list[int] = []

    enum_proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if hint_lower in buf.value.lower():
            matched_hwnd.append(hwnd)
            return False
        return True

    try:
        user32.EnumWindows(enum_proc_type(_callback), 0)
        if matched_hwnd:
            hwnd = matched_hwnd[0]
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
            return True
    except Exception:
        pass
    return False


def _interpolate_cursor_points(
    start: tuple[int, int],
    end: tuple[int, int],
    steps: int = 14,
) -> list[tuple[int, int]]:
    """Generate a smooth quadratic Bezier curved path of `(x, y)` points from `start` to `end`."""
    sx, sy = start
    ex, ey = end
    steps = max(2, steps)
    # Random Bezier arc offset (±15..55px) so movement curves organically instead of straight lines
    arc_x = random.uniform(15.0, 55.0) * random.choice((-1.0, 1.0))
    arc_y = random.uniform(15.0, 55.0) * random.choice((-1.0, 1.0))
    mid_x = (sx + ex) / 2.0 + arc_x
    mid_y = (sy + ey) / 2.0 + arc_y
    pts: list[tuple[int, int]] = []
    for i in range(1, steps + 1):
        t = i / steps
        # Ease-in-out cubic pacing
        e = t * t * (3.0 - 2.0 * t)
        inv = 1.0 - e
        px = inv * inv * sx + 2.0 * inv * e * mid_x + e * e * ex
        py = inv * inv * sy + 2.0 * inv * e * mid_y + e * e * ey
        pts.append((int(round(px)), int(round(py))))
    pts[-1] = (int(ex), int(ey))
    return pts


def click_screen_point(x: int, y: int, window_title_hint: str = "HMA") -> bool:
    """
    Optionally focus a visible window matching `window_title_hint` (e.g. 'HMA'),
    glide the cursor smoothly to `(x, y)`, and perform a clean left-click via `ctypes.windll.user32`.
    """
    if sys.platform != "win32" or os.name != "nt":
        return False
    try:
        if window_title_hint and _bring_window_to_front(window_title_hint):
            time.sleep(random.uniform(0.35, 0.55))
        user32 = ctypes.windll.user32
        start_pos = get_cursor_pos()
        steps = random.randint(11, 16)
        for px, py in _interpolate_cursor_points(start_pos, (int(x), int(y)), steps=steps):
            user32.SetCursorPos(px, py)
            time.sleep(random.uniform(0.012, 0.024))
        time.sleep(random.uniform(0.08, 0.16))
        user32.mouse_event(0x0002, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTDOWN
        time.sleep(random.uniform(0.04, 0.08))
        user32.mouse_event(0x0004, 0, 0, 0, 0)  # MOUSEEVENTF_LEFTUP
        return True
    except Exception:
        return False


def _normalize_selector(selector: str) -> str:
    """Normalize selector string for Playwright (auto-prefix raw XPath with `xpath=`)."""
    stripped = selector.strip()
    if stripped.startswith(("xpath=", "css=", "text=", "role=")):
        return stripped
    if stripped.startswith(("//", "(//", "./")):
        return f"xpath={stripped}"
    return stripped


def _is_context_alive(context: Any) -> bool:
    """Return True if the Playwright context still has at least one open page."""
    try:
        pages = getattr(context, "pages", None)
        if not pages:
            return False
        return any(not p.is_closed() for p in pages)
    except Exception:
        return False


def check_profile_lock(profile_dir: Path, log: Callable[[str], None] = print) -> bool:
    """
    Check if another Chrome process or lockfile appears to be using `profile_dir`.
    Logs an actionable warning and returns True if an active lock/process is detected.
    """
    locked = False
    profile_str = str(profile_dir.resolve())

    if sys.platform == "win32" and os.name == "nt":
        try:
            escaped = profile_str.replace("'", "''")
            ps_cmd = (
                "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe'\" | "
                f"Where-Object {{ $_.CommandLine -like '*{escaped}*' }} | "
                "Select-Object -ExpandProperty ProcessId"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=CREATE_NO_WINDOW,
            )
            pids = [line.strip() for line in res.stdout.splitlines() if line.strip().isdigit()]
            if pids:
                locked = True
                log(
                    f"PERINGATAN: Profil Chrome '{profile_dir.name}' sedang digunakan oleh proses Chrome "
                    f"(PID: {', '.join(pids)}). Tutup jendela Chrome profil tersebut terlebih dahulu agar tidak bentrok!"
                )
        except Exception:
            pass

    for lock_name in ("SingletonLock", "Lockfile"):
        lock_path = profile_dir / lock_name
        if lock_path.exists() or lock_path.is_symlink():
            if not locked:
                log(
                    f"Info: Ditemukan file '{lock_name}' di {profile_dir}. "
                    "Jika browser gagal terbuka, tutup semua Chrome yang memakai profil ini."
                )
            locked = True
            break

    return locked


def _find_chrome_executable() -> Optional[str]:
    """Find system Chrome/Chromium executable on Windows, Linux, or macOS."""
    if sys.platform == "win32":
        candidates = [
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            BASE_DIR / "GoogleChromePortable" / "App" / "Chrome-bin" / "chrome.exe",
        ]
        for path in candidates:
            if path.exists():
                return str(path)
        return None

    for binary in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(binary)
        if found:
            return found

    unix_candidates = [
        Path("/usr/bin/google-chrome"),
        Path("/usr/bin/google-chrome-stable"),
        Path("/usr/bin/chromium"),
        Path("/usr/bin/chromium-browser"),
        Path("/snap/bin/chromium"),
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    ]
    for path in unix_candidates:
        if path.exists():
            return str(path)
    return None


def open_profile_for_setup(
    profile_dir: Path = DEFAULT_GMAIL_PROFILE_DIR,
    vpn_extension_path: str = "",
    log: Callable[[str], None] = print,
    start_url: str = "https://accounts.google.com",
    label: str = "Gmail",
) -> None:
    """Open a persistent Chromium profile directly (no Playwright/CDP flags) for 1x login."""
    profile_dir = Path(profile_dir)
    profile_dir.mkdir(parents=True, exist_ok=True)
    check_profile_lock(profile_dir, log=log)
    log(f"Membuka browser profil {label} (tanpa CDP) di: {profile_dir}")

    exe_path = _find_chrome_executable()
    if not exe_path:
        raise RuntimeError("Google Chrome tidak ditemukan di sistem maupun GoogleChromePortable.")

    cmd = [
        exe_path,
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if vpn_extension_path and Path(vpn_extension_path).exists():
        ext_path = str(Path(vpn_extension_path).resolve())
        cmd.extend([
            f"--disable-extensions-except={ext_path}",
            f"--load-extension={ext_path}",
        ])
    if start_url and start_url.strip():
        cmd.append(start_url.strip())

    log(f"Silakan login {label} di browser profil ini. Tutup browser jika sudah selesai.")
    proc = subprocess.Popen(cmd)
    proc.wait()
    log(f"Browser profil {label} ditutup.")


def open_domain_otp_profile_for_setup(
    profile_dir: Path = DEFAULT_DOMAIN_OTP_PROFILE_DIR,
    url: str = "",
    log: Callable[[str], None] = print,
) -> None:
    """Open the separate persistent Chromium profile dedicated to Domain Email OTP webmail."""
    target_url = (url or "").strip() or "https://mail.google.com"
    open_profile_for_setup(
        profile_dir=Path(profile_dir),
        vpn_extension_path="",
        log=log,
        start_url=target_url,
        label="OTP Domain Email",
    )


def _windows_anti_flicker_args() -> list[str]:
    """Disable DirectComposition/GPU compositing on Windows headed Chrome to stop Intel HD MPO flicker."""
    if sys.platform != "win32":
        return []
    return [
        "--disable-gpu",
        "--disable-direct-composition",
        "--disable-gpu-compositing",
    ]


def _launch_lightweight_browser(
    pw: Any,
    log: Callable[[str], None] = print,
    label: str = "Muse AI",
    headless: bool = False,
) -> Browser:
    """Launch a lightweight ephemeral Chromium/Chrome browser (zero Chrome profile folder bloat)."""
    launch_args = [
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if not headless:
        launch_args.extend(_windows_anti_flicker_args())
    if sys.platform != "win32":
        launch_args.append("--disable-dev-shm-usage")
    common_kwargs: dict[str, Any] = {
        "headless": headless,
        "args": launch_args,
        "ignore_default_args": ["--enable-automation"],
    }
    try:
        log(f"[{label}] Meluncurkan Playwright ringan (channel='chrome', headless={headless}, tanpa profil disk)...")
        return pw.chromium.launch(channel="chrome", **common_kwargs)
    except Exception as chrome_exc:
        log(f"[{label}] channel='chrome' tidak tersedia ({chrome_exc}); fallback ke Chromium bawaan Playwright...")
        return pw.chromium.launch(**common_kwargs)


def _launch_persistent_browser(
    pw: Any,
    profile_dir: Path,
    vpn_extension_path: str = "",
    log: Callable[[str], None] = print,
    label: str = "Gmail OTP",
    headless: bool = False,
) -> BrowserContext:
    """Launch persistent Chromium/Chrome context (used ONLY for the dedicated Gmail OTP profile)."""
    profile_dir.mkdir(parents=True, exist_ok=True)
    launch_args = [
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if not headless:
        launch_args.extend(_windows_anti_flicker_args())
    if sys.platform != "win32":
        launch_args.append("--disable-dev-shm-usage")
    if vpn_extension_path and Path(vpn_extension_path).exists():
        ext_path = str(Path(vpn_extension_path).resolve())
        launch_args.extend([
            f"--disable-extensions-except={ext_path}",
            f"--load-extension={ext_path}",
        ])

    common_kwargs: dict[str, Any] = {
        "user_data_dir": str(profile_dir),
        "headless": headless,
        "args": launch_args,
        "ignore_default_args": ["--enable-automation"],
        "no_viewport": True,
    }
    try:
        log(f"[{label}] Meluncurkan Playwright persistent (channel='chrome') di: {profile_dir.name}")
        return pw.chromium.launch_persistent_context(channel="chrome", **common_kwargs)
    except Exception as chrome_exc:
        log(f"[{label}] channel='chrome' tidak tersedia ({chrome_exc}); fallback ke Chromium bawaan Playwright...")
        return pw.chromium.launch_persistent_context(**common_kwargs)


def _sync_context_cookies_quietly(
    context: Any,
    session_file: Path,
    cookies_file: Optional[Path] = None,
) -> bool:
    """Refresh cookies via pure CDP `context.cookies()` (never `storage_state()`) to avoid window flicker."""
    try:
        cookies = context.cookies()
        origins: list[Any] = []
        if session_file.exists():
            try:
                existing = json.loads(session_file.read_text(encoding="utf-8"))
                if isinstance(existing, dict) and isinstance(existing.get("origins"), list):
                    origins = existing["origins"]
            except Exception:
                origins = []
        session_file.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = session_file.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps({"cookies": cookies, "origins": origins}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        tmp_path.replace(session_file)
        if cookies_file is not None:
            _export_cookies_safely(session_file, cookies_file, log=lambda _: None)
        return True
    except Exception:
        return False


def open_saved_muse_session(
    account_id_or_path: str | Path,
    muse_url: str = "https://muse.ai",
    label: str = "",
    log: Callable[[str], None] = print,
    registry_file: Optional[Path] = None,
) -> None:
    """
    Open a saved Muse AI account using its lightweight `storage_state` JSON file.
    Periodically refreshes cookies quietly via pure CDP while open (zero window flicker).
    """
    session_file, resolved_label = _resolve_session_path(account_id_or_path, registry_file=registry_file)
    cookies_file = COOKIES_DIR / f"{session_file.stem}_cookies.json"
    display_label = label or resolved_label
    if not session_file.exists():
        raise FileNotFoundError(
            f"File session JSON belum ditemukan untuk '{display_label}': {session_file}"
        )

    log(f"Membuka sesi Muse AI ringan: {display_label} ({session_file.name})...")
    with sync_playwright() as pw:
        browser = _launch_lightweight_browser(pw, log=log, label=display_label)
        try:
            context = browser.new_context(storage_state=str(session_file), no_viewport=True)
            page = context.new_page()
            page.goto(muse_url or "https://muse.ai", wait_until="domcontentloaded")
            log(f"[{display_label}] Siap digunakan! Tutup jendela browser jika sudah selesai.")

            last_sync = time.time()
            while _is_context_alive(context):
                active_page = next((p for p in getattr(context, "pages", []) if not p.is_closed()), None)
                if active_page is not None:
                    try:
                        active_page.wait_for_timeout(1000)
                    except Exception:
                        time.sleep(0.5)
                else:
                    time.sleep(0.5)
                if time.time() - last_sync >= 60:
                    _sync_context_cookies_quietly(context, session_file, cookies_file)
                    last_sync = time.time()
            _export_cookies_safely(session_file, cookies_file, log=lambda _: None)
            log(f"[{display_label}] Jendela browser ditutup.")
        finally:
            try:
                browser.close()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Human-Paced Playwright Interaction Helpers
# ---------------------------------------------------------------------------


def _human_pause(min_sec: float = 0.35, max_sec: float = 0.95) -> None:
    """Sleep for a small randomized human-like interval."""
    time.sleep(random.uniform(min_sec, max_sec))


def _smooth_move_to_locator(page: Any, locator: Any) -> None:
    """
    Best-effort quadratic Bezier curved mouse glide to a slightly randomized point inside
    `locator`'s bounding box, with occasional subtle micro-scroll and natural hover pause.
    Safely no-ops on mocked locators or elements without numeric bounding boxes.
    """
    try:
        box = locator.bounding_box(timeout=800)
        if not isinstance(box, dict):
            return
        x = box.get("x")
        y = box.get("y")
        w = box.get("width")
        h = box.get("height")
        if not all(isinstance(v, (int, float)) for v in (x, y, w, h)):
            return
        if w <= 0 or h <= 0:
            return

        # Occasional subtle micro-scroll (~25% chance) like a human scanning the page
        if random.random() < 0.25:
            try:
                page.mouse.wheel(0, random.randint(-70, 95))
                time.sleep(random.uniform(0.06, 0.14))
            except Exception:
                pass

        tx = int(round(float(x) + float(w) * random.uniform(0.28, 0.72)))
        ty = int(round(float(y) + float(h) * random.uniform(0.28, 0.72)))
        last_pos = getattr(page, "_last_mouse_pos", None)
        if not (isinstance(last_pos, tuple) and len(last_pos) == 2):
            last_pos = (max(10, tx + random.randint(-260, 260)), max(10, ty + random.randint(-180, 180)))

        pts = _interpolate_cursor_points(last_pos, (tx, ty), steps=random.randint(8, 14))
        for px, py in pts:
            page.mouse.move(px, py)
            time.sleep(random.uniform(0.008, 0.022))
        try:
            setattr(page, "_last_mouse_pos", (tx, ty))
        except Exception:
            pass
        time.sleep(random.uniform(0.08, 0.24))
    except Exception:
        pass


def _human_click(page: Any, locator: Any, timeout_ms: int = 3000) -> None:
    """Smoothly glide mouse along a curved path to `locator`, click it, and pause briefly."""
    _smooth_move_to_locator(page, locator)
    locator.click(timeout=timeout_ms)
    _human_pause(0.18, 0.45)


def _human_type(page: Any, locator: Any, value: str, timeout_ms: int = 3000) -> None:
    """
    Smoothly glide to `locator`, focus it, clear existing text, and type with variable
    per-character human cadence (slight jitter + micro-pauses on punctuation), falling back to `fill()`.
    """
    _smooth_move_to_locator(page, locator)
    try:
        locator.click(timeout=timeout_ms)
    except Exception:
        pass
    try:
        locator.fill("", timeout=timeout_ms)
    except Exception:
        pass

    typed_seq = False
    press_seq = getattr(locator, "press_sequentially", None)
    if callable(press_seq):
        try:
            # Type in small variable-cadence chunks/characters for non-uniform human rhythm
            for ch in value:
                press_seq(ch, delay=random.randint(35, 95), timeout=max(timeout_ms, 2500))
                if ch in ("@", ".", " ", "-", "_"):
                    time.sleep(random.uniform(0.08, 0.19))
                elif random.random() < 0.15:
                    time.sleep(random.uniform(0.05, 0.13))
            typed_seq = True
        except TypeError:
            try:
                press_seq(value, delay=random.randint(45, 95))
                typed_seq = True
            except Exception:
                typed_seq = False
        except Exception:
            typed_seq = False

    if not typed_seq:
        locator.fill(value, timeout=timeout_ms)
    _human_pause(0.18, 0.42)


def _try_type_first(page: Any, selectors: list[str], value: str, timeout_ms: int = 3000) -> bool:
    """Try typing into the first matching visible selector with natural human pacing."""
    if not value:
        return False
    for idx, raw_sel in enumerate(selectors):
        sel = _normalize_selector(raw_sel)
        per_timeout = timeout_ms if idx == 0 else min(timeout_ms, 1500)
        try:
            loc = page.locator(sel).first
            loc.wait_for(state="visible", timeout=per_timeout)
            _human_type(page, loc, value, timeout_ms=per_timeout)
            return True
        except Exception:
            continue
    return False


def _try_click_first(page: Any, selectors: list[str], timeout_ms: int = 3000) -> bool:
    """Try clicking the first matching visible selector with natural mouse movement & pacing."""
    for idx, raw_sel in enumerate(selectors):
        sel = _normalize_selector(raw_sel)
        per_timeout = timeout_ms if idx == 0 else min(timeout_ms, 1500)
        try:
            loc = page.locator(sel).first
            loc.wait_for(state="visible", timeout=per_timeout)
            _human_click(page, loc, timeout_ms=per_timeout)
            return True
        except Exception:
            continue
    return False


def _wait_for_any_text(
    page: Any,
    phrases: list[str],
    timeout_sec: int = 15,
    poll_interval: float = 0.5,
) -> Optional[str]:
    """Poll document.body.innerText (case-insensitive) until any phrase appears."""
    lowered = [p.lower() for p in phrases if p]
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            matched = page.evaluate(
                """(phrases) => {
                    const txt = ((document.body && document.body.innerText) || '').toLowerCase();
                    for (const p of phrases) {
                        if (txt.includes(p)) return p;
                    }
                    return null;
                }""",
                lowered,
            )
            if matched:
                return str(matched)
        except Exception:
            pass
        time.sleep(poll_interval)
    return None


def _select_radix_dob(page: Any, field_name: str, value: str, log: Callable[[str], None] = print) -> bool:
    """
    Click Radix combobox `button[role="combobox"][aria-label=...]` and pick exact `[role="option"]`.

    Uses Playwright's native `get_by_role("option", name=value, exact=True)` which automatically
    scrolls the option into view and dispatches real pointer/mouse events, with JS fallback
    and combobox label verification.
    """
    trigger_sel = f'button[role="combobox"][aria-label="{field_name}"]'
    try:
        trigger = page.locator(trigger_sel).first
        trigger.wait_for(state="visible", timeout=4000)
        trigger.click(timeout=3000)

        try:
            page.locator('[role="listbox"], [role="option"]').first.wait_for(state="visible", timeout=3000)
        except Exception:
            time.sleep(0.25)

        clicked = False
        try:
            option = page.get_by_role("option", name=value, exact=True).first
            option.click(timeout=3000)
            clicked = True
        except Exception:
            clicked = False

        if not clicked:
            js_clicked = page.evaluate(
                """(target) => {
                    const roots = [document.querySelector('[role="listbox"]'), document].filter(Boolean);
                    for (const root of roots) {
                        const els = root.querySelectorAll('[role="option"], li, div[data-value]');
                        for (const el of els) {
                            if ((el.textContent || '').trim() === target) {
                                el.scrollIntoView({block: 'center'});
                                for (const evtName of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click']) {
                                    el.dispatchEvent(new MouseEvent(evtName, { bubbles: true, cancelable: true, view: window }));
                                }
                                el.click();
                                return true;
                            }
                        }
                    }
                    return false;
                }""",
                value,
            )
            if not js_clicked:
                log(f"Gagal menemukan opsi {field_name}: {value}")
                return False

        time.sleep(0.2)
        current_text = page.evaluate(
            """(sel) => {
                const btn = document.querySelector(sel);
                return btn ? (btn.textContent || '').trim() : '';
            }""",
            trigger_sel,
        )
        if current_text and value.lower() in str(current_text).lower():
            log(f"Berhasil memilih {field_name}: {value}")
            _human_pause(0.25, 0.55)
            return True

        log(f"Opsi {field_name} diklik ({value}), teks combobox saat ini: '{current_text}'")
        return True
    except Exception as exc:
        log(f"Gagal memilih {field_name} ({value}): {exc}")
        return False


_GMAIL_DELETE_SELECTORS = [
    'div[role="button"][act="10"]',
    'div[act="10"][title="Delete"]',
    'div[act="10"][title="Hapus"]',
    'div[act="10"]',
    '[role="button"][title="Delete"]',
    '[role="button"][title="Hapus"]',
    '[role="button"][aria-label="Delete"]',
    '[role="button"][data-tooltip="Delete"]',
    '[role="button"][aria-label="Hapus"]',
    '[role="button"][data-tooltip="Hapus"]',
    'button[aria-label="Delete"]',
    'button[aria-label="Hapus"]',
    'div[aria-label="Delete"]',
    'div[data-tooltip="Delete"]',
    'div[aria-label="Hapus"]',
    'div[data-tooltip="Hapus"]',
]


def _click_visible_gmail_delete_button(gmail_page: Any, timeout_ms: int = 2500) -> Optional[str]:
    """
    Click the FIRST *actually visible* Gmail Delete/Trash button (skipping hidden inbox toolbar
    buttons that share `aria-label="Delete"` / `act="10"` with 0x0 rect in Gmail's SPA DOM).
    Verified live DOM in Thread View: `div[role="button"][act="10"][title="Delete"]`.
    """
    for sel in _GMAIL_DELETE_SELECTORS:
        try:
            loc = gmail_page.locator(sel)
            count = loc.count()
            for idx in range(min(count, 8)):
                item = loc.nth(idx)
                try:
                    if item.is_visible(timeout=250):
                        item.click(timeout=timeout_ms)
                        return sel
                except Exception:
                    continue
        except Exception:
            continue

    # JS fallback: find any visible Delete/Trash button by bounding box & dispatch real mouse events
    try:
        js_hit = gmail_page.evaluate(
            """(selectors) => {
                for (const sel of selectors) {
                    const els = document.querySelectorAll(sel);
                    for (const el of els) {
                        const rect = el.getBoundingClientRect();
                        const style = window.getComputedStyle(el);
                        if (
                            rect.width > 0 &&
                            rect.height > 0 &&
                            style.display !== 'none' &&
                            style.visibility !== 'hidden' &&
                            style.opacity !== '0'
                        ) {
                            for (const evt of ['mousedown', 'mouseup', 'click']) {
                                el.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window }));
                            }
                            return sel + ' (js)';
                        }
                    }
                }
                return null;
            }""",
            _GMAIL_DELETE_SELECTORS,
        )
        if js_hit:
            return str(js_hit)
    except Exception:
        pass
    return None


def _verify_gmail_deleted(gmail_page: Any, timeout_sec: float = 5.0) -> bool:
    """
    Verify that Gmail actually deleted the email:
      - Toast 'moved to trash' / 'dipindahkan ke sampah' appeared, OR
      - Thread View's 'Back to Inbox' (`div[act="19"]`) disappeared AND inbox list (`tr.zA`) is visible.
    """
    deadline = time.time() + timeout_sec
    toast_phrases = (
        "moved to trash",
        "dipindahkan ke sampah",
        "conversation moved to trash",
        "percakapan dipindahkan ke sampah",
    )
    while time.time() < deadline:
        try:
            body_lower = str(
                gmail_page.evaluate("() => ((document.body && document.body.innerText) || '').toLowerCase()") or ""
            )
            if any(p in body_lower for p in toast_phrases):
                return True
        except Exception:
            pass
        try:
            back_btn = gmail_page.locator('div[act="19"]')
            in_thread = False
            for idx in range(min(back_btn.count(), 4)):
                try:
                    if back_btn.nth(idx).is_visible(timeout=150):
                        in_thread = True
                        break
                except Exception:
                    continue
            if not in_thread and gmail_page.locator("tr.zA").first.is_visible(timeout=300):
                return True
        except Exception:
            pass
        time.sleep(0.35)
    return False


def _pick_best_otp_inbox_row_index(gmail_page: Any, max_rows: int = 6) -> int:
    """
    Scan the top `max_rows` inbox rows (`tr.zA`) and return the index of the most likely OTP email
    (prioritizing rows mentioning 'confirmation code', 'security code', 'verification code', or 'kode'
    so Meta notification emails like 'Did you just remove/add an email address?' at row 0 don't block OTP).
    Returns 0 if no specific OTP row is matched.
    """
    try:
        idx = gmail_page.evaluate(
            """(limit) => {
                const rows = Array.from(document.querySelectorAll('tr.zA')).slice(0, limit);
                const strong = ['confirmation code', 'security code', 'verification code', 'kode konfirmasi', 'kode keamanan', 'kode verifikasi', 'one-time code', 'sign-up code', 'login code'];
                const ignore = ['did you just remove', 'did you just add', 'important information about your meta', 'action needed on your meta'];
                for (let i = 0; i < rows.length; i++) {
                    const txt = (rows[i].innerText || '').toLowerCase();
                    if (strong.some(k => txt.includes(k))) return i;
                }
                for (let i = 0; i < rows.length; i++) {
                    const txt = (rows[i].innerText || '').toLowerCase();
                    if ((txt.includes('code') || txt.includes('kode')) && !ignore.some(k => txt.includes(k))) return i;
                }
                return 0;
            }""",
            max_rows,
        )
        if isinstance(idx, int) and idx >= 0:
            return idx
    except Exception:
        pass
    return 0


def _delete_current_gmail_message(
    gmail_page: Any,
    log: Callable[[str], None] = print,
    fallback_row_index: int = 0,
) -> bool:
    """
    Reliably delete the currently opened OTP email/thread in Gmail (EN & ID UI, works even when
    Gmail keyboard shortcuts are OFF):
      1. Click the visible thread toolbar Delete button (`div[role="button"][act="10"]` / `title="Delete"`)
         and verify deletion (toast or Back-to-Inbox disappeared).
      2. Fallback: go back to `#inbox`, tick the target row checkbox (`tr.zA [role="checkbox"]`),
         and click the visible inbox toolbar Delete button.
    """
    method = _click_visible_gmail_delete_button(gmail_page, timeout_ms=2500)
    if method and _verify_gmail_deleted(gmail_page, timeout_sec=5.0):
        log(f"[Gmail] Email OTP berhasil dihapus via toolbar thread ({method}).")
        return True

    # Fallback: Inbox row checkbox -> visible toolbar Delete button
    log("[Gmail] Info: Tombol hapus di thread belum terkonfirmasi; mencoba fallback hapus via checkbox inbox...")
    try:
        gmail_page.goto("https://mail.google.com/mail/u/0/#inbox", wait_until="domcontentloaded")
        target_row = gmail_page.locator("tr.zA").nth(fallback_row_index)
        target_row.wait_for(state="visible", timeout=8000)

        checkbox_clicked = False
        for cb_sel in ('[role="checkbox"]', 'div[role="checkbox"]', 'td.oZ-x3 div'):
            try:
                cb = target_row.locator(cb_sel).first
                if cb.is_visible(timeout=1500):
                    cb.click(timeout=2500)
                    checkbox_clicked = True
                    break
            except Exception:
                continue

        if checkbox_clicked:
            time.sleep(0.5)
            fb_method = _click_visible_gmail_delete_button(gmail_page, timeout_ms=2500)
            if fb_method:
                if _verify_gmail_deleted(gmail_page, timeout_sec=5.0):
                    log(f"[Gmail] Email OTP berhasil dihapus via fallback checkbox inbox ({fb_method}).")
                    return True
                log(f"[Gmail] Tombol hapus fallback inbox diklik ({fb_method}).")
                return True
    except Exception as exc:
        log(f"[Gmail] Info: Fallback hapus checkbox inbox gagal ({exc}).")

    log("[Gmail] PERINGATAN: Email OTP gagal dipastikan terhapus dari Gmail.")
    return False


def fetch_latest_otp_from_gmail(
    gmail_context: Any,
    log: Callable[[str], None] = print,
    timeout_sec: int = 60,
    exclude_otps: Optional[set[str]] = None,
    inbox_url: str = "https://mail.google.com/mail/u/0/#inbox",
    source_label: str = "Gmail",
) -> Optional[str]:
    """
    Fetch the latest 6-digit OTP from a dedicated persistent Chromium context
    (either the Gmail OTP profile or the separate Domain Email OTP profile).
    """
    excluded = {str(x).strip() for x in (exclude_otps or set()) if str(x).strip()}
    target_url = (inbox_url or "").strip() or "https://mail.google.com/mail/u/0/#inbox"
    is_gmail_inbox = "mail.google.com" in target_url.lower()

    log(f"Menunggu 3 detik agar email OTP masuk ke {source_label} (profil terpisah)...")
    time.sleep(3)
    log(f"Membuka Inbox {source_label} ({target_url}) di profil terpisah untuk mengambil OTP...")

    open_pages = [p for p in getattr(gmail_context, "pages", []) if not p.is_closed()]
    gmail_page = open_pages[0] if open_pages else gmail_context.new_page()

    gmail_page.goto(target_url, wait_until="domcontentloaded")
    if is_gmail_inbox:
        gmail_page.locator('div[role="main"]').first.wait_for(state="visible", timeout=20000)

    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            if is_gmail_inbox:
                gmail_page.locator("tr.zA").first.wait_for(state="visible", timeout=6000)
                row_idx = _pick_best_otp_inbox_row_index(gmail_page, max_rows=6)
                target_row = gmail_page.locator("tr.zA").nth(row_idx)
                target_row.click(timeout=3000)

                try:
                    gmail_page.locator("div.a3s.aiL, div.adn, div.gs").first.wait_for(state="visible", timeout=4000)
                except Exception:
                    time.sleep(1)

                # Prefer `div.a3s.aiL` (exact message body) and take the LAST (newest) message in Conversation View
                body_text = gmail_page.evaluate(
                    """() => {
                        const bodies = document.querySelectorAll('div.a3s.aiL');
                        if (bodies.length > 0) {
                            return (bodies[bodies.length - 1].innerText || bodies[bodies.length - 1].textContent || '');
                        }
                        const msgs = document.querySelectorAll('div.adn, div.gs');
                        if (msgs.length > 0) {
                            return (msgs[msgs.length - 1].innerText || msgs[msgs.length - 1].textContent || '');
                        }
                        return '';
                    }"""
                )
                if body_text:
                    match = re.search(r"\b(\d{6})\b", str(body_text))
                    if match:
                        otp = match.group(1)
                        if otp in excluded:
                            log(f"[{source_label}] OTP lama ({otp}) terdeteksi di baris #{row_idx + 1} — menghapus email lama lalu menunggu OTP baru...")
                            _delete_current_gmail_message(gmail_page, log=log, fallback_row_index=row_idx)
                            time.sleep(3)
                            gmail_page.goto(target_url, wait_until="domcontentloaded")
                            continue

                        log(f"[{source_label}] OTP ditemukan: {otp} (baris #{row_idx + 1}). Menghapus email OTP agar tidak menumpuk...")
                        _delete_current_gmail_message(gmail_page, log=log, fallback_row_index=row_idx)
                        time.sleep(0.4)
                        return otp
            else:
                # Generic webmail fallback for custom domain OTP Chromium profile
                time.sleep(2)
                body_text = gmail_page.evaluate(
                    "() => (document.body && (document.body.innerText || document.body.textContent)) || ''"
                )
                if body_text:
                    matches = re.findall(r"\b(\d{6})\b", str(body_text))
                    for otp in matches:
                        if otp not in excluded:
                            log(f"[{source_label}] OTP 6 digit ditemukan: {otp}")
                            return otp
        except Exception:
            pass

        log(f"OTP belum ditemukan di {source_label}, menunggu 3 detik lalu reload inbox...")
        time.sleep(3)
        gmail_page.goto(target_url, wait_until="domcontentloaded")

    log(f"Timeout menunggu OTP di {source_label}.")
    return None


def _open_muse_settings(page: Any, log: Callable[[str], None] = print) -> bool:
    """
    Open the Muse AI Settings dialog using the verified 2-step dock interaction:
      1. Click bottom-left dock button `button[data-testid="hatch-dock-more"]` (aria-label="Settings")
      2. Click `[role="menuitem"]:has-text("Settings")` (or localized equivalent)
      3. Wait for `[role="dialog"], [aria-modal="true"]` to appear.
    Retries once (with Escape dismiss) if the dock menu settled without showing Settings.
    """
    dock_selectors = [
        'button[data-testid="hatch-dock-more"]',
        '[data-testid="hatch-dock-more"]',
        'button[aria-label="Settings"]',
        'button[aria-label="More"]',
        'button[aria-label*="Settings" i]',
    ]
    menu_item_selectors = [
        '[role="menuitem"]:has-text("Settings")',
        '[role="menu"] button:has-text("Settings")',
        '[role="menu"] div:has-text("Settings")',
        '[role="menuitem"]:has-text("設定")',
        '[role="menuitem"]:has-text("设置")',
        'button:has-text("Settings")',
        'a:has-text("Settings")',
    ]

    for attempt in range(1, 3):
        # Already open?
        try:
            if page.locator('[role="dialog"], [aria-modal="true"]').first.is_visible(timeout=500):
                return True
        except Exception:
            pass

        log(f"Membuka menu pojok kiri bawah (hatch-dock-more) -> Settings (percobaan {attempt}/2)...")
        dock_clicked = _try_click_first(page, dock_selectors, timeout_ms=8000)
        if not dock_clicked:
            log("PERINGATAN: Tombol dock menu ([data-testid='hatch-dock-more']) tidak ditemukan.")
            time.sleep(1)
            continue

        time.sleep(0.5)
        menu_clicked = _try_click_first(page, menu_item_selectors, timeout_ms=4000)
        if menu_clicked:
            try:
                page.locator('[role="dialog"], [aria-modal="true"]').first.wait_for(state="visible", timeout=6000)
                log("Dialog Settings Muse AI berhasil terbuka.")
                return True
            except Exception:
                log("Menu Settings diklik, menunggu tampilan Settings...")
                time.sleep(1.0)
                return True

        # Retry once after dismissing stale menu (per muse4ai verified dock settle quirk)
        try:
            page.keyboard.press("Escape")
        except Exception:
            pass
        time.sleep(0.5)

    log("PERINGATAN: Gagal membuka dialog Settings Muse AI.")
    return False


def _wait_for_muse_chat_ready(page: Any, timeout_sec: int = 60, log: Callable[[str], None] = print) -> bool:
    """Wait until Muse AI logged-in chat shell is ready (`hatch-dock-more` or `textarea`)."""
    deadline = time.time() + timeout_sec
    last_status_log = 0.0
    while time.time() < deadline:
        try:
            if page.locator('[data-testid="hatch-dock-more"], textarea[placeholder="Message"], textarea').first.is_visible(timeout=500):
                return True
        except Exception:
            pass

        # Handle late disclosure redirect if it appears while waiting
        try:
            cur_url = (page.url or "").lower()
            if "/access/disclosure" in cur_url:
                if _try_click_first(
                    page,
                    ['button:has-text("Continue")', 'button:has-text("Lanjutkan")', '[role="button"]:has-text("Continue")'],
                    timeout_ms=2000,
                ):
                    log("Tombol Continue pada /access/disclosure diklik saat menunggu setup.")
                    time.sleep(1.5)
                    continue
        except Exception:
            pass

        now = time.time()
        if now - last_status_log >= 5.0:
            try:
                cur_url = page.url or ""
                body_snippet = page.evaluate("() => ((document.body && document.body.innerText) || '').slice(0, 120)")
                if "setting up muse" in str(body_snippet).lower():
                    log(f"Masih di layar 'Setting up Muse' ({cur_url}), menunggu selesai...")
                else:
                    log(f"Menunggu halaman chat Muse AI siap (URL: {cur_url})...")
            except Exception:
                pass
            last_status_log = now
        time.sleep(0.5)
    return False


def _wait_for_post_signup_transition(
    page: Any,
    log: Callable[[str], None] = print,
    timeout_sec: int = 35,
) -> str:
    """
    Wait after clicking Confirm on 'Finish creating your account' (which shows 'Creating account...'
    for ~10-20s) until Muse transitions to one of:
      - 'disclosure' (/access/disclosure or 'Get started with Muse')
      - 'setup' (activation_view=setup or 'Setting up Muse')
      - 'chat' (hatch-dock-more or textarea visible)
      - 'waitlist' ('waiting list' / 'waitlist' / 'daftar tunggu')
      - 'unknown' on timeout.
    """
    deadline = time.time() + timeout_sec
    last_log = 0.0
    while time.time() < deadline:
        try:
            cur_url = (page.url or "").lower()
            if "/access/disclosure" in cur_url:
                log(f"Transisi terdeteksi: halaman Disclosure ({page.url}).")
                return "disclosure"
            if "activation_view=setup" in cur_url:
                log(f"Transisi terdeteksi: halaman Setup/Chat ({page.url}).")
                return "setup"

            body_lower = str(
                page.evaluate("() => ((document.body && document.body.innerText) || '').toLowerCase()") or ""
            )
            if "get started with muse" in body_lower:
                log(f"Transisi terdeteksi: 'Get started with Muse' ({page.url}).")
                return "disclosure"
            if "setting up muse" in body_lower:
                log(f"Transisi terdeteksi: 'Setting up Muse' ({page.url}).")
                return "setup"
            if any(w in body_lower for w in ("waiting list", "waitlist", "daftar tunggu")):
                log(f"Status Waiting List terdeteksi ({page.url}).")
                return "waitlist"

            if page.locator('[data-testid="hatch-dock-more"], textarea[placeholder="Message"]').first.is_visible(timeout=300):
                log(f"Transisi terdeteksi: langsung masuk Chat Muse AI ({page.url}).")
                return "chat"

            now = time.time()
            if now - last_log >= 5.0:
                if "creating account" in body_lower:
                    log("Masih memproses 'Creating account...' — menunggu halaman berikutnya...")
                else:
                    log(f"Menunggu transisi setelah daftar (URL: {page.url})...")
                last_log = now
        except Exception:
            pass
        time.sleep(0.5)
    return "unknown"


def _complete_muse_onboarding(page: Any, log: Callable[[str], None] = print, timeout_sec: int = 60) -> bool:
    """
    Complete Muse post-signup onboarding screens:
      1. 'Get started with Muse' (/access/disclosure) -> click Continue -> wait for 'Continuing...' to finish
      2. 'Setting up Muse' (?activation_view=setup) -> wait until chat shell (`hatch-dock-more`) is ready.
    """
    cur_url = (page.url or "").lower()
    on_disclosure = "/access/disclosure" in cur_url
    if not on_disclosure:
        try:
            body_lower = str(
                page.evaluate("() => ((document.body && document.body.innerText) || '').toLowerCase()") or ""
            )
            on_disclosure = "get started with muse" in body_lower
        except Exception:
            on_disclosure = False

    if on_disclosure:
        log(f"Halaman 'Get started with Muse' terdeteksi ({page.url}). Mengklik Continue...")
        if _try_click_first(
            page,
            ['button:has-text("Continue")', 'button:has-text("Lanjutkan")', '[role="button"]:has-text("Continue")'],
            timeout_ms=8000,
        ):
            log("Tombol Continue pada disclosure diklik. Menunggu 'Continuing...' selesai...")
            # Wait up to 15s for URL to leave /access/disclosure
            leave_deadline = time.time() + 15
            while time.time() < leave_deadline:
                try:
                    if "/access/disclosure" not in (page.url or "").lower():
                        break
                except Exception:
                    break
                time.sleep(0.5)
            log(f"Berpindah ke: {page.url}")
    else:
        # Still try quick Continue click if a disclosure modal/screen appears right now
        if _try_click_first(
            page,
            ['button:has-text("Continue")', 'button:has-text("Lanjutkan")'],
            timeout_ms=2500,
        ):
            log("Tombol Continue pada layar onboarding diklik.")
            time.sleep(1.5)

    log("Menunggu 'Setting up Muse' selesai hingga halaman chat siap (tombol dock / textarea)...")
    ready = _wait_for_muse_chat_ready(page, timeout_sec=timeout_sec, log=log)
    if ready:
        log(f"Halaman chat Muse AI sudah siap ({page.url}).")
    else:
        log(f"PERINGATAN: Chat Muse AI belum terdeteksi penuh dalam {timeout_sec} detik (URL: {page.url}).")
    return ready


def _redeem_invite_code(page: Any, referral_code: str, log: Callable[[str], None] = print) -> bool:
    """
    Redeem a 6-character invite code inside Muse Settings -> General -> Redeem invite code.
    Handles skeleton loading, `<div role="button">` row, multi-dialog stacking (targets the
    'Redeem a code' dialog, never Settings radio inputs), progressive 6-box / single `input-otp`
    code entry with real keyboard events + Confirm-enabled verification, and closing 'You're in'.
    """
    code = referral_code.strip().upper()
    if not code:
        return False

    log(f"Fase 3A: Settings -> General -> Redeem invite code ({code})...")
    if not _open_muse_settings(page, log=log):
        log("PERINGATAN: Dialog Settings gagal dibuka untuk Redeem invite code.")
        return False

    # Wait for Settings -> General skeleton loader to finish rendering Usage / Redeem invite code
    general_state = _wait_for_any_text(
        page,
        ["redeem invite code", "additional tokens"],
        timeout_sec=10,
    )
    if general_state == "additional tokens":
        try:
            has_redeem = page.locator('[role="dialog"] :has-text("Redeem invite code")').first.is_visible(timeout=500)
        except Exception:
            has_redeem = False
        if not has_redeem:
            log("Info: 'Additional tokens' sudah aktif dan tombol 'Redeem invite code' tidak ada (sudah di-redeem).")
            return True

    redeem_clicked = _try_click_first(
        page,
        [
            '[role="dialog"] [role="button"]:has-text("Redeem invite code")',
            '[role="dialog"] button:has-text("Redeem invite code")',
            '[role="button"]:has-text("Redeem invite code")',
            'button:has-text("Redeem invite code")',
            'text="Redeem invite code"',
        ],
        timeout_ms=6000,
    )
    if not redeem_clicked:
        log("PERINGATAN: Tombol 'Redeem invite code' tidak ditemukan di Settings.")
        return False

    log("Tombol 'Redeem invite code' diklik. Menunggu modal 'Redeem a code' & input kode selesai memuat...")
    _wait_for_any_text(page, ["redeem a code", "enter the invite code"], timeout_sec=10)

    redeem_dialog_sel = '[role="dialog"]:has-text("Redeem a code")'
    input_sel = 'input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="file"])'

    def _get_redeem_dialog() -> Any:
        d = page.locator(redeem_dialog_sel).last
        if d.count() > 0:
            return d
        return page.locator('[role="dialog"], [aria-modal="true"]').last

    def _is_confirm_enabled(dlg_loc: Any) -> bool:
        try:
            btn = dlg_loc.locator('button:has-text("Confirm"), button[type="submit"], button:has-text("Redeem")').first
            if btn.count() == 0:
                return False
            if btn.is_disabled():
                return False
            if (btn.get_attribute("aria-disabled") or "").strip().lower() == "true":
                return False
            return True
        except Exception:
            return False

    # Wait up to 8s for skeleton to finish and actual code input(s) to mount in DOM
    dlg = _get_redeem_dialog()
    code_inputs = dlg.locator(input_sel)
    mount_deadline = time.time() + 8.0
    input_count = 0
    while time.time() < mount_deadline:
        dlg = _get_redeem_dialog()
        code_inputs = dlg.locator(input_sel)
        try:
            input_count = code_inputs.count()
        except Exception:
            input_count = 0
        if input_count > 0:
            break
        # Also check page-level input-otp in case portal lacks role="dialog"
        try:
            otp_global = page.locator('input[data-input-otp="true"], input[autocomplete="one-time-code"], input[maxlength="6"]')
            if otp_global.count() > 0:
                code_inputs = otp_global
                input_count = otp_global.count()
                break
        except Exception:
            pass
        time.sleep(0.35)

    time.sleep(0.4)
    log(f"Modal 'Redeem a code' siap (jumlah input kode terdeteksi: {input_count}).")

    typed_ref = False
    try:
        if input_count >= 6:
            # Strategy 1: 6 separate single-char input boxes (R N N U 1 I)
            first_box = code_inputs.first
            try:
                first_box.click(timeout=3000, force=True)
            except Exception:
                pass
            time.sleep(0.15)
            for idx, ch in enumerate(code[:input_count]):
                box = code_inputs.nth(idx)
                try:
                    box.click(timeout=1500, force=True)
                    box.fill(ch, timeout=1500)
                except Exception:
                    try:
                        box.focus(timeout=1500)
                    except Exception:
                        pass
                    page.keyboard.type(ch, delay=50)
            time.sleep(0.3)
            if not _is_confirm_enabled(dlg):
                # Retry typing sequentially from box 0 via real keyboard events
                try:
                    first_box.click(timeout=2000, force=True)
                    page.keyboard.press("Control+A")
                    page.keyboard.press("Backspace")
                    page.keyboard.type(code, delay=65)
                except Exception:
                    pass
            typed_ref = True

        elif input_count >= 1:
            # Strategy 2: Single overlaid `input-otp` / text input (standard in Muse/Radix)
            inp = code_inputs.first
            # Attempt 2A: focus + real keyboard typing (triggers React input-otp keydown/input/selection handlers)
            try:
                inp.focus(timeout=2500)
            except Exception:
                pass
            try:
                inp.click(timeout=2500, force=True)
            except Exception:
                pass
            time.sleep(0.15)
            try:
                page.keyboard.press("Control+A")
                page.keyboard.press("Backspace")
                page.keyboard.type(code, delay=random.randint(60, 115))
            except Exception:
                pass
            time.sleep(0.35)

            # Verify whether value entered or Confirm enabled
            entered_ok = _is_confirm_enabled(dlg)
            if not entered_ok:
                try:
                    val = (inp.input_value(timeout=1000) or "").strip().upper()
                    entered_ok = val == code
                except Exception:
                    entered_ok = False

            # Attempt 2B: Playwright fill()
            if not entered_ok:
                log("Info: Mencoba metode fill() untuk input kode referral...")
                try:
                    inp.fill(code, timeout=3000)
                    time.sleep(0.35)
                    entered_ok = _is_confirm_enabled(dlg)
                except Exception:
                    pass

            # Attempt 2C: React native value setter + InputEvent dispatch via JS
            if not entered_ok:
                log("Info: Mencoba metode JS native value setter untuk input kode referral...")
                try:
                    inp.evaluate(
                        """(el, val) => {
                            el.focus();
                            const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                            setter.call(el, val);
                            el.dispatchEvent(new Event('input', { bubbles: true }));
                            el.dispatchEvent(new Event('change', { bubbles: true }));
                        }""",
                        code,
                    )
                    time.sleep(0.35)
                except Exception:
                    pass

            typed_ref = True

        else:
            # Strategy 3: Zero inputs found — click inside dialog slot area & type via keyboard
            log("Info: Input kode tidak terdeteksi langsung — mencoba klik area dialog lalu ketik via keyboard...")
            try:
                box = dlg.bounding_box()
                if box:
                    page.mouse.click(box["x"] + box["width"] * 0.25, box["y"] + box["height"] * 0.52)
                    time.sleep(0.2)
            except Exception:
                pass
            page.keyboard.type(code, delay=70)
            typed_ref = True
    except Exception as exc:
        log(f"Info: Fallback ketik kode referral via keyboard ({exc})...")
        try:
            page.keyboard.type(code, delay=70)
            typed_ref = True
        except Exception:
            typed_ref = False

    if not typed_ref:
        log("PERINGATAN: Gagal mengisi kode referral pada modal 'Redeem a code'.")
        return False

    # Wait briefly for Confirm button to become enabled
    enable_deadline = time.time() + 3.0
    while time.time() < enable_deadline and not _is_confirm_enabled(dlg):
        time.sleep(0.25)

    if _is_confirm_enabled(dlg):
        log("Kode referral berhasil terisi (tombol Confirm aktif).")
    else:
        log("Info: Tombol Confirm belum terdeteksi aktif, tetap mencoba klik Confirm...")

    confirm_clicked = _try_click_first(
        page,
        [
            f'{redeem_dialog_sel} button:has-text("Confirm")',
            f'{redeem_dialog_sel} button[type="submit"]',
            '[role="dialog"] button:has-text("Confirm")',
            'button:has-text("Confirm")',
            'button:has-text("Redeem")',
        ],
        timeout_ms=5000,
    )
    if not confirm_clicked:
        log("PERINGATAN: Tombol 'Confirm' pada modal 'Redeem a code' tidak ditemukan atau masih nonaktif.")
        return False

    log("Tombol 'Confirm' diklik. Menunggu hasil redeem ('You're in')...")
    redeem_res = _wait_for_any_text(
        page,
        ["you're in", "you’re in", "your invite code was redeemed", "redeemed", "already"],
        timeout_sec=15,
    )
    if redeem_res:
        log(f"Redeem kode referral berhasil/terdeteksi ('{redeem_res}').")
    else:
        log("Redeem kode referral dikirim (konfirmasi teks 'You're in' tidak terdeteksi dalam 15 detik).")

    # Close the 'You're in' confirmation modal via its top-right X button
    closed_confirm = _try_click_first(
        page,
        [
            '[role="dialog"]:has-text("You\'re in") button[aria-label="Close"]',
            '[role="dialog"]:has-text("You’re in") button[aria-label="Close"]',
            '[role="dialog"]:has-text("redeemed") button[aria-label="Close"]',
            'button:has-text("Done")',
            'button:has-text("Got it")',
        ],
        timeout_ms=4000,
    )
    if not closed_confirm:
        try:
            dialogs = page.locator('[role="dialog"], [aria-modal="true"]')
            if dialogs.count() >= 2:
                dialogs.last.locator('button[aria-label="Close"]').first.click(timeout=2500)
        except Exception:
            pass
    time.sleep(0.8)
    return True


def _click_visible_exact_button(
    page: Any,
    label: str,
    timeout_ms: int = 5000,
) -> bool:
    """
    Click the TOPMOST (last in DOM) visible, enabled button/`[role="button"]` whose exact
    trimmed text equals `label` (e.g. 'Next' or 'Delete' in Meta Accounts Center stacked modals).
    Falls back to reverse-DOM JS click if Playwright locator doesn't match.
    """
    selectors = [
        f'[role="button"]:text-is({json.dumps(label)})',
        f'button:text-is({json.dumps(label)})',
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel)
            count = loc.count()
            # Iterate from last -> first so topmost stacked modal wins over hidden modals underneath
            for idx in range(count - 1, -1, -1):
                item = loc.nth(idx)
                try:
                    if not item.is_visible(timeout=250):
                        continue
                    aria_disabled = (item.get_attribute("aria-disabled") or "").strip().lower()
                    if aria_disabled == "true":
                        continue
                    item.click(timeout=timeout_ms)
                    return True
                except Exception:
                    continue
        except Exception:
            continue

    # JS fallback: reverse DOM scan for exact trimmed text, visible, enabled
    try:
        clicked = page.evaluate(
            """(target) => {
                const els = Array.from(document.querySelectorAll('[role="button"], button')).reverse();
                for (const el of els) {
                    const txt = (el.innerText || el.textContent || '').trim();
                    if (txt !== target) continue;
                    const rect = el.getBoundingClientRect();
                    const style = window.getComputedStyle(el);
                    if (
                        rect.width <= 0 ||
                        rect.height <= 0 ||
                        style.display === 'none' ||
                        style.visibility === 'hidden' ||
                        style.opacity === '0'
                    ) {
                        continue;
                    }
                    if (el.disabled || (el.getAttribute('aria-disabled') || '').toLowerCase() === 'true') {
                        continue;
                    }
                    for (const evt of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click']) {
                        el.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window }));
                    }
                    el.click();
                    return true;
                }
                return false;
            }""",
            label,
        )
        if clicked:
            return True
    except Exception:
        pass
    return False


def _fill_topmost_visible_input(page: Any, selectors: list[str], value: str, timeout_ms: int = 5000) -> bool:
    """Fill the TOPMOST (last in DOM) visible matching input so stacked Meta modals receive the value."""
    for sel in selectors:
        try:
            loc = page.locator(sel)
            count = loc.count()
            for idx in range(count - 1, -1, -1):
                item = loc.nth(idx)
                try:
                    if item.is_visible(timeout=300):
                        _human_type(page, item, value, timeout_ms=timeout_ms)
                        return True
                except Exception:
                    continue
        except Exception:
            continue
    return _try_type_first(page, selectors, value, timeout_ms=timeout_ms)


def _wait_until_text_absent_or_present(
    page: Any,
    present_phrases: list[str],
    absent_phrase: str,
    timeout_sec: float = 15.0,
) -> Optional[str]:
    """Wait until any phrase in `present_phrases` appears OR `absent_phrase` disappears from body text."""
    lowered_present = [p.lower() for p in present_phrases if p]
    lowered_absent = absent_phrase.lower()
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            body_lower = str(
                page.evaluate("() => ((document.body && document.body.innerText) || '').toLowerCase()") or ""
            )
            for p in lowered_present:
                if p in body_lower:
                    return p
            if lowered_absent and lowered_absent not in body_lower:
                return f"absent:{lowered_absent}"
        except Exception:
            pass
        time.sleep(0.4)
    return None


def _swap_meta_contact_email(
    muse_context: Any,
    muse_page: Any,
    gmail_email: str,
    contact_email: str,
    get_gmail_context: Callable[[], Any],
    log: Callable[[str], None] = print,
    exclude_otps: Optional[set[str]] = None,
    get_domain_otp_context: Optional[Callable[[], Any]] = None,
    domain_otp_url: str = "",
) -> bool:
    """
    Fase 3B: Open Meta Account (`accountscenter.meta.com`) from Muse Settings ->
    Login and security -> Contact info -> Add new contact info -> Add email ->
    Verify 6-digit OTP from Gmail -> Contact info -> click old Gmail -> Delete email -> Delete.
    Selectors verified against live Meta Accounts Center DOM.
    """
    log("Fase 3B: Membuka Meta Account (accountscenter.meta.com) untuk ganti email...")
    if not _open_muse_settings(muse_page, log=log):
        log("Info: Settings tidak terbuka, akan membuka accountscenter.meta.com langsung...")

    meta_page: Optional[Page] = None
    try:
        with muse_context.expect_page(timeout=12000) as page_info:
            # Verified live DOM: `div[role="button"]` containing "Meta Account"
            clicked_meta = _try_click_first(
                muse_page,
                [
                    '[role="dialog"] [role="button"]:has-text("Meta Account")',
                    '[role="dialog"] div[role="button"]:has-text("Password, security, personal details")',
                    '[role="dialog"] a[href*="accountscenter.meta.com"]',
                    '[role="dialog"] button:has-text("Meta Account")',
                    '[role="button"]:has-text("Meta Account")',
                    'a[href*="accountscenter.meta.com"]',
                ],
                timeout_ms=5000,
            )
            if not clicked_meta:
                raise RuntimeError("Meta Account button not found in Settings")
        meta_page = page_info.value
        meta_page.wait_for_load_state("domcontentloaded", timeout=20000)
        log(f"Tab Meta Accounts Center terbuka: {meta_page.url}")
    except Exception as meta_exc:
        log(f"Info: Klik Meta Account tidak membuka tab baru ({meta_exc}); membuka accountscenter.meta.com/password_and_security/ langsung...")
        meta_page = muse_context.new_page()
        meta_page.goto("https://accountscenter.meta.com/password_and_security/", wait_until="domcontentloaded", timeout=25000)

    try:
        meta_page.bring_to_front()
        log("Menunggu halaman Meta Accounts Center selesai memuat...")
        _wait_for_any_text(
            meta_page,
            ["login and security", "contact info", "personal details"],
            timeout_sec=18,
        )
        time.sleep(0.8)

        # Navigate: Login and security -> Contact info (verified live DOM for Meta-only accounts)
        if "contact_points" not in (meta_page.url or "").lower():
            if not _try_click_first(
                meta_page,
                [
                    'div[role="button"][aria-label="Contact info"]',
                    '[role="button"]:has-text("Contact info")',
                    'a:has-text("Contact info")',
                    '[role="link"]:has-text("Contact info")',
                ],
                timeout_ms=3000,
            ):
                log("Klik 'Login and security' di sidebar Meta Account...")
                _try_click_first(
                    meta_page,
                    [
                        'a[href*="/password_and_security"]',
                        'a:has-text("Login and security")',
                        '[role="link"]:has-text("Login and security")',
                        '[role="button"]:has-text("Login and security")',
                        'a:has-text("Personal details")',
                        '[role="link"]:has-text("Personal details")',
                    ],
                    timeout_ms=8000,
                )
                _wait_for_any_text(meta_page, ["contact info"], timeout_sec=10)
                time.sleep(0.5)
                log("Klik 'Contact info'...")
                _try_click_first(
                    meta_page,
                    [
                        'div[role="button"][aria-label="Contact info"]',
                        '[role="button"]:has-text("Contact info")',
                        'a:has-text("Contact info")',
                        '[role="link"]:has-text("Contact info")',
                    ],
                    timeout_ms=8000,
                )
            _wait_for_any_text(meta_page, ["add new contact"], timeout_sec=10)
            time.sleep(0.5)

        log("Klik 'Add new contact info' -> 'Add email'...")
        _try_click_first(
            meta_page,
            [
                '[role="button"]:has-text("Add new contact info")',
                '[role="button"]:has-text("Add new contact")',
                'button:has-text("Add new contact")',
                'text="Add new contact info"',
            ],
            timeout_ms=8000,
        )
        time.sleep(0.8)
        _try_click_first(
            meta_page,
            [
                '[role="button"]:has-text("Add email")',
                'button:has-text("Add email")',
                '[role="menuitem"]:has-text("Add email")',
                'text="Add email"',
            ],
            timeout_ms=8000,
        )
        _wait_for_any_text(meta_page, ["add email", "enter email"], timeout_sec=8)
        time.sleep(0.5)

        log(f"Mengisi email Contact Info baru: {contact_email}")
        # Verified live DOM: plain `<input type="text">` with no aria-label/placeholder
        typed_contact = _try_type_first(
            meta_page,
            [
                'input[type="text"]',
                'input[type="email"]',
                'input[name="email"]',
                'input[aria-label*="email" i]',
                'input[placeholder*="email" i]',
            ],
            contact_email,
            timeout_ms=6000,
        )
        # Optional account checkbox (only appears on linked Facebook/IG accounts, absent on Meta-only)
        try:
            checkboxes = meta_page.locator('input[type="checkbox"]')
            if checkboxes.count() > 0 and not checkboxes.first.is_checked():
                checkboxes.first.check(force=True)
        except Exception:
            pass

        if not typed_contact:
            log("PERINGATAN: Input email baru di Meta Accounts Center tidak ditemukan.")
            return False

        _try_click_first(
            meta_page,
            [
                '[role="button"]:text-is("Next")',
                '[role="button"]:has-text("Next")',
                'button:has-text("Next")',
                'button[type="submit"]',
            ],
            timeout_ms=5000,
        )
        log("Tombol 'Next' diklik. Menunggu layar 'Enter your confirmation code'...")
        _wait_for_any_text(meta_page, ["enter your confirmation code", "confirmation code"], timeout_sec=15)
        time.sleep(0.5)

        otp_ctx_getter = get_domain_otp_context if get_domain_otp_context is not None else get_gmail_context
        otp_source = "OTP Domain" if get_domain_otp_context is not None else "Gmail"
        otp_inbox_url = (domain_otp_url or "").strip() if get_domain_otp_context is not None else "https://mail.google.com/mail/u/0/#inbox"
        if not otp_inbox_url:
            otp_inbox_url = "https://mail.google.com/mail/u/0/#inbox"
        verify_code = fetch_latest_otp_from_gmail(
            otp_ctx_getter(),
            log=log,
            exclude_otps=exclude_otps,
            inbox_url=otp_inbox_url,
            source_label=otp_source,
        )
        if not verify_code:
            log(f"PERINGATAN: Kode konfirmasi email Meta tidak ditemukan di {otp_source}.")
            return False

        meta_page.bring_to_front()
        log(f"Memasukkan kode konfirmasi Meta ({verify_code})...")
        _fill_topmost_visible_input(
            meta_page,
            [
                'input[type="text"]',
                'input[aria-label*="confirmation code" i]',
                'input[aria-label*="code" i]',
                'input[placeholder*="code" i]',
                'input[inputmode="numeric"]',
            ],
            verify_code,
            timeout_ms=6000,
        )
        time.sleep(0.6)

        log("Mengklik tombol 'Next' untuk konfirmasi OTP Meta...")
        clicked_next = _click_visible_exact_button(meta_page, "Next", timeout_ms=5000)
        if not clicked_next:
            clicked_next = _try_click_first(
                meta_page,
                [
                    '[role="button"]:text-is("Next")',
                    '[role="button"]:has-text("Next")',
                    '[role="button"]:has-text("Confirm")',
                    'button:has-text("Next")',
                    'button[type="submit"]',
                ],
                timeout_ms=5000,
            )

        # Retry with Enter + second visible Next click if confirmation dialog is still open after 2.5s
        otp_result = _wait_until_text_absent_or_present(
            meta_page,
            ["email added", "you've added", "you’ve added"],
            absent_phrase="enter your confirmation code",
            timeout_sec=3.0,
        )
        if not otp_result:
            log("Modal OTP masih terbuka — mencoba tekan Enter & klik ulang tombol 'Next'...")
            try:
                meta_page.keyboard.press("Enter")
            except Exception:
                pass
            time.sleep(0.4)
            _click_visible_exact_button(meta_page, "Next", timeout_ms=4000)
            otp_result = _wait_until_text_absent_or_present(
                meta_page,
                ["email added", "you've added", "you’ve added"],
                absent_phrase="enter your confirmation code",
                timeout_sec=12.0,
            )

        if otp_result:
            log(f"Email cadangan berhasil dikonfirmasi ({otp_result}).")
        else:
            log("Info: Konfirmasi 'Email added' belum terdeteksi otomatis; melanjutkan ke Contact info...")
        time.sleep(0.8)

        # Hapus Gmail utama dari Contact info
        log(f"Menghapus Gmail utama ({gmail_email}) dari Contact info...")
        # Wait briefly for any post-'Email added' modal close animation to settle, then verify
        # whether the Contact info dialog showing gmail_email is ACTUALLY visible (never trust URL alone!).
        gmail_dialog_sel = f'[role="dialog"] [role="button"]:has-text({json.dumps(gmail_email)})'

        def _is_gmail_row_visible(wait_ms: int = 1500) -> bool:
            try:
                return meta_page.locator(gmail_dialog_sel).first.is_visible(timeout=wait_ms)
            except Exception:
                return False

        if not _is_gmail_row_visible(1500):
            for open_attempt in range(1, 3):
                log(f"Membuka ulang modal 'Contact info' (percobaan {open_attempt}/2)...")
                _try_click_first(
                    meta_page,
                    [
                        'div[role="button"][aria-label="Contact info"]',
                        '[role="button"]:has-text("Contact info")',
                        'a:has-text("Contact info")',
                        '[role="link"]:has-text("Contact info")',
                    ],
                    timeout_ms=6000,
                )
                _wait_for_any_text(meta_page, [gmail_email.lower(), "add new contact"], timeout_sec=8)
                time.sleep(0.5)
                if _is_gmail_row_visible(1500):
                    break
                if open_attempt == 1:
                    meta_page.goto(
                        "https://accountscenter.meta.com/password_and_security/",
                        wait_until="domcontentloaded",
                        timeout=20000,
                    )
                    _wait_for_any_text(meta_page, ["contact info"], timeout_sec=10)

        deleted_primary = False
        if _try_click_first(
            meta_page,
            [
                gmail_dialog_sel,
                f'[role="button"]:has-text({json.dumps(gmail_email)})',
                f'a:has-text({json.dumps(gmail_email)})',
                f'text={json.dumps(gmail_email)}',
                f'//*[contains(text(), {json.dumps(gmail_email)})]',
            ],
            timeout_ms=6000,
        ):
            _wait_for_any_text(meta_page, ["delete email"], timeout_sec=8)
            time.sleep(0.4)
            log("Klik 'Delete email'...")
            if _try_click_first(
                meta_page,
                [
                    '[role="dialog"] [role="button"]:has-text("Delete email")',
                    '[role="button"]:has-text("Delete email")',
                    'button:has-text("Delete email")',
                    'text="Delete email"',
                ],
                timeout_ms=6000,
            ):
                _wait_for_any_text(meta_page, ["delete email?"], timeout_sec=8)
                time.sleep(0.5)
                log("Klik tombol konfirmasi 'Delete'...")
                # Click the topmost visible exact 'Delete' confirmation button (never 'Delete email')
                deleted_clicked = _click_visible_exact_button(meta_page, "Delete", timeout_ms=6000)
                if not deleted_clicked:
                    deleted_clicked = _try_click_first(
                        meta_page,
                        [
                            '[role="dialog"] [role="button"]:text-is("Delete")',
                            '[role="button"]:text-is("Delete")',
                            'button:text-is("Delete")',
                            '[role="dialog"] button:has-text("Delete")',
                            'button[type="submit"]',
                        ],
                        timeout_ms=6000,
                    )
                if deleted_clicked:
                    del_result = _wait_until_text_absent_or_present(
                        meta_page,
                        ["email deleted", "you've deleted", "you’ve deleted"],
                        absent_phrase="delete email?",
                        timeout_sec=12.0,
                    )
                    if del_result:
                        deleted_primary = True
                        log(f"Gmail utama berhasil dihapus ({del_result}).")
                    else:
                        log("PERINGATAN: Konfirmasi 'Email deleted' tidak terdeteksi setelah klik Delete.")
                else:
                    log("PERINGATAN: Tombol konfirmasi 'Delete' tidak berhasil diklik.")
            else:
                log("PERINGATAN: Tombol 'Delete email' tidak ditemukan di modal detail email.")
        else:
            log(f"PERINGATAN: Email '{gmail_email}' tidak ditemukan di daftar Contact info.")
        return deleted_primary
    finally:
        if meta_page is not None and meta_page is not muse_page:
            try:
                if not meta_page.is_closed():
                    meta_page.close()
            except Exception:
                pass
        try:
            if not muse_page.is_closed():
                muse_page.bring_to_front()
                # Tutup modal Settings agar tampilan kembali bersih ke Chat Muse
                _try_click_first(
                    muse_page,
                    ['[role="dialog"] button[aria-label="Close"]', 'button[aria-label="Close"]'],
                    timeout_ms=2500,
                )
        except Exception:
            pass


def activate_vpn_japan(context: Any, extension_id: str, log: Callable[[str], None]) -> None:
    """Fase 2 (opsional/legacy): Open vpn1click popup in a dedicated tab, select Japan, and activate VPN."""
    ext_id = (extension_id or DEFAULT_VPN_EXT_ID).strip()
    popup_url = f"chrome-extension://{ext_id}/popup.html"
    log(f"Fase 2: Membuka popup vpn1click ({popup_url})...")
    vpn_page = context.new_page()
    try:
        vpn_page.goto(popup_url, wait_until="domcontentloaded")
        time.sleep(1.5)
        _try_click_first(vpn_page, ["select", '[role="combobox"]', 'button:has-text("Select")', ".country-select"], timeout_ms=4000)
        time.sleep(0.6)
        _try_click_first(vpn_page, ['option:has-text("Japan")', 'li:has-text("Japan")', 'div:has-text("Japan")', '[data-country="JP"]'], timeout_ms=4000)
        time.sleep(0.6)
        _try_click_first(vpn_page, ['button:has-text("Connect")', 'button:has-text("Start")', 'button:has-text("On")', ".connect-btn", "#connect"], timeout_ms=4000)
        log("Menunggu koneksi VPN Japan stabil (8 detik)...")
        time.sleep(8)
        log("VPN Japan diaktifkan.")
    finally:
        try:
            if not vpn_page.is_closed():
                vpn_page.close()
        except Exception:
            pass


def save_account_record(
    config: AutomationConfig,
    status: str,
    log: Callable[[str], None],
    accounts_file: Optional[Path] = None,
    session_file: Optional[Path] = None,
) -> None:
    """Fase 4: Save account registration summary to data/muse_accounts.md."""
    target_file = accounts_file or ACCOUNTS_FILE
    target_file.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "# Muse AI Registered Accounts\n\n"
        "| Timestamp | Email | Password | Nama | Tgl Lahir | Contact Info Email | Kode Referral | Session JSON | Status |\n"
        "|---|---|---|---|---|---|---|---|---|\n"
    )
    if not target_file.exists():
        target_file.write_text(header, encoding="utf-8")

    clean_status = re.sub(r"\s+", " ", str(status)).replace("|", "/")
    session_label = _format_rel_path(session_file)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    redacted_pass = "[REDACTED]" if config.muse_password else "-"
    row = (
        f"| {ts} | {config.gmail_email} | {redacted_pass} | "
        f"{config.muse_name} | {config.muse_dob} | {config.contact_email or '-'} | "
        f"{config.referral_code or '-'} | {session_label} | {clean_status} |\n"
    )
    with target_file.open("a", encoding="utf-8") as f:
        f.write(row)
    log(f"Data akun disimpan ke: {target_file}")


def _submit_login_email_with_retry(
    muse_page: Any,
    email: str,
    email_selectors: list[str],
    log: Callable[[str], None] = print,
    max_attempts: int = 3,
) -> bool:
    """
    Fill the Muse login email input and click Continue with SSR-hydration / redirect-wipe protection.
    Verifies the email stayed in the input and that the page transitioned to OTP (or hid the email input),
    retrying up to `max_attempts` times if hydration wiped the field.
    """
    target_email = email.strip().lower()
    otp_sel = 'input[aria-label="6-digit security code"], input[autocomplete="one-time-code"]'
    continue_selectors = [
        'button[data-pel-click="login_contact_continue_click"]',
        'button:has-text("Continue")',
        'form button[type="submit"]',
    ]

    def _find_visible_email_input() -> Any:
        for sel in email_selectors:
            try:
                loc = muse_page.locator(sel).first
                if loc.is_visible(timeout=250):
                    return loc
            except Exception:
                continue
        return None

    for attempt in range(1, max_attempts + 1):
        if attempt == 1:
            log(f"Mengisi email pendaftaran (Gmail utama): {email}")
        else:
            log(f"Input email ter-reset oleh halaman, mengisi ulang & klik Continue (percobaan {attempt}/{max_attempts})...")

        typed_email = _try_type_first(muse_page, email_selectors, email, timeout_ms=8000)
        if not typed_email:
            if attempt < max_attempts:
                time.sleep(0.8)
                continue
            return False

        # Wait briefly and verify React hydration didn't wipe the value
        time.sleep(0.4)
        inp = _find_visible_email_input()
        if inp is not None:
            try:
                cur_val = (inp.input_value(timeout=800) or "").strip().lower()
                if cur_val != target_email:
                    log("Nilai email sempat terhapus saat hidrasi; mengisi ulang sebelum klik Continue...")
                    inp.fill(email, timeout=3000)
                    time.sleep(0.3)
            except Exception:
                pass

        clicked_continue = _try_click_first(muse_page, continue_selectors, timeout_ms=5000)
        if not clicked_continue:
            log("Tombol Continue tidak langsung terklik; mencoba tekan Enter...")
            try:
                muse_page.keyboard.press("Enter")
            except Exception:
                pass

        # Wait up to 6s for transition to OTP screen or email input disappearing
        wait_deadline = time.time() + 6.0
        while time.time() < wait_deadline:
            try:
                if muse_page.locator(otp_sel).first.is_visible(timeout=250):
                    return True
            except Exception:
                pass

            vis_inp = _find_visible_email_input()
            if vis_inp is None:
                return True

            # If hydration wiped the field back to empty, break immediately to retry!
            try:
                cur_val = (vis_inp.input_value(timeout=300) or "").strip().lower()
                if cur_val == "":
                    break
            except Exception:
                pass
            time.sleep(0.4)

    return True


def _submit_login_otp_with_retry(
    muse_page: Any,
    initial_otp: str,
    fetch_otp_fn: Callable[[set[str]], Optional[str]],
    log: Callable[[str], None] = print,
    max_code_attempts: int = 2,
) -> Optional[str]:
    """
    Fill and submit the 6-digit Muse login OTP with protection against:
      1. Auto-submit race (waiting 1.0s after typing before clicking Confirm).
      2. Stale/expired Confirm glitch (retrying a 2nd Confirm click when still visible).
      3. Truly stale/rejected OTP (fetching a newer OTP from Gmail with `exclude_otps` and
         clicking Resend if needed).
    """
    otp_selectors = [
        'input[aria-label="6-digit security code"]',
        'input[autocomplete="one-time-code"]',
    ]
    confirm_selectors = [
        'button[data-pel-click="login_otp_confirm_click"]',
        'button:has-text("Confirm")',
        'button[type="submit"]',
    ]
    resend_selectors = [
        'button:has-text("Resend")',
        'button:has-text("Send new code")',
        'button:has-text("Send code again")',
    ]
    error_phrases = (
        "incorrect or has expired",
        "code is incorrect",
        "code has expired",
        "invalid code",
        "expired code",
    )

    def _is_otp_input_visible() -> bool:
        for sel in otp_selectors:
            try:
                if muse_page.locator(sel).first.is_visible(timeout=250):
                    return True
            except Exception:
                continue
        return False

    def _has_otp_error() -> bool:
        try:
            body_text = muse_page.evaluate(
                "() => ((document.body && document.body.innerText) || '').toLowerCase()"
            )
            if not isinstance(body_text, str):
                return False
            return any(phrase in body_text for phrase in error_phrases)
        except Exception:
            return False

    current_otp = (initial_otp or "").strip()
    tried_otps: set[str] = set()

    for attempt in range(max(1, max_code_attempts)):
        if not current_otp:
            break
        try:
            muse_page.bring_to_front()
        except Exception:
            pass

        # Clear any leftover digits before typing
        for sel in otp_selectors:
            try:
                loc = muse_page.locator(sel).first
                if loc.is_visible(timeout=250):
                    loc.fill("", timeout=1500)
                    break
            except Exception:
                continue

        _try_type_first(muse_page, otp_selectors, current_otp, timeout_ms=4000)

        # Wait 1.0s for React state settle; some flows auto-submit on the 6th digit
        time.sleep(1.0)
        if not _is_otp_input_visible():
            log(f"OTP {current_otp} ter-submit otomatis oleh halaman (tidak perlu klik Confirm ganda).")
            return current_otp

        # 1st Confirm click
        _try_click_first(muse_page, confirm_selectors, timeout_ms=3000)
        time.sleep(1.8)
        if not _is_otp_input_visible():
            return current_otp

        # Still visible (including transient 'incorrect or has expired') -> retry Confirm a 2nd time
        log(f"Form OTP masih terlihat setelah klik Confirm #1 (percobaan kode #{attempt + 1}) — mencoba klik Confirm #2...")
        time.sleep(1.0)
        _try_click_first(muse_page, confirm_selectors, timeout_ms=3000)
        time.sleep(2.0)
        if not _is_otp_input_visible():
            return current_otp

        # Still stuck on OTP -> fetch a fresher OTP from Gmail (and click Resend if needed)
        if attempt + 1 < max_code_attempts:
            tried_otps.add(current_otp)
            log(f"OTP {current_otp} ditolak/kadaluarsa — memeriksa OTP terbaru di Gmail (exclude: {sorted(tried_otps)})...")
            fresh_otp = fetch_otp_fn(set(tried_otps))
            if (not fresh_otp or fresh_otp.strip() in tried_otps) and (_has_otp_error() or _is_otp_input_visible()):
                log("Belum ada OTP baru di Gmail — mencoba klik tombol Resend...")
                if _try_click_first(muse_page, resend_selectors, timeout_ms=2500):
                    time.sleep(2.0)
                fresh_otp = fetch_otp_fn(set(tried_otps))
            if fresh_otp and fresh_otp.strip() not in tried_otps:
                current_otp = fresh_otp.strip()
                continue
            break

    return current_otp


def _fill_finish_account_form(
    muse_page: Any,
    first_name: str,
    last_name: str,
    month_label: str,
    day_label: str,
    year_label: str,
    log: Callable[[str], None] = print,
) -> list[str]:
    """
    Fill 'Finish creating your account' fields in a naturally randomized human order
    (shuffling Name vs Birthday groups and shuffling Month/Day/Year dropdown order)
    so every run varies instead of repeating an identical A-B-C sequence.
    Returns the list of field names in the order they were filled.
    """
    name_tasks = [
        ("First name", lambda: _try_type_first(muse_page, ['input[placeholder="First name"]', 'input[aria-label="First name"]'], first_name, timeout_ms=5000)),
        ("Last name", lambda: _try_type_first(muse_page, ['input[placeholder="Last name"]', 'input[aria-label="Last name"]'], last_name, timeout_ms=3000)),
    ]
    if random.random() < 0.30:
        name_tasks.reverse()

    dob_tasks = [
        ("Month", lambda: _select_radix_dob(muse_page, "Month", month_label, log=log)),
        ("Day", lambda: _select_radix_dob(muse_page, "Day", day_label, log=log)),
        ("Year", lambda: _select_radix_dob(muse_page, "Year", year_label, log=log)),
    ]
    random.shuffle(dob_tasks)

    groups = [name_tasks, dob_tasks]
    random.shuffle(groups)

    filled_order: list[str] = []
    for grp in groups:
        for field_label, action in grp:
            action()
            filled_order.append(field_label)
            _human_pause(0.15, 0.42)
    return filled_order


def run_automation(
    config: AutomationConfig,
    log: Callable[[str], None] = print,
    close_event: Optional[threading.Event] = None,
    on_browser_waiting: Optional[Callable[[bool], None]] = None,
) -> str:
    """Execute the full A-Z Muse AI registration automation via lightweight Playwright + isolated Gmail OTP profile."""
    gmail_profile = Path(config.gmail_profile_dir)
    gmail_profile.mkdir(parents=True, exist_ok=True)
    domain_otp_profile = Path(config.domain_otp_profile_dir)
    domain_otp_profile.mkdir(parents=True, exist_ok=True)
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    check_profile_lock(gmail_profile, log=log)
    if domain_otp_profile.resolve() != gmail_profile.resolve():
        check_profile_lock(domain_otp_profile, log=log)

    existing_records = load_accounts_registry()
    account_id, account_num = _next_account_id(existing_records)
    account_label = f"Muse #{account_num:03d} - {config.muse_name or 'Account'}"
    session_file = SESSIONS_DIR / f"{account_id}.json"

    status = "FAILED"
    log(f"Akun baru: {account_label} (Session ringan: {_format_rel_path(session_file)})")
    log(f"Profil Gmail OTP (terpisah): {gmail_profile}")
    log(f"Profil OTP Domain Email (terpisah): {domain_otp_profile}")

    with sync_playwright() as pw:
        # Lightweight ephemeral Chromium for Muse AI (zero disk profile folder bloat)
        muse_browser = _launch_lightweight_browser(pw, log=log, label=account_label, headless=config.headless)
        muse_context = muse_browser.new_context(no_viewport=True)
        gmail_context: Optional[BrowserContext] = None
        domain_otp_context: Optional[BrowserContext] = None

        def get_gmail_context() -> BrowserContext:
            nonlocal gmail_context
            if gmail_context is None or not _is_context_alive(gmail_context):
                gmail_context = _launch_persistent_browser(
                    pw,
                    gmail_profile,
                    vpn_extension_path="",
                    log=log,
                    label=f"Gmail OTP ({config.gmail_email or 'default'})",
                    headless=config.headless,
                )
            return gmail_context

        def get_domain_otp_context() -> BrowserContext:
            nonlocal domain_otp_context
            if domain_otp_profile.resolve() == gmail_profile.resolve():
                return get_gmail_context()
            if domain_otp_context is None or not _is_context_alive(domain_otp_context):
                domain_otp_context = _launch_persistent_browser(
                    pw,
                    domain_otp_profile,
                    vpn_extension_path="",
                    log=log,
                    label="OTP Domain Email",
                    headless=config.headless,
                )
            return domain_otp_context

        try:
            muse_page: Page = muse_context.new_page()
            _inject_window_label(muse_page, account_label)

            # Fase 1: Buka Muse AI di sesi ringan bersih
            log(f"Fase 1: Membuka halaman daftar Muse AI ({config.muse_url})...")
            muse_page.goto(config.muse_url, wait_until="domcontentloaded", timeout=30000)
            _inject_window_label(muse_page, account_label)
            try:
                log(f"Halaman Muse AI dimuat: {muse_page.url} | {muse_page.title()}")
            except Exception:
                pass

            email_selectors = [
                'input[placeholder="Mobile number or email"]',
                'input[aria-label="Mobile number or email"]',
                'input[inputmode="email"]',
                'input[type="email"]',
            ]

            def _wait_for_login_email_input(wait_sec: int) -> bool:
                deadline = time.time() + wait_sec
                last_log = 0.0
                while time.time() < deadline:
                    for sel in email_selectors:
                        try:
                            if muse_page.locator(sel).first.is_visible(timeout=250):
                                return True
                        except Exception:
                            continue
                    # Dismiss cookie consent or "Use another account" if shown
                    try:
                        clicked_btn = muse_page.evaluate(
                            """() => {
                                const labels = [
                                    'use another account', 'another account', 'switch account',
                                    'log into another account', 'allow all cookies', 'accept all'
                                ];
                                const els = Array.from(document.querySelectorAll('button, a, div[role="button"]'));
                                for (const el of els) {
                                    const r = el.getBoundingClientRect();
                                    if (r.width <= 0 || r.height <= 0) continue;
                                    const txt = (el.innerText || el.textContent || '').trim().toLowerCase();
                                    if (labels.some(l => txt.includes(l))) {
                                        el.click();
                                        return txt;
                                    }
                                }
                                return null;
                            }"""
                        )
                        if clicked_btn:
                            log(f"Mengklik '{clicked_btn}' di halaman awal Muse AI...")
                            time.sleep(1.0)
                            continue
                    except Exception:
                        pass

                    now = time.time()
                    if now - last_log >= 5.0:
                        log(f"Menunggu form login Muse AI muncul (URL: {muse_page.url})...")
                        last_log = now
                    time.sleep(0.5)
                return False

            if not _wait_for_login_email_input(25):
                log("Form login Muse AI belum muncul dalam 25 detik — mencoba reload halaman 1x...")
                muse_page.reload(wait_until="domcontentloaded", timeout=30000)
                _inject_window_label(muse_page, account_label)
                _wait_for_login_email_input(15)

            # Tunggu 1.2 detik agar hidrasi React / redirect ?aymh_complete=1 stabil sebelum isi email
            time.sleep(1.2)

            if not _submit_login_email_with_retry(
                muse_page,
                config.gmail_email,
                email_selectors,
                log=log,
                max_attempts=3,
            ):
                try:
                    snippet = muse_page.evaluate(
                        "() => ((document.body && document.body.innerText) || '').replace(/\\s+/g, ' ').slice(0, 180)"
                    )
                except Exception:
                    snippet = ""
                raise RuntimeError(
                    f"Input email login Muse AI tidak ditemukan (URL: {muse_page.url}, isi: {snippet!r})"
                )

            # OTP dari Gmail (diambil dari profil Gmail terpisah)
            signup_otp: Optional[str] = None
            try:
                muse_page.locator(
                    'input[aria-label="6-digit security code"], input[autocomplete="one-time-code"]'
                ).first.wait_for(state="visible", timeout=8000)
                otp = fetch_latest_otp_from_gmail(get_gmail_context(), log=log)
                if otp:
                    signup_otp = _submit_login_otp_with_retry(
                        muse_page,
                        initial_otp=otp,
                        fetch_otp_fn=lambda tried: fetch_latest_otp_from_gmail(
                            get_gmail_context(), log=log, exclude_otps=tried
                        ),
                        log=log,
                    )
            except Exception:
                log("Input OTP Muse AI tidak muncul, melanjutkan...")

            # Form "Finish creating your account"
            log("Mengisi form 'Finish creating your account' (First name, Last name, Birthday)...")
            parts = config.muse_name.strip().split()
            first_name = parts[0] if len(parts) >= 1 else "User"
            last_name = parts[1] if len(parts) >= 2 else "Muse"

            month_names = [
                "January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December",
            ]
            try:
                y_str, m_str, d_str = config.muse_dob.strip().split("-")
                month_label = month_names[int(m_str) - 1]
                day_label = str(int(d_str))
                year_label = str(int(y_str))
            except Exception:
                month_label, day_label, year_label = "January", "15", "1998"

            _fill_finish_account_form(
                muse_page,
                first_name=first_name,
                last_name=last_name,
                month_label=month_label,
                day_label=day_label,
                year_label=year_label,
                log=log,
            )

            _try_click_first(
                muse_page,
                ['button[data-pel-click="login_birthday_continue_click"]', 'button:has-text("Confirm")', 'button[type="submit"]'],
                timeout_ms=5000,
            )

            # Tunggu 'Creating account...' selesai dan deteksi halaman tujuan:
            # disclosure (/access/disclosure), setup (?activation_view=setup), chat, atau waitlist
            log("Menunggu 'Creating account...' selesai (bisa memakan 10-25 detik)...")
            post_state = _wait_for_post_signup_transition(muse_page, log=log, timeout_sec=35)
            already_past_waitlist = post_state in ("disclosure", "setup", "chat")

            # Fase 2: VPN (HMA VPN manual atau 1ClickVPN extension) -> Refresh (hanya jika kena Waiting List)
            if not already_past_waitlist:
                if post_state == "waitlist":
                    log("Status Waiting List terdeteksi — melanjutkan ke Fase 2 (VPN Japan)...")
                else:
                    log("Transisi setelah daftar belum terdeteksi otomatis; melanjutkan ke Fase 2 (VPN Japan)...")
                if config.vpn_extension_id.strip():
                    activate_vpn_japan(muse_context, config.vpn_extension_id, log)
                else:
                    log("[Fase 2] Silakan ON-kan HMA VPN ke region Japan sekarang! Menunggu 15 detik sebelum refresh...")
                    time.sleep(15)
                log("Fase 2: Kembali ke tab Muse AI dan refresh halaman...")
                muse_page.bring_to_front()
                muse_page.reload(wait_until="domcontentloaded")
                time.sleep(2)
            else:
                log(f"Akun langsung lolos ke tahap '{post_state}' tanpa Waiting List — melewati Fase 2 VPN.")

            # Fase 3: Disclosure ('Get started with Muse' -> Continue) -> 'Setting up Muse' -> Chat ready
            log("Fase 3: Menyelesaikan onboarding Muse AI (Disclosure -> Setting up Muse -> Chat)...")
            _complete_muse_onboarding(muse_page, log=log, timeout_sec=60)

            # Fase 3A: Settings -> General -> Redeem invite code (6-box / 1-box)
            if config.referral_code:
                _redeem_invite_code(muse_page, config.referral_code, log=log)

            # Fase 3B: Settings -> Meta Account -> Login and security -> Contact info -> Add email -> Verify -> Delete old Gmail
            swap_ok = True
            if config.contact_email:
                swap_ok = _swap_meta_contact_email(
                    muse_context=muse_context,
                    muse_page=muse_page,
                    gmail_email=config.gmail_email,
                    contact_email=config.contact_email,
                    get_gmail_context=get_gmail_context,
                    log=log,
                    exclude_otps={signup_otp} if signup_otp else None,
                    get_domain_otp_context=get_domain_otp_context,
                    domain_otp_url=config.domain_otp_url,
                )
                log("Fase 3 selesai.")
            else:
                log("Email Contact Info baru kosong; melewati penambahan Contact Info.")

            if swap_ok:
                status = "SUCCESS"
                log("Otomatisasi selesai dengan sukses!")
            else:
                status = "PARTIAL: email cadangan ditambah, tapi gagal hapus Gmail utama"
                log(f"PERINGATAN: {status}")
        except Exception as exc:
            log(f"Terjadi kesalahan: {exc}\n{traceback.format_exc()}")
            status = f"ERROR: {exc}"
        finally:
            cookies_file = COOKIES_DIR / f"{account_id}_cookies.json"
            cookies_exported = False
            # Save lightweight storage_state JSON (~20-80 KB) for reopening anytime
            if _save_storage_state_safely(muse_context, session_file, log=log):
                log(f"Session ringan disimpan ke: {_format_rel_path(session_file)}")
                if _export_cookies_safely(session_file, cookies_file, log=log):
                    cookies_exported = True
                    log(f"Cookies JSON disimpan ke: {_format_rel_path(cookies_file)}")

            if status == "SUCCESS":
                credit_st = CREDIT_STATUS_ACTIVE
                note_text = ""
            elif status.startswith("PARTIAL"):
                credit_st = CREDIT_STATUS_HOLD
                note_text = status[:120]
            else:
                credit_st = CREDIT_STATUS_ERROR
                note_text = status[:120]
            register_muse_account(
                config,
                session_file=session_file,
                credit_status=credit_st,
                notes=note_text,
                account_id=account_id,
                label=account_label,
                cookies_file=cookies_file if cookies_exported else None,
            )
            save_account_record(config, status, log, session_file=session_file)

            # Tutup browser Gmail OTP & OTP Domain lebih dulu karena tugas OTP sudah selesai
            if gmail_context is not None:
                try:
                    gmail_context.close()
                except Exception:
                    pass
            if domain_otp_context is not None:
                try:
                    domain_otp_context.close()
                except Exception:
                    pass

            should_keep_open = config.keep_browser_open and not (
                status == "SUCCESS" and config.auto_close_on_success
            )
            if should_keep_open:
                log(
                    f"Mode tester aktif — browser Muse AI ({account_label}) dibiarkan tetap terbuka ({status}). "
                    "Klik 'Tutup Browser' di aplikasi atau tutup jendela Chrome secara manual."
                )
                if on_browser_waiting:
                    on_browser_waiting(True)
                try:
                    last_sync = time.time()
                    while True:
                        if close_event is not None and close_event.wait(timeout=0.5):
                            log("Menutup browser Muse AI sesuai permintaan...")
                            if _save_storage_state_safely(muse_context, session_file, log=lambda _: None):
                                _export_cookies_safely(session_file, cookies_file, log=lambda _: None)
                            break
                        if close_event is None:
                            time.sleep(0.5)
                        if not _is_context_alive(muse_context):
                            log("Jendela browser Muse AI sudah ditutup manual.")
                            break
                        if time.time() - last_sync >= 15:
                            if _save_storage_state_safely(muse_context, session_file, log=lambda _: None):
                                _export_cookies_safely(session_file, cookies_file, log=lambda _: None)
                            last_sync = time.time()
                finally:
                    if on_browser_waiting:
                        on_browser_waiting(False)
            else:
                log("Menutup seluruh tab & browser secara otomatis...")

            try:
                for p in list(getattr(muse_context, "pages", [])):
                    try:
                        if not p.is_closed():
                            p.close()
                    except Exception:
                        pass
                muse_context.close()
            except Exception:
                pass
            try:
                muse_browser.close()
            except Exception:
                pass
    return status
