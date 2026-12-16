import asyncio
import logging

from aiogram import F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from keyboards import free_vpn_menu, free_vpn_send_menu
from loader import bot, db_manage, dp
from locales import get_text as _
from tariffs import FREE_VPN_REWARD_KOPECKS, kopecks_to_rub
from utils.screens import notify_admins_about_new_screens
from utils.states import StateFreeVpn

logger = logging.getLogger(__name__)

# Одно уведомление админам на пачку скриншотов одного пользователя.
_notify_tasks: dict[int, asyncio.Task] = {}
NOTIFY_DELAY_SECONDS = 2.0
# Одно подтверждение пользователю на отправляемый альбом.
_confirm_tasks: dict[int, asyncio.Task] = {}
CONFIRM_DELAY_SECONDS = 1.2
_bot_username: str | None = None


async def _get_bot_username() -> str:
    global _bot_username
    if not _bot_username:
        me = await bot.get_me()
        _bot_username = me.username or ""
    return _bot_username


# Кнопка «Бесплатный VPN» в главном меню
@dp.callback_query(F.data == "free_vpn")
async def free_vpn_handler(query: CallbackQuery, state: FSMContext):
    await state.clear()

    username = await _get_bot_username()
    if query.message:
        await query.message.answer(
            text=_(
                "free_vpn_text",
                bot_username=username,
                reward=kopecks_to_rub(FREE_VPN_REWARD_KOPECKS),
            ),
            reply_markup=free_vpn_menu(),
        )
    await query.answer()


# Кнопка «Отправить скрины боту»
@dp.callback_query(F.data == "free_vpn_send")
async def free_vpn_send_handler(query: CallbackQuery, state: FSMContext):
    await state.set_state(StateFreeVpn.screenshots)

    if query.message:
        await query.message.answer(
            text=_("free_vpn_send_text"),
            reply_markup=free_vpn_send_menu(),
        )
    await query.answer()


async def _notify_later(user_id: int) -> None:
    try:
        await asyncio.sleep(NOTIFY_DELAY_SECONDS)
    except asyncio.CancelledError:
        return

    _notify_tasks.pop(user_id, None)
    try:
        await notify_admins_about_new_screens(db_manage, user_id)
    except Exception as e:
        logger.error("Не удалось уведомить админов о скриншотах %s: %s", user_id, e)


def _schedule_admin_notify(user_id: int) -> None:
    old = _notify_tasks.pop(user_id, None)
    if old is not None and not old.done():
        old.cancel()
    _notify_tasks[user_id] = asyncio.create_task(_notify_later(user_id))


async def _send_confirmation(chat_id: int, text: str, markup) -> None:
    try:
        await bot.send_message(chat_id=chat_id, text=text, reply_markup=markup)
    except Exception as e:
        logger.warning("Не удалось отправить подтверждение скриншота: %s", e)


async def _confirm_later(
    user_id: int, chat_id: int, text: str, markup
) -> None:
    try:
        await asyncio.sleep(CONFIRM_DELAY_SECONDS)
    except asyncio.CancelledError:
        return
    _confirm_tasks.pop(user_id, None)
    await _send_confirmation(chat_id, text, markup)


def _schedule_confirm(user_id: int, chat_id: int, text: str, markup) -> None:
    old = _confirm_tasks.pop(user_id, None)
    if old is not None and not old.done():
        old.cancel()
    _confirm_tasks[user_id] = asyncio.create_task(
        _confirm_later(user_id, chat_id, text, markup)
    )


async def _save_screenshot(message: Message) -> None:
    if message.from_user is None:
        return

    file_id = None
    if message.photo:
        file_id = message.photo[-1].file_id
    elif message.document and (message.document.mime_type or "").startswith("image/"):
        file_id = message.document.file_id

    if not file_id:
        await message.answer(_("free_vpn_send_only_screenshots"))
        return

    await db_manage.add_free_vpn_screenshot(message.from_user.id, file_id)
    _schedule_admin_notify(message.from_user.id)

    text = _("free_vpn_screenshot_received")
    markup = free_vpn_send_menu()
    if message.media_group_id:
        # Альбом приходит несколькими сообщениями — подтверждаем один раз.
        _schedule_confirm(message.from_user.id, message.chat.id, text, markup)
    else:
        await _send_confirmation(message.chat.id, text, markup)


@dp.message(StateFreeVpn.screenshots, F.photo | F.document)
async def free_vpn_media_handler(message: Message, state: FSMContext):
    await _save_screenshot(message)


@dp.message(StateFreeVpn.screenshots)
async def free_vpn_other_handler(message: Message):
    await message.answer(_("free_vpn_send_only_screenshots"))
