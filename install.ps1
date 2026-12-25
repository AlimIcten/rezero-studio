$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

Write-Host "=========================================="
Write-Host "      Re:Zero Studio — Kurulum Sihirbazı  "
Write-Host "=========================================="
Write-Host ""

# 1. Check Docker & Docker Compose
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Host "Hata: Docker bulunamadı." -ForegroundColor Red
    Write-Host "Lütfen önce Docker Desktop kurun: https://docs.docker.com/desktop/install/windows-install/"
    exit 1
}

try {
    docker compose version | Out-Null
} catch {
    Write-Host "Hata: 'docker compose' bulunamadı. Lütfen Docker Desktop'ı güncelleyin." -ForegroundColor Red
    exit 1
}

try {
    docker info | Out-Null
} catch {
    Write-Host "Hata: Docker Desktop çalışmıyor. Lütfen başlatıp tekrar deneyin." -ForegroundColor Red
    exit 1
}

# Preserve existing APP_SECRET_KEY if .env already exists
$existingSecret = ""
if (Test-Path ".env") {
    $secretLine = Get-Content ".env" | Where-Object { $_ -match "^APP_SECRET_KEY=" } | Select-Object -First 1
    if ($secretLine) {
        $existingSecret = $secretLine.Substring("APP_SECRET_KEY=".Length)
    }
}

Write-Host "Kurulum modunu seçin:"
Write-Host "  1) Yerel / Bilgisayarım (http://localhost:PORT)"
Write-Host "  2) Sunucu — Kendi Proxy'm var (Nginx / Cloudflare Tunnel / Mevcut Caddy)"
Write-Host "  3) Sunucu — Otomatik HTTPS (Dahili Caddy ile sıfır ayar)"
Write-Host ""
$mode = Read-Host "Seçiminiz [1/2/3] (varsayılan: 1)"
if ([string]::IsNullOrWhiteSpace($mode)) { $mode = "1" }

function Ask-Port([int]$defaultPort) {
    while ($true) {
        $inputPort = Read-Host "Uygulama portu (varsayılan: $defaultPort)"
        if ([string]::IsNullOrWhiteSpace($inputPort)) { return $defaultPort }
        $parsed = 0
        if ([int]::TryParse($inputPort, [ref]$parsed) -and $parsed -ge 1 -and $parsed -le 65535) {
            return $parsed
        }
        Write-Host "Geçersiz port. 1 ile 65535 arasında bir sayı girin." -ForegroundColor Yellow
    }
}

$bindHost = "127.0.0.1"
$port = 8000
$cookieSecure = "false"
$domain = ""
$useCaddy = $false

switch ($mode) {
    "1" {
        $port = Ask-Port 8000
        $allowLan = Read-Host "Yerel ağdaki diğer cihazlardan (telefon/tablet) erişilsin mi? [e/H]"
        if ($allowLan -match "^[eEyY]$") {
            $bindHost = "0.0.0.0"
        } else {
            $bindHost = "127.0.0.1"
        }
        $cookieSecure = "false"
    }
    "2" {
        $port = Ask-Port 8000
        $bindHost = "127.0.0.1"
        $hasHttps = Read-Host "Proxy (Nginx / Cloudflare / Caddy) önünde HTTPS kullanılacak mı? [E/h]"
        if ($hasHttps -match "^[hHnN]$") {
            $cookieSecure = "false"
        } else {
            $cookieSecure = "true"
        }
    }
    "3" {
        while ($true) {
            $rawDomain = Read-Host "Alan adınız (örn: studio.rezeroturkce.com)"
            $domain = ($rawDomain.Trim() -replace "^https?://", "" -replace "/.*$", "")
            if ($domain -match "^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$") {
                break
            }
            Write-Host "Lütfen geçerli bir alan adı girin (örn: studio.rezeroturkce.com)." -ForegroundColor Yellow
        }
        $bindHost = "127.0.0.1"
        $port = 8000
        $cookieSecure = "true"
        $useCaddy = $true
    }
    default {
        Write-Host "Geçersiz seçim: $mode" -ForegroundColor Red
        exit 1
    }
}

function Write-Utf8NoBom([string]$Path, [string]$Content) {
    $fullPath = if ([System.IO.Path]::IsPathRooted($Path)) { $Path } else { Join-Path (Get-Location).Path $Path }
    $normalized = $Content -replace "`r`n", "`n"
    [System.IO.File]::WriteAllText($fullPath, $normalized, [System.Text.UTF8Encoding]::new($false))
}

$envContent = @(
    "BIND_HOST=$bindHost"
    "PORT=$port"
    "COOKIE_SECURE=$cookieSecure"
    "APP_SECRET_KEY=$existingSecret"
) -join "`n"
Write-Utf8NoBom ".env" "$envContent`n"

Write-Host ""
Write-Host ".env dosyası oluşturuldu."

if ($useCaddy) {
    $caddyfileContent = @"
$domain {
    reverse_proxy rezero-studio:8000
}
"@
    Write-Utf8NoBom "Caddyfile" "$caddyfileContent`n"

    $composeCaddyContent = @'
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
'@
    Write-Utf8NoBom "docker-compose.caddy.yml" "$composeCaddyContent`n"

    Write-Host "Caddyfile ve docker-compose.caddy.yml oluşturuldu."
    Write-Host "Uygulama ve Caddy derlenip başlatılıyor..."
    docker compose -f docker-compose.yml -f docker-compose.caddy.yml up -d --build
} else {
    Remove-Item -ErrorAction SilentlyContinue "docker-compose.caddy.yml", "Caddyfile"
    Write-Host "Uygulama derlenip başlatılıyor..."
    docker compose up -d --build
}

Write-Host ""
Write-Host "Sağlık kontrolü bekleniyor..."
$healthOk = $false
for ($i = 0; $i -lt 30; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$port/api/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) {
            $healthOk = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 1
    }
}

Write-Host ""
Write-Host "=========================================="
if ($healthOk) {
    Write-Host "  Kurulum tamamlandı! Re:Zero Studio hazır." -ForegroundColor Green
} else {
    Write-Host "  Konteyner başlatıldı (sağlık kontrolü henüz yanıt vermedi)." -ForegroundColor Yellow
    Write-Host "  Logları kontrol etmek için: docker compose logs -f"
}
Write-Host "=========================================="

switch ($mode) {
    "1" {
        Write-Host "Tarayıcı adresi: http://localhost:$port"
        if ($bindHost -eq "0.0.0.0") {
            Write-Host "Yerel ağ erişimi açık (bu bilgisayarın yerel IP'si:$port)."
        }
    }
    "2" {
        Write-Host "Uygulama yalnızca yerel arayüzde dinliyor: http://127.0.0.1:$port"
        Write-Host ""
        Write-Host "Kendi proxy'niz için yönlendirme hedefi:"
        Write-Host "  - Nginx:              proxy_pass http://127.0.0.1:$port;"
        Write-Host "  - Cloudflare Tunnel:  http://127.0.0.1:$port"
        Write-Host "  - Caddy:              reverse_proxy 127.0.0.1:$port"
    }
    "3" {
        Write-Host "Alan adınızın A kaydını bu sunucunun IP adresine yönlendirin."
        Write-Host "80 ve 443 portları açıksa SSL otomatik alınacaktır:"
        Write-Host "  https://$domain"
    }
}
Write-Host ""
Write-Host "İlk girişte yönetici (Admin) hesabınızı oluşturabilirsiniz."
