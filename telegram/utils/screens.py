"""Уведомления по скриншотам «Бесплатный VPN» (отправка и результат проверки)."""

import html
import logging

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from loader import TG_ADMIN, bot, locale
from tariffs import FREE_VPN_REWARD_KOPECKS, kopecks_to_rub

logger = logging.getLogger(__name__)


def _lang_of(user) -> str:
    if user is not None and str(user[6]) in ("ru", "en", "fa"):
        return str(user[6])
    return "ru"


def display_name(user, user_id: int) -> str:
    """Человекочитаемое имя пользователя для сообщений."""
    if user is None:
        return f"ID {user_id}"
    username = user[1]
    first_name = user[2] or ""
    if username:
        return f"{first_name} (@{username})".strip()
    return first_name or f"ID {user_id}"


def user_link(user, user_id: int) -> str:
    """
    HTML-ссылка на профиль пользователя в Telegram.

    Работает и без username: ссылка строится по user_id.
    """
    name = html.escape(display_name(user, user_id))
    return f'<a href="tg://user?id={int(user_id)}">{name}</a>'


async def get_screenshot_reviewer_ids(db_manage) -> list[int]:
    """id админов и главных админов, которым приходят уведомления."""
    admins = await db_manage.get_admins()
    ids: list[int] = []
    for admin in admins:
        try:
            admin_id = int(admin[0])
        except (TypeError, ValueError):
            continue
        if admin_id not in ids:
            ids.append(admin_id)

    if TG_ADMIN:
        try:
            main_admin_id = int(TG_ADMIN)
        except (TypeError, ValueError):
            main_admin_id = None
        if main_admin_id is not None and main_admin_id not in ids:
            ids.append(main_admin_id)

    return ids


async def notify_admins_about_new_screens(db_manage, user_id: int) -> None:
    """Уведомляет всех админов о новых скриншотах пользователя."""
    user = await db_manage.get_user_by_id(user_id)
    count = await db_manage.count_pending_free_vpn_screenshots(user_id)
    name = user_link(user, user_id)

    reviewer_ids = await get_screenshot_reviewer_ids(db_manage)
    for reviewer_id in reviewer_ids:
        reviewer = await db_manage.get_user_by_id(reviewer_id)
        lang = _lang_of(reviewer)
        text = locale.get_text(
            "free_vpn_admin_notify",
            lang,
            user_id=user_id,
            name=name,
            count=count,
        )
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=locale.get_text("btn_check_screens", lang),
                        callback_data=f"screens_user:{user_id}:0",
                    )
                ]
            ]
        )
        try:
            await bot.send_message(
                chat_id=reviewer_id, text=text, reply_markup=keyboard
            )
        except Exception as e:
            logger.warning("Не удалось уведомить админа %s: %s", reviewer_id, e)


async def notify_user_about_screenshot(
    db_manage, user_id: int, approved: bool
) -> None:
    """Сообщает пользователю результат проверки его скриншота."""
    user = await db_manage.get_user_by_id(user_id)
    lang = _lang_of(user)
    if approved:
        text = locale.get_text(
            "free_vpn_screenshot_approved",
            lang,
            reward=kopecks_to_rub(FREE_VPN_REWARD_KOPECKS),
        )
    else:
        text = locale.get_text("free_vpn_screenshot_rejected", lang)

    try:
        await bot.send_message(chat_id=user_id, text=text)
    except Exception as e:
        logger.warning("Не удалось уведомить пользователя %s: %s", user_id, e)
