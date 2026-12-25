import tempfile
import unittest
from pathlib import Path

from automation import (
    DEFAULT_DOMAIN_OTP_PROFILE_DIR,
    DEFAULT_GMAIL_PROFILE_DIR,
    GMAIL_POOL_STATUS_ACTIVE,
    GMAIL_POOL_STATUS_BLOCKED,
    AutomationConfig,
    delete_gmail_pool_entry,
    get_gmail_pool_profile_dir,
    gmail_email_to_slug,
    load_gmail_pool,
    mark_gmail_pool_status,
    pick_random_active_gmail,
    upsert_gmail_pool_entry,
)


class TestGmailPoolManager(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self.tmp.name)
        self.pool_file = self.tmp_dir / "gmail_pool.json"
        self.pool_root = self.tmp_dir / "profiles" / "gmail-pool"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_slug_and_separate_profile_dir(self) -> None:
        s1 = gmail_email_to_slug("User.One+tag@gmail.com")
        s2 = gmail_email_to_slug("User.Two@gmail.com")
        self.assertNotEqual(s1, s2)
        p1 = get_gmail_pool_profile_dir("User.One@gmail.com", pool_root=self.pool_root)
        p2 = get_gmail_pool_profile_dir("User.Two@gmail.com", pool_root=self.pool_root)
        self.assertNotEqual(p1, p2)
        self.assertEqual(p1.parent, self.pool_root)

    def test_upsert_mark_and_delete(self) -> None:
        e1 = upsert_gmail_pool_entry(
            "Alpha@gmail.com",
            password="pw1",
            totp_secret="SECRET1",
            pool_file=self.pool_file,
            pool_root=self.pool_root,
        )
        self.assertEqual(e1["email"], "alpha@gmail.com")
        self.assertEqual(e1["status"], GMAIL_POOL_STATUS_ACTIVE)
        self.assertEqual(e1["success_count"], 0)
        self.assertEqual(e1["fail_count"], 0)

        # Updating existing preserves ID and counters
        updated = mark_gmail_pool_status(
            "alpha@gmail.com",
            GMAIL_POOL_STATUS_ACTIVE,
            pool_file=self.pool_file,
            increment_success=True,
        )
        self.assertIsNotNone(updated)
        self.assertEqual(updated["success_count"], 1)

        e1_again = upsert_gmail_pool_entry(
            "alpha@gmail.com",
            totp_secret="SECRET2",
            pool_file=self.pool_file,
            pool_root=self.pool_root,
        )
        self.assertEqual(e1_again["id"], e1["id"])
        self.assertEqual(e1_again["totp_secret"], "SECRET2")
        self.assertEqual(e1_again["success_count"], 1)

        # Mark blocked
        blocked = mark_gmail_pool_status(
            "alpha@gmail.com",
            GMAIL_POOL_STATUS_BLOCKED,
            reason="OTP gagal masuk",
            pool_file=self.pool_file,
            increment_fail=True,
        )
        self.assertIsNotNone(blocked)
        self.assertEqual(blocked["status"], GMAIL_POOL_STATUS_BLOCKED)
        self.assertEqual(blocked["fail_count"], 1)
        self.assertIn("OTP gagal", blocked["fail_reason"])

        # Reset back to active clears reason
        reset = mark_gmail_pool_status(
            "alpha@gmail.com",
            GMAIL_POOL_STATUS_ACTIVE,
            pool_file=self.pool_file,
        )
        self.assertEqual(reset["status"], GMAIL_POOL_STATUS_ACTIVE)
        self.assertEqual(reset["fail_reason"], "")

        # Delete
        self.assertTrue(delete_gmail_pool_entry("alpha@gmail.com", pool_file=self.pool_file))
        self.assertFalse(delete_gmail_pool_entry("alpha@gmail.com", pool_file=self.pool_file))
        self.assertEqual(load_gmail_pool(pool_file=self.pool_file), [])

    def test_random_rotation_skips_blocked_and_excluded(self) -> None:
        upsert_gmail_pool_entry("a@gmail.com", pool_file=self.pool_file, pool_root=self.pool_root)
        upsert_gmail_pool_entry("b@gmail.com", pool_file=self.pool_file, pool_root=self.pool_root)
        upsert_gmail_pool_entry("c@gmail.com", pool_file=self.pool_file, pool_root=self.pool_root)

        mark_gmail_pool_status(
            "b@gmail.com",
            GMAIL_POOL_STATUS_BLOCKED,
            reason="banned",
            pool_file=self.pool_file,
            increment_fail=True,
        )

        # Excluding 'a' leaves only 'c'
        picked = pick_random_active_gmail(pool_file=self.pool_file, exclude_emails={"a@gmail.com"})
        self.assertIsNotNone(picked)
        self.assertEqual(picked["email"], "c@gmail.com")

        # Excluding both active returns None
        self.assertIsNone(
            pick_random_active_gmail(
                pool_file=self.pool_file,
                exclude_emails={"a@gmail.com", "c@gmail.com"},
            )
        )

        # Block remaining -> returns None
        mark_gmail_pool_status("a@gmail.com", GMAIL_POOL_STATUS_BLOCKED, pool_file=self.pool_file)
        mark_gmail_pool_status("c@gmail.com", GMAIL_POOL_STATUS_BLOCKED, pool_file=self.pool_file)
        self.assertIsNone(pick_random_active_gmail(pool_file=self.pool_file))

    def test_automation_config_separate_domain_otp_profile(self) -> None:
        cfg = AutomationConfig(
            gmail_email="test@gmail.com",
            gmail_password="pw",
            totp_secret="",
            muse_name="Test User",
            muse_dob="1998-01-15",
            muse_password="StrongPassword!123",
        )
        self.assertEqual(cfg.gmail_profile_dir, DEFAULT_GMAIL_PROFILE_DIR)
        self.assertEqual(cfg.domain_otp_profile_dir, DEFAULT_DOMAIN_OTP_PROFILE_DIR)
        self.assertNotEqual(cfg.gmail_profile_dir.resolve(), cfg.domain_otp_profile_dir.resolve())

    def test_cli_register_pool_and_domain_otp_flags(self) -> None:
        import cli_register

        args = cli_register.parse_args(
            [
                "--use-gmail-pool",
                "--setup-domain-otp",
                "--domain-otp-url",
                "https://mail.example.com",
            ]
        )
        self.assertTrue(args.use_gmail_pool)
        self.assertTrue(args.setup_domain_otp)
        self.assertEqual(args.domain_otp_url, "https://mail.example.com")

    def test_create_manual_login_account(self) -> None:
        from automation import create_manual_login_account, load_accounts_registry

        sess_dir = self.tmp_dir / "sessions"
        cook_dir = self.tmp_dir / "cookies"
        reg_file = self.tmp_dir / "accounts_registry.json"
        rec = create_manual_login_account(
            label="Akun Chrome 1",
            email="chrome1@example.com",
            notes="Pindahan Chrome",
            sessions_dir=sess_dir,
            cookies_dir=cook_dir,
            registry_file=reg_file,
        )
        self.assertEqual(rec["id"], "muse-001")
        self.assertEqual(rec["label"], "Akun Chrome 1")
        self.assertTrue((sess_dir / "muse-001.json").exists())
        self.assertTrue((cook_dir / "muse-001_cookies.json").exists())
        self.assertEqual(len(load_accounts_registry(registry_file=reg_file)), 1)


if __name__ == "__main__":
    unittest.main()
