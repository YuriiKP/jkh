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

# ssh сам по себе умеет висеть: ConnectTimeout спасает только на этапе TCP, а если TCP открылся и
# дальше тишина (фильтр/MTU/на порту чужой демон) — сессия живёт минутами. Поэтому жёсткий timeout.
SSH_TIMEOUT="${SSH_TIMEOUT:-20}"
ssh_opts=(-o BatchMode=yes -o ConnectTimeout=8 -o ServerAliveInterval=5 -o ServerAliveCountMax=2 \
          -p "$SSH_PORT" -i "$SSH_KEY")

failed=()
n=0
for host in "${nodes[@]}"; do
  n=$((n + 1))
  echo "[$n/${#nodes[@]}] $host"
  # CR, кавычка или хвост комментария в .env делают из IP нерезолвимый «хост», и ssh падает молча.
  case "$host" in
    *[!A-Za-z0-9.:_-]*) echo "   ✗ странный host — проверьте .env (кавычки, CRLF, перевод строки)"; failed+=("$host"); continue ;;
  esac

  # 2.1 TCP-проверка — быстрая (5 с) подсказка «сеть или ключ»; решение всё равно за ssh ниже.
  probe=0
  if timeout 5 bash -c "exec 3<>/dev/tcp/$host/$SSH_PORT" 2>/dev/null; then
    probe=1
    echo "   · TCP $host:$SSH_PORT доступен"
  else
    echo "   · TCP $host:$SSH_PORT за 5 с не открылся — проверяю ssh напрямую"
  fi

  if [ "$SSH_PORT" = "22" ]; then known="$host"; else known="[$host]:$SSH_PORT"; fi
  # ВАЖНО: ssh-keyscan на недоступной ноде возвращает не 0. С `set -e` конструкция
  # "A || B" умирала молча — ровно на новых нодах, которых нет в known_hosts.
  if ! ssh-keygen -F "$known" >/dev/null 2>&1; then
    if timeout 8 ssh-keyscan -T 5 -p "$SSH_PORT" "$host" >> "$HOME/.ssh/known_hosts" 2>/dev/null; then
      echo "   · ключ хоста добавлен в known_hosts"
    else
      echo "   · не получил ключ хоста ($host:$SSH_PORT) — проверяю ssh напрямую"
    fi
  fi

  # 2.2 Вход по ключу. 124 — таймаут, 255 — ssh не пустил (обычный случай для новой ноды).
  rc=0
  err=$(timeout "$SSH_TIMEOUT" ssh "${ssh_opts[@]}" "$REMOTE_USER@$host" true 2>&1) || rc=$?
  if [ "$rc" -eq 0 ]; then
    echo "→ $host: доступ по ключу есть"
    continue
  fi
  if [ "$rc" -eq 124 ]; then
    echo "   ✗ ssh не ответил за ${SSH_TIMEOUT} с"
    if [ "$probe" -eq 1 ]; then
      echo "     TCP открывался, а ssh молчит: фильтр по порту/MTU/на 1122 слушает не sshd"
    else
      echo "     и TCP не открылся: с этого хоста до ноды нет сети"
      echo "     (ping не показатель — setup_node.sh гасит ICMP, поэтому живые ноды тоже не пингуются)"
    fi
    failed+=("$host")
    continue
  fi
  echo "→ $host: ssh: ${err:-<без вывода>}"

  if [ ! -t 0 ]; then
    echo "   ✗ нет доступа по ключу, а спросить пароль не у кого (нет терминала)"; failed+=("$host"); continue
  fi
  echo "→ $host: ключа ещё нет, ставлю (спросит пароль root ноды)"
  rc=0
  timeout "$SSH_TIMEOUT" ssh-copy-id -i "$SSH_KEY.pub" -o ConnectTimeout=8 \
    -p "$SSH_PORT" "$REMOTE_USER@$host" || rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "   ✗ ssh-copy-id не прошёл (код $rc: пароль/PasswordAuthentication/порт/таймаут)"
    failed+=("$host")
    continue
  fi
  rc=0
  err=$(timeout "$SSH_TIMEOUT" ssh "${ssh_opts[@]}" "$REMOTE_USER@$host" true 2>&1) || rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "   ✗ после ssh-copy-id вход по ключу так и не работает: ${err:-код $rc}"
    failed+=("$host")
    continue
  fi
  echo "→ $host: ключ установлен и проверен"
done

if [ "${#failed[@]}" -gt 0 ]; then
  echo "⚠️  недоступны: ${failed[*]} — выпускаю серт и раскладываю на остальные ноды" >&2
else
  echo "✅ доступ по ключу есть ко всем ${#nodes[@]} нодам"
fi

# 3. Сертификат и раздача (issue-cert.sh в конце сам вызывает deploy-cert.sh)
bash ./issue-cert.sh || die "issue-cert.sh завершился с ошибкой — причина в выводе выше"

# 4. Контроль
vf=0
bash ./verify.sh || vf=$?

if [ "${#failed[@]}" -gt 0 ] || [ "$vf" -ne 0 ]; then
  if [ "${#failed[@]}" -gt 0 ]; then echo "⚠️  без доступа: ${failed[*]}" >&2; fi
  if [ "$vf" -ne 0 ]; then echo "⚠️  verify.sh: на части нод серт не совпал с выдающим хостом" >&2; fi
  echo "   проверьте сеть/ключ и повторите ./setup.sh" >&2
  exit 1
fi
echo "✅ всё готово"
