#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

echo "=========================================="
echo "      Re:Zero Studio — Kurulum Sihirbazı  "
echo "=========================================="
echo ""

# 1. Check Docker & Docker Compose
if ! command -v docker >/dev/null 2>&1; then
  echo "Hata: Docker bulunamadı."
  echo "Lütfen önce Docker'ı kurun: https://docs.docker.com/get-docker/"
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "Hata: 'docker compose' (Compose v2) bulunamadı."
  echo "Lütfen Docker Compose eklentisini kurun veya Docker'ı güncelleyin."
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Hata: Docker servisi çalışmıyor veya erişim izni yok."
  echo "Docker'ı başlatıp (veya kullanıcınızı docker grubuna ekleyip) tekrar deneyin."
  exit 1
fi

# Preserve existing APP_SECRET_KEY if .env already exists
EXISTING_SECRET=""
if [ -f .env ]; then
  EXISTING_SECRET="$(grep -E '^APP_SECRET_KEY=' .env | head -n 1 | cut -d'=' -f2- || true)"
fi

echo "Kurulum modunu seçin:"
echo "  1) Yerel / Bilgisayarım (http://localhost:PORT)"
echo "  2) Sunucu — Kendi Proxy'm var (Nginx / Cloudflare Tunnel / Mevcut Caddy)"
echo "  3) Sunucu — Otomatik HTTPS (Dahili Caddy ile sıfır ayar)"
echo ""
read -r -p "Seçiminiz [1/2/3] (varsayılan: 1): " MODE
MODE="${MODE:-1}"

ask_port() {
  local default_port="$1"
  local input_port=""
  while true; do
    read -r -p "Uygulama portu (varsayılan: ${default_port}): " input_port
    input_port="${input_port:-$default_port}"
    if [[ "$input_port" =~ ^[0-9]+$ ]] && [ "$input_port" -ge 1 ] && [ "$input_port" -le 65535 ]; then
      PORT="$input_port"
      return
    fi
    echo "Geçersiz port. 1 ile 65535 arasında bir sayı girin."
  done
}

BIND_HOST="127.0.0.1"
PORT="8000"
COOKIE_SECURE="false"
DOMAIN=""
USE_CADDY="0"

case "$MODE" in
  1)
    ask_port "8000"
    read -r -p "Yerel ağdaki diğer cihazlardan (telefon/tablet) erişilsin mi? [e/H]: " ALLOW_LAN
    if [[ "${ALLOW_LAN:-h}" =~ ^[eEyY]$ ]]; then
      BIND_HOST="0.0.0.0"
    else
      BIND_HOST="127.0.0.1"
    fi
    COOKIE_SECURE="false"
    ;;
  2)
    ask_port "8000"
    BIND_HOST="127.0.0.1"
    read -r -p "Proxy (Nginx / Cloudflare / Caddy) önünde HTTPS kullanılacak mı? [E/h]: " HAS_HTTPS
    if [[ "${HAS_HTTPS:-e}" =~ ^[hHnN]$ ]]; then
      COOKIE_SECURE="false"
    else
      COOKIE_SECURE="true"
    fi
    ;;
  3)
    while true; do
      read -r -p "Alan adınız (örn: studio.rezeroturkce.com): " DOMAIN
      DOMAIN="$(echo "$DOMAIN" | tr -d '[:space:]' | sed 's#^https\?://##; s#/.*$##')"
      if [[ -n "$DOMAIN" && "$DOMAIN" =~ ^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$ ]]; then
        break
      fi
      echo "Lütfen geçerli bir alan adı girin (örn: studio.rezeroturkce.com)."
    done
    BIND_HOST="127.0.0.1"
    PORT="8000"
    COOKIE_SECURE="true"
    USE_CADDY="1"
    ;;
  *)
    echo "Geçersiz seçim: $MODE"
    exit 1
    ;;
esac

# Write .env
cat > .env <<EOF
BIND_HOST=${BIND_HOST}
PORT=${PORT}
COOKIE_SECURE=${COOKIE_SECURE}
APP_SECRET_KEY=${EXISTING_SECRET}
EOF
chmod 600 .env

echo ""
echo ".env dosyası oluşturuldu."

if [ "$USE_CADDY" = "1" ]; then
  cat > Caddyfile <<EOF
${DOMAIN} {
    reverse_proxy rezero-studio:8000
}
EOF

  cat > docker-compose.caddy.yml <<'EOF'
services:
  caddy:
    image: caddy:2-alpine
    container_name: rezero-studio-caddy
    restart: unless-stopped
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - caddy_data:/data
      - caddy_config:/config
    depends_on:
      - rezero-studio

volumes:
  caddy_data:
  caddy_config:
EOF

  echo "Caddyfile ve docker-compose.caddy.yml oluşturuldu."
  echo "Uygulama ve Caddy derlenip başlatılıyor..."
  docker compose -f docker-compose.yml -f docker-compose.caddy.yml up -d --build
else
  # Remove stale Caddy override if switching away from mode 3
  rm -f docker-compose.caddy.yml Caddyfile
  echo "Uygulama derlenip başlatılıyor..."
  docker compose up -d --build
fi

echo ""
echo "Sağlık kontrolü bekleniyor..."
HEALTH_OK="0"
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
    HEALTH_OK="1"
    break
  fi
  sleep 1
done

echo ""
echo "=========================================="
if [ "$HEALTH_OK" = "1" ]; then
  echo "  Kurulum tamamlandı! Re:Zero Studio hazır."
else
  echo "  Konteyner başlatıldı (sağlık kontrolü henüz yanıt vermedi)."
  echo "  Logları kontrol etmek için: docker compose logs -f"
fi
echo "=========================================="

case "$MODE" in
  1)
    echo "Tarayıcı adresi: http://localhost:${PORT}"
    if [ "$BIND_HOST" = "0.0.0.0" ]; then
      echo "Yerel ağ erişimi açık (bu bilgisayarın yerel IP'si:${PORT})."
    fi
    ;;
  2)
    echo "Uygulama yalnızca yerel arayüzde dinliyor: http://127.0.0.1:${PORT}"
    echo ""
    echo "Kendi proxy'niz için yönlendirme hedefi:"
    echo "  - Nginx:              proxy_pass http://127.0.0.1:${PORT};"
    echo "  - Cloudflare Tunnel:  http://127.0.0.1:${PORT}"
    echo "  - Caddy:              reverse_proxy 127.0.0.1:${PORT}"
    ;;
  3)
    echo "Alan adınızın A kaydını bu sunucunun IP adresine yönlendirin."
    echo "80 ve 443 portları açıksa SSL otomatik alınacaktır:"
    echo "  https://${DOMAIN}"
    ;;
esac
echo ""
echo "İlk girişte yönetici (Admin) hesabınızı oluşturabilirsiniz."
