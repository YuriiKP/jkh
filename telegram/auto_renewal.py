"""
Фоновое автопродление подписки.

Раз в сутки у каждого пользователя с включённым автопродлением списывается
базовая цена за сутки и подписка продлевается на 1 день. Если средств не
хватает — автопродление выключается, пользователь получает уведомление.

Цикл проверяет базу раз в час, но каждому пользователю продление выполняется
не чаще одного раза в сутки (по полю last_auto_renew).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from locales import Locales, get_text as _, setup_context
from tariffs import PRICE_PER_DAY_KOPECKS

logger = logging.getLogger(__name__)

# Как часто проверять базу (секунды).
CHECK_INTERVAL_SECONDS = 3600
# Период автопродления (часы): одно списание не чаще, чем раз в этот интервал.
RENEWAL_PERIOD_HOURS = 24


def _as_naive(value: datetime | None) -> datetime | None:
    """Приводит datetime к локальному naive, чтобы сравнивать с datetime.now()."""
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone().replace(tzinfo=None)
    return value


def _is_due(
    last_auto_renew: datetime | None,
    now: datetime,
    expire: datetime | int | None = None,
) -> bool:
    """Пора ли выполнять автопродление для пользователя."""
    last = _as_naive(last_auto_renew)
    if last is None:
        return True

    # Если автопродление включили незадолго до конца подписки, суточный
    # интервал ещё не истёк, а продлить нужно успеть до её окончания.
    if expire is not None:
        if isinstance(expire, (int, float)):
            expire = datetime.fromtimestamp(expire)
        expire = _as_naive(expire)
        if expire is not None and expire - now <= timedelta(
            hours=RENEWAL_PERIOD_HOURS
        ):
            return True

    return (now - last) >= timedelta(hours=RENEWAL_PERIOD_HOURS)


async def _process_due_renewals(db_manage, subscription_service, bot, locale) -> None:
    users = await db_manage.get_auto_renew_users()
    now = datetime.now()

    for user_id, balance, last_auto_renew in users:
        # Автопродление применимо только к активной подписке. Если активной
        # подписки нет (пользователь не покупал её или она истекла) — молча
        # выключаем автопродление: продлевать нечего и уведомлять не о чем.
        # При недоступности панели пропускаем и повторяем проверку позже.
        try:
            active_user = await subscription_service.get_active_user(user_id)
        except Exception:
            continue

        if active_user is None:
            await db_manage.set_auto_renew(user_id, False)
            continue

        if not _is_due(last_auto_renew, now, active_user.expire):
            continue

        # Определяем язык пользователя для уведомлений.
        user_info = await db_manage.get_user_by_id(user_id)
        lang = str(user_info[6]) if user_info else "en"
        if lang not in ("ru", "en", "fa"):
            lang = "en"
        setup_context(locale, lang)

        # Не хватает средств — выключаем автопродление и уведомляем.
        if balance < PRICE_PER_DAY_KOPECKS:
            await db_manage.set_auto_renew(user_id, False)
            try:
                await bot.send_message(
                    chat_id=user_id, text=_("auto_renew_insufficient")
                )
            except Exception as e:
                logger.warning(
                    "Не удалось уведомить пользователя %s об отключении автопродления: %s",
                    user_id,
                    e,
                )
            continue

        # Списываем цену за сутки и фиксируем время одним атомарным UPDATE.
        # Так даже при повторном запуске цикла списание за сутки не задвоится.
        if not await db_manage.try_spend_and_mark(user_id, PRICE_PER_DAY_KOPECKS):
            await db_manage.set_auto_renew(user_id, False)
            try:
                await bot.send_message(
                    chat_id=user_id, text=_("auto_renew_insufficient")
                )
            except Exception as e:
                logger.warning(
                    "Не удалось уведомить пользователя %s об отключении автопродления: %s",
                    user_id,
                    e,
                )
            continue

        # Продлеваем на 1 день. При ошибке возвращаем списанные средства
        # (отметка времени уже стоит, поэтому повторного списания сегодня не будет).
        try:
            await subscription_service.grant(user_id=user_id, days=1)
        except Exception as e:
            await db_manage.add_balance(user_id, PRICE_PER_DAY_KOPECKS)
            logger.error(
                "Не удалось продлить подписку пользователю %s (списание откачено): %s",
                user_id,
                e,
            )
            continue

        logger.info("Автопродление выполнено для пользователя %s", user_id)


async def auto_renewal_loop(db_manage, subscription_service, bot, locale: Locales) -> None:
    """Бесконечный цикл автопродления."""
    logger.info("Фоновый цикл автопродления запущен")
    while True:
        try:
            await _process_due_renewals(db_manage, subscription_service, bot, locale)
        except Exception as e:
            logger.error("Ошибка в цикле автопродления: %s", e)
        await asyncio.sleep(CHECK_INTERVAL_SECONDS)
