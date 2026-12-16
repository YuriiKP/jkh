import asyncio

from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web
from auto_renewal import auto_renewal_loop
from handlers import dp
from loader import (
    BASE_WEBHOOK_URL,
    PASARGUARD_NOTIFY_PATH,
    PASARGUARD_NOTIFY_SECRET,
    WEB_SERVER_HOST,
    WEB_SERVER_PORT,
    WEBHOOK_PATH,
    WEBHOOK_SECRET,
    YOO_KASSA_SECRET_KEY,
    YOO_KASSA_WEBHOOK_PATH,
    bot,
    db_manage,
    dp,
    load_menu_image,
    locale,
    subscription_service,
    user_template_service,
)
from notification_webhook import register_pasarguard_notification_route
from yookassa_webhook import register_yookassa_webhook_route


def _join_url(base: str | None, path: str) -> str:
    base = (base or "").rstrip("/")
    path = (path or "").strip()
    if not path.startswith("/"):
        path = f"/{path}" if path else ""
    return f"{base}{path}"


_auto_renewal_started = False


def _start_auto_renewal() -> asyncio.Task | None:
    """Запускает фоновый цикл автопродления подписок (только один раз)."""
    global _auto_renewal_started
    if _auto_renewal_started:
        return None
    _auto_renewal_started = True
    return asyncio.create_task(
        auto_renewal_loop(db_manage, subscription_service, bot, locale)
    )


def _build_webhook_app() -> web.Application:
    app = web.Application()

    webhook_url = _join_url(BASE_WEBHOOK_URL, WEBHOOK_PATH)

    async def on_startup(_: web.Application) -> None:
        await db_manage.create_tables()
        # Загружаем изображение меню при запуске
        try:
            await load_menu_image()
        except Exception as e:
            print(f"Ошибка загрузки изображения меню: {e}")

        _start_auto_renewal()

        if WEBHOOK_PATH:
            await bot.set_webhook(
                url=webhook_url,
                secret_token=WEBHOOK_SECRET,
                drop_pending_updates=True,
            )

    async def on_shutdown(_: web.Application) -> None:
        if WEBHOOK_PATH:
            await bot.delete_webhook(drop_pending_updates=False)
        await bot.session.close()

    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)

    # Ручка для уведомлений от панели (только если путь задан)
    if PASARGUARD_NOTIFY_PATH:
        register_pasarguard_notification_route(
            app,
            db_manage=db_manage,
            bot=bot,
            locale=locale,
            notify_path=PASARGUARD_NOTIFY_PATH,
            notify_secret=PASARGUARD_NOTIFY_SECRET,
            user_template_service=user_template_service,
        )

    # Ручка для уведомлений от ЮKassa
    if YOO_KASSA_WEBHOOK_PATH:
        register_yookassa_webhook_route(
            app,
            bot=bot,
            webhook_path=YOO_KASSA_WEBHOOK_PATH,
            secret_key=YOO_KASSA_SECRET_KEY,
        )

    # Telegram webhook — только если включен
    if WEBHOOK_PATH:
        SimpleRequestHandler(
            dispatcher=dp,
            bot=bot,
            secret_token=WEBHOOK_SECRET,
        ).register(app, path=WEBHOOK_PATH)
        setup_application(app, dp, bot=bot)
    return app


async def _run_polling():
    """
    Запуск бота в режиме лонг-поллинга.
    Выполняется внутри единственного события asyncio.run.
    """
    try:
        await bot.delete_webhook(drop_pending_updates=True)
    except Exception as e:
        print(f"Ошибка удаления вебхука: {e}")

    await db_manage.create_tables()
    # Загружаем изображение меню при запуске
    try:
        await load_menu_image()
    except Exception as e:
        print(f"Ошибка загрузки изображения меню: {e}")

    _start_auto_renewal()

    await dp.start_polling(bot)
    await bot.session.close()


def main():
    # Если WEBHOOK_PATH передан — запускаемся на вебхуке (aiohttp сам управляет циклом событий),
    # иначе — на лонг-поллинге через asyncio.run.
    if WEBHOOK_PATH:
        app = _build_webhook_app()
        web.run_app(app, host=WEB_SERVER_HOST, port=WEB_SERVER_PORT)
    else:
        # Если задан PASARGUARD_NOTIFY_PATH — поднимаем aiohttp для приема уведомлений,
        # иначе — обычный запуск (только long-polling).
        if PASARGUARD_NOTIFY_PATH:

            async def _run_polling_with_http():
                app = _build_webhook_app()
                runner = web.AppRunner(app)
                await runner.setup()
                site = web.TCPSite(runner, host=WEB_SERVER_HOST, port=WEB_SERVER_PORT)
                await site.start()
                try:
                    await _run_polling()
                finally:
                    await runner.cleanup()

            asyncio.run(_run_polling_with_http())
        else:
            asyncio.run(_run_polling())


if __name__ == "__main__":
    main()
