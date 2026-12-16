"""
Единая настройка цен и тарифов.

Базовая цена — стоимость одних суток доступа. Все суммы (покупка подписки,
автопродление) рассчитываются от неё. Деньги храним и считаем в копейках
(целое число), чтобы дробные рубли (2,5 ₽ = 250 копеек) не теряли точность.

Готовые суммы пополнения и сроки подписки — варианты для кнопок. Пользователь
может указать и свою сумму/срок (не ниже минимальных).
"""

from __future__ import annotations

import os


def _env_float(name: str, default: float) -> float:
    """Читает дробную настройку из окружения (пустое значение = default)."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    """Читает целую настройку из окружения (пустое значение = default)."""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


# Базовая цена: рублей за сутки (может быть дробной).
PRICE_PER_DAY_RUB: float = _env_float("PRICE_PER_DAY_RUB", 2.5)
PRICE_PER_DAY_KOPECKS: int = int(round(PRICE_PER_DAY_RUB * 100))

# Готовые суммы пополнения баланса (рубли).
TOPUP_AMOUNTS_RUB: tuple[int, ...] = (100, 300, 500, 1000)
# Минимальная сумма пополнения (рубли).
MIN_TOPUP_RUB: int = _env_int("MIN_TOPUP_RUB", 50)

# Готовые сроки подписки (дни).
SUBSCRIPTION_DURATIONS_DAYS: tuple[int, ...] = (7, 30, 60, 90)
# Минимальный срок подписки при вводе своего количества дней.
MIN_SUBSCRIPTION_DAYS: int = _env_int("MIN_SUBSCRIPTION_DAYS", 1)

# Сколько звёзд списывается за 1 рубль (оплата через Telegram Stars).
STARS_PER_RUB: float = _env_float("STARS_PER_RUB", 0.55)

# Процент реферального вознаграждения — сколько пригласивший получает
# от суммы пополнения баланса рефералом (по умолчанию 30%).
REFERRAL_PERCENT: int = _env_int("REFERRAL_PERCENT", 30)

# Награда за один одобренный скриншот «Бесплатный VPN» (рубли/копейки).
FREE_VPN_REWARD_RUB: float = _env_float("FREE_VPN_REWARD_RUB", 1.0)
FREE_VPN_REWARD_KOPECKS: int = int(round(FREE_VPN_REWARD_RUB * 100))

# Префикс payload реферальной диплинк-ссылки (payload = "ref_<user_id>").
# Подчёркивание исключает коллизию со случайными диплинками подписки
# (они состоят только из латинских букв в нижнем регистре и цифр).
REFERRAL_DEEP_LINK_PREFIX = "ref_"

# Группа Pasarguard, в которую попадает пользователь после оплаты.
DEFAULT_GROUP_NAME = os.getenv("DEFAULT_GROUP_NAME", "main")

# Префиксы callback_data кнопок.
TOPUP_CALLBACK_PREFIX = "topup:"
SUB_DAYS_CALLBACK_PREFIX = "subdays:"


def rub_to_kopecks(rub: float | int) -> int:
    """Переводит рубли в копейки (целое число)."""
    return int(round(float(rub) * 100))


def kopecks_to_rub(kopecks: int) -> str:
    """Форматирует копейки в строку рублей с двумя знаками (1250 -> '12.50')."""
    return f"{kopecks / 100:.2f}"


def days_price_kopecks(days: int) -> int:
    """Стоимость подписки на `days` дней в копейках."""
    return days * PRICE_PER_DAY_KOPECKS


def stars_for_kopecks(kopecks: int) -> int:
    """Количество звёзд для оплаты суммы в копейках (минимум 1 звезда)."""
    rub = kopecks / 100
    return max(1, int(round(rub * STARS_PER_RUB)))


def topup_kopecks_from_callback(callback_data: str) -> int | None:
    """Извлекает сумму в копейках из callback_data вида 'topup:10000'."""
    if not callback_data.startswith(TOPUP_CALLBACK_PREFIX):
        return None
    raw = callback_data[len(TOPUP_CALLBACK_PREFIX):]
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def days_from_callback(callback_data: str) -> int | None:
    """Извлекает число дней из callback_data вида 'subdays:30'."""
    if not callback_data.startswith(SUB_DAYS_CALLBACK_PREFIX):
        return None
    raw = callback_data[len(SUB_DAYS_CALLBACK_PREFIX):]
    try:
        value = int(raw)
    except ValueError:
        return None
    return value if value > 0 else None
