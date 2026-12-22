import os
import sys
import unittest
from pathlib import Path

TELEGRAM_DIR = Path(__file__).resolve().parents[1] / "telegram"
sys.path.insert(0, str(TELEGRAM_DIR))

from keyboards.menu_keyboard import user_menu  # noqa: E402
from locales.locales import Locales, setup_context  # noqa: E402


class UserMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cwd = os.getcwd()
        os.chdir(TELEGRAM_DIR)
        try:
            setup_context(Locales(), "ru")
        finally:
            os.chdir(cls.cwd)

    @staticmethod
    def button_keys(markup):
        return [
            [(button.callback_data, button.url) for button in row]
            for row in markup.inline_keyboard
        ]

    def test_trial_button_is_topmost_for_new_user(self):
        rows = user_menu("true").inline_keyboard

        self.assertEqual([button.callback_data for button in rows[0]], ["trial_bay"])
        self.assertEqual(
            [[button.callback_data for button in row] for row in rows[1:]],
            [
                ["balance", "buy"],
                ["btn_profile", "referral"],
                ["free_vpn"],
            ],
        )

    def test_trial_button_stays_topmost_when_subscription_url_exists(self):
        rows = user_menu("true", "https://example.test/sub").inline_keyboard

        self.assertEqual([button.callback_data for button in rows[0]], ["trial_bay"])
        self.assertEqual(
            [button.url for button in rows[1]], ["https://example.test/sub"]
        )

    def test_menu_after_trial_matches_start_menu_with_subscription(self):
        url = "https://example.test/sub"
        after_trial = user_menu("false", url)
        regular_start = user_menu("false", url)

        self.assertEqual(self.button_keys(after_trial), self.button_keys(regular_start))
        self.assertEqual(
            [button.callback_data for button in after_trial.inline_keyboard[0]],
            [None],
        )
        self.assertEqual(after_trial.inline_keyboard[0][0].url, url)
        self.assertNotIn(
            "trial_bay",
            [
                button.callback_data
                for row in after_trial.inline_keyboard
                for button in row
            ],
        )


if __name__ == "__main__":
    unittest.main()
