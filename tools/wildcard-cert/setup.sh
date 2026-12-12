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

# 2. Доступ на каждую ноду: есть ключ — идём дальше, нет — ставим ssh-copy-id (пароль ноды)
# CRLF и перевод строки внутри NODES не должны «съедать» ноды — нормализуем в пробелы.
NODES_CLEAN=${NODES//$'\r'/}
read -r -a nodes <<< "${NODES_CLEAN//$'\n'/ }"
echo "→ нод в NODES: ${#nodes[@]} (${nodes[*]})"

# accept-new: незнакомый ключ хоста добавляется в known_hosts сам (как «yes» один раз),
# изменившийся — по-прежнему отказ, пока мы не сбросим запись явно.
SSH_TIMEOUT="${SSH_TIMEOUT:-30}"
ssh_opts=(-o BatchMode=yes -o StrictHostKeyChecking=accept-new
          -o ConnectTimeout=8 -o ServerAliveInterval=5 -o ServerAliveCountMax=2
          -p "$SSH_PORT" -i "$SSH_KEY")

# Одна попытка входа по ключу. Кладёт результат в SSH_RC и текст ошибки в SSH_ERR.
ssh_try() {
  SSH_RC=0
  SSH_ERR=$(timeout "$SSH_TIMEOUT" ssh "${ssh_opts[@]}" "$REMOTE_USER@$1" true 2>&1) || SSH_RC=$?
}

failed=()
n=0
for host in "${nodes[@]}"; do
  n=$((n + 1))
  echo "[$n/${#nodes[@]}] $host"
  case "$host" in
    *[!A-Za-z0-9.:_-]*) echo "   ✗ странный host — проверьте .env (кавычки, CRLF, перевод строки)"; failed+=("$host"); continue ;;
  esac
  if [ "$SSH_PORT" = "22" ]; then known="$host"; else known="[$host]:$SSH_PORT"; fi

  ssh_try "$host"
  # «Host key verification failed» — это НЕ про ключ доступа: в known_hosts лежит старая/битая
  # запись о хосте (обычно после смены IP или оборванного ssh-keyscan). Чистим и пробуем снова.
  if [ "$SSH_RC" -ne 0 ] && grep -qiE 'host key verification|identification has changed' <<< "$SSH_ERR"; then
    echo "   ⚠️ запись о хосте в known_hosts не подходит — удаляю её и пробую ещё раз"
    ssh-keygen -R "$known" >/dev/null 2>&1 || true
    ssh_try "$host"
  fi

  if [ "$SSH_RC" -eq 0 ]; then
    echo "→ $host: доступ по ключу есть"
    continue
  fi
  if [ "$SSH_RC" -eq 124 ]; then
    echo "   ✗ ssh не ответил за ${SSH_TIMEOUT} с — нода молчит на ${SSH_PORT}/tcp"
    failed+=("$host")
    continue
  fi
  echo "→ $host: ssh: ${SSH_ERR:-код $SSH_RC}"

  if [ ! -t 0 ]; then
    echo "   ✗ нет доступа по ключу, а пароль спросить не у кого (нет терминала)"; failed+=("$host"); continue
  fi
  echo "→ $host: ключа нет, ставлю (спросит пароль root ноды)"
  # ssh-copy-id интерактивный: timeout ему не ставим, иначе убьёт набор пароля.
  rc=0
  ssh-copy-id -i "$SSH_KEY.pub" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=8 \
    -p "$SSH_PORT" "$REMOTE_USER@$host" || rc=$?
  if [ "$rc" -ne 0 ]; then
    echo "   ✗ ssh-copy-id не прошёл (код $rc: неверный пароль / PasswordAuthentication no / порт)"
    failed+=("$host")
    continue
  fi
  ssh_try "$host"
  if [ "$SSH_RC" -ne 0 ]; then
    echo "   ✗ после установки ключа вход так и не работает: ${SSH_ERR:-код $SSH_RC}"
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
