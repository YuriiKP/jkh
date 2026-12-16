from aiogram import F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from keyboards import balance_menu, back_menu, user_payment_method_menu
from loader import db_manage, dp
from locales import get_text as _
from tariffs import (
    MIN_TOPUP_RUB,
    TOPUP_CALLBACK_PREFIX,
    kopecks_to_rub,
    rub_to_kopecks,
    topup_kopecks_from_callback,
)
from utils.states import StateTopUp

from ..common import edit_menu_with_image


async def show_balance(query: CallbackQuery, state: FSMContext) -> None:
    """Показывает экран баланса с меню пополнения."""
    await state.clear()

    balance = await db_manage.get_balance(query.from_user.id)
    await edit_menu_with_image(
        event=query,
        text=_("balance_text", balance=kopecks_to_rub(balance)),
        reply_markup=balance_menu(),
    )


# Кнопка «Баланс»
@dp.callback_query(F.data == "balance")
async def balance_handler(query: CallbackQuery, state: FSMContext):
    await show_balance(query, state)


# Готовая сумма пополнения (callback_data = "topup:<копейки>")
@dp.callback_query(F.data.startswith(TOPUP_CALLBACK_PREFIX))
async def topup_preset_handler(query: CallbackQuery, state: FSMContext):
    kopecks = topup_kopecks_from_callback(query.data)
    if kopecks is None:
        await query.answer(_("invalid_request"), show_alert=True)
        return

    await state.clear()
    await state.update_data(topup_kopecks=kopecks)

    await edit_menu_with_image(
        event=query,
        text=_("payment_method_text"),
        reply_markup=user_payment_method_menu(),
    )


# Своя сумма пополнения
@dp.callback_query(F.data == "topup_custom")
async def topup_custom_handler(query: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(StateTopUp.custom_amount)

    await edit_menu_with_image(
        event=query,
        text=_("topup_custom_amount_text", min=MIN_TOPUP_RUB),
        reply_markup=back_menu("balance"),
    )


# Ввод своей суммы пополнения
@dp.message(StateTopUp.custom_amount)
async def topup_custom_amount_input(message: Message, state: FSMContext):
    raw = (message.text or "").strip().replace(",", ".")

    try:
        rub = float(raw)
    except ValueError:
        await message.answer(_("topup_invalid_amount", min=MIN_TOPUP_RUB))
        return

    if rub < MIN_TOPUP_RUB:
        await message.answer(_("topup_invalid_amount", min=MIN_TOPUP_RUB))
        return

    kopecks = rub_to_kopecks(rub)
    if kopecks <= 0:
        await message.answer(_("topup_invalid_amount", min=MIN_TOPUP_RUB))
        return

    await state.clear()
    await state.update_data(topup_kopecks=kopecks)

    await edit_menu_with_image(
        event=message,
        text=_("payment_method_text"),
        reply_markup=user_payment_method_menu(),
    )


# Оплата через поддержку
@dp.callback_query(F.data == "btn_pay_with_support")
async def pay_with_support_handler(query: CallbackQuery, state: FSMContext):
    await state.clear()

    builder = InlineKeyboardBuilder()
    builder.button(text=_("payment_contact_support"), url="https://t.me/foteleg_b")
    builder.button(text=_("btn_back"), callback_data="balance")
    builder.adjust(1)

    await edit_menu_with_image(
        event=query, text=_("support_payment_text"), reply_markup=builder.as_markup()
    )
