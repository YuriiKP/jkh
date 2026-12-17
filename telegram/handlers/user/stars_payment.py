import logging

from aiogram import F
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
)
from loader import db_manage, dp
from locales import get_text as _
from tariffs import kopecks_to_rub, stars_for_kopecks, topup_kopecks_from_callback
from utils.admin_notify import notify_admin_about_purchase
from utils.referral import credit_referral_bonus

logger = logging.getLogger(__name__)


# Выбор оплаты пополнения звёздами: выставляем инвойс Telegram Stars.
@dp.callback_query(F.data == "btn_pay_with_stars")
async def pay_with_stars_handler(query: CallbackQuery, state: FSMContext):
    state_data = await state.get_data()
    kopecks = state_data.get("topup_kopecks")
    if not isinstance(kopecks, int) or kopecks <= 0:
        await query.answer(_("invalid_request"), show_alert=True)
        return

    stars = stars_for_kopecks(kopecks)
    rub = kopecks_to_rub(kopecks)

    await state.clear()

    prices = [LabeledPrice(label=f"Баланс {rub} ₽", amount=stars)]

    if query.message:
        await query.message.answer_invoice(
            title=f"Пополнение баланса на {rub} ₽",
            description=f"Пополнение баланса ЖКХ ВПН на {rub} ₽ ({stars} ⭐️)",
            prices=prices,
            payload=f"topup:{kopecks}",
            currency="XTR",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text=_("payment_pay_stars", stars=stars), pay=True
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            text=_("payment_cancel"),
                            callback_data="balance",
                            style="danger",
                        )
                    ],
                ]
            ),
        )

        await query.message.delete()


# Успешная оплата звёздами: зачисляем средства на баланс.
@dp.message(F.successful_payment)
async def stars_payment_handler(message: Message):
    payment = message.successful_payment
    if payment is None or message.from_user is None:
        return

    user_id = message.from_user.id
    kopecks = topup_kopecks_from_callback(payment.invoice_payload)
    if kopecks is None:
        logger.error(
            f"Stars payment {payment.telegram_payment_charge_id}: неизвестный payload "
            f"{payment.invoice_payload!r} для пользователя {user_id}"
        )
        await message.answer(_("payment_error"))
        return

    await db_manage.add_balance(user_id, kopecks)
    await credit_referral_bonus(db_manage, user_id, kopecks)
    # Пополнение баланса автоматически включает автопродление.
    await db_manage.set_auto_renew(user_id, True)
    balance = await db_manage.get_balance(user_id)

    # Фиксируем платёж в БД
    await db_manage.add_payment(
        user_id=user_id,
        amount=payment.total_amount,
        currency=payment.currency,
        payload=f"topup:{kopecks}",
        telegram_payment_charge_id=payment.telegram_payment_charge_id,
        provider_payment_charge_id=payment.provider_payment_charge_id,
    )

    await message.answer(
        _(
            "balance_topup_success_stars",
            amount=kopecks_to_rub(kopecks),
            balance=kopecks_to_rub(balance),
        )
    )

    await notify_admin_about_purchase(
        user_id=user_id,
        product=f"Пополнение баланса на {kopecks_to_rub(kopecks)} ₽ (звёзды)",
        first_name=message.from_user.first_name,
        username=message.from_user.username,
    )
