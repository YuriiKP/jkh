import base64
import json
import time

# Профиль маршрутизации в точности по схеме Happ/Incy.
# URL геофайлов пока указывают на файлы Suno — чтобы можно было проверить сразу.
profile = {
    "Name": "Smart Routes",
    "GlobalProxy": "true",
    "RouteOrder": "block-proxy-direct",
    "RemoteDNSType": "DoH",
    "RemoteDNSDomain": "https://8.8.8.8/dns-query",
    "RemoteDNSIP": "8.8.8.8",
    "DomesticDNSType": "DoH",
    "DomesticDNSDomain": "https://77.88.8.8/dns-query",
    "DomesticDNSIP": "77.88.8.8",
    "Geoipurl": "https://subscription.svennweb.tech/s/4f8c9a21d7e3b6c5f1a2d8e9b4c6a7f3/geoip.dat",
    "Geositeurl": "https://subscription.svennweb.tech/s/4f8c9a21d7e3b6c5f1a2d8e9b4c6a7f3/geosite.dat",
    "LastUpdated": str(int(time.time())),
    "DnsHosts": {},
    "DirectSites": [],
    "DirectIp": [],
    "ProxySites": [],
    "ProxyIp": [],
    "BlockSites": [],
    "BlockIp": [],
    "DomainStrategy": "IPIfNonMatch",
    "FakeDNS": "false",
    "UseChunkFiles": "false",
}

compact = json.dumps(profile, ensure_ascii=False, separators=(",", ":"))
encoded = base64.b64encode(compact.encode("utf-8")).decode("ascii")

with open("build/pasarguard-routing-header.txt", "w", encoding="utf-8") as f:
    f.write("JSON:\n")
    f.write(compact + "\n\n")
    f.write("ДЛИНА JSON: %d байт\n" % len(compact.encode("utf-8")))
    f.write(
        "ДЛИНА ЗНАЧЕНИЯ: %d символов\n\n" % len(("happ://routing/onadd/" + encoded))
    )
    f.write("ИМЯ: routing\n")
    f.write("ЗНАЧЕНИЕ:\n")
    f.write("happ://routing/onadd/" + encoded + "\n")

print("ok")
