import logging

from aiogram import F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from keyboards import (
    back_menu,
    insufficient_balance_menu,
    subscription_confirm_menu,
    subscription_menu,
    user_btn_main_menu,
)
from loader import db_manage, dp, subscription_service
from locales import get_text as _
from tariffs import (
    MIN_SUBSCRIPTION_DAYS,
    SUB_DAYS_CALLBACK_PREFIX,
    days_from_callback,
    days_price_kopecks,
    kopecks_to_rub,
)
from utils.admin_notify import notify_admin_about_purchase
from utils.marzban_api import MarzbanAPIError
from utils.states import StateSubscription
from utils.subscription import SubscriptionError

from ..common import edit_menu_with_image

logger = logging.getLogger(__name__)


async def show_subscription(
    query: CallbackQuery, state: FSMContext, user_id: int
) -> None:
    """Показывает экран покупки подписки (баланс + сроки + автопродление)."""
    await state.clear()

    balance = await db_manage.get_balance(user_id)
    auto_renew = await db_manage.get_auto_renew(user_id)

    await edit_menu_with_image(
        event=query,
        text=_(
            "subscription_text",
            balance=kopecks_to_rub(balance),
            price=kopecks_to_rub(days_price_kopecks(1)),
        ),
        reply_markup=subscription_menu(auto_renew),
    )


# Кнопка «Подписка»
@dp.callback_query(F.data == "buy")
async def buy_handler(query: CallbackQuery, state: FSMContext):
    await show_subscription(query, state, query.from_user.id)


# Выбор готового срока подписки
@dp.callback_query(F.data.startswith(SUB_DAYS_CALLBACK_PREFIX))
async def select_days_handler(query: CallbackQuery, state: FSMContext):
    days = days_from_callback(query.data)
    if days is None:
        await query.answer(_("invalid_request"), show_alert=True)
        return

    await state.clear()
    await state.update_data(sub_days=days)

    await edit_menu_with_image(
        event=query,
        text=_(
            "subscription_confirm_text",
            days=days,
            price=kopecks_to_rub(days_price_kopecks(days)),
        ),
        reply_markup=subscription_confirm_menu(),
    )


# Своё количество дней подписки
@dp.callback_query(F.data == "subdays_custom")
async def custom_days_handler(query: CallbackQuery, state: FSMContext):
    await state.clear()
    await state.set_state(StateSubscription.custom_days)

    await edit_menu_with_image(
        event=query,
        text=_("subscription_custom_days_text", min=MIN_SUBSCRIPTION_DAYS),
        reply_markup=back_menu("buy"),
    )


# Ввод своего количества дней
@dp.message(StateSubscription.custom_days)
async def custom_days_input(message: Message, state: FSMContext):
    raw = (message.text or "").strip()
    try:
        days = int(raw)
    except ValueError:
        await message.answer(_("subscription_invalid_days", min=MIN_SUBSCRIPTION_DAYS))
        return

    if days < MIN_SUBSCRIPTION_DAYS:
        await message.answer(_("subscription_invalid_days", min=MIN_SUBSCRIPTION_DAYS))
        return

    await state.clear()
    await state.update_data(sub_days=days)

    await edit_menu_with_image(
        event=message,
        text=_(
            "subscription_confirm_text",
            days=days,
            price=kopecks_to_rub(days_price_kopecks(days)),
        ),
        reply_markup=subscription_confirm_menu(),
    )


# Подтверждение оплаты подписки с баланса
@dp.callback_query(F.data == "confirm_subscribe")
async def confirm_subscribe_handler(query: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    days = data.get("sub_days")
    if not isinstance(days, int) or days <= 0:
        await query.answer(_("invalid_request"), show_alert=True)
        return

    price = days_price_kopecks(days)
    user_id = query.from_user.id

    user_tg = await db_manage.get_user_by_id(user_id)
    first_name = user_tg[2] if user_tg else query.from_user.first_name
    username = user_tg[1] if user_tg else query.from_user.username

    # Списываем средства с баланса (атомарно, только если хватает).
    if not await db_manage.try_spend_balance(user_id, price):
        await edit_menu_with_image(
            event=query,
            text=_(
                "subscription_insufficient",
                days=days,
                price=kopecks_to_rub(price),
            ),
            reply_markup=insufficient_balance_menu(),
        )
        return

    # Выдаём/продлеваем подписку. При ошибке возвращаем списанные средства.
    try:
        await subscription_service.grant(
            user_id=user_id,
            days=days,
            note=f"{query.from_user.first_name} @{query.from_user.username}",
        )
    except (SubscriptionError, MarzbanAPIError) as e:
        await db_manage.add_balance(user_id, price)
        logger.error(
            f"Не удалось выдать подписку пользователю {user_id} (списание откачено): {e}"
        )
        await edit_menu_with_image(
            event=query,
            text=_("subscription_error"),
            reply_markup=user_btn_main_menu(),
        )
        return

    # Снимаем флаг пробного периода, если он ещё не использован
    if user_tg and str(user_tg[7]) == "true":
        await db_manage.update_user(user_id, trial="false")

    # Покупка/продление подписки автоматически включает автопродление
    # (пользователь может выключить его вручную позже).
    await db_manage.set_auto_renew(user_id, True)

    await state.clear()
    balance = await db_manage.get_balance(user_id)

    await edit_menu_with_image(
        event=query,
        text=_(
            "subscription_success",
            days=days,
            balance=kopecks_to_rub(balance),
        ),
        reply_markup=user_btn_main_menu(),
    )

    await notify_admin_about_purchase(
        user_id=user_id,
        product=f"Подписка {days} дн. (с баланса)",
        first_name=first_name,
        username=username,
    )


# Переключение автопродления
@dp.callback_query(F.data == "toggle_autorenew")
async def toggle_autorenew_handler(query: CallbackQuery, state: FSMContext):
    await state.clear()

    user_id = query.from_user.id
    current = await db_manage.get_auto_renew(user_id)
    new_value = not current
    await db_manage.set_auto_renew(user_id, new_value)

    await query.answer(
        _("auto_renew_enabled_notice") if new_value else _("auto_renew_disabled_notice")
    )

    await show_subscription(query, state, user_id)
