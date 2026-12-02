#!/usr/bin/env bash
# Матрица TCP/UDP доступности цели с этого хоста (ноды xray).
#   ./portmatrix.sh <DST_IP> [iface|auto|direct]
#   auto   — найти tun/wg-интерфейс (по умолчанию; на docker-ноде его не будет)
#   direct — без привязки: путь тот же, что у ноды (outbound freedom), т.е. это и есть egress VPN-клиента
#   wg0/tun0/... — привязаться к конкретному интерфейсу
#   root/sudo нужен для -sS/-sU; недостающие утилиты (nmap, curl, ping, dig, nc, timeout, ip)
#   скрипт доставит сам через apt/dnf/yum/apk/pacman
#   L7_PORTS/L7_HOST — проверка реального ответа (curl): TCP-проба видит только SYN,
#   при дропе payload она даёт зелёный свет на мёртвом канале
DST=${1:?usage: $0 <IP> [iface|auto|direct]}
S=""; [ "$(id -u)" -ne 0 ] && S="sudo"

# --- зависимости: доставить недостающее ---
NEED=()
for c in nmap curl ping dig nc timeout ip; do command -v "$c" >/dev/null 2>&1 || NEED+=("$c"); done
if [ ${#NEED[@]} -gt 0 ]; then
  echo "== deps: нет ${NEED[*]} — устанавливаю"
  if command -v apt-get >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    $S apt-get update -qq
    $S apt-get install -y -qq nmap curl iputils-ping netcat-openbsd coreutils iproute2 sudo
    # dnsutils — transitional (Debian 12+/Ubuntu 22.04+), реальный пакет bind9-dnsutils
    command -v dig >/dev/null 2>&1 || $S apt-get install -y -qq dnsutils || $S apt-get install -y -qq bind9-dnsutils
  elif command -v dnf >/dev/null 2>&1; then
    $S dnf install -y nmap curl iputils bind-utils nmap-ncat coreutils iproute sudo
  elif command -v yum >/dev/null 2>&1; then
    $S yum install -y nmap curl iputils bind-utils nmap-ncat coreutils iproute sudo
  elif command -v apk >/dev/null 2>&1; then
    $S apk add --no-cache nmap curl iputils bind-tools netcat-openbsd coreutils iproute2 sudo
  elif command -v pacman >/dev/null 2>&1; then
    $S pacman -S --needed --noconfirm nmap curl iputils bind netcat coreutils iproute2 sudo
  else
    echo "!! нет утилит: ${NEED[*]} — пакетный менеджер не распознан, поставь вручную"; exit 1
  fi
  MISS=(); for c in nmap curl ping dig nc timeout ip; do command -v "$c" >/dev/null 2>&1 || MISS+=("$c"); done
  if [ ${#MISS[@]} -gt 0 ]; then echo "!! всё ещё не установлено: ${MISS[*]}"; exit 1; fi
  echo "== deps: ok"
fi

MODE=${2:-auto}
[ "$MODE" = auto ] && MODE=$(ip -o link show | awk -F': ' '{print $2}' | grep -E '^(wg|tun|tap|ppp|nordlynx|proton|tailscale)' | head -1)
[ "$MODE" = direct ] && MODE=""
if [ -n "$MODE" ] && ! ip link show "$MODE" >/dev/null 2>&1; then
  echo "!! интерфейса '$MODE' нет. Доступные:"; ip -br a; exit 1
fi
IF=$MODE
B=();  [ -n "$IF" ] && B=(-I "$IF")
NE=(); [ -n "$IF" ] && NE=(-e "$IF")
CB=(); [ -n "$IF" ] && CB=(--interface "$IF")

# 1443/3443/5443/9443/11443/12443/13443 — альтернативы 443, типичные для обхода блокировки 443
TCP=${TCP_PORTS:-22,25,53,80,110,143,443,465,587,993,995,1443,3306,3389,3443,5443,8080,8443,9443,11443,12443,13443}
UDP=${UDP_PORTS:-53,123,443,500,1194,1443,3443,3478,4500,5443,9443,11443,12443,13443,51820}
P=${PROBE_PORT:-443}
N=${PROBE_TRIES:-5}
L7_PORTS=${L7_PORTS:-443,8443}  # какие порты дёргать по HTTP(S) за реальным ответом
L7_HOST=${L7_HOST:-}            # SNI/Host для L7-пробы, если сервер без default-vhost (напр. animeme.ru)

echo "== iface: ${IF:-direct (без привязки)}"
echo "== route: $(ip route get "$DST" | head -1)"
echo "== egress: $(curl -s --max-time 8 "${CB[@]}" https://ifconfig.me || echo FAIL)"
echo "== ping:"; ping -c 4 -W 2 "${B[@]}" "$DST" | tail -2

echo "== TCP:";       $S nmap -Pn -sS "${NE[@]}" --reason --max-retries 1 -p "$TCP" --host-timeout 120s "$DST" | grep -E '^[0-9]+/tcp'
echo "== TCP/$P x$N:"; ok=0; for i in $(seq "$N"); do timeout 4 bash -c "exec 3<>/dev/tcp/$DST/$P" 2>/dev/null && ok=$((ok+1)); done; echo "$ok/$N open"

# L7: TCP-коннект ничего не доказывает — SYN пропускают, payload режут (ТСПУ).
# Ждём реальный HTTP-ответ; нет ответа при открытом TCP = чёрная дыра.
echo "== L7 ($L7_PORTS${L7_HOST:+ sni=$L7_HOST}):"
for p in $(echo "$L7_PORTS" | tr ',' ' '); do
  A=(); U="https://$DST:$p/"; [ -n "$L7_HOST" ] && { A=(--resolve "$L7_HOST:$p:$DST"); U="https://$L7_HOST:$p/"; }
  code=$(curl -k -s -o /dev/null -w '%{http_code}' --max-time 5 --connect-timeout 3 "${CB[@]}" "${A[@]}" "$U" 2>/dev/null); rc=$?
  if [ "$rc" = 7 ]; then echo "  $p: closed (TCP не открылся)"; continue; fi
  if [ "$rc" = 0 ]; then echo "  $p: ok(https $code)"; continue; fi
  rc1=$rc
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 4 --connect-timeout 3 "${CB[@]}" "http://$DST:$p/" 2>/dev/null); rc=$?
  if [ "$rc" = 0 ]; then echo "  $p: ok(http $code)"; continue; fi
  case $rc1 in
    35) echo "  $p: TLS-ошибка (не TLS / чужой vhost) — попробуй L7_HOST";;
    52) echo "  $p: обмен был, но не HTTP (сервер закрыл без ответа)";;
    56) echo "  $p: RST после коннекта (DPI или сервер рвёт)";;
    *)  echo "  $p: МЁРТВ (TCP ок, ответа нет) — режут payload, TCP-матрица тут врёт";;
  esac
done
echo "== UDP:";       $S nmap -Pn -sU "${NE[@]}" --reason --max-retries 1 -p "$UDP" --host-timeout 180s "$DST" | grep -E '^[0-9]+/udp'
echo "== control:";   nc -vz -w 5 1.1.1.1 443 2>&1 | tail -1
dig +time=3 +tries=1 @1.1.1.1 example.com +short >/dev/null && echo "udp/53 ok"
