# Настройки для issue-cert.sh / deploy-cert.sh / verify.sh.
# Заполните и НЕ коммитьте в git: в CF_TOKEN лежит токен Cloudflare.

# Домен: выпускается сам DOMAIN и *.DOMAIN.
DOMAIN="example.com"            # ← заменить
ACME_EMAIL="admin@example.com"  # ← заменить (регистрация в Let's Encrypt)

# Cloudflare API Token с правами Zone:Zone:Read + Zone:DNS:Edit только на эту зону.
CF_TOKEN=""
# Обычно не нужны; заполнять, только если acme.sh ругается на токен:
# CF_ACCOUNT_ID=""
# CF_ZONE_ID=""

# Ноды, куда раскладывать серт (IP или host через пробел).
NODES=""

# SSH. setup_node.sh в этом репозитории переводит SSH на 1122 — если у вас 22, поменять.
SSH_PORT="1122"
REMOTE_USER="root"
SSH_KEY="/root/.ssh/id_ed25519"

# Пути. /var/lib/pg-node уже примонтирован в контейнер node.
# ВАЖНО: /var/lib/pg-node/certs/ занят сертификатом node API (панель↔нода) — не пересекаемся.
REMOTE_CERT_DIR="/var/lib/pg-node/certs-wildcard"
LOCAL_CERT_DIR="/var/lib/pg-node/certs-wildcard"
REMOTE_CERT_FILE="fullchain.pem"
REMOTE_KEY_FILE="privkey.pem"

# Что выполнить на ноде после замены файлов.
RESTART_CMD="docker restart node"
