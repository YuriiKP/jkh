# Геофайлы для подписок

`geosite.dat` и `geoip.dat` — геобазы Xray, которые можно раздавать клиентам
вместе с подпиской (через профиль маршрутизации Happ/Incy).

## Что внутри

- База: [XTLS/Xray-rules-dat](https://github.com/XTLS/Xray-rules-dat) —
  `geosite.dat` (1570 категорий) и `geoip.dat` (22 категории).
- Дополнительно добавлены категории, которых в базе нет:
  - `geosite`: `WIN-SPY`, `TORRENT`, `TWITCH-ADS`, `WHITELIST`,
    `CATEGORY-GEOBLOCK-RU`;
  - `geoip`: `DIRECT`, `WHITELIST`.
- Источник дополнительных категорий — публичная подписка SunoVPN (её профиль
  маршрутизации), файлы получены 30.11.2026.

Итого: `geosite.dat` — 1575 категорий (7,3 МБ), `geoip.dat` — 24 категории (3,2 МБ).

## Прямые ссылки

```
https://cdn.jsdelivr.net/gh/YuriiKP/jkh@main/geo/geosite.dat
https://cdn.jsdelivr.net/gh/YuriiKP/jkh@main/geo/geoip.dat
```

Запасной вариант — напрямую с GitHub (если jsDelivr недоступен):

```
https://raw.githubusercontent.com/YuriiKP/jkh/main/geo/geosite.dat
https://raw.githubusercontent.com/YuriiKP/jkh/main/geo/geoip.dat
```

jsDelivr кэширует файлы: после обновления в репозитории новая версия по
`@main` появляется не сразу (до нескольких часов). Можно закрепить конкретный
коммит — `.../gh/YuriiKP/jkh@<хеш-коммита>/geo/geosite.dat`: такой адрес
кэшируется навсегда и не меняется.

## Как подключить к подписке

В Pasarguard: «Заголовки ответа» → добавить заголовок `routing` со значением
`happ://routing/onadd/<base64 JSON-профиля>`, где в профиле указаны
`Geositeurl` и `Geoipurl` на ссылки выше. Клиенты Happ и Incy, получив эту
ссылку, скачают файлы и запустят правила `geosite:win-spy`, `geosite:torrent`,
`geosite:twitch-ads`, `geosite:whitelist` и остальные категории из шаблонов
панели (`templates/xray/default.json`).

## Проверка

Файлы проверены ядром Xray 26.11.9 (`xray run -test`):

- `templates/xray/default.json` — конфигурация OK;
- подписка Pasarguard (категории `geosite:win-spy`, `geosite:category-gov-ru`) — OK;
- подписка SunoVPN (`geosite:torrent`, `geosite:twitch-ads`, `geosite:whitelist`) — OK,
  кроме двух служебных строк провайдера с VLESS без TLS: такие соединения Xray
  не разрешает по своей политике.

## Обновление

Файлы — обычные protobuf-датасеты Xray (`GeoSiteList` / `GeoIPList`).
Обновление базы: скачать свежие `geosite.dat`/`geoip.dat` из XTLS/Xray-rules-dat
и заново слить с дополнительными категориями (элементы списка независимы,
дубликаты заменяются по коду категории).
