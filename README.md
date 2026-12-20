# Re:Zero Studio

`rezeroturkce.com` çevirmenleri, editörleri ve site sahipleri için geliştirilmiş, self-host edilebilir web tabanlı çeviri ve editörlük stüdyosu.

## Özellikler
- **Otomatik Kısım & Bölüm Seçimi (Syosetu JP):** Link yapıştırmadan Kısım (`Arc 1–10`) ve Bölüm No (`0`, `11.5`, `20`, `75B`...) seçerek Syosetu'dan otomatik çekme veya manuel Japonca metin yapıştırma.
- **Bağlam Farkındalıklı Gemini Çeviri Motoru:** `1.447` Japonca tohum sözlük, `131` karakter sesi, önceki 3 Türkçe + sonraki 2 Japonca bağlam penceresi, Japonca/Korece/Kiril/yabancı alfabe sızıntı QA yeniden denemesi, konuşma tırnağı koruması, canlı ilerleme (SSE), durdurma ve kaldığı yerden devam.
- **Kesintisiz Okuma Sayfası Editörü:** Paragraf kutuları olmadan `rezeroturkce.com` okuma akışı, daraltılabilir bağımsız sol menü, isteğe bağlı `JP` kaynak görünümü, düzenlenebilir bölüm başlığı, optimistik çakışma koruması (409 diff modalı) ve kelime bazlı revizyon geçmişi (`Geri Al`).
- **Sol Dış Marjda Tekil Konuşmacı Önerisi (AI):** Çeviri sonrası karakter hafızalı ve kısa isim kurallı (`Crusch`, `Subaru`, `Beatrice`, `Beyaz Koç`...) AI önerileri üretilir; her konuşma satırı sol dış marjdaki `✓ ✕ ✎` ikonlarıyla **tek tek** onaylanır, değiştirilir veya reddedilir.
- **Vurgulu & Düzenlenebilir Sözlük:** Çeviride eşleşen sözlük terimleri metinde mat vurguyla görünür; tıklanarak onaylanabilir veya düzenlenip bölüme uygulanabilir.
- **`rezeroturkce.com` Uyumlu Çıktı:** WordPress Gutenberg blok HTML'i (`wp:paragraph`, `wp:image` + `Görsel Sahibi`, `△▼△▼△▼△`, satır içi `Ç.N.`, bölüm sonu `#` notları) tek tıkla kopyalama, UTF-8 `.html` indirme ve isteğe bağlı WordPress REST API ile doğrudan **Taslak (Draft)** gönderme.
- **Ekip, Roller & Hibrit API Havuzu:** `Admin`, `Editör` ve `Çevirmen` rolleri, tek kullanımlık davet linkleri, ortak ekip havuzu + kişisel Gemini API anahtarları, **Güncel Free-Tier Modelleri Otomatik Keşfet (İlk 8)** aracı, hız/kota performans çubukları ve 4 mat karakter teması (`Emilia`, `Rem`, `Beatrice`, `Subaru`).

---

## Ücretsiz Gemini API (Free Tier) Model ve Performans Tavsiyesi

> [!TIP]
> **Free Tier Kota Notu:** `gemini-4-hydrogen` ve `gemini-4-helium` gibi en üst yeni nesil modellerin ücretsiz seviyedeki (Free Tier) günlük istek limitleri oldukça sınırlıdır; uzun bir bölümü tek başına bitirmeden günlük limitleri dolabilir.
>
> - **Ücretsiz API ile sorunsuz ve hızlı çeviri için** `Ayarlar → Gemini Model Sırası` bölümünden **`gemini-3.5-flash-lite`** veya **`gemini-3.1-flash-lite`** modellerini üst sıralara (`↑`) almanız tavsiye edilir.
> - **Ayarlar → Çeviri & Performans Ayarları** bölümünden **Düşünme (Thinking)** seviyesini **`Düşük (LOW)`** veya **`Minimal`** tutarak hızı 3–4 kat artırabilir; **Grup Karakter Sınırını** (`1.500 – 10.000` krk) ihtiyacınıza göre kaydırarak hız/kota dengesini ayarlayabilirsiniz (özetleme/atlama görürseniz küçültün).
> - Yeni Gemini modelleri çıktığında `Ayarlar → Güncel Free-Tier Modelleri Bul (İlk 8)` düğmesiyle aktif modelleri otomatik tarayıp güncelleyebilirsiniz.

---

## Hızlı Kurulum (Docker Compose — Önerilen)

```bash
cp .env.example .env
docker compose up -d --build
```

Tarayıcıdan `http://sunucu-adresi:8000` adresini açıp ilk **Admin** hesabını oluşturun. Tüm kalıcı veriler (SQLite veritabanı, yüklenen görseller, şifreleme anahtarı) `./data` klasöründe saklanır.

## Evde Sunucu Olmadan Sunucuyu Simüle Etme

1. **Yerel Docker Testi (Aynı ağdaki telefon/PC'den erişim):**
   - `docker compose up -d --build` ile gerçek sunucu konteynerini kendi bilgisayarınızda başlatın.
   - Aynı Wi-Fi'daki telefonunuzdan `http://<bilgisayar-yerel-ip>:8000` adresine girip ekip kullanımını ve mobil arayüzü test edebilirsiniz.
2. **Dış Dünyadan Ekipçe Ücretsiz Test (Cloudflare Tunnel):**
   - Port açmadan ve sunucu kiralamadan geçici bir HTTPS adresle başka şehirdeki çevirmenlere açmak için:
     ```bash
     cloudflared tunnel --url http://localhost:8000
     ```
   - Verdiği `https://....trycloudflare.com` adresini ekip arkadaşlarınızla paylaşıp gerçek sunucudaymış gibi test edebilirsiniz.

## Docker Olmadan Yerel Çalıştırma

```bash
# 1. Frontend derle
cd frontend && npm install && npm run build && cd ..

# 2. Backend başlat
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

## Testleri Çalıştırma

```bash
PYTHONPATH=backend backend/.venv/bin/pytest backend/tests -v
```
