from aiogram.fsm.state import State, StatesGroup


class State_Ban_Admin(StatesGroup):
    msg = State()


class State_Mailing(StatesGroup):
    msg = State()
    add_button = State()


class StateCreateDeepLink(StatesGroup):
    days = State()


class StateTopUp(StatesGroup):
    """Ввод своей суммы пополнения баланса."""

    custom_amount = State()


class StateSubscription(StatesGroup):
    """Ввод своего количества дней подписки."""

    custom_days = State()


class StateFreeVpn(StatesGroup):
    """Пользователь присылает скриншоты комментария для «Бесплатный VPN»."""

    screenshots = State()
