import logging
import random
import string
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
    func,
    inspect,
    select,
    text,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base

logger = logging.getLogger(__name__)

Base = declarative_base()


class User(Base):
    __tablename__ = "users"

    user_id = Column(BigInteger, primary_key=True)
    username = Column(String(64), nullable=True)
    first_name = Column(String(64), nullable=False)
    last_name = Column(String(64), nullable=True)
    reg_time = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
    status_user = Column(String(64), default="user")
    language = Column(String(2), default="ru")
    trial = Column(String(5), default="true")
    rules_accepted = Column(Boolean, default=False)
    balance = Column(Integer, default=0)  # баланс в копейках
    auto_renew = Column(Boolean, default=True)  # автопродление (включено по умолчанию)
    last_auto_renew = Column(DateTime, nullable=True)  # время последнего автопродления
    referrer_id = Column(BigInteger, nullable=True)  # кто пригласил (реферал)
    referral_earnings = Column(Integer, default=0)  # заработок с рефералов (копейки)


class Payment(Base):
    __tablename__ = "payments"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, nullable=False)
    amount = Column(Integer, nullable=False)
    currency = Column(String(3), nullable=False)
    payload = Column(String(255), nullable=False)
    telegram_payment_charge_id = Column(String(255), nullable=False)
    provider_payment_charge_id = Column(String(255), nullable=True)
    payment_date = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
    status = Column(String(20), default="completed")


class DeepLink(Base):
    __tablename__ = "deep_links"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    deep_link = Column(String(32), unique=True, nullable=False)
    duration_days = Column(Integer, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
    activated_at = Column(DateTime, nullable=True)
    activated_by_user_id = Column(BigInteger, nullable=True)


class PasarguardNotificationEvent(Base):
    """
    События, полученные по webhook'у от панели (для дедупликации).
    """

    __tablename__ = "pasarguard_notification_events"
    __table_args__ = (
        UniqueConstraint(
            "source", "event_id", name="uq_pasarguard_event_source_event_id"
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    source = Column(String(64), nullable=False, default="pasarguard")
    event_id = Column(String(128), nullable=False)
    user_id = Column(BigInteger, nullable=False)
    days_left = Column(Integer, nullable=False)
    received_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))


class FreeVpnScreenshot(Base):
    """Скриншоты комментариев для «Бесплатный VPN» (на модерации)."""

    __tablename__ = "free_vpn_screenshots"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, nullable=False, index=True)
    file_id = Column(String(255), nullable=False)
    status = Column(String(16), default="pending", index=True)
    created_at = Column(DateTime, server_default=text("CURRENT_TIMESTAMP"))
    reviewed_by = Column(BigInteger, nullable=True)
    reviewed_at = Column(DateTime, nullable=True)


class DB_M:
    # Колонки, которые добавляются к уже существующей таблице `users`
    # при старте бота (MySQL create_all не меняет существующие таблицы).
    _NEW_USER_COLUMNS: dict[str, str] = {
        "balance": "INTEGER NOT NULL DEFAULT 0",
        "auto_renew": "BOOLEAN NOT NULL DEFAULT TRUE",
        "last_auto_renew": "DATETIME NULL",
        "referrer_id": "BIGINT NULL",
        "referral_earnings": "INTEGER NOT NULL DEFAULT 0",
    }

    def __init__(self, db_uri):
        if not db_uri:
            raise ValueError(
                "SQLALCHEMY_DATABASE_URL_TG не установлен в переменных окружения"
            )

        self.engine = create_async_engine(
            db_uri, echo=False, pool_pre_ping=True, pool_size=10, max_overflow=20
        )
        self.async_session = async_sessionmaker(
            self.engine, class_=AsyncSession, expire_on_commit=False
        )

    async def create_tables(self):
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await self._add_missing_columns()
        await self._backfill_auto_renew_default()

    async def _add_missing_columns(self) -> None:
        """Добавляет недостающие колонки к существующей таблице users (миграция)."""
        try:
            async with self.engine.connect() as conn:
                existing = await conn.run_sync(
                    lambda sync_conn: {
                        c["name"] for c in inspect(sync_conn).get_columns("users")
                    }
                )
        except Exception as e:
            logger.warning("Не удалось проверить колонки таблицы users: %s", e)
            return

        for name, ddl in self._NEW_USER_COLUMNS.items():
            if name in existing:
                continue
            try:
                async with self.engine.begin() as conn:
                    await conn.execute(
                        text(f"ALTER TABLE users ADD COLUMN {name} {ddl}")
                    )
                logger.info("Добавлена колонка users.%s", name)
            except Exception as e:
                logger.warning("Не удалось добавить колонку users.%s: %s", name, e)

    async def _backfill_auto_renew_default(self) -> None:
        """
        Включает автопродление существующим пользователям, у которых оно ещё
        не было тронуто (колонка появилась со значением по умолчанию False).

        Идемпотентно: пользователь, который осознанно выключил автопродление,
        имеет last_auto_renew != NULL и под условие не попадает.
        """
        async with self.async_session() as session:
            stmt = (
                update(User)
                .where(User.auto_renew.is_(False), User.last_auto_renew.is_(None))
                .values(auto_renew=True, last_auto_renew=datetime.now())
            )
            await session.execute(stmt)
            await session.commit()

    async def add_new_user(
        self,
        user_id,
        username,
        first_name,
        last_name,
        language="ru",
        trial="true",
        rules_accepted=False,
        referrer_id=None,
    ):
        async with self.async_session() as session:
            # Проверяем, существует ли пользователь
            result = await session.execute(select(User).where(User.user_id == user_id))
            existing_user = result.scalar_one_or_none()

            if existing_user is None:
                # Пользователь не существует, создаем нового
                new_user = User(
                    user_id=user_id,
                    username=username,
                    first_name=first_name,
                    last_name=last_name,
                    language=language,
                    trial="true",
                    rules_accepted=rules_accepted,
                    auto_renew=True,
                    last_auto_renew=datetime.now(),
                    referrer_id=referrer_id,
                )
                session.add(new_user)
                await session.commit()

    async def get_user_by_id(self, user_id):
        async with self.async_session() as session:
            result = await session.execute(select(User).where(User.user_id == user_id))
            user = result.scalar_one_or_none()

            if user is None:
                return None

            # Возвращаем в формате кортежа для совместимости:
            # (user_id, username, first_name, last_name, reg_time, status_user,
            #  language, trial, rules_accepted, balance, auto_renew, last_auto_renew)
            return (
                user.user_id,
                user.username,
                user.first_name,
                user.last_name,
                user.reg_time,
                user.status_user,
                user.language,
                user.trial,
                user.rules_accepted,
                user.balance,
                user.auto_renew,
                user.last_auto_renew,
            )

    async def get_status_user(self, user_id):
        async with self.async_session() as session:
            result = await session.execute(
                select(User.status_user).where(User.user_id == user_id)
            )
            status_user = result.scalar_one_or_none()

            # Если пользователь не найден, возвращаем дефолтный статус 'user'
            if status_user is None:
                status_user = "user"

            # Возвращаем в формате кортежа для совместимости: (status_user,)
            return (status_user,)

    async def get_admins(self):
        async with self.async_session() as session:
            result = await session.execute(
                select(User).where(
                    (User.status_user == "main_admin") | (User.status_user == "admin")
                )
            )
            admins = result.scalars().all()

            # Возвращаем список кортежей для совместимости
            return [
                (
                    admin.user_id,
                    admin.username,
                    admin.first_name,
                    admin.last_name,
                    admin.reg_time,
                    admin.status_user,
                    admin.language,
                    admin.trial,
                )
                for admin in admins
            ]

    async def create_deep_link(self, duration_days: int) -> str:
        """
        Генерирует уникальный deep_link и сохраняет запись в БД.
        Возвращает строку deep_link (payload).
        """
        while True:
            # Генерируем случайную строку длиной 8 символов
            deep_link = "".join(
                random.choices(string.ascii_lowercase + string.digits, k=8)
            )
            # Проверяем уникальность
            async with self.async_session() as session:
                result = await session.execute(
                    select(DeepLink).where(DeepLink.deep_link == deep_link)
                )
                existing = result.scalar_one_or_none()
                if existing is None:
                    break

        async with self.async_session() as session:
            new_deep_link = DeepLink(
                deep_link=deep_link, duration_days=duration_days, is_active=True
            )
            session.add(new_deep_link)
            await session.commit()

        return deep_link

    async def get_deep_link(self, deep_link: str):
        """
        Возвращает диплинк подписки.
        Если диплинк не найден или не активен, возвращает None.
        """
        async with self.async_session() as session:
            result = await session.execute(
                select(DeepLink).where(DeepLink.deep_link == deep_link)
            )
            record = result.scalar_one_or_none()
            if record is None or not record.is_active:
                return None
            return record

    async def activate_deep_link(self, deep_link: str, user_id: int) -> bool:
        """
        Активирует диплинк, помечая его использованным и записывая user_id.
        Возвращает True в случае успеха, False если диплинк не найден или уже использован.
        """
        async with self.async_session() as session:
            result = await session.execute(
                select(DeepLink).where(DeepLink.deep_link == deep_link)
            )
            record = result.scalar_one_or_none()
            if record is None or not record.is_active:
                return False

            # Обновляем запись
            stmt = (
                update(DeepLink)
                .where(DeepLink.id == record.id)
                .values(
                    is_active=False,
                    activated_at=func.now(),
                    activated_by_user_id=user_id,
                )
            )
            await session.execute(stmt)
            await session.commit()
            return True

    async def list_deep_links(self):
        """
        Возвращает список всех диплинков.
        """
        async with self.async_session() as session:
            result = await session.execute(
                select(DeepLink).order_by(DeepLink.created_at.desc())
            )
            records = result.scalars().all()
            return records

    async def update_user(self, user_id, **kwargs) -> None:
        """
        Обновляет данные пользователя.
        """
        if not kwargs:
            return

        async with self.async_session() as session:
            stmt = update(User).where(User.user_id == user_id).values(**kwargs)
            await session.execute(stmt)
            await session.commit()

    async def get_balance(self, user_id) -> int:
        """Возвращает баланс пользователя в копейках."""
        async with self.async_session() as session:
            result = await session.execute(
                select(User.balance).where(User.user_id == user_id)
            )
            value = result.scalar_one_or_none()
            return int(value or 0)

    async def add_balance(self, user_id, kopecks: int) -> int:
        """Пополняет баланс на `kopecks` копеек и возвращает новый баланс."""
        async with self.async_session() as session:
            stmt = (
                update(User)
                .where(User.user_id == user_id)
                .values(balance=User.balance + kopecks)
            )
            await session.execute(stmt)
            await session.commit()
        return await self.get_balance(user_id)

    async def get_referrer_id(self, user_id) -> int | None:
        """Возвращает id пригласившего пользователя (или None)."""
        async with self.async_session() as session:
            result = await session.execute(
                select(User.referrer_id).where(User.user_id == user_id)
            )
            return result.scalar_one_or_none()

    async def count_referrals(self, user_id) -> int:
        """Возвращает количество приглашённых пользователей."""
        async with self.async_session() as session:
            result = await session.execute(
                select(func.count(User.user_id)).where(User.referrer_id == user_id)
            )
            return int(result.scalar() or 0)

    async def get_referral_earnings(self, user_id) -> int:
        """Возвращает общий заработок с рефералов (копейки)."""
        async with self.async_session() as session:
            result = await session.execute(
                select(User.referral_earnings).where(User.user_id == user_id)
            )
            value = result.scalar_one_or_none()
            return int(value or 0)

    async def register_referral(self, user_id, referrer_id) -> bool:
        """
        Привязывает пользователя к пригласившему (идемпотентно, один раз).

        Возвращает True, если привязка выполнена. Отклоняет самоприглашение,
        повторную привязку и ссылку на несуществующего пригласившего.
        """
        if int(user_id) == int(referrer_id):
            return False

        async with self.async_session() as session:
            referrer = await session.execute(
                select(User.user_id).where(User.user_id == referrer_id)
            )
            if referrer.scalar_one_or_none() is None:
                return False

            stmt = (
                update(User)
                .where(User.user_id == user_id, User.referrer_id.is_(None))
                .values(referrer_id=referrer_id)
            )
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0

    async def credit_referral(self, user_id, kopecks: int) -> None:
        """Начисляет реферальное вознаграждение (на баланс и в статистику)."""
        async with self.async_session() as session:
            stmt = (
                update(User)
                .where(User.user_id == user_id)
                .values(
                    balance=User.balance + kopecks,
                    referral_earnings=User.referral_earnings + kopecks,
                )
            )
            await session.execute(stmt)
            await session.commit()

    async def add_free_vpn_screenshot(self, user_id, file_id: str) -> int:
        """Сохраняет скриншот «Бесплатный VPN» со статусом pending."""
        async with self.async_session() as session:
            shot = FreeVpnScreenshot(user_id=user_id, file_id=file_id)
            session.add(shot)
            await session.commit()
            return shot.id

    async def get_next_pending_free_vpn_screenshot(self, user_id):
        """Возвращает самый ранний непроверенный скриншот пользователя."""
        async with self.async_session() as session:
            result = await session.execute(
                select(FreeVpnScreenshot)
                .where(
                    FreeVpnScreenshot.user_id == user_id,
                    FreeVpnScreenshot.status == "pending",
                )
                .order_by(FreeVpnScreenshot.created_at.asc(), FreeVpnScreenshot.id.asc())
                .limit(1)
            )
            return result.scalar_one_or_none()

    async def get_free_vpn_screenshot(self, screenshot_id):
        """Возвращает скриншот по id."""
        async with self.async_session() as session:
            result = await session.execute(
                select(FreeVpnScreenshot).where(FreeVpnScreenshot.id == screenshot_id)
            )
            return result.scalar_one_or_none()

    async def set_free_vpn_screenshot_status(
        self, screenshot_id, status: str, reviewed_by: int
    ) -> bool:
        """
        Атомарно меняет статус скриншота, только если он ещё pending.
        Возвращает True, если статус изменён.
        """
        async with self.async_session() as session:
            stmt = (
                update(FreeVpnScreenshot)
                .where(
                    FreeVpnScreenshot.id == screenshot_id,
                    FreeVpnScreenshot.status == "pending",
                )
                .values(
                    status=status,
                    reviewed_by=reviewed_by,
                    reviewed_at=datetime.now(),
                )
            )
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0

    async def count_pending_free_vpn_screenshots(self, user_id) -> int:
        """Количество непроверенных скриншотов пользователя."""
        async with self.async_session() as session:
            result = await session.execute(
                select(func.count(FreeVpnScreenshot.id)).where(
                    FreeVpnScreenshot.user_id == user_id,
                    FreeVpnScreenshot.status == "pending",
                )
            )
            return int(result.scalar() or 0)

    async def get_pending_free_vpn_users(self, offset: int = 0, limit: int = 10):
        """Пользователи с непроверенными скриншотами: [(user_id, count), ...]."""
        async with self.async_session() as session:
            result = await session.execute(
                select(
                    FreeVpnScreenshot.user_id,
                    func.count(FreeVpnScreenshot.id),
                )
                .where(FreeVpnScreenshot.status == "pending")
                .group_by(FreeVpnScreenshot.user_id)
                .order_by(func.min(FreeVpnScreenshot.created_at).asc())
                .offset(offset)
                .limit(limit)
            )
            return result.all()

    async def count_pending_free_vpn_users(self) -> int:
        """Количество пользователей с непроверенными скриншотами."""
        async with self.async_session() as session:
            result = await session.execute(
                select(func.count(func.distinct(FreeVpnScreenshot.user_id))).where(
                    FreeVpnScreenshot.status == "pending"
                )
            )
            return int(result.scalar() or 0)

    async def try_spend_balance(self, user_id, kopecks: int) -> bool:
        """
        Атомарно списывает `kopecks` копеек, если средств достаточно.
        Возвращает True, если списание прошло.
        """
        async with self.async_session() as session:
            stmt = (
                update(User)
                .where(User.user_id == user_id, User.balance >= kopecks)
                .values(balance=User.balance - kopecks)
            )
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0

    async def get_auto_renew(self, user_id) -> bool:
        """Возвращает, включено ли автопродление."""
        async with self.async_session() as session:
            result = await session.execute(
                select(User.auto_renew).where(User.user_id == user_id)
            )
            value = result.scalar_one_or_none()
            return bool(value)

    async def set_auto_renew(self, user_id, enabled: bool) -> None:
        """
        Включает/выключает автопродление.
        При включении суточный интервал начинается заново (первое списание через сутки).
        """
        async with self.async_session() as session:
            values: dict = {"auto_renew": enabled}
            if enabled:
                values["last_auto_renew"] = datetime.now()
            stmt = update(User).where(User.user_id == user_id).values(**values)
            await session.execute(stmt)
            await session.commit()

    async def try_spend_and_mark(self, user_id, kopecks: int) -> bool:
        """
        Атомарно списывает `kopecks` (если средств хватает) и фиксирует время
        автопродления. Возвращает True, если списание выполнено.

        Списание и отметка времени выполняются одним UPDATE, поэтому даже при
        повторном запуске цикла списание за сутки не произойдёт дважды.
        """
        async with self.async_session() as session:
            stmt = (
                update(User)
                .where(User.user_id == user_id, User.balance >= kopecks)
                .values(
                    balance=User.balance - kopecks,
                    last_auto_renew=datetime.now(),
                )
            )
            result = await session.execute(stmt)
            await session.commit()
            return result.rowcount > 0

    async def get_auto_renew_users(self):
        """Пользователи с включённым автопродлением: (user_id, balance, last_auto_renew)."""
        async with self.async_session() as session:
            result = await session.execute(
                select(User.user_id, User.balance, User.last_auto_renew).where(
                    User.auto_renew.is_(True)
                )
            )
            return result.all()

    async def count_users(self) -> int:
        async with self.async_session() as session:
            result = await session.execute(select(func.count(User.user_id)))
            count = result.scalar()

            return count

    async def get_users_id(self) -> list:
        async with self.async_session() as session:
            result = await session.execute(select(User.user_id))
            users_id = result.scalars().all()

            # Возвращаем список кортежей для совместимости: [(user_id,), ...]
            return [(user_id,) for user_id in users_id]

    async def add_payment(
        self,
        user_id,
        amount,
        currency,
        payload,
        telegram_payment_charge_id,
        provider_payment_charge_id=None,
        status="completed",
    ):
        async with self.async_session() as session:
            new_payment = Payment(
                user_id=user_id,
                amount=amount,
                currency=currency,
                payload=payload,
                telegram_payment_charge_id=telegram_payment_charge_id,
                provider_payment_charge_id=provider_payment_charge_id,
                status=status,
            )
            session.add(new_payment)
            await session.commit()

    async def get_payments_by_user(self, user_id):
        async with self.async_session() as session:
            result = await session.execute(
                select(Payment)
                .where(Payment.user_id == user_id)
                .order_by(Payment.payment_date.desc())
            )
            payments = result.scalars().all()

            # Возвращаем список словарей
            return [
                {
                    "id": p.id,
                    "user_id": p.user_id,
                    "amount": p.amount,
                    "currency": p.currency,
                    "payload": p.payload,
                    "telegram_payment_charge_id": p.telegram_payment_charge_id,
                    "provider_payment_charge_id": p.provider_payment_charge_id,
                    "payment_date": p.payment_date,
                    "status": p.status,
                }
                for p in payments
            ]

    async def register_pasarguard_notification_event(
        self,
        *,
        event_id: str,
        user_id: int,
        days_left: int,
        source: str = "pasarguard",
    ) -> bool:
        """
        Регистрирует событие уведомления.
        Возвращает True если событие новое (будем слать сообщение),
        False если уже было (дубль — игнорируем).
        """
        async with self.async_session() as session:
            exists = await session.execute(
                select(PasarguardNotificationEvent.id).where(
                    (PasarguardNotificationEvent.source == source)
                    & (PasarguardNotificationEvent.event_id == event_id)
                )
            )
            if exists.scalar_one_or_none() is not None:
                return False

            session.add(
                PasarguardNotificationEvent(
                    source=source,
                    event_id=event_id,
                    user_id=user_id,
                    days_left=int(days_left),
                )
            )
            await session.commit()
            return True
