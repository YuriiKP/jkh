#!/usr/bin/env bash
# Раскладка сертификата на все ноды.
# Вызывается acme.sh после выпуска/продления; можно гонять руками сколько угодно раз.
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

ssh_opts=(-o ConnectTimeout=8 -o BatchMode=yes -p "$SSH_PORT" -i "${SSH_KEY:-/root/.ssh/id_ed25519}")
local_serial=$(openssl x509 -in "$CRT" -noout -serial 2>/dev/null | cut -d= -f2)
fail=0
NODES_CLEAN=${NODES//$'\r'/}
read -r -a nodes <<< "${NODES_CLEAN//$'\n'/ }"
echo "→ нод в NODES: ${#nodes[@]} (${nodes[*]})"
for host in "${nodes[@]}"; do
  echo "→ $host"
  # Уже такой же серт — не копируем и не рестартим. FORCE=1 отключает проверку.
  if [ "${FORCE:-0}" != "1" ] && [ -n "$local_serial" ]; then
    remote_serial=$(ssh "${ssh_opts[@]}" "$REMOTE_USER@$host" \
      "openssl x509 -in '$REMOTE_CERT_DIR/$REMOTE_CERT_FILE' -noout -serial 2>/dev/null" 2>/dev/null | cut -d= -f2)
    if [ "$remote_serial" = "$local_serial" ]; then
      echo "   уже актуально, пропускаю"
      continue
    fi
  fi
  if ssh "${ssh_opts[@]}" "$REMOTE_USER@$host" "mkdir -p '$REMOTE_CERT_DIR/.incoming'" \
    && scp -q -P "$SSH_PORT" -o ConnectTimeout=8 -o BatchMode=yes \
         -i "${SSH_KEY:-/root/.ssh/id_ed25519}" \
         "$tmp/$REMOTE_KEY_FILE" "$tmp/$REMOTE_CERT_FILE" \
         "$REMOTE_USER@$host:$REMOTE_CERT_DIR/.incoming/" \
    && ssh "${ssh_opts[@]}" "$REMOTE_USER@$host" "
         install -m 600 '$REMOTE_CERT_DIR/.incoming/$REMOTE_KEY_FILE'  '$REMOTE_CERT_DIR/$REMOTE_KEY_FILE' &&
         install -m 644 '$REMOTE_CERT_DIR/.incoming/$REMOTE_CERT_FILE' '$REMOTE_CERT_DIR/$REMOTE_CERT_FILE' &&
         rm -rf '$REMOTE_CERT_DIR/.incoming' &&
         $RESTART_CMD"
  then
    echo "   ок"
  else
    echo "   ошибка: SSH или рестарт не прошли (серт на выдающем хосте уже обновлён)" >&2
    fail=1
  fi
done

if [ "$fail" -eq 0 ]; then
  echo "✅ серт разложен на все ноды"
  exit 0
fi
echo "⚠️  не все ноды обновились — повторите ./deploy-cert.sh" >&2
exit 1
