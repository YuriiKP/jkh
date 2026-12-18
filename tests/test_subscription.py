import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

TELEGRAM_DIR = Path(__file__).resolve().parents[1] / "telegram"
sys.path.insert(0, str(TELEGRAM_DIR))

from utils.subscription import _to_naive_datetime  # noqa: E402


class ToNaiveDatetimeTests(unittest.TestCase):
    def test_aware_datetime_keeps_the_same_instant(self):
        value = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)

        self.assertEqual(
            _to_naive_datetime(value),
            value.astimezone().replace(tzinfo=None),
        )


if __name__ == "__main__":
    unittest.main()
