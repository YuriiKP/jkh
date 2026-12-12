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

"$ACME" --set-default-ca --server letsencrypt >/dev/null

# У Timeweb записи расходятся по NS с задержкой: первая валидация может не пройти.
# Тогда повторяем выпуск, но с паузой ПОСЛЕ добавления записей (--dnssleep), чтобы они
# успели разойтись. Обычный случай идёт без паузы.
log="$HOME/.acme.sh/issue-$DOMAIN.log"
attempt=1
rc=1
while [ "$attempt" -le 3 ]; do
  case "$attempt" in
    1) dnsleep="" ;;
    2) dnsleep="--dnssleep 240" ;;
    3) dnsleep="--dnssleep 300" ;;
  esac
  echo "→ выпуск: $DOMAIN и *.$DOMAIN (попытка $attempt/3)"
  rc=0
  # shellcheck disable=SC2086
  if "$ACME" --issue --dns dns_timeweb $dnsleep --keylength ec-384 \
      --accountemail "$ACME_EMAIL" -d "$DOMAIN" -d "*.$DOMAIN" 2>&1 | tee "$log"; then
    rc=0
  else
    rc=${PIPESTATUS[0]}
  fi
  # 0 — выпущено, 2 — серт уже есть и продление не пора
  if [ "$rc" -eq 0 ] || [ "$rc" -eq 2 ]; then
    break
  fi
  if grep -qiE 'DNS problem|NXDOMAIN|secondary validation|Invalid status|Error adding TXT record' "$log"; then
    echo "→ похоже на задержку DNS у Timeweb — повторю с паузой"
  else
    echo "→ ошибка не про DNS, повтор не поможет" >&2
    break
  fi
  attempt=$((attempt + 1))
done

if [ "$rc" -ne 0 ] && [ "$rc" -ne 2 ]; then
  echo "ошибка выпуска (код $rc), смотри $log" >&2
  exit "$rc"
fi
if [ "$rc" -eq 2 ]; then
  echo "→ acme.sh: серт ещё свежий, продление не требуется — раскладываю текущий"
fi

mkdir -p "$LOCAL_CERT_DIR"
echo "→ установка в $LOCAL_CERT_DIR и раздача на ноды"
if ! "$ACME" --install-cert -d "$DOMAIN" --ecc \
  --fullchain-file "$LOCAL_CERT_DIR/$REMOTE_CERT_FILE" \
  --key-file       "$LOCAL_CERT_DIR/$REMOTE_KEY_FILE" \
  --reloadcmd      "bash '$PWD/deploy-cert.sh'"; then
  echo "✗ acme.sh --install-cert не прошёл — чаще всего это упавший deploy-cert.sh (его вывод выше)" >&2
  exit 1
fi

echo "✅ готово"
