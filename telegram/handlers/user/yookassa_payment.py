import asyncio
import logging
import time

from aiogram import F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from loader import (
    YOO_KASSA_RETURN_URL,
    db_manage,
    dp,
    yookassa_client,
)
from locales import get_text as _
from tariffs import kopecks_to_rub

from ..common import edit_menu_with_image

logger = logging.getLogger(__name__)

# Окно идемпотентности (секунды). Повторное нажатие «Оплатить» в пределах этого
# интервала переиспользует уже созданный платёж, а не создаёт второй.
PAYMENT_IDEMPOTENCE_WINDOW = 120

# Локи по пользователю: одновременная обработка двух копий одного апдейта
# не должна приводить к двум запросам на создание платежа.
_user_locks: dict[int, asyncio.Lock] = {}


def _get_user_lock(user_id: int) -> asyncio.Lock:
    """Возвращает (создавая при необходимости) лок для конкретного пользователя."""
    lock = _user_locks.get(user_id)
    if lock is None:
        lock = asyncio.Lock()
        _user_locks[user_id] = lock
    return lock


def _build_idempotence_key(user_id: int, amount_kopecks: int) -> str:
    """
    Строит детерминированный ключ идемпотентности ЮKassa.

    Ключ одинаков для всех повторов в пределах PAYMENT_IDEMPOTENCE_WINDOW,
    поэтому повторный запрос с тем же ключом вернёт уже созданный платёж.
    """
    bucket = int(time.time()) // PAYMENT_IDEMPOTENCE_WINDOW
    return f"yookassa-topup-{user_id}-{amount_kopecks}-{bucket}"


def _build_payment_keyboard(payment_link: str, rub_amount: float, user_id: int):
    """Собирает клавиатуру экрана оплаты: ссылка, проверка статуса, отмена."""
    builder = InlineKeyboardBuilder()
    builder.button(
        text=_("payment_pay_rub", amount=rub_amount),
        url=payment_link,
        style="primary",
    )
    builder.button(
        text=_("payment_check_status"), callback_data=f"check_payment:{user_id}"
    )
    builder.button(text=_("payment_cancel"), callback_data="balance", style="danger")
    builder.adjust(1)
    return builder.as_markup()


@dp.callback_query(F.data == "btn_pay_with_yookassa")
async def pay_with_yookassa_handler(query: CallbackQuery, state: FSMContext):
    """
    Создаёт платёж пополнения баланса через ЮKassa.
    """
    if not yookassa_client:
        await query.answer(_("payment_service_unavailable"), show_alert=True)
        return

    # Сразу гасим «крутилку» на кнопке — дальше обработка может занять время.
    await query.answer()

    state_data = await state.get_data()
    kopecks = state_data.get("topup_kopecks")
    if not isinstance(kopecks, int) or kopecks <= 0:
        await edit_menu_with_image(
            event=query,
            text=_("payment_creation_failed"),
            reply_markup=InlineKeyboardBuilder()
            .button(text=_("btn_back"), callback_data="balance")
            .adjust(1)
            .as_markup(),
        )
        return

    user_id = query.from_user.id
    rub_amount = kopecks / 100.0

    lock = _get_user_lock(user_id)
    async with lock:
        payment_link = await yookassa_client.create_payment_link(
            amount=rub_amount,
            currency="RUB",
            description=f"Пополнение баланса на {kopecks_to_rub(kopecks)} ₽",
            user_id=user_id,
            return_url=YOO_KASSA_RETURN_URL,
            metadata={
                "product": "balance_topup",
                "amount_kopecks": str(kopecks),
            },
            idempotence_key=_build_idempotence_key(user_id, kopecks),
        )

    if not payment_link:
        builder = InlineKeyboardBuilder()
        builder.button(
            text=_("btn_try_again"),
            callback_data="btn_pay_with_yookassa",
            style="primary",
        )
        builder.button(text=_("payment_cancel"), callback_data="balance", style="danger")
        builder.adjust(1)

        await edit_menu_with_image(
            event=query,
            text=_("payment_creation_failed"),
            reply_markup=builder.as_markup(),
        )
        return

    await edit_menu_with_image(
        event=query,
        text=_("yookassa_payment_instructions"),
        reply_markup=_build_payment_keyboard(payment_link, rub_amount, user_id),
    )


@dp.callback_query(F.data.startswith("check_payment:"))
async def check_payment_status_handler(query: CallbackQuery, state: FSMContext):
    """
    Обработчик для проверки статуса платежа пополнения.
    """
    if not yookassa_client:
        await query.answer(_("payment_service_unavailable"), show_alert=True)
        return

    try:
        user_id = int(query.data.split(":", 1)[1])
    except (ValueError, IndexError):
        await query.answer(_("invalid_request"), show_alert=True)
        return

    # Проверять можно только свой платёж.
    if user_id != query.from_user.id:
        logger.warning(
            f"Пользователь {query.from_user.id} пытается проверить "
            f"платёж пользователя {user_id}"
        )
        await query.answer(_("invalid_request"), show_alert=True)
        return

    await query.answer()
    await state.clear()

    payments = await db_manage.get_payments_by_user(user_id)

    successful_payment = None
    for payment in payments:
        if payment["status"] == "completed" and str(payment["payload"]).startswith(
            ("balance_topup", "topup:")
        ):
            successful_payment = payment
            break

    if successful_payment:
        balance = await db_manage.get_balance(user_id)
        builder = InlineKeyboardBuilder()
        builder.button(text=_("btn_balance"), callback_data="balance")
        builder.button(text=_("btn_main_menu"), callback_data="start")
        builder.adjust(1)

        await edit_menu_with_image(
            event=query,
            text=_("payment_already_processed", balance=kopecks_to_rub(balance)),
            reply_markup=builder.as_markup(),
        )
    else:
        builder = InlineKeyboardBuilder()
        builder.button(
            text=_("btn_try_again"),
            callback_data="btn_pay_with_yookassa",
            style="primary",
        )
        builder.button(text=_("btn_back"), callback_data="balance")
        builder.adjust(1)

        await edit_menu_with_image(
            event=query, text=_("payment_not_found"), reply_markup=builder.as_markup()
        )
