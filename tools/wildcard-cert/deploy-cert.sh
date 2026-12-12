#!/usr/bin/env bash
# Раскладка сертификата на все ноды.
# Вызывается acme.sh после выпуска/продления; можно гонять руками сколько угодно раз.
# Про каждую ноду печатается, что именно делается: связь, серийник, копирование, рестарт.
set -uo pipefail
cd "$(dirname "$0")"

if [ ! -f ./.env ]; then
  echo "нет ./.env — скопируйте шаблон: cp .env.example .env" >&2
  exit 1
fi
. ./.env

CRT="$LOCAL_CERT_DIR/$REMOTE_CERT_FILE"
KEY="$LOCAL_CERT_DIR/$REMOTE_KEY_FILE"
if [ ! -s "$CRT" ] || [ ! -s "$KEY" ]; then
  echo "нет $CRT / $KEY — сначала запустите ./issue-cert.sh" >&2
  exit 1
fi
if [ -z "${NODES:-}" ]; then
  echo "не заполнен NODES в .env" >&2
  exit 1
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
install -m 600 "$KEY" "$tmp/$REMOTE_KEY_FILE"
install -m 644 "$CRT" "$tmp/$REMOTE_CERT_FILE"

SSH_KEY="${SSH_KEY:-/root/.ssh/id_ed25519}"
# ConnectTimeout спасает только на TCP; если TCP открылся и дальше тишина — режет timeout.
SSH_TIMEOUT="${SSH_TIMEOUT:-20}"
ssh_opts=(-o ConnectTimeout=8 -o BatchMode=yes -o ServerAliveInterval=5 -o ServerAliveCountMax=2 \
          -p "$SSH_PORT" -i "$SSH_KEY")
local_serial=$(openssl x509 -in "$CRT" -noout -serial 2>/dev/null | cut -d= -f2)
echo "→ выдающий хост: $CRT, serial ${local_serial:-не прочитал}"

NODES_CLEAN=${NODES//$'\r'/}
read -r -a nodes <<< "${NODES_CLEAN//$'\n'/ }"
echo "→ нод в NODES: ${#nodes[@]} (${nodes[*]})"

ok=0
skipped=0
failed=()
for host in "${nodes[@]}"; do
  echo "── $host"
  case "$host" in
    *[!A-Za-z0-9.:_-]*) echo "   ✗ странный host '$host' — проверьте .env (кавычки/CRLF)"; failed+=("$host"); continue ;;
  esac

  # 1. Связь. Явная проверка TCP, чтобы «нет сети» было видно сразу, а не через три ssh-таймаута.
  if ! timeout 5 bash -c "exec 3<>/dev/tcp/$host/$SSH_PORT" 2>/dev/null; then
    echo "   ✗ $host:$SSH_PORT не отвечает (5 с) — с этого хоста до ноды нет сети"
    failed+=("$host")
    continue
  fi
  echo "   · TCP $host:$SSH_PORT доступен"

  # 2. Серийник на ноде. stderr не глотаем: по нему видно, это «ключ не приняли» или «файла нет».
  # ssh отдаёт 255 только когда не смог сам (сеть/ключ/хост-ключ); код 1 — это уже ответ ноды
  # (например, openssl не нашёл файл серта) — это не ошибка связи, просто «серта нет».
  # 124 — сработал timeout: TCP открылся, а ssh молчит.
  ssh_rc=0
  timeout "$SSH_TIMEOUT" ssh "${ssh_opts[@]}" "$REMOTE_USER@$host" \
    "openssl x509 -in '$REMOTE_CERT_DIR/$REMOTE_CERT_FILE' -noout -serial" \
    >"$tmp/serial.out" 2>"$tmp/serial.err" || ssh_rc=$?
  remote_serial=$(cut -d= -f2 "$tmp/serial.out" 2>/dev/null | tr -d '[:space:]')
  if [ "$ssh_rc" -eq 124 ]; then
    echo "   ✗ ssh не ответил за ${SSH_TIMEOUT} с — TCP открыт, а дальше тишина (фильтр/MTU/чужой демон на порту)"
    failed+=("$host")
    continue
  fi
  if [ "$ssh_rc" -eq 255 ]; then
    echo "   ✗ ssh не прошёл: $(tr '\n' ' ' < "$tmp/serial.err")"
    case "$(cat "$tmp/serial.err" 2>/dev/null)" in
      *timed\ out*|*refused*) echo "     похоже, порт закрыт/нет маршрута: timeout 5 bash -c 'exec 3<>/dev/tcp/$host/$SSH_PORT' && echo ok" ;;
      *"Host key verification"*) echo "     сменился ключ хоста: ssh-keygen -R '[$host]:$SSH_PORT' и повторить" ;;
      *"Permission denied"*) echo "     нода не приняла ключ: ssh-copy-id -i $SSH_KEY.pub -p $SSH_PORT $REMOTE_USER@$host" ;;
    esac
    failed+=("$host")
    continue
  fi

  if [ -z "$remote_serial" ]; then
    echo "   · серта на ноде нет ($REMOTE_CERT_DIR/$REMOTE_CERT_FILE)"
  else
    echo "   · серт на ноде: serial $remote_serial"
  fi

  # 3. Уже такой же серт — не копируем и не рестартим. FORCE=1 отключает проверку.
  if [ "${FORCE:-0}" != "1" ] && [ -n "$local_serial" ] && [ "$remote_serial" = "$local_serial" ]; then
    echo "   = уже актуально (serial совпал), ничего не делаю"
    skipped=$((skipped + 1))
    continue
  fi

  # 4. Копирование и рестарт. stderr не глушим — причина ошибки будет видна выше.
  echo "   → кладу $REMOTE_CERT_FILE + $REMOTE_KEY_FILE в $REMOTE_CERT_DIR, затем: $RESTART_CMD"
  if timeout "$SSH_TIMEOUT" ssh "${ssh_opts[@]}" "$REMOTE_USER@$host" "mkdir -p '$REMOTE_CERT_DIR/.incoming'" \
    && timeout "$SSH_TIMEOUT" scp -q -o ConnectTimeout=8 -o BatchMode=yes -o ServerAliveInterval=5 \
         -o ServerAliveCountMax=2 -P "$SSH_PORT" -i "$SSH_KEY" \
         "$tmp/$REMOTE_KEY_FILE" "$tmp/$REMOTE_CERT_FILE" \
         "$REMOTE_USER@$host:$REMOTE_CERT_DIR/.incoming/" \
    && timeout "$SSH_TIMEOUT" ssh "${ssh_opts[@]}" "$REMOTE_USER@$host" "
         install -m 600 '$REMOTE_CERT_DIR/.incoming/$REMOTE_KEY_FILE'  '$REMOTE_CERT_DIR/$REMOTE_KEY_FILE' &&
         install -m 644 '$REMOTE_CERT_DIR/.incoming/$REMOTE_CERT_FILE' '$REMOTE_CERT_DIR/$REMOTE_CERT_FILE' &&
         rm -rf '$REMOTE_CERT_DIR/.incoming' &&
         $RESTART_CMD"
  then
    echo "   ✓ готово: файлы заменены, перезапущено ($RESTART_CMD)"
    ok=$((ok + 1))
  else
    echo "   ✗ не удалось: ssh/scp/install или рестарт (причина — в сообщении выше)" >&2
    failed+=("$host")
  fi
done

echo
if [ "${#failed[@]}" -eq 0 ]; then
  echo "✅ серт разложен: обновлено $ok, уже актуальных $skipped, ошибок 0"
  exit 0
fi
echo "⚠️  обновлено $ok, уже актуальных $skipped, с ошибкой ${#failed[@]}: ${failed[*]}" >&2
echo "   повторите ./deploy-cert.sh (или ./setup.sh) по этим нодам" >&2
exit 1
