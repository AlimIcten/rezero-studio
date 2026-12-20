# Güvenlik Politikası

## Desteklenen Sürümler

| Sürüm | Destek |
|---|---|
| `main` (en güncel) | Destekleniyor |

## Güvenlik Açığı Bildirme

Lütfen güvenlik açıklarını herkese açık Issue olarak **bildirmeyin**. Bunun yerine GitHub üzerinden **Private Vulnerability Reporting** özelliğini kullanın:

- https://github.com/AlimIcten/rezero-studio/security/advisories/new

Raporunuzda mümkünse şunları ekleyin:
- Etkilenen uç nokta, dosya veya bileşen
- Yeniden üretme adımları
- Olası etki değerlendirmesi

## Self-Host Güvenlik Önerileri

- Uygulamayı internete açarken HTTPS (Nginx, Caddy veya Cloudflare) arkasında çalıştırın ve `.env` içinde `COOKIE_SECURE=true` ayarlayın.
- `data/.secret_key`, `data/studio.db` ve `.env` dosyalarını asla git deposuna eklemeyin.
- WordPress bağlantısı için yalnızca özel olarak üretilmiş **Application Password** kullanın; normal WP yönetici şifrenizi kullanmayın.
