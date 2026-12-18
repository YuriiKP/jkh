import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TELEGRAM_DIR = Path(__file__).resolve().parents[1] / "telegram"
sys.path.insert(0, str(TELEGRAM_DIR))

from auto_renewal import RENEWAL_PERIOD_HOURS, _is_due  # noqa: E402


class IsDueTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 19, 12, 0, 0)

    def test_first_renewal_is_due(self):
        self.assertTrue(_is_due(None, self.now))

    def test_not_due_while_period_not_elapsed_and_expire_is_far(self):
        last = self.now - timedelta(hours=1)
        expire = self.now + timedelta(days=10)
        self.assertFalse(_is_due(last, self.now, expire))

    def test_due_after_period_even_if_expire_is_far(self):
        last = self.now - timedelta(hours=RENEWAL_PERIOD_HOURS)
        expire = self.now + timedelta(days=10)
        self.assertTrue(_is_due(last, self.now, expire))

    def test_due_when_enabled_just_before_expiry(self):
        last = self.now - timedelta(minutes=1)
        expire = self.now + timedelta(minutes=30)
        self.assertTrue(_is_due(last, self.now, expire))

    def test_due_at_day_before_expiry_even_before_period(self):
        last = self.now - timedelta(hours=1)
        expire = self.now + timedelta(hours=RENEWAL_PERIOD_HOURS)
        self.assertTrue(_is_due(last, self.now, expire))

    def test_unix_expire_is_supported(self):
        last = self.now - timedelta(minutes=1)
        expire = int((self.now + timedelta(minutes=30)).timestamp())
        self.assertTrue(_is_due(last, self.now, expire))

    def test_aware_expire_is_converted_to_local_time(self):
        local_now = datetime.now().astimezone().replace(tzinfo=None)
        last = local_now - timedelta(hours=1)
        expire = datetime.now(timezone.utc) + timedelta(hours=30)
        self.assertFalse(_is_due(last, local_now, expire))


if __name__ == "__main__":
    unittest.main()
