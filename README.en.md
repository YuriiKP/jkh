# JKH — self-hosted VPN subscription stack

Telegram bot plus Pasarguard panel and Xray node: a complete, Docker-based
infrastructure for selling and serving VPN subscriptions.

[Русская версия](README.md)

## What it is

JKH (Жилищный канал хостинга) turns a Telegram bot into a VPN storefront. The bot
talks to the Pasarguard panel, which owns users and servers; Xray nodes terminate
the traffic; Caddy publishes subscription pages with automatic TLS.

## Components

| Part | Role |
| --- | --- |
| `telegram/` | aiogram bot: plans, trial days, payments, profile, admin panel |
| Pasarguard | panel that manages VPN users and servers |
| `node/` | Xray node that carries the traffic |
| `app/subscription/` | subscription endpoints (`share.py`, least-ping share) |
| `templates/` | Xray and Sing-box subscription templates, HTML subscription page |
| MySQL | users, subscriptions, plans |
| Caddy | web server with automatic SSL, proxies the panels |

## Features

- Selling VPN subscriptions through a Telegram bot.
- Automatic configuration generation for Xray and Sing-box clients.
- Trial periods per user.
- Admin panel: users, roles, notifications, deep links.
- Webhook and long-polling modes for the bot.
- Russian, English, and Persian bot interface.
- Automatic certificate renewal (Caddy / Certbot).
- One `docker compose up` for the whole stack; Dokploy is supported as a convenience.

## Quick start

1. A server with Docker and Docker Compose, and a domain for certificates.
2. A bot token from [@BotFather](https://t.me/botfather).
3. Copy `.env.example` to `.env` and fill in the values.
4. Start the stack and watch the bot logs:

   ```bash
   docker compose up -d
   docker compose ps
   docker compose logs -f telegram
   ```

Keys for the node (`xray x25519`, `openssl rand -hex`) and the full setup
walkthrough are in [README.md](README.md) (Russian).

## Disclaimer

This repository is a demonstration and an overview of the technology. Running a VPN
service must comply with the law of your country; the person deploying and
operating it is responsible for licensing, taxes, and personal-data protection.

## License

MIT — see [LICENSE](LICENSE).
