import logging

from aiogram import F
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from filters import IsAdmin
from filters import TextBtn as __
from loader import db_manage, dp
from locales import get_text as _
from tariffs import FREE_VPN_REWARD_KOPECKS, kopecks_to_rub
from utils.screens import display_name, notify_user_about_screenshot, user_link

logger = logging.getLogger(__name__)

SCREENS_PER_PAGE = 8


def _back_to_list_markup(page: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=_("btn_back"), callback_data=f"screens_list:{page}"
                )
            ]
        ]
    )


async def _render_screens_list(event, page: int) -> None:
    """Показывает список пользователей с непроверенными скриншотами."""
    total = await db_manage.count_pending_free_vpn_users()
    pages = max(1, (total + SCREENS_PER_PAGE - 1) // SCREENS_PER_PAGE)
    page = max(0, min(page, pages - 1))

    rows: list[list[InlineKeyboardButton]] = []
    if total == 0:
        text = _("screens_list_empty")
    else:
        users = await db_manage.get_pending_free_vpn_users(
            offset=page * SCREENS_PER_PAGE, limit=SCREENS_PER_PAGE
        )
        text = _("screens_list_text", total=total, page=page + 1, pages=pages)
        for user_id, count in users:
            user = await db_manage.get_user_by_id(user_id)
            label = f"{display_name(user, user_id)} — {count}"
            rows.append(
                [
                    InlineKeyboardButton(
                        text=label,
                        callback_data=f"screens_user:{user_id}:{page}",
                    )
                ]
            )

        nav_row: list[InlineKeyboardButton] = []
        if page > 0:
            nav_row.append(
                InlineKeyboardButton(
                    text=_("btn_page_prev"),
                    callback_data=f"screens_list:{page - 1}",
                )
            )
        if page + 1 < pages:
            nav_row.append(
                InlineKeyboardButton(
                    text=_("btn_page_next"),
                    callback_data=f"screens_list:{page + 1}",
                )
            )
        if nav_row:
            rows.append(nav_row)

    rows.append(
        [InlineKeyboardButton(text=_("btn_main_menu"), callback_data="start")]
    )
    markup = InlineKeyboardMarkup(inline_keyboard=rows)

    if isinstance(event, CallbackQuery):
        try:
            await event.message.edit_text(text=text, reply_markup=markup)
        except TelegramBadRequest:
            await event.message.answer(text=text, reply_markup=markup)
    else:
        await event.answer(text=text, reply_markup=markup)


async def _send_screenshot(
    message: Message, shot, target_user_id: int, page: int
) -> None:
    user = await db_manage.get_user_by_id(target_user_id)
    name = user_link(user, target_user_id)
    remaining = await db_manage.count_pending_free_vpn_screenshots(target_user_id)
    caption = _(
        "screens_review_caption",
        name=name,
        user_id=target_user_id,
        remaining=remaining,
        reward=kopecks_to_rub(FREE_VPN_REWARD_KOPECKS),
    )
    markup = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=_("btn_screens_approve"),
                    callback_data=f"screens_approve:{shot.id}:{target_user_id}:{page}",
                ),
                InlineKeyboardButton(
                    text=_("btn_screens_reject"),
                    callback_data=f"screens_reject:{shot.id}:{target_user_id}:{page}",
                ),
            ],
            [
                InlineKeyboardButton(
                    text=_("btn_back"),
                    callback_data=f"screens_list:{page}",
                )
            ],
        ]
    )
    await message.answer_photo(
        photo=shot.file_id, caption=caption, reply_markup=markup
    )


# Кнопка «Проверка скринов» в админ-меню
@dp.message(__("admin_check_screens"), IsAdmin())
async def check_screens_menu_handler(message: Message, state: FSMContext):
    await state.clear()
    await _render_screens_list(message, 0)


# Пагинация списка пользователей
@dp.callback_query(F.data.startswith("screens_list:"), IsAdmin())
async def screens_list_callback(query: CallbackQuery):
    try:
        page = int(query.data.split(":", 1)[1])
    except (ValueError, IndexError):
        page = 0

    await query.answer()
    await _render_screens_list(query, page)


# Открыть скриншоты конкретного пользователя (кнопка из списка/уведомления)
@dp.callback_query(F.data.startswith("screens_user:"), IsAdmin())
async def screens_user_callback(query: CallbackQuery):
    parts = query.data.split(":")
    try:
        target_user_id = int(parts[1])
        page = int(parts[2]) if len(parts) > 2 else 0
    except (ValueError, IndexError):
        await query.answer(_("invalid_request"), show_alert=True)
        return

    await query.answer()
    shot = await db_manage.get_next_pending_free_vpn_screenshot(target_user_id)
    if shot is None:
        empty_text = _("screens_review_empty")
        markup = _back_to_list_markup(page)
        try:
            await query.message.edit_text(text=empty_text, reply_markup=markup)
        except TelegramBadRequest:
            await query.message.answer(text=empty_text, reply_markup=markup)
        return

    await _send_screenshot(query.message, shot, target_user_id, page)


# Одобрить / отклонить скриншот
@dp.callback_query(
    F.data.startswith("screens_approve:") | F.data.startswith("screens_reject:"),
    IsAdmin(),
)
async def screens_decision_callback(query: CallbackQuery):
    approve = query.data.startswith("screens_approve:")
    parts = query.data.split(":")
    try:
        shot_id = int(parts[1])
        target_user_id = int(parts[2])
        page = int(parts[3]) if len(parts) > 3 else 0
    except (ValueError, IndexError):
        await query.answer(_("invalid_request"), show_alert=True)
        return

    new_status = "approved" if approve else "rejected"
    updated = await db_manage.set_free_vpn_screenshot_status(
        shot_id, new_status, query.from_user.id
    )
    if not updated:
        await query.answer(_("screens_already_reviewed"), show_alert=True)
        return

    if approve:
        await db_manage.add_balance(target_user_id, FREE_VPN_REWARD_KOPECKS)

    await notify_user_about_screenshot(db_manage, target_user_id, approved=approve)
    await query.answer(
        _("screens_approved_alert") if approve else _("screens_rejected_alert")
    )

    decision_text = (
        _("screens_approved_label") if approve else _("screens_rejected_label")
    )
    try:
        await query.message.edit_caption(
            caption=decision_text, reply_markup=None
        )
    except TelegramBadRequest:
        pass

    shot = await db_manage.get_next_pending_free_vpn_screenshot(target_user_id)
    if shot is None:
        await query.message.answer(
            text=_("screens_review_empty"),
            reply_markup=_back_to_list_markup(page),
        )
    else:
        await _send_screenshot(query.message, shot, target_user_id, page)
