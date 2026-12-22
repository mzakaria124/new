"""
Unit tests for Muse AI Auto-Register & Lightweight 100+ Account Manager (Playwright).
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import automation

try:
    import Muse
    import app
except Exception:
    Muse = None  # type: ignore[assignment]
    app = None  # type: ignore[assignment]


class TestAppHelpers(unittest.TestCase):
    def test_load_local_env_parses_values_and_ignores_comments(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env_file = Path(td) / ".env"
            env_file.write_text(
                "# Comment line\n"
                "GMAIL_EMAIL=user@example.com\n"
                'MUSE_REFERRAL_CODE="ABC123"\n'
                "SINGLE_QUOTED='hello'\n"
                "INVALID_LINE_NO_EQUALS\n",
                encoding="utf-8",
            )
            parsed = automation.load_local_env(env_file)
            if Muse is not None and app is not None:
                self.assertEqual(parsed, Muse.load_local_env(env_file))
                self.assertEqual(parsed, app.load_local_env(env_file))
            self.assertEqual(parsed["GMAIL_EMAIL"], "user@example.com")
            self.assertEqual(parsed["MUSE_REFERRAL_CODE"], "ABC123")
            self.assertEqual(parsed["SINGLE_QUOTED"], "hello")
            self.assertNotIn("INVALID_LINE_NO_EQUALS", parsed)

    def test_load_local_env_missing_file_returns_empty(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            parsed = automation.load_local_env(Path(td) / "nonexistent.env")
            self.assertEqual(parsed, {})

    @unittest.skipIf(Muse is None, "GUI/tkinter unavailable")
    def test_save_local_env_updates_keys_and_preserves_existing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env_file = Path(td) / ".env"
            env_file.write_text(
                "# Keep comment\n"
                "GMAIL_EMAIL=old@gmail.com\n"
                "GMAIL_PASSWORD=oldpass\n"
                "VPN_EXTENSION_ID=abc123\n",
                encoding="utf-8",
            )
            Muse.save_local_env(
                {
                    "GMAIL_EMAIL": "demo.user@example.com",
                    "GMAIL_PASSWORD": "TestPass@2026!",
                    "GMAIL_TOTP_SECRET": "",
                    "MUSE_REFERRAL_CODE": "RNNU1I",
                },
                env_path=env_file,
            )
            raw = env_file.read_text(encoding="utf-8")
            self.assertIn("# Keep comment", raw)
            parsed = automation.load_local_env(env_file)
            self.assertEqual(parsed["GMAIL_EMAIL"], "demo.user@example.com")
            self.assertEqual(parsed["GMAIL_PASSWORD"], "TestPass@2026!")
            self.assertEqual(parsed["GMAIL_TOTP_SECRET"], "")
            self.assertEqual(parsed["MUSE_REFERRAL_CODE"], "RNNU1I")
            self.assertEqual(parsed["VPN_EXTENSION_ID"], "abc123")

    def test_last_names_capitalized(self) -> None:
        self.assertIn("Lubis", automation.LAST_NAMES_ID)
        for name in automation.LAST_NAMES_ID:
            self.assertTrue(name[0].isupper(), f"Expected capitalized last name: {name}")

    def test_pick_referral_code_supports_empty_single_and_random_multiple(self) -> None:
        self.assertEqual(automation.pick_referral_code(""), "")
        self.assertEqual(automation.pick_referral_code("   , ;  "), "")
        self.assertEqual(automation.pick_referral_code("rnnu1i"), "RNNU1I")
        raw = "RNNU1I, abcd12; EFGH34  ijkl56"
        expected = {"RNNU1I", "ABCD12", "EFGH34", "IJKL56"}
        seen = {automation.pick_referral_code(raw) for _ in range(40)}
        self.assertTrue(seen.issubset(expected))
        self.assertGreaterEqual(len(seen), 2)

    @unittest.skipIf(Muse is None, "GUI/tkinter unavailable")
    def test_compute_loop_delay_clamps_and_defaults(self) -> None:
        self.assertEqual(Muse.compute_loop_delay("10", "20"), (10, 20))
        self.assertEqual(Muse.compute_loop_delay("bad", "bad"), (10, 20))
        self.assertEqual(Muse.compute_loop_delay("0", "5"), (1, 5))
        self.assertEqual(Muse.compute_loop_delay("25", "10"), (25, 25))

    def test_auto_close_on_success_closes_browser_even_with_keep_open(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = automation.AutomationConfig(
                gmail_email="main@gmail.com",
                gmail_password="pw",
                totp_secret="",
                muse_name="Budi Santoso",
                muse_dob="1995-05-10",
                muse_password="pass",
                referral_code="",
                contact_email="",
                gmail_profile_dir=Path(td) / "gmail",
                keep_browser_open=True,
                auto_close_on_success=True,
            )
            fake_page = MagicMock()
            fake_page.is_closed.return_value = False
            fake_page.evaluate.return_value = False
            fake_page.locator.return_value.first.wait_for.side_effect = Exception("no otp")
            fake_ctx = MagicMock()
            fake_ctx.new_page.return_value = fake_page
            fake_ctx.pages = [fake_page]
            fake_browser = MagicMock()
            fake_browser.new_context.return_value = fake_ctx
            fake_pw = MagicMock()
            fake_pw.__enter__.return_value = fake_pw

            waiting_events: list[bool] = []
            with (
                patch("automation.sync_playwright", return_value=fake_pw),
                patch("automation._launch_lightweight_browser", return_value=fake_browser),
                patch("automation.check_profile_lock", return_value=False),
                patch("automation._try_type_first", return_value=True),
                patch("automation._try_click_first", return_value=True),
                patch("automation._select_radix_dob", return_value=True),
                patch("automation._wait_for_post_signup_transition", return_value="chat"),
                patch("automation._complete_muse_onboarding", return_value=True),
                patch("automation._save_storage_state_safely", return_value=True),
                patch("automation.register_muse_account"),
                patch("automation.save_account_record"),
                patch("automation.time.sleep"),
            ):
                res = automation.run_automation(cfg, log=lambda _m: None, on_browser_waiting=waiting_events.append)

            self.assertEqual(res, "SUCCESS")
            self.assertEqual(waiting_events, [])
            fake_browser.close.assert_called_once()

    def test_parse_xy_coord_and_hma_env_persistence(self) -> None:
        self.assertEqual(automation.parse_xy_coord("1234,567"), (1234, 567))
        self.assertEqual(automation.parse_xy_coord("  800 , 420  "), (800, 420))
        self.assertIsNone(automation.parse_xy_coord(""))
        self.assertIsNone(automation.parse_xy_coord("abc,123"))

        if Muse is not None:
            with tempfile.TemporaryDirectory() as td:
                env_file = Path(td) / ".env"
                Muse.save_local_env({"HMA_REFRESH_XY": "1200,540"}, env_path=env_file)
                loaded = automation.load_local_env(env_file)
                self.assertEqual(loaded["HMA_REFRESH_XY"], "1200,540")

    def test_submit_login_email_with_retry_recovers_from_hydration_wipe(self) -> None:
        page = MagicMock()
        email_inp = MagicMock()
        email_inp.is_visible.return_value = True
        # Attempt 1: check after fill sees email, then during wait hydration wipes to "" -> triggers attempt 2!
        email_inp.input_value.side_effect = ["user@gmail.com", "", "user@gmail.com"]

        otp_inp = MagicMock()
        # Attempt 1: OTP not visible; Attempt 2: OTP becomes visible!
        otp_inp.is_visible.side_effect = [False, True]

        def fake_locator(sel):
            loc = MagicMock()
            if "security code" in sel or "one-time-code" in sel:
                loc.first = otp_inp
            else:
                loc.first = email_inp
            return loc

        page.locator.side_effect = fake_locator
        logs: list[str] = []
        with (
            patch("automation.time.sleep"),
            patch("automation._try_type_first", return_value=True) as mock_type,
            patch("automation._try_click_first", return_value=True) as mock_click,
        ):
            ok = automation._submit_login_email_with_retry(
                page,
                "user@gmail.com",
                ['input[placeholder="Mobile number or email"]'],
                log=logs.append,
                max_attempts=3,
            )

        self.assertTrue(ok)
        self.assertEqual(mock_type.call_count, 2)
        self.assertEqual(mock_click.call_count, 2)
        self.assertTrue(any("ter-reset oleh halaman" in m for m in logs))

    def test_human_type_uses_press_sequentially_and_falls_back_to_fill(self) -> None:
        page = MagicMock()
        loc = MagicMock()
        loc.bounding_box.return_value = {"x": 100, "y": 200, "width": 200, "height": 40}
        with patch("automation.time.sleep"):
            automation._human_type(page, loc, "hello@example.com", timeout_ms=2000)
        self.assertGreaterEqual(page.mouse.move.call_count, 8)
        typed_chars = "".join(c[0][0] for c in loc.press_sequentially.call_args_list)
        self.assertEqual(typed_chars, "hello@example.com")

        # Fallback to fill() when press_sequentially raises
        loc2 = MagicMock()
        loc2.bounding_box.return_value = None
        loc2.press_sequentially.side_effect = RuntimeError("not supported")
        with patch("automation.time.sleep"):
            automation._human_type(page, loc2, "fallback", timeout_ms=2000)
        loc2.fill.assert_any_call("fallback", timeout=2000)

    def test_fill_finish_account_form_randomizes_order_across_runs(self) -> None:
        page = MagicMock()
        orders = set()
        with (
            patch("automation.time.sleep"),
            patch("automation._try_type_first", return_value=True),
            patch("automation._select_radix_dob", return_value=True),
        ):
            for _ in range(25):
                order = tuple(
                    automation._fill_finish_account_form(
                        page, "Budi", "Santoso", "May", "10", "1995", log=lambda _m: None
                    )
                )
                self.assertEqual(set(order), {"First name", "Last name", "Month", "Day", "Year"})
                orders.add(order)
        self.assertGreaterEqual(len(orders), 3)

    def test_interpolate_cursor_points_ends_at_target(self) -> None:
        pts = automation._interpolate_cursor_points((100, 100), (800, 450), steps=12)
        self.assertEqual(len(pts), 12)
        self.assertEqual(pts[-1], (800, 450))


class TestAccountRegistryAndSessions(unittest.TestCase):
    def test_registry_crud_auto_numbering_and_credit_status_edit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            reg_file = Path(td) / "accounts_registry.json"
            sess1 = Path(td) / "sessions" / "muse-001.json"
            sess2 = Path(td) / "sessions" / "muse-002.json"

            cfg1 = automation.AutomationConfig(
                gmail_email="main@gmail.com",
                gmail_password="pw",
                totp_secret="",
                muse_name="Budi Santoso",
                muse_dob="1995-05-10",
                muse_password="pass1",
                referral_code="RNNU1I",
                contact_email="budi123@example.com",
            )
            cfg2 = automation.AutomationConfig(
                gmail_email="main@gmail.com",
                gmail_password="pw",
                totp_secret="",
                muse_name="Sari Dewi",
                muse_dob="1997-08-15",
                muse_password="pass2",
                contact_email="sari456@example.com",
            )

            rec1 = automation.register_muse_account(cfg1, session_file=sess1, registry_file=reg_file)
            rec2 = automation.register_muse_account(cfg2, session_file=sess2, registry_file=reg_file)

            self.assertEqual(rec1["id"], "muse-001")
            self.assertEqual(rec1["label"], "Muse #001 - Budi Santoso")
            self.assertEqual(rec1["credit_status"], automation.CREDIT_STATUS_ACTIVE)
            self.assertEqual(rec2["id"], "muse-002")
            self.assertEqual(rec2["label"], "Muse #002 - Sari Dewi")

            # Edit label, credit status -> Kredit Habis, reload_date, and notes
            ok = automation.update_account_entry(
                "muse-001",
                label="Akun Video #1 (Habis)",
                credit_status=automation.CREDIT_STATUS_EXHAUSTED,
                notes="Sudah generate 10 video",
                reload_date="2026-12-27",
                registry_file=reg_file,
            )
            self.assertTrue(ok)

            loaded = automation.load_accounts_registry(reg_file)
            self.assertEqual(len(loaded), 2)
            self.assertEqual(loaded[0]["label"], "Akun Video #1 (Habis)")
            self.assertEqual(loaded[0]["credit_status"], automation.CREDIT_STATUS_EXHAUSTED)
            self.assertEqual(loaded[0]["notes"], "Sudah generate 10 video")
            self.assertEqual(loaded[0]["reload_date"], "2026-12-27")

            # Unknown ID returns False
            self.assertFalse(automation.update_account_entry("muse-999", label="X", registry_file=reg_file))

    def test_delete_account_entry_and_delete_error_accounts_cleanup_sessions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            reg_file = Path(td) / "accounts_registry.json"
            sess_dir = Path(td) / "sessions"
            sess_dir.mkdir(parents=True, exist_ok=True)
            s1 = sess_dir / "muse-001.json"
            s2 = sess_dir / "muse-002.json"
            s3 = sess_dir / "muse-003.json"
            for s in (s1, s2, s3):
                s.write_text("{}", encoding="utf-8")

            base_cfg = automation.AutomationConfig(
                gmail_email="main@gmail.com",
                gmail_password="pw",
                totp_secret="",
                muse_name="Test User",
                muse_dob="1995-05-10",
                muse_password="pass",
                contact_email="t@example.com",
            )
            automation.register_muse_account(base_cfg, session_file=s1, credit_status=automation.CREDIT_STATUS_ACTIVE, registry_file=reg_file)
            automation.register_muse_account(base_cfg, session_file=s2, credit_status=automation.CREDIT_STATUS_ERROR, registry_file=reg_file)
            automation.register_muse_account(base_cfg, session_file=s3, credit_status=automation.CREDIT_STATUS_EXHAUSTED, registry_file=reg_file)

            # Delete all error accounts -> only muse-002 removed
            removed_err = automation.delete_error_accounts(delete_session_files=True, registry_file=reg_file)
            self.assertEqual(removed_err, 1)
            self.assertFalse(s2.exists())
            self.assertTrue(s1.exists())
            self.assertTrue(s3.exists())
            remaining_ids = [r["id"] for r in automation.load_accounts_registry(reg_file)]
            self.assertEqual(remaining_ids, ["muse-001", "muse-003"])

            # Delete single account muse-003 -> session file removed
            self.assertTrue(automation.delete_account_entry("muse-003", delete_session_file=True, registry_file=reg_file))
            self.assertFalse(s3.exists())
            self.assertEqual([r["id"] for r in automation.load_accounts_registry(reg_file)], ["muse-001"])
            self.assertFalse(automation.delete_account_entry("muse-999", registry_file=reg_file))

    def test_export_cookies_json_normalizes_fields_and_cleanup_deletes_cookies_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            storage_path = td_path / "sessions" / "muse-001.json"
            cookies_path = td_path / "cookies" / "muse-001_cookies.json"
            reg_file = td_path / "accounts_registry.json"
            storage_path.parent.mkdir(parents=True, exist_ok=True)
            storage_path.write_text(
                json.dumps(
                    {
                        "cookies": [
                            {
                                "name": "c_user",
                                "value": "1000123456",
                                "domain": ".meta.com",
                                "path": "/",
                                "expires": 1893456000.5,
                                "httpOnly": False,
                                "secure": True,
                                "sameSite": "None",
                            },
                            {
                                "name": "session_tok",
                                "value": "abc",
                                "domain": "muse.ai",
                                "path": "",
                                "expires": -1,
                                "httpOnly": True,
                                "secure": True,
                                "sameSite": "lax",
                            },
                        ],
                        "origins": [],
                    }
                ),
                encoding="utf-8",
            )

            out = automation.export_cookies_json(storage_path, cookies_path)
            self.assertEqual(out, cookies_path)
            self.assertTrue(cookies_path.exists())

            exported = json.loads(cookies_path.read_text(encoding="utf-8"))
            self.assertEqual(len(exported), 2)
            self.assertEqual(exported[0]["name"], "c_user")
            self.assertEqual(exported[0]["expirationDate"], 1893456000.5)
            self.assertEqual(exported[0]["expires"], 1893456000.5)
            self.assertEqual(exported[0]["sameSite"], "None")
            self.assertFalse(exported[0]["session"])

            self.assertEqual(exported[1]["name"], "session_tok")
            self.assertEqual(exported[1]["path"], "/")
            self.assertEqual(exported[1]["sameSite"], "Lax")
            self.assertTrue(exported[1]["session"])
            self.assertEqual(exported[1]["expires"], -1)
            self.assertNotIn("expirationDate", exported[1])

            # Register with cookies_file and verify delete_account_entry removes both files
            cfg = automation.AutomationConfig(
                gmail_email="main@gmail.com",
                gmail_password="pw",
                totp_secret="",
                muse_name="Cookie User",
                muse_dob="1995-05-10",
                muse_password="pass",
                contact_email="c@example.com",
            )
            rec = automation.register_muse_account(
                cfg,
                session_file=storage_path,
                cookies_file=cookies_path,
                registry_file=reg_file,
            )
            self.assertTrue(rec["cookies_file"])
            self.assertTrue(
                automation.delete_account_entry(rec["id"], delete_session_file=True, registry_file=reg_file)
            )
            self.assertFalse(storage_path.exists())
            self.assertFalse(cookies_path.exists())

    def test_import_cookies_json_account_normalizes_cookie_editor_and_registers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            reg_file = td_path / "accounts_registry.json"
            sess_dir = td_path / "sessions"
            cookies_dir = td_path / "cookies"

            cookie_editor_payload = json.dumps(
                [
                    {
                        "name": "datr",
                        "value": "xyz123",
                        "domain": ".meta.com",
                        "path": "/",
                        "expirationDate": 1893456000.25,
                        "httpOnly": True,
                        "secure": True,
                        "sameSite": "no_restriction",
                    },
                    {
                        "name": "muse_sess",
                        "value": "tok999",
                        "domain": "muse.ai",
                        "path": "",
                        "session": True,
                        "httpOnly": False,
                        "secure": True,
                        "sameSite": "unspecified",
                    },
                ]
            )

            rec = automation.import_cookies_json_account(
                label="Akun Import #1",
                raw_cookies_json=cookie_editor_payload,
                email="import1@example.com",
                notes="Dari Cookie-Editor",
                registry_file=reg_file,
                sessions_dir=sess_dir,
                cookies_dir=cookies_dir,
            )

            self.assertEqual(rec["id"], "muse-001")
            self.assertEqual(rec["label"], "Akun Import #1")
            self.assertEqual(rec["email"], "import1@example.com")
            self.assertEqual(rec["notes"], "Dari Cookie-Editor")
            self.assertEqual(rec["credit_status"], automation.CREDIT_STATUS_ACTIVE)

            session_file = sess_dir / "muse-001.json"
            cookies_file = cookies_dir / "muse-001_cookies.json"
            self.assertTrue(session_file.exists())
            self.assertTrue(cookies_file.exists())

            storage_state = json.loads(session_file.read_text(encoding="utf-8"))
            self.assertEqual(storage_state["origins"], [])
            self.assertEqual(len(storage_state["cookies"]), 2)
            self.assertEqual(storage_state["cookies"][0]["expires"], 1893456000.25)
            self.assertEqual(storage_state["cookies"][0]["sameSite"], "None")
            self.assertEqual(storage_state["cookies"][1]["expires"], -1)
            self.assertEqual(storage_state["cookies"][1]["sameSite"], "Lax")
            self.assertEqual(storage_state["cookies"][1]["path"], "/")

            # Also verify registry contains the imported account
            loaded = automation.load_accounts_registry(reg_file)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["id"], "muse-001")

    def test_save_storage_state_safely_writes_lightweight_json_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            session_path = Path(td) / "sessions" / "muse-001.json"
            ctx = MagicMock()
            ok = automation._save_storage_state_safely(ctx, session_path)
            self.assertTrue(ok)
            self.assertTrue(session_path.parent.exists())
            ctx.storage_state.assert_called_once_with(path=str(session_path))


class TestAutomationHelpers(unittest.TestCase):
    def test_no_legacy_jquery_contains_selectors_in_automation(self) -> None:
        src = (Path(__file__).resolve().parent / "automation.py").read_text(encoding="utf-8")
        self.assertNotIn(":contains(", src, "Playwright uses :has-text(), not jQuery :contains()")

    def test_get_totp_code_returns_6_digits(self) -> None:
        with patch("automation.time.sleep") as mock_sleep:
            code = automation.get_totp_code("JBSW Y3DP EHPK 3PXP", min_remaining=0)
            self.assertEqual(len(code), 6)
            self.assertTrue(code.isdigit())
            mock_sleep.assert_not_called()

    def test_normalize_selector(self) -> None:
        self.assertEqual(automation._normalize_selector('//button[text()="OK"]'), 'xpath=//button[text()="OK"]')
        self.assertEqual(automation._normalize_selector('(//div[@role="option"])[1]'), 'xpath=(//div[@role="option"])[1]')
        self.assertEqual(automation._normalize_selector('./span'), 'xpath=./span')
        self.assertEqual(automation._normalize_selector('xpath=//a'), 'xpath=//a')
        self.assertEqual(automation._normalize_selector('button:has-text("Continue")'), 'button:has-text("Continue")')
        self.assertEqual(automation._normalize_selector('text="Settings"'), 'text="Settings"')
        self.assertEqual(automation._normalize_selector('input[type="email"]'), 'input[type="email"]')

    def test_save_account_record_writes_clean_markdown_with_session_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "muse_accounts.md"
            sess = automation.SESSIONS_DIR / "muse-001.json"
            cfg = automation.AutomationConfig(
                gmail_email="test@gmail.com",
                gmail_password="secret",
                totp_secret="JBSWY3DPEHPK3PXP",
                muse_name="Budi Santoso",
                muse_dob="1995-05-10",
                muse_password="SuperSecret!99",
                referral_code="REF123",
                contact_email="budi@example.com",
            )
            logs: list[str] = []
            automation.save_account_record(
                cfg,
                "ERROR: line1\nline2 | pipe",
                log=logs.append,
                accounts_file=target,
                session_file=sess,
            )

            content = target.read_text(encoding="utf-8")
            self.assertIn("# Muse AI Registered Accounts", content)
            self.assertIn("Session JSON", content)
            self.assertIn("data/sessions/muse-001.json", content)
            self.assertIn("test@gmail.com", content)
            self.assertNotIn("SuperSecret!99", content)
            self.assertIn("[REDACTED]", content)
            self.assertIn("ERROR: line1 line2 / pipe", content)
            self.assertEqual(len(content.splitlines()), 5)

    def test_fetch_latest_otp_uses_isolated_gmail_context_and_keeps_it_reusable(self) -> None:
        gmail_context = MagicMock()
        gmail_page = MagicMock()
        gmail_page.is_closed.return_value = False
        gmail_page.evaluate.return_value = "Your verification code is 482910 for Muse."
        gmail_context.pages = [gmail_page]

        logs: list[str] = []
        with patch("automation.time.sleep"):
            otp = automation.fetch_latest_otp_from_gmail(gmail_context, log=logs.append, timeout_sec=10)

        self.assertEqual(otp, "482910")
        gmail_context.new_page.assert_not_called()
        gmail_page.goto.assert_called_with("https://mail.google.com/mail/u/0/#inbox", wait_until="domcontentloaded")
        gmail_page.close.assert_not_called()

    def test_select_radix_dob_uses_native_role_option_and_verifies(self) -> None:
        page = MagicMock()
        page.evaluate.return_value = "May"

        logs: list[str] = []
        with patch("automation.time.sleep"):
            ok = automation._select_radix_dob(page, "Month", "May", log=logs.append)

        self.assertTrue(ok)
        page.locator.assert_any_call('button[role="combobox"][aria-label="Month"]')
        page.get_by_role.assert_called_once_with("option", name="May", exact=True)
        page.get_by_role.return_value.first.click.assert_called_once_with(timeout=3000)
        self.assertTrue(any("Berhasil memilih Month: May" in msg for msg in logs))

    def test_select_radix_dob_js_fallback_when_role_click_fails(self) -> None:
        page = MagicMock()
        page.get_by_role.return_value.first.click.side_effect = Exception("not clickable")
        page.evaluate.side_effect = [True, "1998"]

        logs: list[str] = []
        with patch("automation.time.sleep"):
            ok = automation._select_radix_dob(page, "Year", "1998", log=logs.append)

        self.assertTrue(ok)
        self.assertEqual(page.evaluate.call_count, 2)
        self.assertTrue(any("Berhasil memilih Year: 1998" in msg for msg in logs))

    def test_check_profile_lock_detects_singleton_lock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prof = Path(td)
            (prof / "SingletonLock").write_text("", encoding="utf-8")
            logs: list[str] = []
            with patch("automation.os.name", "posix"):
                locked = automation.check_profile_lock(prof, log=logs.append)
            self.assertTrue(locked)
            self.assertTrue(any("SingletonLock" in m for m in logs))

    def test_is_context_alive(self) -> None:
        p_open = MagicMock()
        p_open.is_closed.return_value = False
        p_closed = MagicMock()
        p_closed.is_closed.return_value = True

        ctx_alive = MagicMock(pages=[p_closed, p_open])
        ctx_dead = MagicMock(pages=[p_closed])
        ctx_empty = MagicMock(pages=[])

        self.assertTrue(automation._is_context_alive(ctx_alive))
        self.assertFalse(automation._is_context_alive(ctx_dead))
        self.assertFalse(automation._is_context_alive(ctx_empty))

    def test_open_muse_settings_uses_two_step_hatch_dock_more_and_menuitem(self) -> None:
        page = MagicMock()
        # Dialog initially not visible, becomes visible after clicking hatch-dock-more -> Settings menuitem
        page.locator.return_value.first.is_visible.return_value = False
        logs: list[str] = []
        with patch("automation.time.sleep"), patch("automation._try_click_first", side_effect=[True, True]) as mock_click:
            ok = automation._open_muse_settings(page, log=logs.append)
        self.assertTrue(ok)
        self.assertEqual(mock_click.call_count, 2)
        first_selectors = mock_click.call_args_list[0][0][1]
        second_selectors = mock_click.call_args_list[1][0][1]
        self.assertIn('[data-testid="hatch-dock-more"]', first_selectors)
        self.assertIn('[role="menuitem"]:has-text("Settings")', second_selectors)

    def test_wait_for_post_signup_transition_detects_disclosure_and_setup(self) -> None:
        page = MagicMock()
        page.url = "https://muse.ai/access/disclosure"
        logs: list[str] = []
        with patch("automation.time.sleep"):
            state = automation._wait_for_post_signup_transition(page, log=logs.append, timeout_sec=5)
        self.assertEqual(state, "disclosure")

        page2 = MagicMock()
        page2.url = "https://muse.ai/?activation_view=setup"
        with patch("automation.time.sleep"):
            state2 = automation._wait_for_post_signup_transition(page2, log=logs.append, timeout_sec=5)
        self.assertEqual(state2, "setup")

    def test_complete_muse_onboarding_clicks_continue_on_disclosure_and_waits_chat(self) -> None:
        page = MagicMock()
        # First check: on /access/disclosure, after click leaves to ?activation_view=setup
        type(page).url = unittest.mock.PropertyMock(
            side_effect=[
                "https://muse.ai/access/disclosure",
                "https://muse.ai/access/disclosure",
                "https://muse.ai/?activation_view=setup",
                "https://muse.ai/?activation_view=setup",
                "https://muse.ai/?activation_view=setup",
            ]
        )
        logs: list[str] = []
        with (
            patch("automation.time.sleep"),
            patch("automation._try_click_first", return_value=True) as mock_click,
            patch("automation._wait_for_muse_chat_ready", return_value=True) as mock_ready,
        ):
            ok = automation._complete_muse_onboarding(page, log=logs.append, timeout_sec=30)
        self.assertTrue(ok)
        mock_click.assert_called_once()
        mock_ready.assert_called_once()

    def test_redeem_invite_code_fills_six_boxes_in_redeem_dialog_and_excludes_radios(self) -> None:
        page = MagicMock()
        dlg = MagicMock()
        dlg.count.return_value = 1
        boxes = MagicMock()
        boxes.count.return_value = 6
        per_box = [MagicMock() for _ in range(6)]
        boxes.nth.side_effect = lambda idx: per_box[idx]
        dlg.locator.return_value = boxes
        page.locator.return_value.last = dlg

        logs: list[str] = []
        with (
            patch("automation.time.sleep"),
            patch("automation._open_muse_settings", return_value=True),
            patch("automation._wait_for_any_text", side_effect=["redeem invite code", "redeem a code", "you're in"]),
            patch("automation._try_click_first", side_effect=[True, True, True]),
        ):
            ok = automation._redeem_invite_code(page, "RNNU1I", log=logs.append)

        self.assertTrue(ok)
        # Ensure radio inputs are explicitly excluded in locator filter
        input_filter = dlg.locator.call_args_list[0][0][0]
        self.assertIn(':not([type="radio"])', input_filter)
        for idx, ch in enumerate("RNNU1I"):
            per_box[idx].fill.assert_called_once_with(ch, timeout=1500)

    def test_redeem_invite_code_single_input_otp_types_via_keyboard_and_verifies_confirm(self) -> None:
        page = MagicMock()
        dlg = MagicMock()
        dlg.count.return_value = 1
        single_inp = MagicMock()
        single_inp.input_value.return_value = "RNNU1I"
        inputs_loc = MagicMock()
        inputs_loc.count.return_value = 1
        inputs_loc.first = single_inp

        confirm_btn = MagicMock()
        confirm_btn.count.return_value = 1
        confirm_btn.is_disabled.return_value = False
        confirm_btn.get_attribute.return_value = None
        confirm_loc = MagicMock()
        confirm_loc.first = confirm_btn

        def dlg_locator(sel):
            if "button" in sel:
                return confirm_loc
            return inputs_loc

        dlg.locator.side_effect = dlg_locator
        page.locator.return_value.last = dlg

        logs: list[str] = []
        with (
            patch("automation.time.sleep"),
            patch("automation._open_muse_settings", return_value=True),
            patch("automation._wait_for_any_text", side_effect=["redeem invite code", "redeem a code", "you're in"]),
            patch("automation._try_click_first", side_effect=[True, True, True]),
        ):
            ok = automation._redeem_invite_code(page, "rnnu1i", log=logs.append)

        self.assertTrue(ok)
        single_inp.focus.assert_called_once()
        page.keyboard.type.assert_called_once()
        self.assertEqual(page.keyboard.type.call_args[0][0], "RNNU1I")
        self.assertGreaterEqual(page.keyboard.type.call_args.kwargs.get("delay", 0), 60)
        self.assertTrue(any("tombol Confirm aktif" in m for m in logs))

    def test_swap_meta_contact_email_uses_verified_meta_account_and_login_security_flow(self) -> None:
        muse_context = MagicMock()
        muse_page = MagicMock()
        muse_page.is_closed.return_value = False
        meta_page = MagicMock()
        meta_page.is_closed.return_value = False
        meta_page.url = "https://accountscenter.meta.com/"
        meta_page.locator.return_value.count.return_value = 0

        # Simulate expect_page context manager yielding meta_page
        page_info = MagicMock(value=meta_page)
        muse_context.expect_page.return_value.__enter__.return_value = page_info

        logs: list[str] = []
        click_calls: list[list[str]] = []

        def fake_click(_pg, sels, timeout_ms=3000):
            click_calls.append(list(sels))
            # First Contact info check on Home fails so it clicks Login and security first
            if len(click_calls) == 2:
                return False
            return True

        with (
            patch("automation.time.sleep"),
            patch("automation._open_muse_settings", return_value=True),
            patch("automation._try_click_first", side_effect=fake_click),
            patch("automation._try_type_first", return_value=True) as mock_type,
            patch("automation._fill_topmost_visible_input", return_value=True) as mock_fill_top,
            patch("automation._click_visible_exact_button", return_value=True) as mock_exact_btn,
            patch("automation._wait_until_text_absent_or_present", return_value="email added"),
            patch("automation._wait_for_any_text", return_value="ok"),
            patch("automation.fetch_latest_otp_from_gmail", return_value="965188"),
        ):
            ok = automation._swap_meta_contact_email(
                muse_context=muse_context,
                muse_page=muse_page,
                gmail_email="old@gmail.com",
                contact_email="new@example.com",
                get_gmail_context=MagicMock(),
                log=logs.append,
            )

        self.assertTrue(ok)
        # First click must prioritize div[role="button"] Meta Account
        self.assertEqual(click_calls[0][0], '[role="dialog"] [role="button"]:has-text("Meta Account")')
        # Add email input must prioritize plain input[type="text"] (verified live DOM)
        self.assertEqual(mock_type.call_args_list[0][0][1][0], 'input[type="text"]')
        # OTP fills topmost visible input and clicks topmost exact "Next", then exact "Delete"
        mock_fill_top.assert_called_once()
        exact_labels = [c[0][1] for c in mock_exact_btn.call_args_list]
        self.assertEqual(exact_labels, ["Next", "Delete"])

    def test_click_visible_gmail_delete_skips_hidden_and_clicks_visible_toolbar_button(self) -> None:
        gmail_page = MagicMock()
        hidden_btn = MagicMock()
        hidden_btn.is_visible.return_value = False
        visible_btn = MagicMock()
        visible_btn.is_visible.return_value = True

        loc = MagicMock()
        loc.count.return_value = 2
        loc.nth.side_effect = [hidden_btn, visible_btn]
        gmail_page.locator.return_value = loc
        gmail_page.evaluate.return_value = "conversation moved to trash."

        logs: list[str] = []
        with patch("automation.time.sleep"):
            ok = automation._delete_current_gmail_message(gmail_page, log=logs.append)

        self.assertTrue(ok)
        hidden_btn.click.assert_not_called()
        visible_btn.click.assert_called_once()
        self.assertTrue(any("toolbar thread" in m for m in logs))

    def test_delete_current_gmail_message_falls_back_to_inbox_checkbox(self) -> None:
        gmail_page = MagicMock()
        checkbox = MagicMock()
        checkbox.is_visible.return_value = True
        target_row = MagicMock()
        target_row.locator.return_value.first = checkbox
        gmail_page.locator.return_value.nth.return_value = target_row

        logs: list[str] = []
        with (
            patch("automation.time.sleep"),
            patch("automation._click_visible_gmail_delete_button", side_effect=[None, 'div[role="button"][act="10"]']),
            patch("automation._verify_gmail_deleted", return_value=True),
        ):
            ok = automation._delete_current_gmail_message(gmail_page, log=logs.append, fallback_row_index=1)

        self.assertTrue(ok)
        gmail_page.goto.assert_called_with("https://mail.google.com/mail/u/0/#inbox", wait_until="domcontentloaded")
        gmail_page.locator.return_value.nth.assert_called_with(1)
        checkbox.click.assert_called_once()
        self.assertTrue(any("fallback checkbox inbox" in m for m in logs))

    def test_fetch_latest_otp_excludes_stale_otp_deletes_it_and_returns_fresh_otp(self) -> None:
        gmail_context = MagicMock()
        gmail_page = MagicMock()
        gmail_page.is_closed.return_value = False
        gmail_page.evaluate.side_effect = [
            "Your old Muse code is 111222.",
            "Your new Meta confirmation code is 965188.",
        ]
        gmail_context.pages = [gmail_page]

        logs: list[str] = []
        with (
            patch("automation.time.sleep"),
            patch("automation._pick_best_otp_inbox_row_index", return_value=1),
            patch("automation._delete_current_gmail_message", return_value=True) as mock_del,
        ):
            otp = automation.fetch_latest_otp_from_gmail(
                gmail_context,
                log=logs.append,
                timeout_sec=15,
                exclude_otps={"111222"},
            )

        self.assertEqual(otp, "965188")
        # Called twice: once to delete stale 111222 email, once to delete fresh 965188 email
        self.assertEqual(mock_del.call_count, 2)
        self.assertEqual(mock_del.call_args_list[0].kwargs.get("fallback_row_index"), 1)
        self.assertTrue(any("OTP lama (111222)" in m for m in logs))

    def test_click_visible_exact_button_prefers_topmost_enabled_modal_button(self) -> None:
        page = MagicMock()
        underneath_btn = MagicMock()
        underneath_btn.is_visible.return_value = True
        underneath_btn.get_attribute.return_value = None

        top_disabled_btn = MagicMock()
        top_disabled_btn.is_visible.return_value = True
        top_disabled_btn.get_attribute.return_value = "true"

        top_enabled_btn = MagicMock()
        top_enabled_btn.is_visible.return_value = True
        top_enabled_btn.get_attribute.return_value = None

        loc = MagicMock()
        loc.count.return_value = 3
        # Order in DOM: [underneath_btn, top_enabled_btn, top_disabled_btn]
        # Reverse scan checks idx 2 (disabled -> skip), idx 1 (topmost enabled -> click!)
        items = [underneath_btn, top_enabled_btn, top_disabled_btn]
        loc.nth.side_effect = lambda i: items[i]
        page.locator.return_value = loc

        ok = automation._click_visible_exact_button(page, "Next", timeout_ms=2000)
        self.assertTrue(ok)
        top_disabled_btn.click.assert_not_called()
        underneath_btn.click.assert_not_called()
        top_enabled_btn.click.assert_called_once()

    def test_run_automation_tester_mode_keeps_browser_open_and_false_auto_closes(self) -> None:
        import threading

        with tempfile.TemporaryDirectory() as td:
            # Case 1: keep_browser_open=True (tester mode) -> waits for close_event even on SUCCESS
            cfg_keep = automation.AutomationConfig(
                gmail_email="main@gmail.com",
                gmail_password="pw",
                totp_secret="",
                muse_name="Budi Santoso",
                muse_dob="1995-05-10",
                muse_password="pass",
                referral_code="",
                contact_email="",
                gmail_profile_dir=Path(td) / "gmail",
                keep_browser_open=True,
            )
            fake_page = MagicMock()
            fake_page.is_closed.return_value = False
            fake_page.evaluate.return_value = False
            fake_ctx = MagicMock()
            fake_ctx.new_page.return_value = fake_page
            fake_ctx.pages = [fake_page]
            fake_browser = MagicMock()
            fake_browser.new_context.return_value = fake_ctx
            fake_pw = MagicMock()
            fake_pw.__enter__.return_value = fake_pw

            close_evt = threading.Event()
            close_evt.set()  # immediately release wait loop after on_browser_waiting(True)
            waiting_events: list[bool] = []
            logs: list[str] = []
            with (
                patch("automation.sync_playwright", return_value=fake_pw),
                patch("automation._launch_lightweight_browser", return_value=fake_browser),
                patch("automation.check_profile_lock", return_value=False),
                patch("automation._try_type_first", return_value=True),
                patch("automation._try_click_first", return_value=True),
                patch("automation._select_radix_dob", return_value=True),
                patch("automation._wait_for_post_signup_transition", return_value="chat"),
                patch("automation._complete_muse_onboarding", return_value=True),
                patch("automation._save_storage_state_safely", return_value=True),
                patch("automation.register_muse_account"),
                patch("automation.save_account_record"),
                patch("automation.time.sleep"),
            ):
                fake_page.locator.return_value.first.wait_for.side_effect = Exception("no otp")
                res_keep = automation.run_automation(
                    cfg_keep,
                    log=logs.append,
                    close_event=close_evt,
                    on_browser_waiting=waiting_events.append,
                )

            self.assertEqual(res_keep, "SUCCESS")
            self.assertEqual(waiting_events, [True, False])
            fake_browser.close.assert_called_once()

            # Case 2: keep_browser_open=False -> auto-closes immediately without waiting
            cfg_auto = automation.AutomationConfig(
                gmail_email="main@gmail.com",
                gmail_password="pw",
                totp_secret="",
                muse_name="Budi Santoso",
                muse_dob="1995-05-10",
                muse_password="pass",
                referral_code="",
                contact_email="",
                gmail_profile_dir=Path(td) / "gmail2",
                keep_browser_open=False,
            )
            fake_browser2 = MagicMock()
            fake_browser2.new_context.return_value = fake_ctx
            waiting_events2: list[bool] = []
            with (
                patch("automation.sync_playwright", return_value=fake_pw),
                patch("automation._launch_lightweight_browser", return_value=fake_browser2),
                patch("automation.check_profile_lock", return_value=False),
                patch("automation._try_type_first", return_value=True),
                patch("automation._try_click_first", return_value=True),
                patch("automation._select_radix_dob", return_value=True),
                patch("automation._wait_for_post_signup_transition", return_value="chat"),
                patch("automation._complete_muse_onboarding", return_value=True),
                patch("automation._save_storage_state_safely", return_value=True),
                patch("automation.register_muse_account"),
                patch("automation.save_account_record"),
                patch("automation.time.sleep"),
            ):
                res_auto = automation.run_automation(
                    cfg_auto,
                    log=logs.append,
                    on_browser_waiting=waiting_events2.append,
                )

            self.assertEqual(res_auto, "SUCCESS")
            self.assertEqual(waiting_events2, [])
            fake_browser2.close.assert_called_once()

    def test_run_automation_reports_partial_when_primary_gmail_delete_fails(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = automation.AutomationConfig(
                gmail_email="main@gmail.com",
                gmail_password="pw",
                totp_secret="",
                muse_name="Budi Santoso",
                muse_dob="1995-05-10",
                muse_password="pass",
                referral_code="",
                contact_email="new@example.com",
                gmail_profile_dir=Path(td) / "gmail",
                keep_browser_open=False,
            )
            fake_page = MagicMock()
            fake_page.is_closed.return_value = False
            fake_page.evaluate.return_value = False
            fake_page.locator.return_value.first.wait_for.side_effect = Exception("no otp")
            fake_ctx = MagicMock()
            fake_ctx.new_page.return_value = fake_page
            fake_ctx.pages = [fake_page]
            fake_browser = MagicMock()
            fake_browser.new_context.return_value = fake_ctx
            fake_pw = MagicMock()
            fake_pw.__enter__.return_value = fake_pw

            logs: list[str] = []
            with (
                patch("automation.sync_playwright", return_value=fake_pw),
                patch("automation._launch_lightweight_browser", return_value=fake_browser),
                patch("automation.check_profile_lock", return_value=False),
                patch("automation._try_type_first", return_value=True),
                patch("automation._try_click_first", return_value=True),
                patch("automation._select_radix_dob", return_value=True),
                patch("automation._wait_for_post_signup_transition", return_value="chat"),
                patch("automation._complete_muse_onboarding", return_value=True),
                patch("automation._swap_meta_contact_email", return_value=False),
                patch("automation._save_storage_state_safely", return_value=True),
                patch("automation.register_muse_account") as mock_reg,
                patch("automation.save_account_record"),
                patch("automation.time.sleep"),
            ):
                res = automation.run_automation(cfg, log=logs.append)

            self.assertTrue(res.startswith("PARTIAL:"))
            self.assertEqual(mock_reg.call_args.kwargs["credit_status"], automation.CREDIT_STATUS_HOLD)

    @unittest.skipIf(Muse is None, "GUI/tkinter unavailable")
    def test_format_elapsed_timer(self) -> None:
        self.assertEqual(Muse.MuseAutoRegisterApp._format_elapsed(0), "00:00")
        self.assertEqual(Muse.MuseAutoRegisterApp._format_elapsed(98), "01:38")
        self.assertEqual(Muse.MuseAutoRegisterApp._format_elapsed(3665), "01:01:05")

    def test_get_app_base_dir_supports_normal_and_frozen_mode(self) -> None:
        expected_dir = Path(__file__).resolve().parent
        self.assertEqual(automation.get_app_base_dir(), expected_dir)
        if Muse is not None:
            self.assertEqual(Muse.get_app_base_dir(), expected_dir)

        with tempfile.TemporaryDirectory() as td:
            fake_exe = Path(td) / "Muse.exe"
            with (
                patch.object(automation.sys, "frozen", True, create=True),
                patch.object(automation.sys, "executable", str(fake_exe)),
            ):
                self.assertEqual(automation.get_app_base_dir(), fake_exe.resolve().parent)
                if Muse is not None:
                    with (
                        patch.object(Muse.sys, "frozen", True, create=True),
                        patch.object(Muse.sys, "executable", str(fake_exe)),
                    ):
                        self.assertEqual(Muse.get_app_base_dir(), fake_exe.resolve().parent)

    def test_cross_platform_linux_guards_and_chrome_discovery(self) -> None:
        with (
            patch.object(automation.sys, "platform", "linux"),
            patch("automation.shutil.which", side_effect=lambda name: "/usr/bin/chromium" if name == "chromium" else None),
        ):
            self.assertEqual(automation._find_chrome_executable(), "/usr/bin/chromium")
            self.assertEqual(automation.get_cursor_pos(), (0, 0))
            self.assertFalse(automation.click_screen_point(100, 100))

    def test_cli_register_builds_config_and_parses_args(self) -> None:
        import cli_register

        args = cli_register.parse_args(["--count", "3", "--headless", "--delay-min", "5", "--delay-max", "12", "--referral", "ABC123"])
        self.assertEqual(args.count, 3)
        self.assertTrue(args.headless)
        self.assertEqual(args.delay_min, 5)
        self.assertEqual(args.delay_max, 12)
        self.assertEqual(args.referral, "ABC123")


class TestSecurityHardening(unittest.TestCase):
    def test_f02_register_muse_account_redacts_password(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            reg_file = Path(td) / "accounts_registry.json"
            sess_file = Path(td) / "sessions" / "muse-001.json"
            cfg = automation.AutomationConfig(
                gmail_email="main@example.com",
                gmail_password="pw",
                totp_secret="",
                muse_name="Budi Santoso",
                muse_dob="1995-05-10",
                muse_password="TopSecretPassword!42",
                contact_email="budi@example.com",
            )
            rec = automation.register_muse_account(cfg, session_file=sess_file, registry_file=reg_file)
            self.assertEqual(rec["password"], "[REDACTED]")
            raw = reg_file.read_text(encoding="utf-8")
            self.assertNotIn("TopSecretPassword!42", raw)
            self.assertIn("[REDACTED]", raw)

    def test_f03_generate_strong_password_entropy_and_classes(self) -> None:
        symbols = set("!@#$%^&*-_")
        seen: set[str] = set()
        for _ in range(10):
            pw = automation.generate_strong_password()
            self.assertGreaterEqual(len(pw), 16)
            self.assertTrue(any(c.isupper() for c in pw))
            self.assertTrue(any(c.islower() for c in pw))
            self.assertTrue(any(c.isdigit() for c in pw))
            self.assertTrue(any(c in symbols for c in pw))
            self.assertNotIn("Muse@" + "26!", pw)
            seen.add(pw)
        self.assertGreaterEqual(len(seen), 9)

    def test_f04_contact_email_domain_from_env_and_default_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env_file = Path(td) / ".env"
            env_file.write_text("CONTACT_EMAIL_DOMAIN=custom-domain.test\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("CONTACT_EMAIL_DOMAIN", None)
                prof_env = automation.generate_random_account_profile(env_path=env_file)
                self.assertTrue(prof_env["contact_email"].endswith("@custom-domain.test"))

                missing_env = Path(td) / "missing.env"
                prof_default = automation.generate_random_account_profile(env_path=missing_env)
                self.assertTrue(prof_default["contact_email"].endswith("@example.com"))

        base = Path(__file__).resolve().parent
        private_dom = "supplieronline" + "shop.web.id"
        for fname in ("automation.py", "Muse.py", "cli_register.py", "app.py"):
            src = (base / fname).read_text(encoding="utf-8")
            self.assertNotIn(private_dom, src, f"Hardcoded private domain found in {fname}")

    def test_f05_load_accounts_registry_fails_hard_and_backs_up_corrupt_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            reg_file = td_path / "accounts_registry.json"
            reg_file.write_text("{corrupt json!!!", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                automation.load_accounts_registry(reg_file)
            backups = list(td_path.glob("accounts_registry.corrupt.*.bak"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(encoding="utf-8"), "{corrupt json!!!")

            # Non-list JSON root also raises RuntimeError + creates backup
            reg_obj = td_path / "obj_registry.json"
            reg_obj.write_text('{"not": "a list"}', encoding="utf-8")
            with self.assertRaises(RuntimeError):
                automation.load_accounts_registry(reg_obj)
            obj_backups = list(td_path.glob("obj_registry.corrupt.*.bak"))
            self.assertEqual(len(obj_backups), 1)

    def test_f06_unlink_path_traversal_guard_and_cookie_domain_allowlist(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            data_root = td_path / "data"
            data_root.mkdir(parents=True, exist_ok=True)
            outside_file = td_path / "outside_secret.txt"
            outside_file.write_text("do not delete", encoding="utf-8")
            inside_file = data_root / "muse-001.json"
            inside_file.write_text("{}", encoding="utf-8")

            # Absolute path outside allowed_root and relative traversal must NOT be deleted
            automation._unlink_record_session(
                {
                    "session_file": str(outside_file),
                    "cookies_file": str(data_root / ".." / "outside_secret.txt"),
                },
                allowed_root=data_root,
            )
            self.assertTrue(outside_file.exists())

            # Inside allowed_root IS deleted
            automation._unlink_record_session(
                {"session_file": str(inside_file)},
                allowed_root=data_root,
            )
            self.assertFalse(inside_file.exists())

            # Cookie domain allowlist: skip evil.com, accept .muse.ai / .meta.com
            reg_file = data_root / "accounts_registry.json"
            sess_dir = data_root / "sessions"
            cookies_dir = data_root / "cookies"
            mixed_payload = json.dumps(
                [
                    {"name": "evil_tok", "value": "bad", "domain": ".evil.com", "path": "/"},
                    {"name": "muse_tok", "value": "good", "domain": ".muse.ai", "path": "/"},
                    {"name": "meta_tok", "value": "good2", "domain": ".meta.com", "path": "/"},
                ]
            )
            rec = automation.import_cookies_json_account(
                label="Allowlist Test",
                raw_cookies_json=mixed_payload,
                registry_file=reg_file,
                sessions_dir=sess_dir,
                cookies_dir=cookies_dir,
            )
            saved_state = json.loads((sess_dir / f"{rec['id']}.json").read_text(encoding="utf-8"))
            domains = [c["domain"] for c in saved_state["cookies"]]
            self.assertEqual(domains, [".muse.ai", ".meta.com"])

            # All-evil payload raises ValueError
            evil_only = json.dumps([{"name": "evil_tok", "value": "bad", "domain": "evil.com"}])
            with self.assertRaises(ValueError):
                automation.import_cookies_json_account(
                    label="Evil Only",
                    raw_cookies_json=evil_only,
                    registry_file=reg_file,
                    sessions_dir=sess_dir,
                    cookies_dir=cookies_dir,
                )

    def test_submit_login_otp_autosubmit_skips_confirm_click(self) -> None:
        page = MagicMock()
        otp_inp = MagicMock()
        # Visible during clear check, then disappears after 1.0s settle (auto-submitted)
        otp_inp.is_visible.side_effect = [True, False, False]
        page.locator.return_value.first = otp_inp

        fetch_fn = MagicMock()
        logs: list[str] = []
        with (
            patch("automation.time.sleep"),
            patch("automation._try_type_first", return_value=True) as mock_type,
            patch("automation._try_click_first", return_value=True) as mock_click,
        ):
            res = automation._submit_login_otp_with_retry(
                page,
                initial_otp="123456",
                fetch_otp_fn=fetch_fn,
                log=logs.append,
            )

        self.assertEqual(res, "123456")
        mock_type.assert_called_once()
        mock_click.assert_not_called()
        fetch_fn.assert_not_called()

    def test_submit_login_otp_retries_second_confirm_click_on_expired_error(self) -> None:
        page = MagicMock()
        # Visibility checks: clear(1), after-type(1), after-confirm#1(1), after-confirm#2(0 -> hidden across both selectors)
        vis_states = [True, True, True, False, False]
        otp_inp = MagicMock()
        otp_inp.is_visible.side_effect = vis_states
        page.locator.return_value.first = otp_inp
        page.evaluate.return_value = "that code is incorrect or has expired."

        fetch_fn = MagicMock()
        logs: list[str] = []
        with (
            patch("automation.time.sleep"),
            patch("automation._try_type_first", return_value=True) as mock_type,
            patch("automation._try_click_first", return_value=True) as mock_click,
        ):
            res = automation._submit_login_otp_with_retry(
                page,
                initial_otp="654321",
                fetch_otp_fn=fetch_fn,
                log=logs.append,
            )

        self.assertEqual(res, "654321")
        self.assertEqual(mock_type.call_count, 1)
        self.assertEqual(mock_click.call_count, 2)
        fetch_fn.assert_not_called()

    def test_submit_login_otp_fetches_newer_otp_when_stale_code_rejected(self) -> None:
        page = MagicMock()
        # Attempt 1: clear(True), after-type(True), after-confirm#1(True), after-confirm#2(True)
        # Attempt 2: clear(True), after-type(True), after-confirm#1(False, False -> hidden!)
        otp_inp = MagicMock()
        otp_inp.is_visible.side_effect = [
            True, True, True, True,
            True, True, False, False,
        ]
        page.locator.return_value.first = otp_inp
        page.evaluate.return_value = "that code is incorrect or has expired."

        seen_excluded: list[set[str]] = []

        def fake_fetch(tried: set[str]) -> str:
            seen_excluded.append(set(tried))
            return "222222"

        logs: list[str] = []
        with (
            patch("automation.time.sleep"),
            patch("automation._try_type_first", return_value=True) as mock_type,
            patch("automation._try_click_first", return_value=True) as mock_click,
        ):
            res = automation._submit_login_otp_with_retry(
                page,
                initial_otp="111111",
                fetch_otp_fn=fake_fetch,
                log=logs.append,
                max_code_attempts=2,
            )

        self.assertEqual(res, "222222")
        self.assertEqual(seen_excluded, [{"111111"}])
        self.assertEqual(mock_type.call_count, 2)
        self.assertEqual(mock_type.call_args_list[0][0][2], "111111")
        self.assertEqual(mock_type.call_args_list[1][0][2], "222222")
        self.assertEqual(mock_click.call_count, 3)

    def test_inject_window_label_is_one_shot_without_observer_or_interval(self) -> None:
        page = MagicMock()
        automation._inject_window_label(page, "Muse #001")
        self.assertEqual(page.evaluate.call_count, 1)
        page.add_init_script.assert_not_called()
        script = page.evaluate.call_args[0][0]
        self.assertNotIn("MutationObserver", script)
        self.assertNotIn("setInterval", script)
        self.assertIn("[Muse #001] ", script)

    def test_sync_context_cookies_quietly_preserves_origins_without_storage_state(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            session_file = td_path / "sessions" / "muse-001.json"
            cookies_file = td_path / "cookies" / "muse-001_cookies.json"
            session_file.parent.mkdir(parents=True, exist_ok=True)
            origins_payload = [{"origin": "https://muse.ai", "localStorage": []}]
            session_file.write_text(
                json.dumps({"cookies": [], "origins": origins_payload}),
                encoding="utf-8",
            )

            ctx = MagicMock()
            ctx.cookies.return_value = [
                {"name": "sid", "value": "v", "domain": ".muse.ai", "path": "/"}
            ]

            ok = automation._sync_context_cookies_quietly(ctx, session_file, cookies_file)
            self.assertTrue(ok)
            ctx.cookies.assert_called_once()
            ctx.storage_state.assert_not_called()

            saved = json.loads(session_file.read_text(encoding="utf-8"))
            self.assertEqual(saved["origins"], origins_payload)
            self.assertEqual(len(saved["cookies"]), 1)
            self.assertEqual(saved["cookies"][0]["name"], "sid")
            self.assertTrue(cookies_file.exists())

    def test_renumber_accounts_registry_closes_gaps_and_renames_files_safely(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            reg_file = td_path / "accounts_registry.json"
            sess_dir = td_path / "sessions"
            cook_dir = td_path / "cookies"
            sess_dir.mkdir(parents=True, exist_ok=True)
            cook_dir.mkdir(parents=True, exist_ok=True)

            s1 = sess_dir / "muse-001.json"
            s4 = sess_dir / "muse-004.json"
            s10 = sess_dir / "muse-010.json"
            c1 = cook_dir / "muse-001_cookies.json"
            c4 = cook_dir / "muse-004_cookies.json"
            c10 = cook_dir / "muse-010_cookies.json"

            s1.write_text('{"tag": "acc-1"}', encoding="utf-8")
            s4.write_text('{"tag": "acc-4"}', encoding="utf-8")
            s10.write_text('{"tag": "acc-10"}', encoding="utf-8")
            c1.write_text('[{"name": "c1"}]', encoding="utf-8")
            c4.write_text('[{"name": "c4"}]', encoding="utf-8")
            c10.write_text('[{"name": "c10"}]', encoding="utf-8")

            seed = [
                {
                    "id": "muse-001",
                    "label": "Muse #001 - A",
                    "credit_status": automation.CREDIT_STATUS_ACTIVE,
                    "session_file": str(s1),
                    "cookies_file": str(c1),
                    "notes": "",
                },
                {
                    "id": "muse-004",
                    "label": "Muse #003 - B",
                    "credit_status": automation.CREDIT_STATUS_ACTIVE,
                    "session_file": str(s4),
                    "cookies_file": str(c4),
                    "notes": "[Cookies Diserahkan 2026-12-22]",
                },
                {
                    "id": "muse-010",
                    "label": "Custom Worker",
                    "credit_status": automation.CREDIT_STATUS_EXHAUSTED,
                    "session_file": str(s10),
                    "cookies_file": str(c10),
                    "notes": "Keep note",
                },
            ]
            automation.save_accounts_registry(seed, reg_file)

            res = automation.renumber_accounts_registry(
                registry_file=reg_file,
                sessions_dir=sess_dir,
                cookies_dir=cook_dir,
            )

            backups = list(td_path.glob("accounts_registry.before_renumber.*.bak"))
            self.assertEqual(len(backups), 1)
            self.assertEqual([r["id"] for r in res], ["muse-001", "muse-002", "muse-003"])
            self.assertEqual([r["label"] for r in res], ["Muse #001 - A", "Muse #002 - B", "Custom Worker"])
            self.assertEqual(res[1]["notes"], "[Cookies Diserahkan 2026-12-22]")

            self.assertEqual((sess_dir / "muse-001.json").read_text(encoding="utf-8"), '{"tag": "acc-1"}')
            self.assertEqual((sess_dir / "muse-002.json").read_text(encoding="utf-8"), '{"tag": "acc-4"}')
            self.assertEqual((sess_dir / "muse-003.json").read_text(encoding="utf-8"), '{"tag": "acc-10"}')
            self.assertEqual((cook_dir / "muse-001_cookies.json").read_text(encoding="utf-8"), '[{"name": "c1"}]')
            self.assertEqual((cook_dir / "muse-002_cookies.json").read_text(encoding="utf-8"), '[{"name": "c4"}]')
            self.assertEqual((cook_dir / "muse-003_cookies.json").read_text(encoding="utf-8"), '[{"name": "c10"}]')

            self.assertFalse(s4.exists())
            self.assertFalse(s10.exists())
            self.assertFalse(c4.exists())
            self.assertFalse(c10.exists())

    def test_launch_lightweight_browser_includes_windows_anti_flicker_flags(self) -> None:
        pw = MagicMock()
        with patch.object(automation.sys, "platform", "win32"):
            automation._launch_lightweight_browser(pw, log=lambda _m: None, headless=False)
            headed_args = pw.chromium.launch.call_args.kwargs["args"]
            self.assertIn("--disable-gpu", headed_args)
            self.assertIn("--disable-direct-composition", headed_args)
            self.assertIn("--disable-gpu-compositing", headed_args)

            pw.chromium.launch.reset_mock()
            automation._launch_lightweight_browser(pw, log=lambda _m: None, headless=True)
            headless_args = pw.chromium.launch.call_args.kwargs["args"]
            self.assertNotIn("--disable-gpu", headless_args)
            self.assertNotIn("--disable-direct-composition", headless_args)
            self.assertNotIn("--disable-gpu-compositing", headless_args)

    def test_bulk_import_cookies_folder_dedupes_auto_tags_and_excludes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            reg_file = td_path / "accounts_registry.json"
            sess_dir = td_path / "sessions"
            cook_dir = td_path / "cookies"
            import_dir = td_path / "import_dir"
            import_dir.mkdir(parents=True, exist_ok=True)

            # Pre-register 1 existing account with hatch_sess="sess_existing"
            automation.import_cookies_json_account(
                label="Existing Account",
                raw_cookies_json=json.dumps(
                    [{"name": "hatch_sess", "value": "sess_existing", "domain": ".muse.ai", "path": "/"}]
                ),
                registry_file=reg_file,
                sessions_dir=sess_dir,
                cookies_dir=cook_dir,
            )

            def _write_json(name: str, cookies: list[dict]) -> None:
                (import_dir / name).write_text(json.dumps(cookies), encoding="utf-8")

            _write_json("A1_MUSE.json", [{"name": "hatch_sess", "value": "sess_new_1", "domain": ".muse.ai", "path": "/"}])
            _write_json("ABIS_AKUN_MUSE_4.json", [{"name": "hatch_sess", "value": "sess_new_2", "domain": ".muse.ai", "path": "/"}])
            _write_json("Z_A1_DUPLICATE.json", [{"name": "hatch_sess", "value": "sess_new_1", "domain": ".muse.ai", "path": "/"}])
            _write_json("EXISTING_DUP.json", [{"name": "hatch_sess", "value": "sess_existing", "domain": ".muse.ai", "path": "/"}])
            _write_json("Aditya_AKUN_MUSE_3.json", [{"name": "hatch_sess", "value": "sess_seo", "domain": ".muse.ai", "path": "/"}])
            _write_json("bad_domain.json", [{"name": "tok", "value": "x", "domain": ".evil.com", "path": "/"}])

            res = automation.bulk_import_cookies_folder(
                import_dir,
                registry_file=reg_file,
                sessions_dir=sess_dir,
                cookies_dir=cook_dir,
            )

            self.assertEqual(len(res["imported"]), 2)
            self.assertEqual(len(res["skipped_duplicates"]), 2)
            self.assertEqual(len(res["skipped_excluded"]), 1)
            self.assertEqual(len(res["errors"]), 1)

            by_label = {r["label"]: r for r in automation.load_accounts_registry(reg_file)}
            self.assertEqual(by_label["A1 MUSE"]["credit_status"], automation.CREDIT_STATUS_ACTIVE)
            self.assertEqual(by_label["ABIS AKUN MUSE 4"]["credit_status"], automation.CREDIT_STATUS_EXHAUSTED)


if __name__ == "__main__":
    unittest.main()
