"""
Реферальная система: начисление вознаграждения пригласившему.

При пополнении баланса рефералом пригласившему начисляется процент от суммы
пополнения (REFERRAL_PERCENT) и отправляется уведомление.
"""

import logging

from loader import bot, locale
from tariffs import REFERRAL_PERCENT, kopecks_to_rub

logger = logging.getLogger(__name__)


async def credit_referral_bonus(db_manage, user_id: int, kopecks: int) -> None:
    """
    Начисляет реферальное вознаграждение пригласившему после пополнения баланса.

    :param db_manage: экземпляр работы с БД бота (DB_M).
    :param user_id: id пользователя, который пополнил баланс (реферал).
    :param kopecks: сумма пополнения в копейках.
    """
    if kopecks <= 0:
        return

    referrer_id = await db_manage.get_referrer_id(user_id)
    if referrer_id is None:
        return

    bonus = int(round(kopecks * REFERRAL_PERCENT / 100))
    if bonus <= 0:
        return

    await db_manage.credit_referral(referrer_id, bonus)

    # Уведомляем пригласившего на его языке.
    lang = "ru"
    referrer = await db_manage.get_user_by_id(referrer_id)
    if referrer is not None and str(referrer[6]) in ("ru", "en", "fa"):
        lang = str(referrer[6])

    try:
        await bot.send_message(
            chat_id=referrer_id,
            text=locale.get_text(
                "referral_bonus_notice",
                lang,
                amount=kopecks_to_rub(kopecks),
                bonus=kopecks_to_rub(bonus),
                percent=REFERRAL_PERCENT,
            ),
        )
    except Exception as e:
        logger.warning("Не удалось уведомить реферера %s: %s", referrer_id, e)
