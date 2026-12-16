import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.types import BufferedInputFile
from dotenv import load_dotenv
from locales import Locales
from middleware import DebugModeMiddleware, MyLocalesMiddleware
from storage import DB_M
from tariffs import DEFAULT_GROUP_NAME
from utils.marzban_api import MarzbanAPIClient
from utils.subscription import SubscriptionService
from utils.user_template import UserTemplateService

logging.basicConfig(level=logging.INFO)

load_dotenv()


# Настройки подключения к Marzban
PASARGUARD_BASE_URL = os.getenv("PASARGUARD_BASE_URL", "").rstrip("/")
PASARGUARD_ADMIN_USERNAME = os.getenv("PASARGUARD_ADMIN_USERNAME")
PASARGUARD_ADMIN_PASSWORD = os.getenv("PASARGUARD_ADMIN_PASSWORD")


# Тг бот
TG_TOKEN = os.getenv("TG_TOKEN")
TG_ADMIN = os.getenv("TG_ADMIN")
SQLALCHEMY_DATABASE_URL_TG = os.getenv("SQLALCHEMY_DATABASE_URL_TG")

YOO_KASSA_PROVIDER_TOKEN = os.getenv("YOO_KASSA_PROVIDER_TOKEN")
YOO_KASSA_SHOP_ID = os.getenv("YOO_KASSA_SHOP_ID")
YOO_KASSA_SECRET_KEY = os.getenv("YOO_KASSA_SECRET_KEY")
YOO_KASSA_WEBHOOK_PATH = os.getenv("YOO_KASSA_WEBHOOK_PATH", "/yookassa-webhook")
YOO_KASSA_RETURN_URL = os.getenv("YOO_KASSA_RETURN_URL", "https://t.me/your_bot")

# Webhook (опционально)
BASE_WEBHOOK_URL = os.getenv("BASE_WEBHOOK_URL")
WEBHOOK_PATH = os.getenv("WEBHOOK_PATH") or ""
WEB_SERVER_HOST = os.getenv("WEB_SERVER_HOST", "127.0.0.1")
WEB_SERVER_PORT = int(os.getenv("WEB_SERVER_PORT", "8080"))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET")

# Debug mode бота (опционально). Отдельная переменная, чтобы не пересекаться
# с DEBUG панели Pasarguard.
BOT_DEBUG = os.getenv("BOT_DEBUG", "false").lower() == "true"

# Pasarguard notifications (опционально)
# Если переменная не задана/пустая — ручка уведомлений не поднимается, запуск без http-сервера.
PASARGUARD_NOTIFY_PATH = (os.getenv("PASARGUARD_NOTIFY_PATH") or "").strip()
PASARGUARD_NOTIFY_SECRET = os.getenv("PASARGUARD_NOTIFY_SECRET")

# Таймаут запросов к Telegram API — 30 с вместо 60 с по умолчанию.
# Обработчик апдейта обязан укладываться в лимит вебхука Telegram (60 с),
# иначе апдейт приходит повторно и обрабатывается дважды.
bot = Bot(
    TG_TOKEN,
    session=AiohttpSession(timeout=30),
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
dp = Dispatcher()

# Инициализация базы данных
db_manage = DB_M(SQLALCHEMY_DATABASE_URL_TG)

# Глобальный клиент Marzban API
marzban_client = MarzbanAPIClient(
    base_url=PASARGUARD_BASE_URL,
    admin_username=PASARGUARD_ADMIN_USERNAME or "",
    admin_password=PASARGUARD_ADMIN_PASSWORD or "",
)

# Единая точка выдачи/продления подписок (оплаты, диплинки, триалы)
subscription_service = SubscriptionService(
    marzban_client,
    default_group_name=DEFAULT_GROUP_NAME,
)

# Имя шаблона Pasarguard, который применяется к пользователю после окончания подписки.
# Если переменная не задана — применение шаблона выключено.
EXPIRED_TEMPLATE_NAME = (os.getenv("EXPIRED_TEMPLATE_NAME") or "").strip() or None

# Сервис применения шаблона после окончания подписки (webhook user_expired).
user_template_service = UserTemplateService(
    marzban_client,
    template_name=EXPIRED_TEMPLATE_NAME,
)

# Глобальный клиент ЮKassa API
if YOO_KASSA_SHOP_ID and YOO_KASSA_SECRET_KEY:
    from utils.yookassa_api import YooKassaAPIClient

    yookassa_client = YooKassaAPIClient(
        shop_id=YOO_KASSA_SHOP_ID,
        secret_key=YOO_KASSA_SECRET_KEY,
    )
else:
    yookassa_client = None


# Создаем контекст для локализации и регистрируем мидлвару
locale = Locales()

# Регистрируем middleware для локализации (должен быть первым для установки языка)
locale_middleware = MyLocalesMiddleware(locale, db_manage)
dp.update.middleware(locale_middleware)

# Регистрируем middleware для режима отладки бота
if BOT_DEBUG is True:
    debug_middleware = DebugModeMiddleware(db_manage)
    dp.update.middleware(debug_middleware)


deep_links_admin_manage = {}


MENU_IMAGE = ""


async def load_menu_image():
    """
    Загружает изображение меню и сохраняет его file_id.
    Вызывается при первом запуске бота.
    """
    global MENU_IMAGE

    if MENU_IMAGE:
        return MENU_IMAGE

    try:
        # Путь к изображению меню
        image_path = os.path.join(os.path.dirname(__file__), "images", "menu.jpg")

        # Проверяем существование файла
        if not os.path.exists(image_path):
            logging.error(f"Изображение меню не найдено: {image_path}")
            return None

        # Определяем chat_id для отправки изображения
        # Если TG_ADMIN установлен, отправляем администратору, иначе отправляем самому себе
        chat_id = TG_ADMIN if TG_ADMIN else None

        # Если TG_ADMIN не установлен, попробуем отправить в чат бота с самим собой
        if not chat_id:
            try:
                # Получаем информацию о боте
                bot_info = await bot.get_me()
                chat_id = bot_info.id
            except Exception as e:
                logging.error(f"Ошибка получения информации о боте: {e}")
                return None

        # Отправляем изображение для получения file_id
        with open(image_path, "rb") as photo_file:
            photo_bytes = photo_file.read()
            photo = BufferedInputFile(photo_bytes, filename="menu.jpg")
            message = await bot.send_photo(
                chat_id=chat_id,
                photo=photo,
                caption="Загрузка изображения меню...",
            )

        # Сохраняем file_id изображения
        if message.photo:
            MENU_IMAGE = message.photo[-1].file_id
        else:
            logging.error("В сообщении нет фото")
            return None
        logging.info(f"Изображение меню загружено успешно. File ID: {MENU_IMAGE}")

        # Пытаемся удалить тестовое сообщение, чтобы не засорять чат
        try:
            await bot.delete_message(chat_id=chat_id, message_id=message.message_id)
            logging.info("Тестовое сообщение удалено успешно")
        except Exception as e:
            logging.warning(f"Не удалось удалить тестовое сообщение: {e}")

        return MENU_IMAGE

    except Exception as e:
        logging.error(f"Ошибка загрузки изображения меню: {e}")
        return None


symbols = (
    "a",
    "b",
    "c",
    "d",
    "e",
    "f",
    "g",
    "h",
    "i",
    "j",
    "k",
    "l",
    "m",
    "n",
    "o",
    "p",
    "q",
    "r",
    "s",
    "t",
    "u",
    "v",
    "w",
    "x",
    "y",
    "z",
    "0",
    "1",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
)


def get_full_subscription_url(subscription_url: str) -> str:
    """
    Преобразует относительную ссылку на подписку в полную ссылку с PASARGUARD_BASE_URL.

    :param subscription_url: Относительная ссылка вида /sub/... или полная ссылка
    :return: Полная ссылка с базовым URL
    """
    if not subscription_url:
        return subscription_url

    # Если ссылка уже полная (начинается с http:// или https://), возвращаем как есть
    if subscription_url.startswith(("http://", "https://")):
        return subscription_url

    # Если ссылка относительная (начинается с /), добавляем базовый URL
    if subscription_url.startswith("/"):
        return f"{PASARGUARD_BASE_URL}{subscription_url}"

    # Если ссылка не начинается с /, добавляем базовый URL и /
    return f"{PASARGUARD_BASE_URL}/{subscription_url}"
