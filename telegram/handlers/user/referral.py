import html

from aiogram import F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery
from aiogram.utils.deep_linking import create_start_link
from keyboards import referral_menu
from loader import bot, db_manage, dp
from locales import get_text as _
from tariffs import REFERRAL_DEEP_LINK_PREFIX, REFERRAL_PERCENT, kopecks_to_rub

from ..common import edit_menu_with_image


async def show_referral(query: CallbackQuery, state: FSMContext) -> None:
    """Показывает экран реферальной системы."""
    await state.clear()

    user_id = query.from_user.id
    earnings = await db_manage.get_referral_earnings(user_id)
    count = await db_manage.count_referrals(user_id)

    link = await create_start_link(
        bot=bot, payload=f"{REFERRAL_DEEP_LINK_PREFIX}{user_id}"
    )

    await edit_menu_with_image(
        event=query,
        text=_(
            "referral_text",
            earned=kopecks_to_rub(earnings),
            count=count,
            percent=REFERRAL_PERCENT,
            link=html.escape(link, quote=True),
        ),
        reply_markup=referral_menu(),
    )


# Кнопка «Реферальная система»
@dp.callback_query(F.data == "referral")
async def referral_handler(query: CallbackQuery, state: FSMContext):
    await show_referral(query, state)
