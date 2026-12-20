# Re:Zero Studio

[![CI](https://github.com/AlimIcten/rezero-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/AlimIcten/rezero-studio/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![React 19 + TypeScript](https://img.shields.io/badge/Frontend-React%2019%20%2B%20TS-61DAFB?logo=react&logoColor=black)
![Docker Ready](https://img.shields.io/badge/Self--Host-Docker%20Compose-2496ED?logo=docker&logoColor=white)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

`rezeroturkce.com` çevirmenleri, editörleri ve site sahipleri için geliştirilmiş, kendi sunucunuzda veya bilgisayarınızda barındırabileceğiniz (self-host) web tabanlı Japonca → Türkçe Re:Zero çeviri ve editörlük stüdyosu.

---

## Özellikler

- **Otomatik Kısım & Bölüm Seçimi (Syosetu JP):** Bölüm linki aramadan Kısım (`Arc 1–10`) ve Bölüm No (`0`, `11.5`, `20`, `75B`...) seçerek Syosetu'dan otomatik çekme veya manuel Japonca metin yapıştırma.
- **Bağlam Farkındalıklı Gemini Çeviri Motoru:** `1.447` Japonca tohum sözlük, `131` karakter sesi profili, önceki 3 Türkçe + sonraki 2 Japonca bağlam penceresi, yabancı alfabe sızıntı QA yeniden denemesi, konuşma tırnağı koruması, canlı ilerleme (SSE), durdurma ve kaldığı yerden devam.
- **Kesintisiz Okuma Sayfası Editörü:** Paragraf kutuları olmadan `rezeroturkce.com` okuma akışı, daraltılabilir bağımsız sol menü, isteğe bağlı `JP` orijinal görünümü, düzenlenebilir bölüm başlığı, optimistik çakışma koruması (`409` diff modalı) ve kelime bazlı revizyon geçmişi (`Geri Al`).
- **Sol Dış Marjda Tekil Konuşmacı Önerisi (AI):** Çeviri sonrası karakter hafızalı ve kısa isim kurallı (`Crusch`, `Subaru`, `Beatrice`, `Beyaz Koç`...) AI önerileri üretilir; her konuşma satırı sol dış marjdaki `✓ ✕ ✎` ikonlarıyla **tek tek** onaylanır, değiştirilir veya reddedilir.
- **Vurgulu & Düzenlenebilir Sözlük:** Çeviride eşleşen sözlük terimleri metinde mat vurguyla görünür; tıklanarak onaylanabilir veya düzenlenip bölüme uygulanabilir.
- **`rezeroturkce.com` Uyumlu Çıktı:** WordPress Gutenberg blok HTML'i (`wp:paragraph`, `wp:image` + `Görsel Sahibi`, `△▼△▼△▼△`, satır içi `Ç.N.`, bölüm sonu `#` notları) tek tıkla kopyalama, UTF-8 `.html` indirme ve isteğe bağlı WordPress REST API ile doğrudan **Taslak (Draft)** gönderme.
- **Ekip, Roller & Hibrit API Havuzu:** `Admin` ve `Çevirmen` rolleri, tek kullanımlık davet bağlantıları, ortak ekip havuzu + kişisel Gemini API anahtarları, **Güncel Free-Tier Modelleri Otomatik Bul (İlk 8)** aracı, hız/kota performans çubukları ve 4 mat karakter teması (`Emilia`, `Rem`, `Beatrice`, `Subaru`).

---

## Ekran Görüntüleri

### Okuma Sayfası Editörü (Konuşmacı Onayı, Sözlük Vurgusu & Çevirmen Notları)
![Okuma Sayfası Editörü](docs/screenshots/editor.png)

### Yeni Bölüm Çevir (Otomatik Syosetu Kısım & Bölüm Seçici)
![Yeni Bölüm Çevir](docs/screenshots/translate.png)

### WordPress Gutenberg Çıktısı (`rezeroturkce.com` Formatı)
![WordPress Gutenberg Çıktısı](docs/screenshots/gutenberg-export.png)

### Sözlük Yönetimi & Ayarlar
| Sözlük (1.447 Terim) | Ayarlar, Temalar & Performans Çubukları |
|---|---|
| ![Sözlük](docs/screenshots/glossary.png) | ![Ayarlar](docs/screenshots/settings.png) |

---

## Ücretsiz Gemini API (Free Tier) Model ve Performans Tavsiyesi

> [!TIP]
> **Free Tier Kota Notu:** `gemini-4-hydrogen` ve `gemini-4-helium` gibi en üst yeni nesil modellerin ücretsiz seviyedeki (Free Tier) günlük istek limitleri oldukça sınırlıdır; uzun bir bölümü tek başına bitirmeden günlük limitleri dolabilir.
>
> - **Ücretsiz API ile kesintisiz ve hızlı çeviri için** `Ayarlar → Gemini Model Sırası` bölümünden **`gemini-3.5-flash-lite`** veya **`gemini-3.1-flash-lite`** modellerini üst sıralara (`↑`) almanız tavsiye edilir.
> - **Ayarlar → Çeviri & Performans Ayarları** bölümünden **Düşünme (Thinking)** seviyesini **`Düşük (LOW)`** veya **`Minimal`** tutarak hızı 3–4 kat artırabilir; **Grup Karakter Sınırını** (`1.500 – 10.000` krk) ihtiyacınıza göre kaydırarak hız/kota dengesini ayarlayabilirsiniz (özetleme veya atlama görürseniz küçültün).
> - Yeni Gemini modelleri çıktığında `Ayarlar → Güncel Free-Tier Modelleri Bul (İlk 8)` düğmesiyle aktif modelleri otomatik tarayıp güncelleyebilirsiniz.

---

## Teknoloji Yığını

- **Backend:** Python 3.12+, FastAPI, Uvicorn, SQLAlchemy 2 (SQLite WAL), Cryptography (Fernet), PyJWT, Bcrypt, HTTPX, BeautifulSoup4
- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS v4, Lucide Icons
- **Paketleme:** Multi-stage `Dockerfile` (non-root) + `docker-compose.yml`

---

## Kurulum

### 1. Tek Komutla Etkileşimli Kurulum Sihirbazı (Önerilen)

Kurulum sihirbazı Docker'ı kontrol eder; yerel bilgisayar, kendi proxy'niz (Nginx / Cloudflare Tunnel / mevcut Caddy) veya dahili otomatik HTTPS (Caddy) seçeneklerinden birini seçmenizi ister ve `.env` dosyasını otomatik oluşturup uygulamayı başlatır:

**Linux / macOS:**
```bash
bash install.sh
```

**Windows (PowerShell):**
```powershell
.\install.ps1
```

### 2. Manuel Docker Compose

```bash
cp .env.example .env
docker compose up -d --build
```

Tarayıcıdan `http://localhost:8000` adresini açıp ilk **Admin** hesabını oluşturun. Tüm kalıcı veriler (SQLite veritabanı, yüklenen görseller, otomatik üretilen `.secret_key`) `./data` klasöründe saklanır.

### 3. Docker Olmadan Yerel Çalıştırma (Linux / macOS / Windows)

```bash
# 1. Frontend derle
cd frontend && npm ci && npm run build && cd ..

# 2. Backend kur ve başlat
cd backend
python3 -m venv .venv
# Linux / macOS:
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
# Windows (PowerShell):
# .venv\Scripts\pip install -r requirements.txt
# .venv\Scripts\uvicorn app.main:app --host 0.0.0.0 --port 8000
```

---

## Ortam Değişkenleri

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `APP_SECRET_KEY` | *(otomatik üretilir)* | API anahtarlarını ve oturum token'larını şifreleyen ana anahtar; boş bırakılırsa `data/.secret_key` dosyasına otomatik oluşturulur. |
| `COOKIE_SECURE` | `false` | Uygulama HTTPS (Nginx / Caddy / Cloudflare) arkasında çalışıyorsa `true` yapın. |
| `BIND_HOST` | `127.0.0.1` | Docker Compose dinleme arayüzü (`127.0.0.1` yerel/proxy arkası, `0.0.0.0` yerel ağ erişimi). |
| `PORT` | `8000` | Docker Compose dış erişim portu. |
| `DATA_DIR` | `./data` | SQLite veritabanı, yüklenen görseller ve `.secret_key` dizini. |
| `DATABASE_URL` | `sqlite:///.../studio.db` | Özel SQLAlchemy veritabanı bağlantı adresi. |
| `ACCESS_TOKEN_TTL_HOURS` | `168` | Oturum çerezi geçerlilik süresi (saat). |

---

## Testleri Çalıştırma

```bash
# Backend test paketi
PYTHONPATH=backend backend/.venv/bin/pytest backend/tests -v

# Frontend tip kontrolü ve derleme
npm --prefix frontend run build
```

---

## Proje Yapısı

```text
rezero-studio/
├── backend/
│   ├── app/
│   │   ├── engine/       # Syosetu kazıyıcı, Gemini istemcisi, QA, karakter sesleri
│   │   ├── routers/      # Auth, kullanıcılar, API anahtarları, bölümler, editör, sözlük, yayın
│   │   ├── services/     # Çeviri işi (SSE), konuşmacı etiketleyici, Gutenberg, WP, model keşfi
│   │   └── seeds/        # 1.447 JP sözlük & varsayılan model yükleyici
│   ├── seeds/            # glossary.json, character_voices.json
│   └── tests/            # pytest + FastAPI TestClient paketi
├── frontend/             # React 19 + TypeScript + Tailwind SPA (4 mat tema)
├── docs/                 # Tasarım belgesi ve uygulama planı
├── Dockerfile
└── docker-compose.yml
```

---

## Katkı ve Güvenlik

- Katkı süreci için [CONTRIBUTING.md](CONTRIBUTING.md) dosyasına bakın.
- Güvenlik açıklarını bildirmek için [SECURITY.md](SECURITY.md) kılavuzunu izleyin.
- **Lisans:** [GNU General Public License v3.0 (GPL-3.0)](LICENSE) altında lisanslanmıştır.
