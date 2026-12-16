from aiogram.types import (
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder
from locales import get_text as _
from tariffs import (
    SUB_DAYS_CALLBACK_PREFIX,
    SUBSCRIPTION_DURATIONS_DAYS,
    TOPUP_AMOUNTS_RUB,
    TOPUP_CALLBACK_PREFIX,
    days_price_kopecks,
    kopecks_to_rub,
    rub_to_kopecks,
)

# Подписи готовых сроков подписки (ключи локализации).
_DURATION_LABEL_KEYS = {
    7: "duration_7_days",
    30: "duration_1_month",
    60: "duration_2_months",
    90: "duration_3_months",
}


def _duration_label(days: int) -> str:
    key = _DURATION_LABEL_KEYS.get(days)
    return _(key) if key else str(days)


def user_menu(trial: str, subscription_url: str | None = None):
    """Главное меню пользователя."""
    builder = InlineKeyboardBuilder()

    if subscription_url:
        builder.button(text=_("btn_connect"), url=subscription_url, style="primary")

    builder.button(text=_("btn_balance"), callback_data="balance", style="primary")
    builder.button(text=_("btn_buy"), callback_data="buy", style="primary")
    builder.button(text=_("btn_profile"), callback_data="btn_profile")
    builder.button(text=_("btn_referral"), callback_data="referral")
    builder.button(text=_("btn_free_vpn"), callback_data="free_vpn")

    if trial == "true":
        builder.button(text=_("btn_trial_buy"), callback_data="trial_bay", style="primary")

    rows = []
    if subscription_url:
        rows.append(1)
    rows.append(2)  # баланс + подписка
    rows.append(2)  # профиль + рефералы
    rows.append(1)  # бесплатный VPN
    if trial == "true":
        rows.append(1)  # пробный период
    builder.adjust(*rows)

    return builder.as_markup()


def rules_menu():
    builder = InlineKeyboardBuilder()

    builder.button(
        text=_("btn_rules_accept"),
        callback_data="btn_rules_accept",
        style="success",
    )
    builder.button(
        text=_("btn_rules_decline"),
        callback_data="btn_rules_decline",
        style="danger",
    )

    builder.adjust(1)

    return builder.as_markup()


def balance_menu():
    """Меню пополнения баланса: готовые суммы + своя сумма + назад."""
    builder = InlineKeyboardBuilder()

    for rub in TOPUP_AMOUNTS_RUB:
        builder.button(
            text=_("btn_topup_amount", rub=rub),
            callback_data=f"{TOPUP_CALLBACK_PREFIX}{rub_to_kopecks(rub)}",
            style="primary",
        )

    builder.button(text=_("btn_topup_custom"), callback_data="topup_custom")
    builder.button(text=_("btn_back_to_main"), callback_data="start")

    builder.adjust(2, 2, 1, 1)

    return builder.as_markup()


def subscription_menu(auto_renew: bool = False):
    """Меню покупки подписки: готовые сроки + свой срок + автопродление + назад."""
    builder = InlineKeyboardBuilder()

    for days in SUBSCRIPTION_DURATIONS_DAYS:
        builder.button(
            text=_(
                "btn_subscription_days",
                label=_duration_label(days),
                price=kopecks_to_rub(days_price_kopecks(days)),
            ),
            callback_data=f"{SUB_DAYS_CALLBACK_PREFIX}{days}",
            style="primary",
        )

    builder.button(text=_("btn_subscription_custom"), callback_data="subdays_custom")
    builder.button(
        text=_("btn_auto_renew_on") if auto_renew else _("btn_auto_renew_off"),
        callback_data="toggle_autorenew",
    )
    builder.button(text=_("btn_back_to_main"), callback_data="start")

    builder.adjust(1)

    return builder.as_markup()


def subscription_confirm_menu():
    """Меню подтверждения покупки подписки с баланса."""
    builder = InlineKeyboardBuilder()

    builder.button(
        text=_("btn_confirm_pay"), callback_data="confirm_subscribe", style="success"
    )
    builder.button(text=_("btn_back"), callback_data="buy")

    builder.adjust(1)

    return builder.as_markup()


def insufficient_balance_menu():
    """Меню при нехватке средств на балансе."""
    builder = InlineKeyboardBuilder()

    builder.button(text=_("btn_topup_short"), callback_data="balance", style="primary")
    builder.button(text=_("btn_back"), callback_data="buy")

    builder.adjust(1)

    return builder.as_markup()


def user_payment_method_menu():
    """Меню выбора способа оплаты пополнения (ЮKassa, звёзды или поддержка)."""
    builder = InlineKeyboardBuilder()

    builder.button(
        text=_("btn_pay_with_yookassa"),
        callback_data="btn_pay_with_yookassa",
        style="primary",
    )
    builder.button(
        text=_("btn_pay_with_stars"),
        callback_data="btn_pay_with_stars",
        style="primary",
    )
    builder.button(text=_("btn_pay_with_support"), callback_data="btn_pay_with_support")
    builder.button(text=_("btn_back"), callback_data="balance")

    builder.adjust(1)
    return builder.as_markup()


def user_btn_main_menu():
    """Меню с одной кнопкой выхода в главное меню."""
    builder = InlineKeyboardBuilder()

    builder.button(text=_("btn_main_menu"), callback_data="start")

    builder.adjust(1)
    return builder.as_markup()


def back_menu(callback_data: str = "balance"):
    """Меню с одной кнопкой отмены (возврат на заданный экран)."""
    builder = InlineKeyboardBuilder()

    builder.button(text=_("btn_cancel"), callback_data=callback_data)

    builder.adjust(1)
    return builder.as_markup()


def user_qr_code_menu():
    """Меню после отправки QR-кода."""
    builder = InlineKeyboardBuilder()

    builder.button(text=_("btn_how_to_connect"), callback_data="how_to_connect")
    builder.button(text=_("btn_back"), callback_data="btn_profile")

    builder.adjust(1)
    return builder.as_markup()


def profile_menu(subscription_url: str | None = None, auto_renew: bool = False):
    """Меню профиля пользователя (с информацией о ключе)."""
    builder = InlineKeyboardBuilder()

    if subscription_url:
        builder.button(text=_("btn_connect"), url=subscription_url, style="primary")

    builder.button(text=_("btn_how_to_connect"), callback_data="how_to_connect")
    builder.button(text=_("btn_get_qr_code"), callback_data="get_qr_code")
    builder.button(
        text=_("btn_auto_renew_on") if auto_renew else _("btn_auto_renew_off"),
        callback_data="profile_toggle_autorenew",
    )
    builder.button(text=_("btn_language"), callback_data="language")
    builder.button(text=_("btn_back_to_main"), callback_data="start")

    if subscription_url:
        builder.adjust(1, 2, 1, 2)
    else:
        builder.adjust(2, 1, 2)
    return builder.as_markup()


def language_menu():
    """Меню выбора языка."""
    builder = InlineKeyboardBuilder()

    builder.button(text=_("btn_lang_ru"), callback_data="btn_lang_ru")
    builder.button(text=_("btn_lang_en"), callback_data="btn_lang_en")
    builder.button(text=_("btn_lang_fa"), callback_data="btn_lang_fa")
    builder.button(text=_("btn_back"), callback_data="btn_profile")

    builder.adjust(1)
    return builder.as_markup()


def referral_menu():
    """Меню реферальной системы."""
    builder = InlineKeyboardBuilder()

    builder.button(text=_("btn_back_to_main"), callback_data="start")

    builder.adjust(1)
    return builder.as_markup()


def free_vpn_menu():
    """Меню «Бесплатный VPN»."""
    builder = InlineKeyboardBuilder()

    builder.button(
        text=_("btn_free_vpn_send"),
        callback_data="free_vpn_send",
        style="primary",
    )
    builder.button(text=_("btn_main_menu"), callback_data="start")

    builder.adjust(1)
    return builder.as_markup()


def free_vpn_send_menu():
    """Меню в режиме отправки скриншотов."""
    builder = InlineKeyboardBuilder()

    builder.button(text=_("btn_back"), callback_data="free_vpn")
    builder.button(text=_("btn_main_menu"), callback_data="start")

    builder.adjust(1)
    return builder.as_markup()


def admin_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=_("about_users_bot")),
                KeyboardButton(text=_("admin_check_screens")),
            ]
        ],
        resize_keyboard=True,
    )


def main_admin_menu():
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=_("btn_admins")),
                KeyboardButton(text=_("about_users_bot")),
            ],
            [
                KeyboardButton(text=_("btn_create_deep_link")),
                KeyboardButton(text=_("admin_check_screens")),
            ],
        ],
        resize_keyboard=True,
    )
