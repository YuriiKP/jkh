#!/usr/bin/env bash
# Выпуск одного wildcard-сертификата (DOMAIN + *.DOMAIN) и первичная раздача на ноды.
# Запускать на выдающем хосте (там же, где останется cron acme.sh).
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -f ./.env ]; then
  echo "нет ./.env — скопируйте шаблон: cp .env.example .env" >&2
  exit 1
fi
set -a
. ./.env
set +a

if [ -z "${DOMAIN:-}" ] || [ "$DOMAIN" = "example.com" ]; then
  echo "заполните DOMAIN в .env" >&2
  exit 1
fi

if [ -z "${TW_Token:-}" ]; then
  echo "заполните TW_Token в .env (Timeweb Cloud → Токены API)" >&2
  exit 1
fi

ACME="$HOME/.acme.sh/acme.sh"
if [ ! -x "$ACME" ]; then
  echo "→ устанавливаю acme.sh"
  curl -fsSL https://get.acme.sh | sh -s email="$ACME_EMAIL"
fi

mkdir -p "$HOME/.acme.sh/dnsapi"
install -m 644 "$PWD/dns_timeweb_wait.sh" "$HOME/.acme.sh/dnsapi/dns_timeweb_wait.sh"

"$ACME" --set-default-ca --server letsencrypt >/dev/null

echo "→ выпуск: $DOMAIN и *.$DOMAIN (DNS-01: timeweb)"
rc=0
"$ACME" --issue --dns dns_timeweb_wait --keylength ec-384 --accountemail "$ACME_EMAIL" \
  -d "$DOMAIN" -d "*.$DOMAIN" || rc=$?
# acme.sh возвращает 2, если серт уже есть и продление ещё не пора — это не ошибка.
if [ "$rc" -ne 0 ] && [ "$rc" -ne 2 ]; then
  echo "ошибка выпуска (код $rc)" >&2
  exit "$rc"
fi

mkdir -p "$LOCAL_CERT_DIR"
echo "→ установка в $LOCAL_CERT_DIR и раздача на ноды"
"$ACME" --install-cert -d "$DOMAIN" --ecc \
  --fullchain-file "$LOCAL_CERT_DIR/$REMOTE_CERT_FILE" \
  --key-file       "$LOCAL_CERT_DIR/$REMOTE_KEY_FILE" \
  --reloadcmd      "bash '$PWD/deploy-cert.sh'"

echo "✅ готово"
