#!/usr/bin/env bash
# Один вход: SSH-доступ ко всем нодам + выпуск и раздача сертификата.
# Идемпотентен: ноды с ключом и с актуальным сертом не трогаются.
# Новым нодам askpass-пароль спрашивается только при интерактивном запуске.
set -euo pipefail
cd "$(dirname "$0")"

die() { echo "❌ $*" >&2; exit 1; }

if [ ! -f ./.env ]; then
  die "нет ./.env — скопируйте шаблон: cp .env.example .env"
fi
. ./.env

[ -n "${NODES:-}" ] || die "заполните NODES в .env"
[ -n "${DOMAIN:-}" ] && [ "$DOMAIN" != "example.com" ] || die "заполните DOMAIN в .env"
[ -n "${TW_Token:-}" ] || die "заполните TW_Token в .env (Timeweb Cloud → Токены API)"

SSH_KEY="${SSH_KEY:-/root/.ssh/id_ed25519}"
ssh_opts=(-o BatchMode=yes -o ConnectTimeout=8 -p "$SSH_PORT" -i "$SSH_KEY")

# 1. SSH-ключ (приватный — только здесь, на выдающем хосте)
if [ ! -f "$SSH_KEY" ]; then
  echo "→ генерирую SSH-ключ $SSH_KEY"
  mkdir -p "$(dirname "$SSH_KEY")"
  ssh-keygen -t ed25519 -N '' -f "$SSH_KEY" -C "wildcard-cert deploy" >/dev/null
fi

# 2. Доступ на каждую ноду: есть ключ — идём дальше, нет — ssh-copy-id (пароль ноды)
# CRLF и перевод строки внутри NODES не должны «съедать» ноды — нормализуем в пробелы.
NODES_CLEAN=${NODES//$'\r'/}
read -r -a nodes <<< "${NODES_CLEAN//$'\n'/ }"
echo "→ нод в NODES: ${#nodes[@]} (${nodes[*]})"
n=0
for host in "${nodes[@]}"; do
  n=$((n + 1))
  echo "[$n/${#nodes[@]}] $host"
  # CR, кавычка или хвост комментария в .env делают из IP нерезолвимый «хост», и ssh падает молча.
  case "$host" in
    *[!A-Za-z0-9.:_-]*) die "странный host '$host' — проверьте .env (кавычки, CRLF, перевод строки)" ;;
  esac
  if [ "$SSH_PORT" = "22" ]; then known="$host"; else known="[$host]:$SSH_PORT"; fi
  ssh-keygen -F "$known" >/dev/null 2>&1 \
    || ssh-keyscan -T 5 -p "$SSH_PORT" "$host" >> "$HOME/.ssh/known_hosts" 2>/dev/null

  if err=$(ssh "${ssh_opts[@]}" "$REMOTE_USER@$host" true 2>&1); then
    echo "→ $host: доступ по ключу есть"
    continue
  fi
  echo "→ $host: ssh: ${err:-<без вывода>}"
  if [ ! -t 0 ]; then
    die "$host: нет доступа по ключу, а спросить пароль не у кого (нет терминала). Запустите ./setup.sh руками."
  fi
  echo "→ $host: ключа ещё нет, ставлю (спросит пароль root ноды)"
  ssh-copy-id -i "$SSH_KEY.pub" -o ConnectTimeout=8 -p "$SSH_PORT" "$REMOTE_USER@$host" \
    || die "$host: ssh-copy-id не прошёл (пароль/PasswordAuthentication/порт)"
  ssh "${ssh_opts[@]}" "$REMOTE_USER@$host" true 2>/dev/null \
    || die "$host: после ssh-copy-id вход по ключу так и не работает"
  echo "→ $host: ключ установлен и проверен"
done
echo "✅ доступ по ключу есть ко всем ${#nodes[@]} нодам"

# 3. Сертификат и раздача (issue-cert.sh в конце сам вызывает deploy-cert.sh)
bash ./issue-cert.sh || die "issue-cert.sh завершился с ошибкой — причина в выводе выше"

# 4. Контроль
bash ./verify.sh || die "verify.sh: на некоторых нодах серт не совпал с выдающим хостом"

echo "✅ всё готово"
