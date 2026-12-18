import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

TELEGRAM_DIR = Path(__file__).resolve().parents[1] / "telegram"
sys.path.insert(0, str(TELEGRAM_DIR))

from notification_webhook import register_pasarguard_notification_route  # noqa: E402
from tariffs import PRICE_PER_DAY_KOPECKS  # noqa: E402


class FakeDB:
    def __init__(self, *, auto_renew: bool, balance: int):
        self.auto_renew = auto_renew
        self.balance = balance
        self.events: set[str] = set()
        self.registered: list[tuple[str, int, int]] = []

    async def get_user_by_id(self, user_id):
        return (user_id, "user", "User", None, None, "user", "ru")

    async def get_auto_renew(self, user_id):
        return self.auto_renew

    async def get_balance(self, user_id):
        return self.balance

    async def register_pasarguard_notification_event(self, *, event_id, user_id, days_left):
        if event_id in self.events:
            return False
        self.events.add(event_id)
        self.registered.append((event_id, user_id, days_left))
        return True


class FakeBot:
    def __init__(self):
        self.messages: list[tuple[int, str]] = []

    async def send_message(self, *, chat_id, text):
        self.messages.append((chat_id, text))


class FakeLocale:
    def get_text(self, key, lang, **kwargs):
        return key


class FakeTemplateService:
    enabled = True

    def __init__(self):
        self.applied: list[str] = []

    async def apply(self, username):
        self.applied.append(username)
        return SimpleNamespace(username=username)


class NotificationWebhookTests(unittest.IsolatedAsyncioTestCase):
    async def start_app(self, *, auto_renew: bool, balance: int):
        self.db = FakeDB(auto_renew=auto_renew, balance=balance)
        self.bot = FakeBot()
        self.templates = FakeTemplateService()
        app = web.Application()
        register_pasarguard_notification_route(
            app,
            db_manage=self.db,
            bot=self.bot,
            locale=FakeLocale(),
            notify_path="/notify",
            user_template_service=self.templates,
        )
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def post(self, payload):
        response = await self.client.post("/notify", json=[payload])
        return response.status, await response.json()

    @staticmethod
    def reminder():
        return {
            "action": "reached_days_left",
            "username": "123",
            "days_left": 1,
        }

    @staticmethod
    def expired():
        return {
            "action": "user_expired",
            "username": "123",
            "user": {
                "username": "123",
                "expire": "2026-12-20T00:00:00Z",
                "edit_at": "2026-12-19T00:00:00Z",
            },
        }

    async def test_reminder_suppressed_when_auto_renewal_can_pay(self):
        await self.start_app(auto_renew=True, balance=PRICE_PER_DAY_KOPECKS)

        status, body = await self.post(self.reminder())

        self.assertEqual(status, 200)
        self.assertEqual(body, {"ok": True, "sent": False, "reason": "auto_renew"})
        self.assertEqual(self.bot.messages, [])
        self.assertEqual(self.db.registered, [])

    async def test_reminder_sent_when_auto_renewal_cannot_pay(self):
        await self.start_app(auto_renew=True, balance=PRICE_PER_DAY_KOPECKS - 1)

        status, body = await self.post(self.reminder())

        self.assertEqual(status, 200)
        self.assertTrue(body["sent"])
        self.assertEqual(len(self.bot.messages), 1)
        self.assertEqual(len(self.db.registered), 1)

    async def test_reminder_sent_when_auto_renewal_disabled(self):
        await self.start_app(auto_renew=False, balance=100_000)

        status, body = await self.post(self.reminder())

        self.assertEqual(status, 200)
        self.assertTrue(body["sent"])
        self.assertEqual(len(self.bot.messages), 1)

    async def test_expired_suppressed_when_auto_renewal_can_pay(self):
        await self.start_app(auto_renew=True, balance=PRICE_PER_DAY_KOPECKS)

        status, body = await self.post(self.expired())

        self.assertEqual(status, 200)
        self.assertEqual(body, {"ok": True, "sent": False, "reason": "auto_renew"})
        self.assertEqual(self.bot.messages, [])
        self.assertEqual(self.templates.applied, [])
        self.assertEqual(self.db.registered, [])

    async def test_expired_sent_and_template_applied_without_funds(self):
        await self.start_app(auto_renew=True, balance=PRICE_PER_DAY_KOPECKS - 1)

        status, body = await self.post(self.expired())

        self.assertEqual(status, 200)
        self.assertTrue(body["sent"])
        self.assertTrue(body["applied"])
        self.assertEqual(len(self.bot.messages), 1)
        self.assertEqual(self.templates.applied, ["123"])

    async def test_expired_sent_and_template_applied_without_auto_renewal(self):
        await self.start_app(auto_renew=False, balance=100_000)

        status, body = await self.post(self.expired())

        self.assertEqual(status, 200)
        self.assertTrue(body["sent"])
        self.assertEqual(self.templates.applied, ["123"])

    async def test_duplicate_reminder_is_still_sent_once(self):
        await self.start_app(auto_renew=False, balance=0)

        await self.post(self.reminder())
        status, body = await self.post(self.reminder())

        self.assertEqual(status, 200)
        self.assertEqual(body, {"ok": True, "duplicate": True})
        self.assertEqual(len(self.bot.messages), 1)


if __name__ == "__main__":
    unittest.main()
