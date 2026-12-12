#!/usr/bin/env bash
# Проверка: на всех нодах лежит тот же серт, что на выдающем хосте.
set -uo pipefail
cd "$(dirname "$0")"

if [ ! -f ./.env ]; then
  echo "нет ./.env — скопируйте шаблон: cp .env.example .env" >&2
  exit 1
fi
. ./.env

serial() { openssl x509 -in "$1" -noout -serial 2>/dev/null | cut -d= -f2; }

CRT="$LOCAL_CERT_DIR/$REMOTE_CERT_FILE"
local_serial=$(serial "$CRT")
if [ -z "$local_serial" ]; then
  echo "не прочитал $CRT — есть ли файл?" >&2
  exit 1
fi

echo "выдающий хост: $local_serial ($(openssl x509 -in "$CRT" -noout -enddate | cut -d= -f2))"
rc=0
for host in $NODES; do
  remote_serial=$(timeout "${SSH_TIMEOUT:-20}" ssh -o ConnectTimeout=8 -o BatchMode=yes \
    -o ServerAliveInterval=5 -o ServerAliveCountMax=2 -p "$SSH_PORT" \
    -i "${SSH_KEY:-/root/.ssh/id_ed25519}" "$REMOTE_USER@$host" \
    "openssl x509 -in '$REMOTE_CERT_DIR/$REMOTE_CERT_FILE' -noout -serial" 2>/dev/null | cut -d= -f2)
  if [ "$remote_serial" = "$local_serial" ]; then
    echo "   $host: ок"
  else
    echo "   $host: РАСХОЖДЕНИЕ (${remote_serial:-не прочитал})" >&2
    rc=1
  fi
done
exit "$rc"
