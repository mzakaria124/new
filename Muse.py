"""
Muse.py — Modern Dark Theme Tkinter UI for Muse AI Auto-Register & 100+ Account Manager (Playwright).

Design System (ACS Maya 60-30-10 Dark Palette & 8pt Grid):
  - 60% Base Canvas: #0B0F17 (Deep Obsidian)
  - 30% Elevated Cards/Panels: #151C2C with #263248 crisp subtle borders
  - 10% Accents & Semantics: Indigo #6366F1, Cyan #38BDF8, Emerald #10B981, Amber #F59E0B, Rose #F43F5E
  - Windows 11 Immersive Dark Titlebar (DwmSetWindowAttribute)
  - PyInstaller portable `sys.frozen` path resolution for `.env`, `profiles/`, and `data/`
"""

from __future__ import annotations

import ctypes
import os
import random
import re
import string
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

import pyotp

from automation import (
    BASE_DIR,
    COOKIES_DIR,
    CREDIT_STATUS_ACTIVE,
    CREDIT_STATUS_EXHAUSTED,
    CREDIT_STATUS_OPTIONS,
    DEFAULT_DOMAIN_OTP_PROFILE_DIR,
    DEFAULT_PROFILE_DIR,
    FIRST_NAMES_ID,
    GMAIL_POOL_STATUS_ACTIVE,
    GMAIL_POOL_STATUS_BLOCKED,
    LAST_NAMES_ID,
    AutomationConfig,
    bulk_import_cookies_folder,
    click_screen_point,
    create_manual_login_account,
    delete_account_entry,
    delete_error_accounts,
    delete_gmail_pool_entry,
    export_cookies_json,
    generate_random_account_profile,
    generate_strong_password,
    get_cursor_pos,
    import_cookies_json_account,
    load_accounts_registry,
    load_gmail_pool,
    load_local_env,
    mark_gmail_pool_status,
    open_domain_otp_profile_for_setup,
    open_profile_for_setup,
    open_saved_muse_session,
    parse_xy_coord,
    pick_random_active_gmail,
    pick_referral_code,
    renumber_accounts_registry,
    resolve_gmail_pool_profile_path,
    run_automation,
    update_account_entry,
    upsert_gmail_pool_entry,
)


# ---------------------------------------------------------------------------
# Portable Path Helpers (PyInstaller `sys.frozen` safe)
# ---------------------------------------------------------------------------


def get_app_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def get_resource_path(filename: str) -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        candidate = Path(meipass) / filename
        if candidate.exists():
            return candidate
    return get_app_base_dir() / filename


# ---------------------------------------------------------------------------
# W3C Dark Design Tokens (60-30-10 Palette)
# ---------------------------------------------------------------------------

THEME = {
    "bg_canvas": "#0B0F17",
    "bg_header": "#0E1420",
    "bg_card": "#151C2C",
    "bg_card_alt": "#111827",
    "bg_input": "#0F1624",
    "bg_terminal": "#080C14",
    "border": "#263248",
    "border_input": "#2B3852",
    "primary": "#6366F1",
    "primary_hover": "#818CF8",
    "primary_active": "#4F46E5",
    "cyan": "#38BDF8",
    "emerald": "#10B981",
    "emerald_hover": "#34D399",
    "emerald_active": "#059669",
    "amber": "#F59E0B",
    "amber_hover": "#FBBF24",
    "amber_active": "#D97706",
    "rose": "#F43F5E",
    "rose_hover": "#FB7185",
    "rose_active": "#E11D48",
    "slate": "#1E293B",
    "slate_hover": "#334155",
    "slate_active": "#0F172A",
    "text_primary": "#F1F5F9",
    "text_bright": "#F8FAFC",
    "text_secondary": "#94A3B8",
    "text_muted": "#64748B",
    "tree_header": "#1B253A",
    "tree_row": "#111827",
    "tree_select": "#312E81",
    "disabled_bg": "#1A2233",
    "disabled_fg": "#475569",
    "tag_aktif": "#34D399",
    "tag_habis": "#FBBF24",
    "tag_siap_reload": "#38BDF8",
    "tag_hold": "#FACC15",
    "tag_error": "#FB7185",
}


def apply_dark_titlebar(window: tk.Misc) -> None:
    """Enable Windows 10/11 Immersive Dark Mode titlebar safely."""
    if sys.platform != "win32":
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            hwnd = window.winfo_id()
        value = ctypes.c_int(1)
        # DWMWA_USE_IMMERSIVE_DARK_MODE = 20 (Win11 / Win10 20H1+), fallback 19 (older Win10)
        res = ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 20, ctypes.byref(value), ctypes.sizeof(value)
        )
        if res != 0:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 19, ctypes.byref(value), ctypes.sizeof(value)
            )
    except Exception:
        pass


def save_local_env(values: dict[str, str], env_path: Path | None = None) -> Path:
    """Update key=value pairs in local .env file while preserving unrelated keys and comments."""
    target = env_path or (get_app_base_dir() / ".env")
    existing_lines = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
    remaining = {k.strip(): str(v).strip() for k, v in values.items() if k.strip()}
    new_lines: list[str] = []

    for raw_line in existing_lines:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            new_lines.append(raw_line)
            continue
        key, _ = stripped.split("=", 1)
        k_clean = key.strip()
        if k_clean in remaining:
            new_lines.append(f"{k_clean}={remaining.pop(k_clean)}")
        else:
            new_lines.append(raw_line)

    for k_clean, val in remaining.items():
        new_lines.append(f"{k_clean}={val}")

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return target


def compute_loop_delay(min_raw: str, max_raw: str) -> tuple[int, int]:
    """Parse and clamp Auto-Loop IP-refresh delay range `(min_sec, max_sec)` safely."""
    try:
        min_s = int(str(min_raw).strip())
    except Exception:
        min_s = 10
    try:
        max_s = int(str(max_raw).strip())
    except Exception:
        max_s = 20
    min_s = max(1, min_s)
    max_s = max(min_s, max_s)
    return min_s, max_s


class MuseAutoRegisterApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("MUSE STUDIO — Auto-Register & Account Manager")
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        win_w = min(980, max(820, screen_w - 40))
        win_h = min(700, max(580, screen_h - 80))
        self.root.geometry(f"{win_w}x{win_h}")
        self.root.minsize(820, 580)
        self.root.resizable(True, True)
        self.root.configure(bg=THEME["bg_canvas"])

        self._apply_window_icon(self.root)
        apply_dark_titlebar(self.root)

        self._is_running = False
        self._run_started_at: float | None = None
        self._timer_after_id: str | None = None
        self._close_browser_event = threading.Event()
        self._stop_loop_event = threading.Event()
        self.root.protocol("WM_DELETE_WINDOW", self._on_window_close)

        self._configure_theme()
        self._build_ui()
        self._load_env_defaults()
        self._generate_random_data()
        self._refresh_accounts_table()
        self._update_totp_loop()

    @staticmethod
    def _apply_window_icon(win: tk.Misc) -> None:
        try:
            icon_path = get_resource_path("muse_icon.ico")
            if icon_path.exists():
                win.iconbitmap(str(icon_path))
        except Exception:
            pass

    def _configure_theme(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        # Dark Combobox dropdown menu colors
        self.root.option_add("*TCombobox*Listbox.background", THEME["bg_input"])
        self.root.option_add("*TCombobox*Listbox.foreground", THEME["text_primary"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", THEME["primary"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", THEME["text_bright"])
        self.root.option_add("*TCombobox*Listbox.font", ("Segoe UI", 9))

        # Base Frames & Labels
        style.configure("TFrame", background=THEME["bg_canvas"])
        style.configure("Card.TFrame", background=THEME["bg_card"])
        style.configure("Header.TFrame", background=THEME["bg_header"])

        style.configure(
            "TLabel",
            background=THEME["bg_canvas"],
            foreground=THEME["text_primary"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "Card.TLabel",
            background=THEME["bg_card"],
            foreground=THEME["text_primary"],
            font=("Segoe UI", 9),
        )
        style.configure(
            "Muted.TLabel",
            background=THEME["bg_card"],
            foreground=THEME["text_secondary"],
            font=("Segoe UI", 8),
        )
        style.configure(
            "CanvasMuted.TLabel",
            background=THEME["bg_canvas"],
            foreground=THEME["text_secondary"],
            font=("Segoe UI", 8),
        )
        style.configure(
            "Cyan.TLabel",
            background=THEME["bg_card"],
            foreground=THEME["cyan"],
            font=("Segoe UI", 8, "bold"),
        )

        # Elevated Card LabelFrame (30% surface)
        style.configure(
            "Card.TLabelframe",
            background=THEME["bg_card"],
            bordercolor=THEME["border"],
            lightcolor=THEME["border"],
            darkcolor=THEME["border"],
            relief="solid",
            borderwidth=1,
        )
        style.configure(
            "Card.TLabelframe.Label",
            background=THEME["bg_card"],
            foreground=THEME["cyan"],
            font=("Segoe UI", 9, "bold"),
            padding=(6, 0),
        )

        # Notebook (Modern Dark Tabs)
        style.configure(
            "TNotebook",
            background=THEME["bg_canvas"],
            borderwidth=0,
            tabmargins=(0, 0, 0, 0),
        )
        style.configure(
            "TNotebook.Tab",
            background=THEME["bg_card"],
            foreground=THEME["text_secondary"],
            padding=(16, 8),
            font=("Segoe UI", 9, "bold"),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            background=[
                ("selected", THEME["primary"]),
                ("active", THEME["slate_hover"]),
            ],
            foreground=[
                ("selected", THEME["text_bright"]),
                ("active", THEME["text_primary"]),
            ],
        )

        # Inputs (Entry & Combobox)
        style.configure(
            "TEntry",
            fieldbackground=THEME["bg_input"],
            foreground=THEME["text_primary"],
            insertcolor=THEME["cyan"],
            bordercolor=THEME["border_input"],
            lightcolor=THEME["border_input"],
            darkcolor=THEME["border_input"],
            selectbackground=THEME["primary"],
            selectforeground=THEME["text_bright"],
            padding=(8, 5),
            relief="flat",
        )
        style.map(
            "TEntry",
            bordercolor=[("focus", THEME["primary"]), ("hover", THEME["cyan"])],
            lightcolor=[("focus", THEME["primary"])],
            darkcolor=[("focus", THEME["primary"])],
        )

        style.configure(
            "TCombobox",
            fieldbackground=THEME["bg_input"],
            background=THEME["slate"],
            foreground=THEME["text_primary"],
            arrowcolor=THEME["cyan"],
            bordercolor=THEME["border_input"],
            lightcolor=THEME["border_input"],
            darkcolor=THEME["border_input"],
            selectbackground=THEME["primary"],
            selectforeground=THEME["text_bright"],
            padding=(8, 5),
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", THEME["bg_input"])],
            foreground=[("readonly", THEME["text_primary"])],
            bordercolor=[("focus", THEME["primary"]), ("hover", THEME["cyan"])],
            background=[("active", THEME["slate_hover"])],
        )

        # Checkbutton
        style.configure(
            "Card.TCheckbutton",
            background=THEME["bg_card"],
            foreground=THEME["text_primary"],
            indicatorcolor=THEME["bg_input"],
            indicatorrelief="flat",
            font=("Segoe UI", 9),
        )
        style.map(
            "Card.TCheckbutton",
            background=[("active", THEME["bg_card"])],
            foreground=[("active", THEME["text_bright"])],
            indicatorcolor=[("selected", THEME["primary"]), ("active", THEME["slate_hover"])],
        )

        # Semantic Buttons (8 interaction states: default, hover, active/pressed, disabled)
        def _config_button(name: str, bg: str, hover: str, active: str, fg: str = "#FFFFFF") -> None:
            style.configure(
                name,
                background=bg,
                foreground=fg,
                bordercolor=bg,
                lightcolor=bg,
                darkcolor=bg,
                focuscolor=THEME["cyan"],
                font=("Segoe UI", 9, "bold"),
                padding=(10, 5),
                relief="flat",
                borderwidth=0,
            )
            style.map(
                name,
                background=[
                    ("disabled", THEME["disabled_bg"]),
                    ("pressed", active),
                    ("active", hover),
                ],
                foreground=[
                    ("disabled", THEME["disabled_fg"]),
                    ("pressed", fg),
                    ("active", fg),
                ],
            )

        _config_button("Primary.TButton", THEME["primary"], THEME["primary_hover"], THEME["primary_active"])
        _config_button("Success.TButton", THEME["emerald"], THEME["emerald_hover"], THEME["emerald_active"])
        _config_button("Warning.TButton", THEME["amber"], THEME["amber_hover"], THEME["amber_active"], fg="#0B0F17")
        _config_button("Danger.TButton", THEME["rose"], THEME["rose_hover"], THEME["rose_active"])
        _config_button("Secondary.TButton", THEME["slate"], THEME["slate_hover"], THEME["slate_active"], fg=THEME["text_primary"])

        # Treeview (Dark Accounts Table)
        style.configure(
            "Treeview",
            background=THEME["tree_row"],
            fieldbackground=THEME["tree_row"],
            foreground=THEME["text_primary"],
            bordercolor=THEME["border"],
            lightcolor=THEME["border"],
            darkcolor=THEME["border"],
            rowheight=28,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background=THEME["tree_header"],
            foreground=THEME["text_bright"],
            bordercolor=THEME["border"],
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padding=(8, 6),
        )
        style.map(
            "Treeview",
            background=[("selected", THEME["tree_select"])],
            foreground=[("selected", THEME["text_bright"])],
        )
        style.map(
            "Treeview.Heading",
            background=[("active", THEME["slate_hover"])],
        )

        # Dark Scrollbar
        style.configure(
            "Vertical.TScrollbar",
            background=THEME["slate"],
            troughcolor=THEME["bg_input"],
            bordercolor=THEME["bg_input"],
            arrowcolor=THEME["text_secondary"],
            relief="flat",
        )
        style.map(
            "Vertical.TScrollbar",
            background=[("active", THEME["slate_hover"]), ("pressed", THEME["primary"])],
        )

    def _build_ui(self) -> None:
        # --- Sleek Top Header Bar ---
        header_outer = tk.Frame(self.root, bg=THEME["bg_header"], bd=0, highlightthickness=0)
        header_outer.pack(fill=tk.X)

        header = tk.Frame(header_outer, bg=THEME["bg_header"], padx=14, pady=8)
        header.pack(fill=tk.X)

        # Left: Brand Title + Badge + Subtitle
        brand_col = tk.Frame(header, bg=THEME["bg_header"])
        brand_col.pack(side=tk.LEFT, fill=tk.Y)

        title_row = tk.Frame(brand_col, bg=THEME["bg_header"])
        title_row.pack(anchor=tk.W)

        tk.Label(
            title_row,
            text="MUSE STUDIO",
            font=("Segoe UI", 15, "bold"),
            fg=THEME["text_bright"],
            bg=THEME["bg_header"],
        ).pack(side=tk.LEFT)

        tk.Label(
            title_row,
            text="PLAYWRIGHT PRO",
            font=("Segoe UI", 8, "bold"),
            fg="#FFFFFF",
            bg=THEME["primary"],
            padx=8,
            pady=2,
        ).pack(side=tk.LEFT, padx=(10, 0), pady=(2, 0))

        tk.Label(
            brand_col,
            text="Auto-Register & 100+ Account Manager",
            font=("Segoe UI", 9),
            fg=THEME["text_secondary"],
            bg=THEME["bg_header"],
        ).pack(anchor=tk.W, pady=(2, 0))

        # Right: Live Status Badge + Prominent Elapsed Timer
        status_col = tk.Frame(header, bg=THEME["bg_header"])
        status_col.pack(side=tk.RIGHT, fill=tk.Y)

        status_row = tk.Frame(status_col, bg=THEME["bg_header"])
        status_row.pack(anchor=tk.E)

        self.lbl_status_badge = tk.Label(
            status_row,
            text="● READY",
            font=("Segoe UI", 8, "bold"),
            fg=THEME["tag_aktif"],
            bg="#0D2824",
            padx=10,
            pady=3,
        )
        self.lbl_status_badge.pack(side=tk.LEFT, padx=(0, 12))

        self.lbl_process_timer = tk.Label(
            status_row,
            text="00:00",
            font=("Consolas", 13, "bold"),
            fg=THEME["cyan"],
            bg=THEME["bg_card"],
            padx=12,
            pady=3,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        self.lbl_process_timer.pack(side=tk.LEFT)

        # Subtle accent hairline separator under header
        tk.Frame(header_outer, bg=THEME["border"], height=1).pack(fill=tk.X)

        # --- Main Content Notebook ---
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=(6, 8))

        self.tab_register = ttk.Frame(self.notebook, padding=(0, 0))
        self.tab_accounts = ttk.Frame(self.notebook, padding=(10, 8))
        self.tab_gmail_pool = ttk.Frame(self.notebook, padding=(10, 8))

        self.notebook.add(self.tab_register, text="  1. Auto Register  ")
        self.notebook.add(self.tab_accounts, text="  2. Daftar Akun Muse (100+)  ")
        self.notebook.add(self.tab_gmail_pool, text="  3. Pool Gmail & OTP Domain  ")

        self._build_register_tab(self.tab_register)
        self._build_accounts_tab(self.tab_accounts)
        self._build_gmail_pool_tab(self.tab_gmail_pool)

    def _set_status_badge(self, mode: str, text: str | None = None) -> None:
        presets = {
            "ready": ("● READY", THEME["tag_aktif"], "#0D2824"),
            "running": ("● RUNNING", THEME["cyan"], "#0C2A42"),
            "jeda": ("● JEDA IP", THEME["tag_habis"], "#2E2209"),
            "error": ("● ERROR", THEME["tag_error"], "#33101B"),
        }
        default_text, fg, bg = presets.get(mode, presets["ready"])
        self.lbl_status_badge.config(text=text or default_text, fg=fg, bg=bg)

    def _build_register_tab(self, parent: ttk.Frame) -> None:
        # Scrollable canvas wrapper so nothing can ever clip on smaller screens / high DPI
        self.reg_canvas = tk.Canvas(
            parent,
            bg=THEME["bg_canvas"],
            bd=0,
            highlightthickness=0,
        )
        reg_scroll = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=self.reg_canvas.yview)
        self.reg_canvas.configure(yscrollcommand=reg_scroll.set)

        reg_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.reg_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        inner = ttk.Frame(self.reg_canvas, padding=(8, 6))
        win_id = self.reg_canvas.create_window((0, 0), window=inner, anchor="nw")

        def _sync_scroll_layout(_event: tk.Event | None = None) -> None:
            cw = self.reg_canvas.winfo_width()
            ch = self.reg_canvas.winfo_height()
            if cw <= 1 or ch <= 1:
                return
            req_h = inner.winfo_reqheight()
            target_h = max(ch, req_h)
            self.reg_canvas.itemconfigure(win_id, width=cw, height=target_h)
            self.reg_canvas.configure(scrollregion=(0, 0, cw, target_h))

        inner.bind("<Configure>", _sync_scroll_layout)
        self.reg_canvas.bind("<Configure>", _sync_scroll_layout)

        def _on_mousewheel(event: tk.Event) -> None:
            try:
                if self.notebook.select() != str(self.tab_register):
                    return
                if hasattr(self, "txt_log") and str(event.widget).startswith(str(self.txt_log)):
                    return
                if inner.winfo_reqheight() <= self.reg_canvas.winfo_height():
                    return
                delta = -1 * int(event.delta / 120) if event.delta else 0
                if delta:
                    self.reg_canvas.yview_scroll(delta, "units")
            except Exception:
                pass

        self.root.bind_all("<MouseWheel>", _on_mousewheel, add="+")

        # --- Top 2-Column Side-by-Side Cards (Section 1 & Section 2) ---
        cards_grid = ttk.Frame(inner)
        cards_grid.pack(fill=tk.X, pady=(0, 6))
        cards_grid.columnconfigure(0, weight=1, uniform="top_cards")
        cards_grid.columnconfigure(1, weight=1, uniform="top_cards")

        # --- Section 1: Gmail & A2F ---
        gmail_frame = ttk.LabelFrame(
            cards_grid, text="1. Akun Gmail Utama & A2F (TOTP)", style="Card.TLabelframe", padding=8
        )
        gmail_frame.grid(row=0, column=0, sticky=tk.NSEW, padx=(0, 5))

        self.var_gmail = tk.StringVar()
        self.var_gmail_pass = tk.StringVar()
        self.var_totp_secret = tk.StringVar()
        self.var_show_gmail_pass = tk.BooleanVar(value=False)

        self._add_row(gmail_frame, 0, "Email Gmail Utama:", self.var_gmail, label_width=18, entry_width=24)
        self.ent_gmail_pass = self._add_row(
            gmail_frame, 1, "Password Gmail:", self.var_gmail_pass, show="*", label_width=18, entry_width=24
        )
        self._add_row(gmail_frame, 2, "Secret Code A2F:", self.var_totp_secret, label_width=18, entry_width=24)

        totp_display = ttk.Frame(gmail_frame, style="Card.TFrame")
        totp_display.grid(row=3, column=0, columnspan=2, sticky=tk.EW, pady=(4, 2))
        ttk.Label(totp_display, text="Live Kode A2F:", style="Card.TLabel").pack(side=tk.LEFT)
        self.lbl_totp_code = tk.Label(
            totp_display,
            text="------",
            font=("Consolas", 12, "bold"),
            fg=THEME["cyan"],
            bg=THEME["bg_input"],
            padx=8,
            pady=1,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        self.lbl_totp_code.pack(side=tk.LEFT, padx=(6, 8))
        self.lbl_totp_timer = ttk.Label(
            totp_display, text="(30s)", style="Muted.TLabel", font=("Consolas", 9, "bold")
        )
        self.lbl_totp_timer.pack(side=tk.LEFT)

        gmail_actions = ttk.Frame(gmail_frame, style="Card.TFrame")
        gmail_actions.grid(row=4, column=0, columnspan=2, sticky=tk.EW, pady=(4, 0))
        ttk.Checkbutton(
            gmail_actions,
            text="Tampilkan Password",
            style="Card.TCheckbutton",
            variable=self.var_show_gmail_pass,
            command=self._toggle_gmail_password_visibility,
        ).pack(side=tk.LEFT)

        ttk.Button(
            gmail_actions,
            text="Simpan Gmail & Referral (.env)",
            style="Secondary.TButton",
            command=self._on_save_env_defaults,
        ).pack(side=tk.RIGHT)

        self.var_use_gmail_pool = tk.BooleanVar(value=False)
        pool_toggle_row = ttk.Frame(gmail_frame, style="Card.TFrame")
        pool_toggle_row.grid(row=5, column=0, columnspan=2, sticky=tk.EW, pady=(6, 0))
        ttk.Checkbutton(
            pool_toggle_row,
            text="Gunakan Pool Gmail (Rotasi Random, 1 Gmail = 1 Chromium)",
            style="Card.TCheckbutton",
            variable=self.var_use_gmail_pool,
        ).pack(side=tk.LEFT)
        ttk.Button(
            pool_toggle_row,
            text="Kelola Pool",
            style="Secondary.TButton",
            command=lambda: self.notebook.select(self.tab_gmail_pool),
        ).pack(side=tk.RIGHT)

        # --- Section 2: Data Muse AI ---
        muse_frame = ttk.LabelFrame(
            cards_grid, text="2. Data Pendaftaran Muse AI", style="Card.TLabelframe", padding=8
        )
        muse_frame.grid(row=0, column=1, sticky=tk.NSEW, padx=(5, 0))

        self.var_name = tk.StringVar()
        self.var_dob = tk.StringVar()
        self.var_muse_pass = tk.StringVar()
        self.var_referral = tk.StringVar()
        self.var_contact_email = tk.StringVar()

        self._add_row(muse_frame, 0, "Nama Lengkap:", self.var_name, label_width=21, entry_width=24)
        self._add_row(muse_frame, 1, "Tgl Lahir (YYYY-MM-DD):", self.var_dob, label_width=21, entry_width=24)
        self._add_row(muse_frame, 2, "Password Muse AI:", self.var_muse_pass, show="*", label_width=21, entry_width=24)
        self._add_row(muse_frame, 3, "Kode Referral (koma=acak):", self.var_referral, label_width=21, entry_width=24)
        self._add_row(muse_frame, 4, "Email Contact Info Baru:", self.var_contact_email, label_width=21, entry_width=24)

        # --- Section 3: Config (Browser, Auto-Loop & HMA VPN) ---
        cfg_frame = ttk.LabelFrame(
            inner, text="3. Konfigurasi Browser, Auto-Loop & HMA VPN", style="Card.TLabelframe", padding=8
        )
        cfg_frame.pack(fill=tk.X, pady=(0, 6))

        self.var_muse_url = tk.StringVar(value="https://muse.ai")
        # Legacy vpn1click StringVars kept in memory for backward compatibility
        self.var_vpn_id = tk.StringVar()
        self.var_vpn_path = tk.StringVar()
        self.var_keep_open = tk.BooleanVar(value=True)
        self.var_auto_loop = tk.BooleanVar(value=False)
        self.var_delay_min = tk.StringVar(value="10")
        self.var_delay_max = tk.StringVar(value="20")
        self.var_loop_target = tk.StringVar(value="0")
        self.var_auto_click_hma = tk.BooleanVar(value=False)
        self.var_hma_xy = tk.StringVar()

        url_bar = ttk.Frame(cfg_frame, style="Card.TFrame")
        url_bar.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(url_bar, text="URL Muse AI:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Entry(url_bar, textvariable=self.var_muse_url, width=28).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 12))
        self.chk_keep_open = ttk.Checkbutton(
            url_bar,
            text="Biarkan browser tetap terbuka setelah selesai / error (mode tester)",
            style="Card.TCheckbutton",
            variable=self.var_keep_open,
        )
        self.chk_keep_open.pack(side=tk.LEFT)

        ttk.Label(
            cfg_frame,
            text="Ringan 100+ Akun (session JSON ~50KB di data/sessions/)  |  VPN Utama: HMA VPN (aktifkan HMA Japan saat Fase 2).",
            style="Muted.TLabel",
        ).pack(anchor=tk.W, pady=(0, 4))

        loop_bar = ttk.Frame(cfg_frame, style="Card.TFrame")
        loop_bar.pack(fill=tk.X, pady=(0, 4))
        ttk.Checkbutton(
            loop_bar,
            text="Auto-Loop (otomatis tutup & lanjut)",
            style="Card.TCheckbutton",
            variable=self.var_auto_loop,
        ).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Label(loop_bar, text="Jeda IP (detik):", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 4))
        ttk.Entry(loop_bar, textvariable=self.var_delay_min, width=5).pack(side=tk.LEFT)
        ttk.Label(loop_bar, text="s/d", style="Muted.TLabel").pack(side=tk.LEFT, padx=4)
        ttk.Entry(loop_bar, textvariable=self.var_delay_max, width=5).pack(side=tk.LEFT, padx=(0, 12))
        ttk.Label(loop_bar, text="Target Akun (0=Unlimited):", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 4))
        ttk.Entry(loop_bar, textvariable=self.var_loop_target, width=5).pack(side=tk.LEFT)

        hma_bar = ttk.Frame(cfg_frame, style="Card.TFrame")
        hma_bar.pack(fill=tk.X)
        ttk.Checkbutton(
            hma_bar,
            text="Auto-Klik Refresh IP HMA",
            style="Card.TCheckbutton",
            variable=self.var_auto_click_hma,
        ).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Label(hma_bar, text="Koordinat (X,Y):", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 4))
        ttk.Entry(hma_bar, textvariable=self.var_hma_xy, width=12).pack(side=tk.LEFT, padx=(0, 8))
        self.btn_record_hma = ttk.Button(
            hma_bar,
            text="Rekam Posisi (3d)",
            style="Secondary.TButton",
            command=self._on_record_hma_xy,
        )
        self.btn_record_hma.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_test_hma = ttk.Button(
            hma_bar,
            text="Tes Klik",
            style="Secondary.TButton",
            command=self._on_test_hma_click,
        )
        self.btn_test_hma.pack(side=tk.LEFT)

        # --- Action Buttons ---
        btn_frame = ttk.Frame(inner)
        btn_frame.pack(fill=tk.X, pady=(0, 6))

        self.btn_start = ttk.Button(
            btn_frame,
            text="▶ Mulai Otomatisasi",
            style="Primary.TButton",
            command=self._on_start_automation,
        )
        self.btn_start.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_generate = ttk.Button(
            btn_frame,
            text="Generate Data Random",
            style="Secondary.TButton",
            command=self._generate_random_data,
        )
        self.btn_generate.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_setup = ttk.Button(
            btn_frame,
            text="Buka Profil Gmail (Setup 1x)",
            style="Secondary.TButton",
            command=self._on_setup_profile,
        )
        self.btn_setup.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_close_browser = ttk.Button(
            btn_frame,
            text="Tutup Browser",
            style="Secondary.TButton",
            command=self._on_close_browser,
            state=tk.DISABLED,
        )
        self.btn_close_browser.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_stop_loop = ttk.Button(
            btn_frame,
            text="■ Stop Loop",
            style="Danger.TButton",
            command=self._on_stop_loop,
            state=tk.DISABLED,
        )
        self.btn_stop_loop.pack(side=tk.LEFT)

        # --- Terminal Log Console ---
        log_frame = ttk.LabelFrame(inner, text="Log Real-Time", style="Card.TLabelframe", padding=6)
        log_frame.pack(fill=tk.BOTH, expand=True)

        self.txt_log = scrolledtext.ScrolledText(
            log_frame,
            height=8,
            state=tk.DISABLED,
            font=("Consolas", 9),
            bg=THEME["bg_terminal"],
            fg="#CBD5E1",
            insertbackground=THEME["cyan"],
            selectbackground=THEME["primary"],
            selectforeground=THEME["text_bright"],
            relief="flat",
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=THEME["border"],
            highlightcolor=THEME["primary"],
            padx=8,
            pady=5,
        )
        self.txt_log.pack(fill=tk.BOTH, expand=True)

    def _build_accounts_tab(self, parent: ttk.Frame) -> None:
        # Top filter & search card
        top_card = ttk.Frame(parent, style="Card.TFrame", padding=10)
        top_card.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(top_card, text="Filter Status:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        self.var_filter_status = tk.StringVar(value="Semua")
        filter_values = [
            "Semua",
            CREDIT_STATUS_ACTIVE,
            CREDIT_STATUS_EXHAUSTED,
            "Siap Reload",
            "Limit / Hold",
            "Error",
        ]
        self.cmb_filter = ttk.Combobox(
            top_card,
            textvariable=self.var_filter_status,
            values=filter_values,
            state="readonly",
            width=22,
        )
        self.cmb_filter.pack(side=tk.LEFT, padx=(0, 12))
        self.cmb_filter.bind("<<ComboboxSelected>>", lambda _e: self._refresh_accounts_table())

        ttk.Label(top_card, text="Cari:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        self.var_search = tk.StringVar()
        self.ent_search = ttk.Entry(top_card, textvariable=self.var_search, width=28)
        self.ent_search.pack(side=tk.LEFT, padx=(0, 12))
        self.ent_search.bind("<KeyRelease>", lambda _e: self._refresh_accounts_table())

        ttk.Button(
            top_card,
            text="↻ Refresh",
            style="Secondary.TButton",
            command=self._refresh_accounts_table,
        ).pack(side=tk.RIGHT)

        # Live summary counter bar
        summary_bar = ttk.Frame(parent)
        summary_bar.pack(fill=tk.X, pady=(0, 8))
        self.lbl_summary = tk.Label(
            summary_bar,
            text="Total: 0  |  Aktif: 0  |  Habis: 0  |  Siap Reload: 0  |  Error: 0",
            font=("Segoe UI", 9, "bold"),
            fg=THEME["cyan"],
            bg=THEME["bg_card"],
            padx=12,
            pady=6,
            anchor=tk.W,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        self.lbl_summary.pack(fill=tk.X)

        # Bottom controls packed BEFORE Treeview so action buttons can NEVER be clipped off-screen
        ttk.Label(
            parent,
            text="Tips: Klik ganda baris untuk langsung buka akun Muse AI. Gunakan 'Edit Akun & Tgl Reload' untuk atur jadwal reload kredit.",
            style="CanvasMuted.TLabel",
        ).pack(side=tk.BOTTOM, anchor=tk.W)

        # Action buttons Row 2 (Edit, Cookies & Cleanup)
        act_bar_2 = ttk.Frame(parent)
        act_bar_2.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, 6))

        self.btn_edit_account = ttk.Button(
            act_bar_2,
            text="Edit Akun & Tgl Reload",
            style="Secondary.TButton",
            command=self._on_edit_selected_account,
        )
        self.btn_edit_account.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_copy_cookies = ttk.Button(
            act_bar_2,
            text="Copy Cookies JSON",
            style="Primary.TButton",
            command=self._on_copy_selected_cookies,
        )
        self.btn_copy_cookies.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_open_cookies_dir = ttk.Button(
            act_bar_2,
            text="Buka Folder Cookies",
            style="Secondary.TButton",
            command=self._on_open_cookies_folder,
        )
        self.btn_open_cookies_dir.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_delete_account = ttk.Button(
            act_bar_2,
            text="Hapus Terpilih",
            style="Danger.TButton",
            command=self._on_delete_selected_account,
        )
        self.btn_delete_account.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_delete_errors = ttk.Button(
            act_bar_2,
            text="Hapus Semua Error",
            style="Danger.TButton",
            command=self._on_delete_all_error_accounts,
        )
        self.btn_delete_errors.pack(side=tk.LEFT, padx=(0, 6))

        self.btn_renumber = ttk.Button(
            act_bar_2,
            text="Rapikan Nomor",
            style="Secondary.TButton",
            command=self._on_renumber_accounts,
        )
        self.btn_renumber.pack(side=tk.LEFT)

        # Action buttons Row 1 (Open & Status)
        act_bar_1 = ttk.Frame(parent)
        act_bar_1.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, 6))

        self.btn_open_account = ttk.Button(
            act_bar_1,
            text="Buka Akun (Playwright)",
            style="Success.TButton",
            command=self._on_open_selected_account,
        )
        self.btn_open_account.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_open_meta = ttk.Button(
            act_bar_1,
            text="Buka Meta Account",
            style="Secondary.TButton",
            command=self._on_open_selected_meta_account,
        )
        self.btn_open_meta.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_set_active = ttk.Button(
            act_bar_1,
            text="Set Aktif",
            style="Success.TButton",
            command=lambda: self._on_set_selected_status(CREDIT_STATUS_ACTIVE),
        )
        self.btn_set_active.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_set_exhausted = ttk.Button(
            act_bar_1,
            text="Set Kredit Habis",
            style="Warning.TButton",
            command=lambda: self._on_set_selected_status(CREDIT_STATUS_EXHAUSTED),
        )
        self.btn_set_exhausted.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_import_cookies = ttk.Button(
            act_bar_1,
            text="+ Import Cookies JSON",
            style="Primary.TButton",
            command=self._on_import_cookies_dialog,
        )
        self.btn_import_cookies.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_bulk_import_folder = ttk.Button(
            act_bar_1,
            text="+ Bulk Import Folder",
            style="Primary.TButton",
            command=self._on_bulk_import_folder,
        )
        self.btn_bulk_import_folder.pack(side=tk.LEFT)

        # Treeview table (fills remaining middle space)
        table_frame = ttk.Frame(parent, style="Card.TFrame")
        table_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        columns = ("label", "credit_status", "reload_date", "email", "notes", "created_at")
        self.tree_accounts = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        self.tree_accounts.heading("label", text="Nama / Label Akun")
        self.tree_accounts.heading("credit_status", text="Status Kredit")
        self.tree_accounts.heading("reload_date", text="Tgl Reload")
        self.tree_accounts.heading("email", text="Email")
        self.tree_accounts.heading("notes", text="Catatan")
        self.tree_accounts.heading("created_at", text="Dibuat")

        self.tree_accounts.column("label", width=185, anchor=tk.W)
        self.tree_accounts.column("credit_status", width=145, anchor=tk.W)
        self.tree_accounts.column("reload_date", width=120, anchor=tk.CENTER)
        self.tree_accounts.column("email", width=215, anchor=tk.W)
        self.tree_accounts.column("notes", width=115, anchor=tk.W)
        self.tree_accounts.column("created_at", width=125, anchor=tk.CENTER)

        self.tree_accounts.tag_configure("aktif", foreground=THEME["tag_aktif"])
        self.tree_accounts.tag_configure("habis", foreground=THEME["tag_habis"])
        self.tree_accounts.tag_configure("siap_reload", foreground=THEME["tag_siap_reload"])
        self.tree_accounts.tag_configure("hold", foreground=THEME["tag_hold"])
        self.tree_accounts.tag_configure("error", foreground=THEME["tag_error"])

        y_scroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree_accounts.yview)
        self.tree_accounts.configure(yscrollcommand=y_scroll.set)
        self.tree_accounts.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        y_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree_accounts.bind("<Double-1>", lambda _e: self._on_open_selected_account())

    def _build_gmail_pool_tab(self, parent: ttk.Frame) -> None:
        # Card 1: Form Tambah Akun Gmail ke Pool
        add_card = ttk.LabelFrame(
            parent,
            text="1. Tambah Akun Gmail ke Pool (Setiap 1 Gmail = 1 Profil Chromium Terpisah)",
            style="Card.TLabelframe",
            padding=10,
        )
        add_card.pack(fill=tk.X, pady=(0, 8))

        self.var_pool_email = tk.StringVar()
        self.var_pool_pass = tk.StringVar()
        self.var_pool_totp = tk.StringVar()

        row1 = ttk.Frame(add_card, style="Card.TFrame")
        row1.pack(fill=tk.X)
        ttk.Label(row1, text="Email Gmail:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Entry(row1, textvariable=self.var_pool_email, width=28).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Label(row1, text="Password (Opsional):", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Entry(row1, textvariable=self.var_pool_pass, width=18, show="*").pack(side=tk.LEFT, padx=(0, 10))
        ttk.Label(row1, text="Secret A2F (Opsional):", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Entry(row1, textvariable=self.var_pool_totp, width=16).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Button(
            row1,
            text="+ Tambah ke Pool",
            style="Primary.TButton",
            command=self._on_pool_add_gmail,
        ).pack(side=tk.LEFT)

        # Card 2: Profil Chromium Terpisah untuk OTP Email Domain
        domain_card = ttk.LabelFrame(
            parent,
            text="2. Chromium Khusus OTP Email Domain (Terpisah dari OTP Gmail)",
            style="Card.TLabelframe",
            padding=10,
        )
        domain_card.pack(fill=tk.X, pady=(0, 8))

        self.var_domain_otp_url = tk.StringVar()
        drow = ttk.Frame(domain_card, style="Card.TFrame")
        drow.pack(fill=tk.X)
        ttk.Label(drow, text="URL Webmail OTP Domain:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        ttk.Entry(drow, textvariable=self.var_domain_otp_url, width=42).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        ttk.Button(
            drow,
            text="Simpan URL (.env)",
            style="Secondary.TButton",
            command=self._on_save_env_defaults,
        ).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(
            drow,
            text="Buka Profil OTP Domain (Setup 1x)",
            style="Success.TButton",
            command=self._on_setup_domain_otp_profile,
        ).pack(side=tk.LEFT)

        # Summary Bar
        self.lbl_pool_summary = tk.Label(
            parent,
            text="Pool Gmail — Total: 0  |  Aktif: 0  |  Gagal/Diblokir: 0",
            font=("Segoe UI", 9, "bold"),
            fg=THEME["cyan"],
            bg=THEME["bg_card"],
            padx=12,
            pady=6,
            anchor=tk.W,
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        self.lbl_pool_summary.pack(fill=tk.X, pady=(0, 8))

        # Action bar packed bottom first so buttons never clip
        pool_actions = ttk.Frame(parent)
        pool_actions.pack(side=tk.BOTTOM, fill=tk.X, pady=(6, 0))

        ttk.Button(
            pool_actions,
            text="Buka Chromium Login (1x)",
            style="Success.TButton",
            command=self._on_pool_open_selected_chrome,
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            pool_actions,
            text="Tandai Aktif (Reset)",
            style="Secondary.TButton",
            command=lambda: self._on_pool_set_selected_status(GMAIL_POOL_STATUS_ACTIVE),
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            pool_actions,
            text="Tandai Gagal / Blokir",
            style="Warning.TButton",
            command=lambda: self._on_pool_set_selected_status(GMAIL_POOL_STATUS_BLOCKED),
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            pool_actions,
            text="Hapus dari Pool",
            style="Danger.TButton",
            command=self._on_pool_delete_selected,
        ).pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(
            pool_actions,
            text="↻ Refresh Pool",
            style="Secondary.TButton",
            command=self._refresh_gmail_pool_table,
        ).pack(side=tk.RIGHT)

        # Pool Treeview
        table_frame = ttk.Frame(parent, style="Card.TFrame")
        table_frame.pack(fill=tk.BOTH, expand=True)

        cols = ("email", "status", "success", "fail", "profile", "reason", "last_used")
        self.tree_gmail_pool = ttk.Treeview(
            table_frame,
            columns=cols,
            show="headings",
            selectmode="browse",
        )
        self.tree_gmail_pool.heading("email", text="Email Gmail")
        self.tree_gmail_pool.heading("status", text="Status")
        self.tree_gmail_pool.heading("success", text="Sukses")
        self.tree_gmail_pool.heading("fail", text="Gagal")
        self.tree_gmail_pool.heading("profile", text="Profil Chromium")
        self.tree_gmail_pool.heading("reason", text="Alasan Gagal / Catatan")
        self.tree_gmail_pool.heading("last_used", text="Terakhir Dipakai")

        self.tree_gmail_pool.column("email", width=210, anchor=tk.W)
        self.tree_gmail_pool.column("status", width=110, anchor=tk.CENTER)
        self.tree_gmail_pool.column("success", width=65, anchor=tk.CENTER)
        self.tree_gmail_pool.column("fail", width=65, anchor=tk.CENTER)
        self.tree_gmail_pool.column("profile", width=210, anchor=tk.W)
        self.tree_gmail_pool.column("reason", width=220, anchor=tk.W)
        self.tree_gmail_pool.column("last_used", width=130, anchor=tk.CENTER)

        self.tree_gmail_pool.tag_configure("active", foreground=THEME["tag_aktif"])
        self.tree_gmail_pool.tag_configure("blocked", foreground=THEME["tag_error"])

        y_scroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree_gmail_pool.yview)
        self.tree_gmail_pool.configure(yscrollcommand=y_scroll.set)
        self.tree_gmail_pool.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        y_scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree_gmail_pool.bind("<Double-1>", lambda _e: self._on_pool_open_selected_chrome())
        self._refresh_gmail_pool_table()

    def _refresh_gmail_pool_table(self) -> None:
        if not hasattr(self, "tree_gmail_pool"):
            return
        for item in self.tree_gmail_pool.get_children():
            self.tree_gmail_pool.delete(item)
        entries = load_gmail_pool()
        active_cnt = 0
        blocked_cnt = 0
        for rec in entries:
            st = str(rec.get("status", GMAIL_POOL_STATUS_ACTIVE)).lower()
            if st == GMAIL_POOL_STATUS_BLOCKED:
                blocked_cnt += 1
                st_label = "Diblokir / Gagal"
                tag = "blocked"
            else:
                active_cnt += 1
                st_label = "Aktif"
                tag = "active"
            self.tree_gmail_pool.insert(
                "",
                tk.END,
                iid=rec.get("id") or rec.get("email"),
                values=(
                    rec.get("email", ""),
                    st_label,
                    rec.get("success_count", 0),
                    rec.get("fail_count", 0),
                    rec.get("profile_dir", ""),
                    rec.get("fail_reason", ""),
                    rec.get("last_used_at", ""),
                ),
                tags=(tag,),
            )
        if hasattr(self, "lbl_pool_summary"):
            self.lbl_pool_summary.config(
                text=f"Pool Gmail — Total: {len(entries)}  |  Aktif: {active_cnt}  |  Gagal/Diblokir: {blocked_cnt}"
            )

    def _get_selected_pool_entry(self) -> dict | None:
        sel = self.tree_gmail_pool.selection()
        if not sel:
            return None
        key = sel[0]
        for rec in load_gmail_pool():
            if rec.get("id") == key or rec.get("email") == key:
                return rec
        return None

    def _on_pool_add_gmail(self) -> None:
        email = self.var_pool_email.get().strip()
        if not email or "@" not in email:
            messagebox.showwarning("Email Tidak Valid", "Masukkan alamat Gmail yang valid.")
            return
        try:
            entry = upsert_gmail_pool_entry(
                email=email,
                password=self.var_pool_pass.get(),
                totp_secret=self.var_pool_totp.get().strip(),
            )
        except Exception as exc:
            messagebox.showwarning("Gagal Tambah Gmail", str(exc))
            return
        self.var_pool_email.set("")
        self.var_pool_pass.set("")
        self.var_pool_totp.set("")
        self._refresh_gmail_pool_table()
        self.append_log(f"[Pool Gmail] Ditambahkan/diperbarui: {entry['email']} (profil: {entry['profile_dir']})")

    def _on_pool_open_selected_chrome(self) -> None:
        entry = self._get_selected_pool_entry()
        if not entry:
            messagebox.showinfo("Pilih Gmail", "Pilih salah satu Gmail di tabel Pool terlebih dahulu.")
            return
        if self._is_running:
            messagebox.showwarning("Sedang Berjalan", "Tunggu proses otomatisasi selesai sebelum membuka profil login.")
            return
        prof_path = resolve_gmail_pool_profile_path(entry)
        self._set_busy(True)
        self.root.after(0, lambda: self._set_status_badge("running", f"● SETUP {entry['email'][:18]}"))

        def worker() -> None:
            try:
                open_profile_for_setup(
                    profile_dir=prof_path,
                    vpn_extension_path=self.var_vpn_path.get().strip(),
                    log=self.append_log,
                    start_url="https://accounts.google.com",
                    label=f"Gmail Pool ({entry['email']})",
                )
            except Exception as exc:
                self.append_log(f"ERROR saat membuka profil Gmail Pool: {exc}\n{traceback.format_exc()}")
            finally:
                self.root.after(0, lambda: self._set_status_badge("ready"))
                self._set_busy(False)

        threading.Thread(target=worker, daemon=True).start()

    def _on_pool_set_selected_status(self, new_status: str) -> None:
        entry = self._get_selected_pool_entry()
        if not entry:
            messagebox.showinfo("Pilih Gmail", "Pilih salah satu Gmail di tabel Pool terlebih dahulu.")
            return
        reason = "Ditandai manual oleh user" if new_status == GMAIL_POOL_STATUS_BLOCKED else ""
        mark_gmail_pool_status(entry["email"], new_status, reason=reason)
        self._refresh_gmail_pool_table()
        label = "Diblokir / Gagal" if new_status == GMAIL_POOL_STATUS_BLOCKED else "Aktif"
        self.append_log(f"[Pool Gmail] Status {entry['email']} diubah menjadi: {label}")

    def _on_pool_delete_selected(self) -> None:
        entry = self._get_selected_pool_entry()
        if not entry:
            messagebox.showinfo("Pilih Gmail", "Pilih salah satu Gmail di tabel Pool terlebih dahulu.")
            return
        if not messagebox.askyesno(
            "Hapus dari Pool",
            f"Hapus {entry['email']} dari daftar Pool Gmail?\n(Folder profil Chromium tidak dihapus otomatis.)",
        ):
            return
        delete_gmail_pool_entry(entry["email"])
        self._refresh_gmail_pool_table()
        self.append_log(f"[Pool Gmail] Dihapus dari daftar pool: {entry['email']}")

    def _on_setup_domain_otp_profile(self) -> None:
        if self._is_running:
            messagebox.showwarning("Sedang Berjalan", "Tunggu proses otomatisasi selesai sebelum membuka profil OTP Domain.")
            return
        url = self.var_domain_otp_url.get().strip()
        self._set_busy(True)
        self.root.after(0, lambda: self._set_status_badge("running", "● SETUP OTP DOMAIN"))

        def worker() -> None:
            try:
                open_domain_otp_profile_for_setup(
                    profile_dir=DEFAULT_DOMAIN_OTP_PROFILE_DIR,
                    url=url,
                    log=self.append_log,
                )
            except Exception as exc:
                self.append_log(f"ERROR saat membuka profil OTP Domain: {exc}\n{traceback.format_exc()}")
            finally:
                self.root.after(0, lambda: self._set_status_badge("ready"))
                self._set_busy(False)

        threading.Thread(target=worker, daemon=True).start()

    @staticmethod
    def _add_row(
        parent: ttk.Frame,
        row: int,
        label: str,
        var: tk.StringVar,
        show: str = "",
        label_width: int = 20,
        entry_width: int = 26,
    ) -> ttk.Entry:
        ttk.Label(parent, text=label, width=label_width, anchor=tk.W, style="Card.TLabel").grid(
            row=row, column=0, sticky=tk.W, pady=2, padx=(0, 6)
        )
        entry = ttk.Entry(parent, textvariable=var, width=entry_width, show=show)
        entry.grid(row=row, column=1, sticky=tk.EW, pady=2)
        parent.columnconfigure(1, weight=1)
        return entry

    def _toggle_gmail_password_visibility(self) -> None:
        self.ent_gmail_pass.config(show="" if self.var_show_gmail_pass.get() else "*")

    def _on_save_env_defaults(self) -> None:
        save_local_env(
            {
                "GMAIL_EMAIL": self.var_gmail.get().strip(),
                "GMAIL_PASSWORD": self.var_gmail_pass.get(),
                "GMAIL_TOTP_SECRET": self.var_totp_secret.get().strip(),
                "MUSE_REFERRAL_CODE": self.var_referral.get().strip(),
                "HMA_REFRESH_XY": self.var_hma_xy.get().strip(),
                "DOMAIN_OTP_URL": self.var_domain_otp_url.get().strip() if hasattr(self, "var_domain_otp_url") else "",
            }
        )
        self.append_log("Konfigurasi Gmail, Referral & OTP Domain disimpan ke .env")

    def _on_record_hma_xy(self) -> None:
        self.btn_record_hma.config(state=tk.DISABLED)

        def _countdown(rem: int) -> None:
            if rem > 0:
                self.btn_record_hma.config(text=f"Arahkan mouse ({rem}d)...")
                self.append_log(f"Arahkan kursor mouse ke tombol Refresh IP HMA VPN... ({rem})")
                self.root.after(1000, lambda: _countdown(rem - 1))
                return
            x, y = get_cursor_pos()
            coord_str = f"{x},{y}"
            self.var_hma_xy.set(coord_str)
            save_local_env({"HMA_REFRESH_XY": coord_str})
            self.btn_record_hma.config(text="Rekam Posisi (3d)", state=tk.NORMAL)
            self.append_log(f"Posisi tombol Refresh IP HMA disimpan: {coord_str} (tersimpan ke .env)")

        _countdown(3)

    def _on_test_hma_click(self) -> None:
        coords = parse_xy_coord(self.var_hma_xy.get())
        if not coords:
            messagebox.showwarning(
                "Koordinat Belum Valid",
                "Rekam posisi tombol Refresh IP HMA terlebih dahulu (klik 'Rekam Posisi (3d)') "
                "atau masukkan koordinat format X,Y (contoh: 1200,540).",
            )
            return
        self.append_log(f"Tes klik tombol Refresh IP HMA di ({coords[0]}, {coords[1]})...")
        ok = click_screen_point(coords[0], coords[1], window_title_hint="HMA")
        self.append_log("Tes klik HMA berhasil dikirim." if ok else "PERINGATAN: Tes klik HMA gagal.")

    def _update_totp_loop(self) -> None:
        secret = re.sub(r"\s+", "", self.var_totp_secret.get()).upper()
        remaining = 30 - (int(time.time()) % 30)
        if secret:
            try:
                code = pyotp.TOTP(secret).now()
                self.lbl_totp_code.config(text=f"{code[:3]} {code[3:]}", fg=THEME["cyan"])
            except Exception:
                self.lbl_totp_code.config(text="INVALID", fg=THEME["tag_error"])
        else:
            self.lbl_totp_code.config(text="------", fg=THEME["text_muted"])
        self.lbl_totp_timer.config(text=f"({remaining:02d}s)")
        self.root.after(1000, self._update_totp_loop)

    def append_log(self, message: str) -> None:
        def _write() -> None:
            self.txt_log.config(state=tk.NORMAL)
            self.txt_log.insert(tk.END, f"[{time.strftime('%H:%M:%S')}] {message}\n")
            self.txt_log.see(tk.END)
            self.txt_log.config(state=tk.DISABLED)

        self.root.after(0, _write)

    def _load_env_defaults(self) -> None:
        env = load_local_env()
        if env.get("GMAIL_EMAIL"):
            self.var_gmail.set(env["GMAIL_EMAIL"])
        if env.get("GMAIL_PASSWORD"):
            self.var_gmail_pass.set(env["GMAIL_PASSWORD"])
        if env.get("GMAIL_TOTP_SECRET"):
            self.var_totp_secret.set(env["GMAIL_TOTP_SECRET"])
        if env.get("MUSE_REFERRAL_CODE"):
            self.var_referral.set(env["MUSE_REFERRAL_CODE"])
        if env.get("HMA_REFRESH_XY"):
            self.var_hma_xy.set(env["HMA_REFRESH_XY"])
        if env.get("DOMAIN_OTP_URL") and hasattr(self, "var_domain_otp_url"):
            self.var_domain_otp_url.set(env["DOMAIN_OTP_URL"])

    def _apply_random_profile(self, prof: dict[str, str]) -> None:
        self.var_name.set(prof["name"])
        self.var_dob.set(prof["dob"])
        self.var_muse_pass.set(prof["password"])
        self.var_contact_email.set(prof["contact_email"])

    def _generate_random_data(self) -> None:
        self._apply_random_profile(generate_random_account_profile())

    @staticmethod
    def _format_elapsed(seconds: float) -> str:
        total = max(0, int(seconds))
        hours, rem = divmod(total, 3600)
        mins, secs = divmod(rem, 60)
        if hours > 0:
            return f"{hours:02d}:{mins:02d}:{secs:02d}"
        return f"{mins:02d}:{secs:02d}"

    def _start_process_timer(self) -> None:
        self._stop_process_timer_loop()
        self._run_started_at = time.monotonic()
        self._set_status_badge("running")
        self.lbl_process_timer.config(text="00:00", fg=THEME["cyan"])
        self._tick_process_timer()

    def _tick_process_timer(self) -> None:
        if not self._is_running or self._run_started_at is None:
            return
        elapsed = time.monotonic() - self._run_started_at
        self.lbl_process_timer.config(text=self._format_elapsed(elapsed))
        self._timer_after_id = self.root.after(1000, self._tick_process_timer)

    def _stop_process_timer_loop(self) -> None:
        if self._timer_after_id is not None:
            try:
                self.root.after_cancel(self._timer_after_id)
            except Exception:
                pass
            self._timer_after_id = None

    def _finish_process_timer(self, success: bool) -> str:
        self._stop_process_timer_loop()
        elapsed = (time.monotonic() - self._run_started_at) if self._run_started_at is not None else 0.0
        formatted = self._format_elapsed(elapsed)
        if success:
            self._set_status_badge("ready", "● SELESAI")
            self.lbl_process_timer.config(text=formatted, fg=THEME["tag_aktif"])
        else:
            self._set_status_badge("error", "● ERROR")
            self.lbl_process_timer.config(text=formatted, fg=THEME["tag_error"])
        return formatted

    def _set_busy(self, busy: bool) -> None:
        self._is_running = busy
        state = tk.DISABLED if busy else tk.NORMAL
        stop_state = tk.NORMAL if busy else tk.DISABLED
        self.root.after(0, lambda: self.btn_setup.config(state=state))
        self.root.after(0, lambda: self.btn_start.config(state=state))
        self.root.after(0, lambda: self.btn_stop_loop.config(state=stop_state))

    def _set_browser_waiting(self, waiting: bool) -> None:
        state = tk.NORMAL if waiting else tk.DISABLED
        self.root.after(0, lambda: self.btn_close_browser.config(state=state))

    def _refresh_accounts_table(self) -> None:
        records = load_accounts_registry()
        today_str = datetime.now().strftime("%Y-%m-%d")

        def _is_ready_reload(rec: dict) -> bool:
            st_val = str(rec.get("credit_status", ""))
            rd = str(rec.get("reload_date", "")).strip()
            return st_val == CREDIT_STATUS_EXHAUSTED and bool(rd) and rd <= today_str

        total = len(records)
        active_cnt = sum(1 for r in records if r.get("credit_status") == CREDIT_STATUS_ACTIVE)
        exhausted_cnt = sum(1 for r in records if r.get("credit_status") == CREDIT_STATUS_EXHAUSTED)
        ready_reload_cnt = sum(1 for r in records if _is_ready_reload(r))
        error_cnt = sum(1 for r in records if str(r.get("credit_status", "")).strip().lower().startswith("error"))
        self.lbl_summary.config(
            text=(
                f"Total: {total}  |  Aktif: {active_cnt}  |  Habis: {exhausted_cnt}  "
                f"|  Siap Reload: {ready_reload_cnt}  |  Error: {error_cnt}"
            )
        )

        selected_id = self._get_selected_account_id()
        for item in self.tree_accounts.get_children():
            self.tree_accounts.delete(item)

        flt = self.var_filter_status.get()
        query = self.var_search.get().strip().lower() if hasattr(self, "var_search") else ""

        for rec in records:
            st = str(rec.get("credit_status", CREDIT_STATUS_ACTIVE))
            rd = str(rec.get("reload_date", "")).strip()
            ready_reload = _is_ready_reload(rec)

            if flt == "Siap Reload":
                if not ready_reload:
                    continue
            elif flt != "Semua" and st != flt:
                continue

            if query:
                haystack = " ".join([
                    str(rec.get("label", "")),
                    str(rec.get("email", "")),
                    str(rec.get("notes", "")),
                    rd,
                ]).lower()
                if query not in haystack:
                    continue

            acc_id = str(rec.get("id", ""))
            if ready_reload:
                tag = "siap_reload"
                rd_display = f"{rd} (Siap!)"
            elif st == CREDIT_STATUS_EXHAUSTED:
                tag = "habis"
                rd_display = rd or "-"
            elif st == "Limit / Hold":
                tag = "hold"
                rd_display = rd or "-"
            elif st.strip().lower().startswith("error"):
                tag = "error"
                rd_display = rd or "-"
            else:
                tag = "aktif"
                rd_display = rd or "-"

            self.tree_accounts.insert(
                "",
                tk.END,
                iid=acc_id,
                values=(
                    rec.get("label", acc_id),
                    st,
                    rd_display,
                    rec.get("email", "-"),
                    rec.get("notes", ""),
                    rec.get("created_at", "-"),
                ),
                tags=(tag,),
            )

        if selected_id and self.tree_accounts.exists(selected_id):
            self.tree_accounts.selection_set(selected_id)

    def _get_selected_account_id(self) -> str | None:
        sel = self.tree_accounts.selection()
        return sel[0] if sel else None

    def _on_open_selected_account(self) -> None:
        acc_id = self._get_selected_account_id()
        if not acc_id:
            messagebox.showinfo("Pilih Akun", "Pilih salah satu akun Muse dari tabel terlebih dahulu.")
            return
        muse_url = self.var_muse_url.get().strip() or "https://muse.ai"

        def worker() -> None:
            try:
                open_saved_muse_session(acc_id, muse_url=muse_url, log=self.append_log)
            except Exception as exc:
                self.append_log(f"ERROR membuka sesi akun '{acc_id}': {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_open_selected_meta_account(self) -> None:
        acc_id = self._get_selected_account_id()
        if not acc_id:
            messagebox.showinfo("Pilih Akun", "Pilih salah satu akun Muse dari tabel terlebih dahulu.")
            return
        meta_url = "https://accountscenter.meta.com/password_and_security/"

        def worker() -> None:
            try:
                open_saved_muse_session(acc_id, muse_url=meta_url, log=self.append_log)
            except Exception as exc:
                self.append_log(f"ERROR membuka Meta Account untuk '{acc_id}': {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_set_selected_status(self, new_status: str) -> None:
        acc_id = self._get_selected_account_id()
        if not acc_id:
            messagebox.showinfo("Pilih Akun", "Pilih salah satu akun Muse dari tabel terlebih dahulu.")
            return
        records = load_accounts_registry()
        current = next((r for r in records if r.get("id") == acc_id), None)
        if not current:
            return
        update_account_entry(acc_id, credit_status=new_status)
        self._refresh_accounts_table()
        self.append_log(f"Status kredit '{current.get('label', acc_id)}' diubah ke: {new_status}")

    def _on_copy_selected_cookies(self) -> None:
        acc_id = self._get_selected_account_id()
        if not acc_id:
            messagebox.showinfo("Pilih Akun", "Pilih salah satu akun Muse dari tabel terlebih dahulu.")
            return
        records = load_accounts_registry()
        rec = next((r for r in records if r.get("id") == acc_id), None)
        if not rec:
            return

        label = str(rec.get("label") or acc_id)
        cookies_rel = str(rec.get("cookies_file", "")).strip()
        cookies_path = Path(cookies_rel) if cookies_rel else (COOKIES_DIR / f"{acc_id}_cookies.json")
        if not cookies_path.is_absolute():
            cookies_path = BASE_DIR / cookies_path

        if not cookies_path.exists():
            sess_rel = str(rec.get("session_file", "")).strip()
            sess_path = Path(sess_rel) if sess_rel else (BASE_DIR / "data" / "sessions" / f"{acc_id}.json")
            if not sess_path.is_absolute():
                sess_path = BASE_DIR / sess_path
            if not sess_path.exists():
                messagebox.showwarning(
                    "Session Tidak Ditemukan",
                    f"File session JSON untuk '{label}' belum tersedia:\n{sess_path}",
                )
                return
            try:
                export_cookies_json(sess_path, cookies_path)
            except Exception as exc:
                messagebox.showerror("Gagal Ekspor Cookies", f"Gagal mengekspor cookies JSON:\n{exc}")
                return

        try:
            cookies_text = cookies_path.read_text(encoding="utf-8")
            self.root.clipboard_clear()
            self.root.clipboard_append(cookies_text)
            self.root.update()
            self.append_log(f"Cookies JSON {label} disalin ke clipboard!")
            self.btn_copy_cookies.config(text="✓ Cookies Tersalin!")
            self.root.after(1800, lambda: self.btn_copy_cookies.config(text="Copy Cookies JSON"))
        except Exception as exc:
            messagebox.showerror("Gagal Menyalin", f"Gagal menyalin cookies ke clipboard:\n{exc}")

    def _on_open_cookies_folder(self) -> None:
        try:
            COOKIES_DIR.mkdir(parents=True, exist_ok=True)
            if sys.platform == "win32":
                os.startfile(str(COOKIES_DIR))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(COOKIES_DIR)])
            else:
                try:
                    subprocess.Popen(["xdg-open", str(COOKIES_DIR)])
                except FileNotFoundError:
                    messagebox.showinfo("Folder Cookies", f"Folder cookies:\n{COOKIES_DIR}")
            self.append_log(f"Membuka folder cookies: {COOKIES_DIR}")
        except Exception as exc:
            messagebox.showerror("Gagal Membuka Folder", f"Gagal membuka folder cookies:\n{exc}")

    def _on_import_cookies_dialog(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("+ Import Akun dari Cookies JSON")
        dlg.geometry("580x460")
        dlg.resizable(True, True)
        dlg.minsize(480, 380)
        dlg.configure(bg=THEME["bg_canvas"])
        dlg.transient(self.root)
        dlg.grab_set()
        self._apply_window_icon(dlg)
        apply_dark_titlebar(dlg)

        frm = ttk.Frame(dlg, style="Card.TFrame", padding=14)
        frm.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        var_lbl = tk.StringVar()
        var_email = tk.StringVar()
        var_notes = tk.StringVar()

        ttk.Label(frm, text="Nama / Label Akun:", style="Card.TLabel").grid(row=0, column=0, sticky=tk.W, pady=4, padx=(0, 8))
        ttk.Entry(frm, textvariable=var_lbl, width=42).grid(row=0, column=1, sticky=tk.EW, pady=4)

        ttk.Label(frm, text="Email (Opsional):", style="Card.TLabel").grid(row=1, column=0, sticky=tk.W, pady=4, padx=(0, 8))
        ttk.Entry(frm, textvariable=var_email, width=42).grid(row=1, column=1, sticky=tk.EW, pady=4)

        ttk.Label(frm, text="Catatan (Opsional):", style="Card.TLabel").grid(row=2, column=0, sticky=tk.W, pady=4, padx=(0, 8))
        ttk.Entry(frm, textvariable=var_notes, width=42).grid(row=2, column=1, sticky=tk.EW, pady=4)

        lbl_row = ttk.Frame(frm, style="Card.TFrame")
        lbl_row.grid(row=3, column=0, columnspan=2, sticky=tk.EW, pady=(8, 4))
        ttk.Label(
            lbl_row,
            text="Paste Cookies JSON (Cookie-Editor array [...] atau Playwright storage_state):",
            style="Cyan.TLabel",
        ).pack(side=tk.LEFT)

        def _pick_json_file() -> None:
            fpath = filedialog.askopenfilename(
                parent=dlg,
                title="Pilih File Cookies JSON dari Chrome",
                filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")],
            )
            if not fpath:
                return
            try:
                content = Path(fpath).read_text(encoding="utf-8")
            except Exception as exc:
                messagebox.showwarning("Gagal Baca File", str(exc), parent=dlg)
                return
            txt_cookies.delete("1.0", tk.END)
            txt_cookies.insert("1.0", content)
            if not var_lbl.get().strip():
                var_lbl.set(Path(fpath).stem)

        ttk.Button(
            lbl_row,
            text="Pilih File JSON...",
            style="Secondary.TButton",
            command=_pick_json_file,
        ).pack(side=tk.RIGHT)

        txt_cookies = scrolledtext.ScrolledText(
            frm,
            height=11,
            font=("Consolas", 9),
            bg=THEME["bg_terminal"],
            fg="#CBD5E1",
            insertbackground=THEME["cyan"],
            selectbackground=THEME["primary"],
            selectforeground=THEME["text_bright"],
            relief="flat",
            borderwidth=0,
            highlightthickness=1,
            highlightbackground=THEME["border"],
            highlightcolor=THEME["primary"],
            padx=8,
            pady=6,
        )
        txt_cookies.grid(row=4, column=0, columnspan=2, sticky=tk.NSEW, pady=(0, 10))

        frm.columnconfigure(1, weight=1)
        frm.rowconfigure(4, weight=1)

        var_open_after = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            frm,
            text="Langsung buka Muse & login ulang (verifikasi & simpan sesi/cookies terbaru)",
            style="Card.TCheckbutton",
            variable=var_open_after,
        ).grid(row=5, column=0, columnspan=2, sticky=tk.W, pady=(0, 8))

        def _launch_relogin(rec: dict) -> None:
            muse_url = self.var_muse_url.get().strip() or "https://muse.ai"
            acc_id = str(rec["id"])
            acc_label = str(rec["label"])

            def _worker() -> None:
                try:
                    open_saved_muse_session(
                        acc_id,
                        muse_url=muse_url,
                        label=acc_label,
                        log=self.append_log,
                    )
                except Exception as exc:
                    self.append_log(f"ERROR saat membuka sesi login ulang '{acc_label}': {exc}")
                finally:
                    self.root.after(0, self._refresh_accounts_table)

            threading.Thread(target=_worker, daemon=True).start()

        def _do_import() -> None:
            raw_json = txt_cookies.get("1.0", tk.END).strip()
            try:
                rec = import_cookies_json_account(
                    label=var_lbl.get(),
                    raw_cookies_json=raw_json,
                    email=var_email.get(),
                    notes=var_notes.get(),
                )
            except Exception as exc:
                messagebox.showwarning("Import Cookies Gagal", str(exc), parent=dlg)
                return

            self._refresh_accounts_table()
            if self.tree_accounts.exists(rec["id"]):
                self.tree_accounts.selection_set(rec["id"])
                self.tree_accounts.see(rec["id"])
            self.append_log(
                f"Berhasil import akun '{rec['label']}' ({rec['id']}) dari Cookies JSON!"
            )
            should_open = bool(var_open_after.get())
            dlg.destroy()
            if should_open:
                self.append_log(
                    f"Membuka '{rec['label']}' untuk verifikasi / login ulang & simpan sesi terbaru..."
                )
                _launch_relogin(rec)

        def _do_manual_login() -> None:
            try:
                rec = create_manual_login_account(
                    label=var_lbl.get(),
                    email=var_email.get(),
                    notes=var_notes.get() or "Pindahan Chrome (login ulang manual)",
                )
            except Exception as exc:
                messagebox.showwarning("Gagal Buat Akun", str(exc), parent=dlg)
                return

            self._refresh_accounts_table()
            if self.tree_accounts.exists(rec["id"]):
                self.tree_accounts.selection_set(rec["id"])
                self.tree_accounts.see(rec["id"])
            self.append_log(
                f"Slot akun '{rec['label']}' ({rec['id']}) dibuat — membuka browser untuk login ulang manual..."
            )
            dlg.destroy()
            _launch_relogin(rec)

        btns = ttk.Frame(frm, style="Card.TFrame")
        btns.grid(row=6, column=0, columnspan=2, sticky=tk.EW)
        ttk.Button(
            btns,
            text="Login Manual (Tanpa Cookies)",
            style="Success.TButton",
            command=_do_manual_login,
        ).pack(side=tk.LEFT)
        ttk.Button(btns, text="Batal", style="Secondary.TButton", command=dlg.destroy).pack(
            side=tk.RIGHT, padx=(8, 0)
        )
        ttk.Button(btns, text="Import & Simpan", style="Primary.TButton", command=_do_import).pack(side=tk.RIGHT)

    def _on_delete_selected_account(self) -> None:
        acc_id = self._get_selected_account_id()
        if not acc_id:
            messagebox.showinfo("Pilih Akun", "Pilih salah satu akun Muse dari tabel terlebih dahulu.")
            return
        records = load_accounts_registry()
        rec = next((r for r in records if r.get("id") == acc_id), None)
        if not rec:
            return
        label = str(rec.get("label", acc_id))
        if not messagebox.askyesno(
            "Konfirmasi Hapus Akun",
            f"Yakin ingin menghapus akun '{label}' beserta file session JSON-nya?",
        ):
            return
        if delete_account_entry(acc_id, delete_session_file=True):
            self._refresh_accounts_table()
            self.append_log(f"Akun '{label}' ({acc_id}) berhasil dihapus.")

    def _on_delete_all_error_accounts(self) -> None:
        records = load_accounts_registry()
        err_count = sum(1 for r in records if str(r.get("credit_status", "")).strip().lower().startswith("error"))
        if err_count == 0:
            messagebox.showinfo("Tidak Ada Error", "Tidak ada akun berstatus Error untuk dihapus.")
            return
        if not messagebox.askyesno(
            "Konfirmasi Hapus Semua Error",
            f"Ditemukan {err_count} akun berstatus Error.\nHapus semua akun Error beserta file session JSON-nya?",
        ):
            return
        deleted = delete_error_accounts(delete_session_files=True)
        self._refresh_accounts_table()
        self.append_log(f"Berhasil menghapus {deleted} akun berstatus Error.")

    def _on_renumber_accounts(self) -> None:
        if not messagebox.askyesno(
            "Rapikan Nomor Akun",
            "Rapikan semua ID, label 'Muse #NNN', dan nama file session/cookies menjadi urut #001 s.d. akhir?\n"
            "(Backup registry otomatis dibuat sebelum proses.)",
        ):
            return
        try:
            updated = renumber_accounts_registry()
            self._refresh_accounts_table()
            msg = f"Berhasil merapikan nomor {len(updated)} akun menjadi urut #001 s.d. #{len(updated):03d}."
            self.append_log(msg)
            messagebox.showinfo("Rapikan Nomor Selesai", msg)
        except Exception as exc:
            self.append_log(f"Gagal merapikan nomor akun: {exc}")
            messagebox.showerror("Gagal Merapikan Nomor", f"Terjadi kesalahan:\n{exc}")

    def _on_bulk_import_folder(self) -> None:
        folder = filedialog.askdirectory(title="Pilih Folder Berisi File Cookies JSON")
        if not folder:
            return
        try:
            res = bulk_import_cookies_folder(folder)
            self._refresh_accounts_table()
            n_imp = len(res["imported"])
            n_dup = len(res["skipped_duplicates"])
            n_exc = len(res["skipped_excluded"])
            n_err = len(res["errors"])
            summary = (
                f"Berhasil diimpor: {n_imp}\n"
                f"Duplikat dilewati: {n_dup}\n"
                f"Dikecualikan (Aditya / AKUN MUSE 3): {n_exc}\n"
                f"Error/Ditolak: {n_err}"
            )
            self.append_log(
                f"Bulk Import Folder selesai ({folder}): impor={n_imp}, duplikat={n_dup}, "
                f"dikecualikan={n_exc}, error={n_err}."
            )
            messagebox.showinfo("Bulk Import Selesai", summary)
        except Exception as exc:
            self.append_log(f"Gagal Bulk Import Folder: {exc}")
            messagebox.showerror("Gagal Bulk Import", f"Terjadi kesalahan:\n{exc}")

    def _on_edit_selected_account(self) -> None:
        acc_id = self._get_selected_account_id()
        if not acc_id:
            messagebox.showinfo("Pilih Akun", "Pilih salah satu akun Muse dari tabel terlebih dahulu.")
            return
        records = load_accounts_registry()
        rec = next((r for r in records if r.get("id") == acc_id), None)
        if not rec:
            return

        dlg = tk.Toplevel(self.root)
        dlg.title(f"Edit Akun & Tgl Reload ({acc_id})")
        dlg.geometry("540x320")
        dlg.resizable(False, False)
        dlg.configure(bg=THEME["bg_canvas"])
        dlg.transient(self.root)
        dlg.grab_set()
        self._apply_window_icon(dlg)
        apply_dark_titlebar(dlg)

        frm = ttk.Frame(dlg, style="Card.TFrame", padding=16)
        frm.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        var_lbl = tk.StringVar(value=str(rec.get("label", "")))
        var_st = tk.StringVar(value=str(rec.get("credit_status", CREDIT_STATUS_ACTIVE)))
        var_reload = tk.StringVar(value=str(rec.get("reload_date", "")))
        var_notes = tk.StringVar(value=str(rec.get("notes", "")))

        ttk.Label(frm, text="Nama / Label Akun:", style="Card.TLabel").grid(row=0, column=0, sticky=tk.W, pady=5)
        ttk.Entry(frm, textvariable=var_lbl, width=38).grid(row=0, column=1, sticky=tk.EW, pady=5)

        ttk.Label(frm, text="Status Kredit:", style="Card.TLabel").grid(row=1, column=0, sticky=tk.W, pady=5)
        ttk.Combobox(
            frm,
            textvariable=var_st,
            values=CREDIT_STATUS_OPTIONS,
            state="readonly",
            width=36,
        ).grid(row=1, column=1, sticky=tk.EW, pady=5)

        ttk.Label(frm, text="Tanggal Reload (YYYY-MM-DD):", style="Card.TLabel").grid(
            row=2, column=0, sticky=tk.W, pady=5
        )
        ttk.Entry(frm, textvariable=var_reload, width=38).grid(row=2, column=1, sticky=tk.EW, pady=5)

        quick_row = ttk.Frame(frm, style="Card.TFrame")
        quick_row.grid(row=3, column=1, sticky=tk.W, pady=(2, 8))

        def _set_reload_offset(days: int) -> None:
            target_dt = datetime.now() + timedelta(days=days)
            var_reload.set(target_dt.strftime("%Y-%m-%d"))

        ttk.Button(
            quick_row, text="+1 Hari", style="Secondary.TButton", width=8, command=lambda: _set_reload_offset(1)
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            quick_row, text="+7 Hari", style="Secondary.TButton", width=8, command=lambda: _set_reload_offset(7)
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            quick_row, text="+30 Hari", style="Secondary.TButton", width=8, command=lambda: _set_reload_offset(30)
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            quick_row, text="Kosongkan", style="Secondary.TButton", width=10, command=lambda: var_reload.set("")
        ).pack(side=tk.LEFT)

        ttk.Label(frm, text="Catatan:", style="Card.TLabel").grid(row=4, column=0, sticky=tk.W, pady=5)
        ttk.Entry(frm, textvariable=var_notes, width=38).grid(row=4, column=1, sticky=tk.EW, pady=5)

        frm.columnconfigure(1, weight=1)

        def _save() -> None:
            rd_val = var_reload.get().strip()
            if rd_val and not re.match(r"^\d{4}-\d{2}-\d{2}$", rd_val):
                messagebox.showwarning(
                    "Format Tanggal Salah",
                    "Tanggal Reload harus dalam format YYYY-MM-DD (contoh: 2026-12-27) atau dikosongkan.",
                    parent=dlg,
                )
                return
            update_account_entry(
                acc_id,
                label=var_lbl.get(),
                credit_status=var_st.get(),
                notes=var_notes.get(),
                reload_date=rd_val,
            )
            self._refresh_accounts_table()
            self.append_log(
                f"Akun '{acc_id}' diperbarui -> Label: '{var_lbl.get().strip()}', "
                f"Status: '{var_st.get()}', Tgl Reload: '{rd_val or '-'}'"
            )
            dlg.destroy()

        btns = ttk.Frame(frm, style="Card.TFrame")
        btns.grid(row=5, column=0, columnspan=2, sticky=tk.E, pady=(14, 0))
        ttk.Button(btns, text="Batal", style="Secondary.TButton", command=dlg.destroy).pack(
            side=tk.RIGHT, padx=(8, 0)
        )
        ttk.Button(btns, text="Simpan", style="Primary.TButton", command=_save).pack(side=tk.RIGHT)

    def _on_close_browser(self) -> None:
        self._close_browser_event.set()

    def _on_stop_loop(self) -> None:
        self._stop_loop_event.set()
        self.append_log("Permintaan Stop Loop diterima — akan berhenti setelah proses/jeda saat ini.")
        self.root.after(0, lambda: self.btn_stop_loop.config(state=tk.DISABLED))

    def _on_window_close(self) -> None:
        self._stop_loop_event.set()
        self._close_browser_event.set()
        self.root.destroy()

    def _on_setup_profile(self) -> None:
        if self._is_running:
            return
        self._set_busy(True)
        self.root.after(0, lambda: self._set_status_badge("running", "● SETUP GMAIL"))
        vpn_path = self.var_vpn_path.get().strip()

        def worker() -> None:
            try:
                open_profile_for_setup(DEFAULT_PROFILE_DIR, vpn_path, log=self.append_log)
            except Exception as exc:
                self.append_log(f"ERROR saat membuka profil: {exc}\n{traceback.format_exc()}")
            finally:
                self.root.after(0, lambda: self._set_status_badge("ready"))
                self._set_busy(False)

        threading.Thread(target=worker, daemon=True).start()

    def _on_start_automation(self) -> None:
        if self._is_running:
            return
        self._close_browser_event.clear()
        self._stop_loop_event.clear()

        gmail_email = self.var_gmail.get().strip()
        gmail_password = self.var_gmail_pass.get()
        totp_secret = self.var_totp_secret.get().strip()
        use_gmail_pool = bool(self.var_use_gmail_pool.get()) if hasattr(self, "var_use_gmail_pool") else False
        domain_otp_url = self.var_domain_otp_url.get().strip() if hasattr(self, "var_domain_otp_url") else ""
        raw_ref = self.var_referral.get().strip()
        vpn_id = self.var_vpn_id.get().strip()
        vpn_path = self.var_vpn_path.get().strip()
        muse_url = self.var_muse_url.get().strip() or "https://muse.ai"
        keep_open = bool(self.var_keep_open.get())
        auto_loop_enabled = bool(self.var_auto_loop.get())
        auto_click_hma = bool(self.var_auto_click_hma.get())
        hma_xy_raw = self.var_hma_xy.get().strip()
        min_delay, max_delay = compute_loop_delay(self.var_delay_min.get(), self.var_delay_max.get())
        try:
            loop_target = max(0, int(self.var_loop_target.get().strip() or "0"))
        except Exception:
            loop_target = 0

        if use_gmail_pool and not pick_random_active_gmail():
            messagebox.showwarning(
                "Pool Gmail Kosong / Habis",
                "Tidak ada akun Gmail berstatus Aktif di Pool Gmail.\n"
                "Tambahkan Gmail di tab '3. Pool Gmail & OTP Domain' atau reset status akun yang diblokir.",
            )
            return

        initial_profile = {
            "name": self.var_name.get().strip(),
            "dob": self.var_dob.get().strip(),
            "password": self.var_muse_pass.get(),
            "contact_email": self.var_contact_email.get().strip(),
        }

        self._set_busy(True)

        def worker() -> None:
            run_idx = 0
            success_count = 0
            last_status = "FAILED"
            last_pool_email = ""
            ref_candidates = [c for c in re.split(r"[,;\s]+", raw_ref) if c.strip()]

            try:
                while True:
                    run_idx += 1
                    self._close_browser_event.clear()

                    active_gmail_email = gmail_email
                    active_gmail_password = gmail_password
                    active_totp_secret = totp_secret
                    active_gmail_profile_dir = DEFAULT_PROFILE_DIR
                    selected_pool_entry = None

                    if use_gmail_pool:
                        exclude_set = {last_pool_email} if last_pool_email else None
                        selected_pool_entry = pick_random_active_gmail(exclude_emails=exclude_set)
                        if selected_pool_entry is None:
                            selected_pool_entry = pick_random_active_gmail()
                        if selected_pool_entry is None:
                            msg = "Semua akun di Pool Gmail sudah habis / ditandai gagal. Proses dihentikan."
                            self.append_log(f"PERINGATAN: {msg}")
                            self.root.after(0, lambda m=msg: messagebox.showwarning("Pool Gmail Habis", m))
                            break
                        active_gmail_email = str(selected_pool_entry["email"])
                        active_gmail_password = str(selected_pool_entry.get("password") or gmail_password)
                        active_totp_secret = str(selected_pool_entry.get("totp_secret") or totp_secret)
                        active_gmail_profile_dir = resolve_gmail_pool_profile_path(selected_pool_entry)
                        last_pool_email = active_gmail_email
                        self.append_log(
                            f"[Pool Gmail] Terpilih secara acak: {active_gmail_email} "
                            f"(profil: {selected_pool_entry.get('profile_dir', active_gmail_profile_dir)})"
                        )

                    if run_idx == 1:
                        prof = initial_profile
                    else:
                        prof = generate_random_account_profile()
                        self.root.after(0, lambda p=prof: self._apply_random_profile(p))
                        self.append_log(
                            f"=== Auto-Loop Akun #{run_idx} === Data random baru: "
                            f"{prof['name']} | {prof['dob']} | {prof['contact_email']}"
                        )

                    chosen_ref = pick_referral_code(raw_ref)
                    if len(ref_candidates) > 1 and chosen_ref:
                        self.append_log(
                            f"Kode referral terpilih secara acak ({len(ref_candidates)} pilihan): {chosen_ref}"
                        )

                    cfg = AutomationConfig(
                        gmail_email=active_gmail_email,
                        gmail_password=active_gmail_password,
                        totp_secret=active_totp_secret,
                        muse_name=prof["name"],
                        muse_dob=prof["dob"],
                        muse_password=prof["password"],
                        referral_code=chosen_ref,
                        contact_email=prof["contact_email"],
                        muse_email=prof["contact_email"],
                        vpn_extension_id=vpn_id,
                        vpn_extension_path=vpn_path,
                        muse_url=muse_url,
                        gmail_profile_dir=active_gmail_profile_dir,
                        domain_otp_profile_dir=DEFAULT_DOMAIN_OTP_PROFILE_DIR,
                        domain_otp_url=domain_otp_url,
                        keep_browser_open=keep_open,
                        auto_close_on_success=auto_loop_enabled,
                    )

                    self.root.after(0, self._start_process_timer)
                    run_started = time.monotonic()
                    try:
                        last_status = run_automation(
                            cfg,
                            log=self.append_log,
                            close_event=self._close_browser_event,
                            on_browser_waiting=self._set_browser_waiting,
                        )
                    except Exception as exc:
                        last_status = f"ERROR: {exc}"
                        self.append_log(f"ERROR fatal otomatisasi: {exc}\n{traceback.format_exc()}")

                    is_success = last_status == "SUCCESS"
                    elapsed_str = self._format_elapsed(time.monotonic() - run_started)
                    self.append_log(
                        f"Total waktu proses akun #{run_idx}: {elapsed_str} ({'Sukses' if is_success else 'Error'})"
                    )

                    if selected_pool_entry is not None:
                        if is_success:
                            mark_gmail_pool_status(
                                active_gmail_email,
                                GMAIL_POOL_STATUS_ACTIVE,
                                increment_success=True,
                            )
                        else:
                            mark_gmail_pool_status(
                                active_gmail_email,
                                GMAIL_POOL_STATUS_BLOCKED,
                                reason=last_status,
                                increment_fail=True,
                            )
                            self.append_log(
                                f"[Pool Gmail] {active_gmail_email} DITANDAI GAGAL/DIBLOKIR ({last_status})."
                            )
                        self.root.after(0, self._refresh_gmail_pool_table)

                    self.root.after(0, self._refresh_accounts_table)

                    if is_success:
                        success_count += 1
                    else:
                        notif_msg = (
                            f"Pembuatan akun Muse AI gagal pada akun #{run_idx}.\n"
                            f"Gmail: {active_gmail_email}\n"
                            f"Status: {last_status}\n\n"
                            "Proses dihentikan otomatis."
                        )
                        if selected_pool_entry is not None:
                            notif_msg += f"\nGmail '{active_gmail_email}' sudah ditandai Diblokir / Gagal di Pool."
                        self.root.after(
                            0,
                            lambda m=notif_msg: messagebox.showwarning("Gagal Buat Akun Muse — Dihentikan", m),
                        )
                        break

                    # Cek apakah lanjut Auto-Loop
                    if not auto_loop_enabled:
                        break
                    if self._stop_loop_event.is_set():
                        self.append_log(f"Auto-Loop dihentikan oleh user (total sukses: {success_count}).")
                        break
                    if loop_target > 0 and success_count >= loop_target:
                        self.append_log(f"Target Auto-Loop tercapai ({success_count}/{loop_target} akun sukses)!")
                        break

                    # Auto-klik tombol Refresh IP HMA jika diaktifkan
                    if auto_click_hma:
                        coords = parse_xy_coord(hma_xy_raw)
                        if coords:
                            self.append_log(
                                f"Mengklik otomatis tombol Refresh IP HMA di ({coords[0]}, {coords[1]})..."
                            )
                            click_screen_point(coords[0], coords[1], window_title_hint="HMA")
                        else:
                            self.append_log(
                                "PERINGATAN: Auto-Klik HMA aktif tapi koordinat X,Y belum direkam!"
                            )

                    # Random IP-refresh cooldown with live countdown
                    wait_sec = random.randint(min_delay, max_delay)
                    self.append_log(
                        f"Akun #{success_count} sukses & browser tertutup. "
                        f"Jeda Refresh IP {wait_sec} detik (silakan ganti IP HMA VPN sekarang)..."
                    )
                    self.root.after(0, self._stop_process_timer_loop)
                    countdown_end = time.monotonic() + wait_sec
                    cancelled = False
                    last_shown = -1
                    while True:
                        rem = int(max(0, round(countdown_end - time.monotonic())))
                        if rem != last_shown:
                            last_shown = rem
                            self.root.after(
                                0,
                                lambda r=rem, sc=success_count: (
                                    self._set_status_badge("jeda", f"● JEDA IP #{sc}"),
                                    self.lbl_process_timer.config(text=f"{r:02d}s", fg=THEME["tag_habis"]),
                                ),
                            )
                        if time.monotonic() >= countdown_end:
                            break
                        if self._stop_loop_event.wait(timeout=0.25):
                            cancelled = True
                            break
                    if cancelled:
                        self.append_log(f"Auto-Loop dibatalkan saat jeda IP (total sukses: {success_count}).")
                        break
            finally:
                final_ok = last_status == "SUCCESS"
                self.root.after(0, lambda ok=final_ok: self._finish_process_timer(ok))
                self.root.after(0, self._refresh_accounts_table)
                self._set_browser_waiting(False)
                self._set_busy(False)

        threading.Thread(target=worker, daemon=True).start()


def main() -> None:
    root = tk.Tk()
    MuseAutoRegisterApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
