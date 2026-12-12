# wildcard-cert — один сертификат на все ноды

Один сертификат `DOMAIN + *.DOMAIN` через acme.sh / Let's Encrypt (DNS-01 через API Timeweb Cloud),
раздача по нодам и автоматическое продление. Всё запускается одной командой.

Нужно: root на выдающем хосте, `curl`/`openssl`/`ssh`, токен Timeweb Cloud (`TW_Token`).
A-записи и NS не нужны — валидация по TXT в уже существующей зоне.

## Запуск

```bash
cd tools/wildcard-cert
cp .env.example .env    # .env локальный, уже в .gitignore
nano .env               # DOMAIN, ACME_EMAIL, TW_Token, NODES
./setup.sh
```

Правки в `.env` не мешают `git pull`: конфиг не в репозитории (в репо только `.env.example`).

Новая нода: вписать в `NODES` и снова `./setup.sh` — пароль (root ноды) спросит только для неё,
остальные не трогаются. Запускать можно сколько угодно раз.

Если скрипты после клонирования/переноса не запускаются (`Permission denied`) — один раз:

```bash
chmod +x tools/wildcard-cert/*.sh
```

`TW_Token` — JWT из панели Timeweb Cloud («Токены API»). acme.sh сам создаёт TXT в зоне; домен и NS
остаются как есть. Если API не видит домен — acme.sh пишет `invalid domain`.

## Что делает setup.sh

1. Генерирует SSH-ключ, если его нет (`SSH_KEY` в `.env`).
2. По каждой ноде проверяет вход по ключу; если не пускает — `ssh-copy-id` (пароль один раз) и проверяет снова. Без терминала (cron) на такой ноде — внятная ошибка.
3. `issue-cert.sh` — ставит acme.sh (если нет) → TXT через API Timeweb Cloud → Let's Encrypt → файлы серта в `LOCAL_CERT_DIR` → `deploy-cert.sh`.
4. `deploy-cert.sh` — раскладывает файлы по нодам (атомарно) → `docker restart node`. Ноды с тем же сертом пропускает; `FORCE=1 ./deploy-cert.sh` — разложить принудительно.
5. `verify.sh` — сверяет серийник на всех нодах.

Дальше cron acme.sh раз в день проверяет срок и за ~30 дней до конца продлевает и заново раздаёт сам.

## Два сертификата — не перепутать

| Что | Где | Кто создаёт |
|---|---|---|
| клиенты → Xray (VLESS/Trojan TLS) | `/var/lib/pg-node/certs/fullchain2.pem` + `privkey2.pem` | этот скрипт (wildcard LE) |
| панель ↔ нода (gRPC :62050) | `/var/lib/pg-node/certs/fullchain.pem` + `privkey.pem` | self-signed с IP SAN, вручную или `pg-node` |

Каталог `/var/lib/pg-node` примонтирован в контейнер node целиком, поэтому файлы видны внутри по тем
же путям — отдельных mount'ов не нужно. В панели у инбаунда: `certificateFile=/var/lib/pg-node/certs/fullchain2.pem`,
`keyFile=/var/lib/pg-node/certs/privkey2.pem`.

Серт ноды wildcard'ом не заменить: в LE-серте нет IP SAN, а панель сверяет SAN адреса из поля
Address. Вручную на ноде:

```bash
cd /var/lib/pg-node/certs
openssl req -x509 -newkey rsa:4096 -sha256 -days 3650 -nodes \
  -keyout privkey.pem -out fullchain.pem \
  -subj "/CN=pg-node" -addext "subjectAltName=IP:<IP-ноды>"
chmod 600 privkey.pem
openssl x509 -in fullchain.pem -noout -fingerprint -sha256
```

## Обслуживание

| Задача | Действие |
|---|---|
| добавил/заменил ноду | вписать в `NODES` → `./setup.sh` |
| новый SNI (поддомен) | ничего: wildcard уже валиден |
| нода лежала при продлении | `./deploy-cert.sh` |
| проверить серт снаружи | `echo \| openssl s_client -connect <IP>:443 -servername u.$DOMAIN 2>/dev/null \| openssl x509 -noout -serial -enddate` |

## Важно

- `.env` содержит `TW_Token` и не коммитится (уже в `.gitignore`).
- Токен Timeweb Cloud даёт доступ ко **всему** аккаунту, а не к одной зоне — хранить только на выдающем хосте и отзывать при утечке.
- Ключ серта ставится с правами 600 под root. Если Xray в контейнере работает не от root — понадобится 640/644 на `privkey2.pem`.
- Ключ общий: изъятая нода = ключ, валидный для любого поддомена. План смены домена — заранее.
- `acme.sh` в `~/.acme.sh`, токен хранит сам; `.env` не удалять — из него пути в деплое.
