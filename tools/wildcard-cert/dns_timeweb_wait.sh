#!/usr/bin/env sh
# dns_timeweb_wait — обёртка над dns_timeweb (Timeweb Cloud DNS API).
# После добавления TXT ждёт, пока запись появится на ВСЕХ NS зоны: у Timeweb
# они расходятся с задержкой, и secondary validation Let's Encrypt может
# попасть на отставший NS (NXDOMAIN). Обычно сходится за 10-60 секунд.
#
# Файл кладётся в $LE_WORKING_DIR/dnsapi/ и включается как --dns dns_timeweb_wait.

dns_timeweb_wait_info='Timeweb Cloud (ждёт синхронизацию NS)
Options:
 TW_Token API JWT token
'

dns_timeweb_wait_add() {
  _tw_load || return 1
  dns_timeweb_add "$1" "$2" || return 1
  _tw_wait_ns_all "$1" "$2"
  return 0
}

dns_timeweb_wait_rm() {
  _tw_load || return 1
  dns_timeweb_rm "$1" "$2"
}

# Загружает штатный плагин dns_timeweb из каталога acme.sh
_tw_load() {
  if [ -z "${_TW_LOADED:-}" ]; then
    _tw_base="${LE_WORKING_DIR:-$HOME/.acme.sh}"
    if [ -f "$_tw_base/dnsapi/dns_timeweb.sh" ]; then
      # shellcheck source=/dev/null
      . "$_tw_base/dnsapi/dns_timeweb.sh"
    else
      _err "не найден $_tw_base/dnsapi/dns_timeweb.sh"
      return 1
    fi
    _TW_LOADED=1
  fi
  return 0
}

# Ждёт, пока TXT будет виден на каждом NS зоны. Не дольше 240 с.
_tw_wait_ns_all() {
  _tw_name=$1
  _tw_val=$2
  _tw_zone="${TW_Main_Domain:-}"
  [ -n "$_tw_zone" ] || { sleep 30; return 0; }

  if command -v dig >/dev/null 2>&1; then
    _tw_ns=$(dig +short NS "$_tw_zone" 2>/dev/null | grep -v '^$')
    [ -n "$_tw_ns" ] || _tw_ns=$(dig +short @"1.1.1.1" "$_tw_zone" NS 2>/dev/null | grep -v '^$')
  fi

  if [ -z "${_tw_ns:-}" ]; then
    _info "NS-список недоступен (нет dig?) — пауза 60 с"
    sleep 60
    return 0
  fi

  _tw_end=$(( $(date +%s) + 240 ))
  while [ "$(date +%s)" -lt "$_tw_end" ]; do
    _tw_bad=0
    for _tw_host in $_tw_ns; do
      if ! dig +short "@${_tw_host%.}" "$_tw_name" TXT 2>/dev/null | grep -qF "$_tw_val"; then
        _tw_bad=1
        break
      fi
    done
    if [ "$_tw_bad" -eq 0 ]; then
      _info "TXT подтверждён всеми NS зоны"
      return 0
    fi
    sleep 5
  done
  _info "NS не подтвердили запись за 240 с — продолжаю"
  return 0
}
