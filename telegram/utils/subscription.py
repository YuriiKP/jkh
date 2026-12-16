"""
Модуль выдачи и продления подписок.

Единая точка входа для всех сценариев предоставления доступа
(оплата через ЮKassa, активация диплинка, пробный период).

Зачем нужен отдельный модуль:
- после оплаты/продления пользователь обязан оказаться в группе Pasarguard,
  иначе у него нет доступа к сервису, хотя он заплатил;
- логика выдачи/продления одна и та же — не должна дублироваться в хендлерах.

Как добавить новую группу:
- группа создаётся в панели Pasarguard (или через MarzbanAPIClient.create_group);
- имя группы задаётся через DEFAULT_GROUP_NAME в telegram/tariffs.py.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from models.group import GroupResponse
from models.proxy import ProxyTable, VlessSettings, XTLSFlows
from models.user import (
    UserCreate,
    UserModify,
    UserResponse,
    UserStatusCreate,
    UserStatusModify,
)
from tariffs import DEFAULT_GROUP_NAME

from utils.marzban_api import MarzbanAPIClient, MarzbanAPIError

logger = logging.getLogger(__name__)


class SubscriptionError(Exception):
    """Ошибка при выдаче или продлении подписки."""


def _to_naive_datetime(value: datetime | int | None) -> datetime:
    """Приводит expire из панели (unix-время или datetime) к naive datetime."""
    if not value:
        return datetime.now()

    result = datetime.fromtimestamp(value) if isinstance(value, int) else value
    if result.tzinfo is not None:
        result = result.replace(tzinfo=None)
    return result


class SubscriptionService:
    """
    Выдаёт и продлевает доступ пользователя в панели Pasarguard.

    Гарантирует, что после вызова `grant` пользователь:
    - существует в панели и активен;
    - находится ровно в одной группе — целевой (а значит, имеет доступ к сервису),
      и ни в каких других группах;
    - имеет безлимитный трафик;
    - имеет срок подписки, продлённый на запрошенное число дней.
    """

    def __init__(
        self,
        client: MarzbanAPIClient,
        *,
        default_group_name: str = DEFAULT_GROUP_NAME,
    ) -> None:
        self._client: MarzbanAPIClient = client
        self._default_group_name: str = default_group_name
        # Кэш «имя группы -> id», чтобы не дёргать API на каждую оплату.
        self._group_id_cache: dict[str, int] = {}

    # ------------------------------------------------------------------
    # Группы
    # ------------------------------------------------------------------

    async def resolve_group_id(self, group_name: str | None = None) -> int:
        """
        Возвращает id группы по имени.

        Если группы нет — выбрасывает SubscriptionError, чтобы ошибка
        в конфигурации не осталась незамеченной.
        """
        name = group_name or self._default_group_name
        cached = self._group_id_cache.get(name)
        if cached is not None:
            return cached

        group = await self._find_group_by_name(name)
        if group is None:
            raise SubscriptionError(
                f"Группа '{name}' не найдена в Pasarguard. Создайте её в панели или проверьте значение DEFAULT_GROUP_NAME."
            )

        self._group_id_cache[name] = group.id
        return group.id

    async def _find_group_by_name(self, name: str) -> GroupResponse | None:
        """Ищет группу по имени, перебирая страницы списка групп."""
        offset = 0
        limit = 100
        while True:
            page = await self._client.list_groups(offset=offset, limit=limit)
            for group in page.groups:
                if group.name == name:
                    return group

            offset += limit
            if not page.groups or offset >= page.total:
                return None

    # ------------------------------------------------------------------
    # Подписка
    # ------------------------------------------------------------------

    async def user_exists(self, user_id: int) -> bool:
        """
        Проверяет, есть ли у пользователя аккаунт в панели (то есть подписка).

        Возвращает False, если пользователя нет (404) или панель недоступна —
        тогда автопродлению нечего продлевать, проверку можно повторить позже.
        """
        try:
            await self._client.get_user(str(user_id))
            return True
        except MarzbanAPIError as e:
            if e.status == 404:
                return False
            logger.warning(
                "Не удалось проверить пользователя %s в панели: %s", user_id, e
            )
            return False
        except Exception as e:
            logger.warning(
                "Не удалось проверить пользователя %s в панели: %s", user_id, e
            )
            return False

    async def grant(
        self,
        user_id: int,
        *,
        days: int,
        group_name: str | None = None,
        note: str | None = None,
    ) -> UserResponse:
        """
        Выдаёт или продлевает подписку пользователя на `days` дней.

        :param days: сколько дней добавить (для нового пользователя — срок подписки).
        :param group_name: явное имя группы (по умолчанию DEFAULT_GROUP_NAME).
        :param note: заметка для нового пользователя.
        """
        if days <= 0:
            raise SubscriptionError("Количество дней подписки должно быть больше нуля")

        target_group_name = group_name or self._default_group_name
        group_id = await self.resolve_group_id(target_group_name)

        try:
            user = await self._client.get_user(str(user_id))
        except MarzbanAPIError as e:
            if e.status != 404:
                raise
            user = None

        if user is None:
            return await self._create_user(user_id, days, group_id, note)

        return await self._extend_user(user, days, group_id)

    async def _create_user(
        self,
        user_id: int,
        days: int,
        group_id: int,
        note: str | None,
    ) -> UserResponse:
        new_user = UserCreate(
            username=str(user_id),
            note=note or f"User {user_id}",
            status=UserStatusCreate.active,
            expire=datetime.now() + timedelta(days=days),
            # data_limit=0 — безлимитный трафик
            data_limit=0,
            group_ids=[group_id],
            proxy_settings=ProxyTable(vless=VlessSettings(flow=XTLSFlows.VISION)),
        )
        user = await self._client.create_user(new_user)
        self._verify_single_group(user, group_id)
        return user

    async def _extend_user(
        self,
        user: UserResponse,
        days: int,
        group_id: int,
    ) -> UserResponse:
        # Продлеваем от текущего срока, но если подписка уже истекла —
        # от текущего момента, чтобы пользователь снова получил доступ.
        base = _to_naive_datetime(user.expire)
        now = datetime.now()
        if base < now:
            base = now
        new_expire = base + timedelta(days=days)

        # Пользователь должен остаться ровно в одной группе — целевой:
        # перезаписываем список групп, а не дополняем его, чтобы исключить
        # доступ через посторонние группы.
        # data_limit=0 — безлимитный трафик (в т.ч. сбрасывает прежний лимит).
        update = UserModify(
            expire=new_expire,
            data_limit=0,
            group_ids=[group_id],
            proxy_settings=ProxyTable(vless=VlessSettings(flow=XTLSFlows.VISION)),
            status=UserStatusModify.active,
        )
        modified = await self._client.modify_user(user.username, update)
        self._verify_single_group(modified, group_id)
        return modified

    # ------------------------------------------------------------------
    # Вспомогательное
    # ------------------------------------------------------------------

    @staticmethod
    def _verify_single_group(user: UserResponse, group_id: int) -> None:
        """
        Проверяет, что пользователь состоит ровно в одной группе — целевой.

        Логирует предупреждение, если состав групп отличается: это означает,
        что либо у пользователя нет доступа (пустой список), либо он остался
        в посторонних группах. Такое несоответствие не должно остаться незамеченным.
        """
        group_ids = set(user.group_ids or [])
        if group_ids != {group_id}:
            logger.warning(
                "Пользователь %s должен быть только в группе %s, но состоит в %s",
                user.username,
                group_id,
                sorted(group_ids),
            )
