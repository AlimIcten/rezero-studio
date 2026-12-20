# Re:Zero Studio — Tasarım Belgesi

**Tarih:** 20 Aralık 2026  
**Proje Klasörü:** `rezero-studio/` (mevcut `ReZero_APKv3` deposundan tamamen bağımsız; ileride ayrı GitHub deposu olarak yayımlanacak)  
**Durum:** Onaylandı

---

## 1. Amaç ve Neden

Witch Cult Translations (WCT) sitesinin kapanmasıyla `rezeroturkce.com` çeviri ekibi İngilizce ara kaynağını kaybetti. Ekibin artık Japonca orijinal Web Novel kaynağından (Syosetu) doğrudan çalışması gerekiyor.

**Re:Zero Studio**, son kullanıcıya yönelik bir okuyucu/EPUB uygulaması **değildir**. Çevirmenler, editörler ve site sahipleri için tasarlanmış, self-host edilebilir bir **web çeviri ve editörlük stüdyosudur**:

1. Mevcut `ReZero_APKv3` uygulamasındaki kanıtlanmış **Syosetu kazıyıcı + Gemini çeviri + 3.004 terimlik sözlük + 131 karakter sesi + Türkçe QA** motorunu kullanır.
2. Bölümleri otomatik yayınlamak yerine insan editörün elinden geçecek **paragraf tabanlı düzenlenebilir bir çalışma alanına** alır.
3. WCT'nin önceden eklediği ancak Japonca kaynakta bulunmayan **konuşmacı isimlerini** (`Subaru: "..."`) çeviri sonrası ayrı bir AI geçişiyle **her konuşma satırı için bağımsız öneri** olarak üretir; editör her konuşmayı tek tek onaylar, değiştirir veya reddeder.
4. Sözlükten çeviriye giren terimleri metin içinde **vurgulu** göstererek 3.004 terimlik otomatik sözlüğün insan eliyle denetlenip iyileştirilmesini sağlar.
5. Bölüm aralarına **görsel (çizer kaynak linkiyle), sahne ayırıcı ve çevirmen notu** eklemeye izin verir ve çıktıyı **`rezeroturkce.com` (WordPress + Gutenberg)** formatında doğrudan yayınlanabilir biçimde üretir.

---

## 2. Hedefler, Hedef Dışı Olanlar ve Başarısızlık Kriterleri

### Hedefler
- **Tek komutla self-host:** Herhangi bir Linux sunucu / VPS / yerel makinede `docker compose up -d` (veya tek Python komutu) ile ekstra veritabanı/kuyruk kurulumu olmadan çalışmak.
- **Cihaz bağımsız erişim:** Hem masaüstü hem mobil tarayıcılarda sade, mat ve rahat düzenleme deneyimi.
- **`rezeroturkce.com` %100 format uyumu:** Gutenberg blok HTML'i (`wp:paragraph`, `wp:image`, `△▼△▼△▼△`, `<strong>Konuşmacı:</strong> “...”`, `Ç.N.`) kopyalama/indirme ve isteğe bağlı WordPress REST API ile doğrudan "Taslak (Draft)" gönderme.
- **Şeffaf ekip çalışması:** `Admin / Editör / Çevirmen` rolleri, bölüm durum akışı, paragraf bazlı revizyon geçmişi (diff), düzenleme çakışma koruması ve hibrit API anahtarı havuzu.
- **İzolasyon:** Tüm kod, bağımlılıklar ve veriler `rezero-studio/` altında kalır; mevcut `ReZero_APKv3` dosyalarına dokunulmaz.

### Hedef Dışı Olanlar (Non-Goals)
- Son kullanıcı okuma portalı, EPUB/Omnibus üretimi, okuma ilerleme takibi veya Android APK paketleme.
- WCT kaynak desteği (WCT kapandığı için yalnız **Syosetu (JP)** ve manuel Japonca metin yapıştırma desteklenir).
- Google Docs benzeri eşzamanlı gerçek zamanlı (CRDT/OT) çoklu imleç düzenleme (bunun yerine bölüm/blok kilidi + optimistik sürüm kontrolü + diff geçmişi yeterlidir).
- Açık kullanıcı kaydı (ekip aracı olduğu için yalnız Admin kullanıcı/davet oluşturur).
- WordPress'e doğrudan "Yayında (Publish)" gönderme (insan onayı gereği WP entegrasyonu yalnız **Taslak / Draft** oluşturur veya günceller).

### Başarısızlık Kriterleri (Anti-Goals)
- Bir konuşmacıyı onaylamanın bölümdeki diğer konuşmaları topluca onaylaması.
- Çıktı HTML'inin WordPress Gutenberg kod editörüne yapıştırıldığında bozulması veya `rezeroturkce.com` stilinden sapması.
- İki editör aynı bölümü açtığında birinin diğerinin düzenlemesini sessizce ezmesi.
- API anahtarlarının veya WordPress uygulama şifresinin tarayıcıya/loglara düz metin sızması.
- Parlak, göz yoran, aşırı animasyonlu veya mobilde kullanılamaz bir arayüz.

---

## 3. Mimari Yaklaşımlar ve Seçilen Karar

| Yaklaşım | Özet | Trade-off | Karar |
|---|---|---|---|
| **1. FastAPI + React (Vite/Tailwind) + SQLite WAL + Docker Compose** | FastAPI hem API'yi hem derlenmiş React arayüzünü tek porttan sunar; mevcut Python çeviri motoru doğrudan entegre olur; sıfır kurulumlu SQLite WAL + yerel `data/uploads/`. | Geliştirmede Node.js build gerekir (self-host Docker imajında hazır). 300+ paragraflık editör, satır içi sözlük vurgusu, tek tek konuşmacı onayı ve diff çok akıcı; kurulum tek komut. | **Seçildi** |
| **2. FastAPI + Jinja2 + HTMX + Alpine.js + SQLite** | Tek dil (Python), frontend build yok. | Yoğun paragraf içi sözlük popover'ları, yüzlerce bağımsız konuşma onay state'i ve diff arayüzü HTMX'te karmaşıklaşır ve mobilde hantallaşır. | Elendi |
| **3. FastAPI + Next.js + PostgreSQL + Redis/Celery** | Çok servisli dağıtık kurulum. | 5–30 kişilik gönüllü çeviri ekibinin self-host etmesi için aşırı ağır (3–4 servis, yüksek RAM/bakım yükü). | Elendi |

---

## 4. Sistem Mimarisi ve Klasör Yapısı

```text
rezero-studio/
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI giriş noktası, statik SPA sunumu, yaşam döngüsü
│   │   ├── config.py            # Ortam değişkenleri (APP_SECRET_KEY, DATA_DIR vb.)
│   │   ├── db.py                # SQLite WAL bağlantısı, SQLAlchemy/migrasyon
│   │   ├── models.py            # Veritabanı tabloları
│   │   ├── schemas.py           # Pydantic istek/yanıt şemaları
│   │   ├── security.py          # Argon2/bcrypt parola, HttpOnly JWT oturum, Fernet şifreleme
│   │   ├── deps.py              # Rol/yetki kontrol bağımlılıkları (Admin/Editor/Translator)
│   │   ├── routers/
│   │   │   ├── auth.py          # Bootstrap kurulum, giriş/çıkış, davetle kayıt, profil
│   │   │   ├── users.py         # Admin kullanıcı & davet yönetimi
│   │   │   ├── api_keys.py      # Ortak havuz (Admin) + kişisel anahtar + model sırası
│   │   │   ├── chapters.py      # Syosetu TOC/çekme, bölüm listesi, durum, kilit, çeviri SSE
│   │   │   ├── editor.py        # Blok CRUD, sıralama, konuşmacı onayı, revizyon diff, görsel yükleme
│   │   │   ├── glossary.py      # 3.004+ terim arama, onaylama, düzenleme, JSON içe/dışa aktarım
│   │   │   └── publish.py       # Gutenberg HTML export + isteğe bağlı WP REST API Draft gönderimi
│   │   ├── services/
│   │   │   ├── translation_job.py   # Arka plan çeviri & SSE yayın yöneticisi, iptal/devam
│   │   │   ├── speaker_tagger.py    # Çeviri sonrası konuşmacı önerisi AI geçişi
│   │   │   ├── gutenberg.py         # rezeroturkce.com uyumlu Gutenberg blok üretici
│   │   │   └── wordpress.py         # İsteğe bağlı WP REST API (medya + taslak) istemcisi
│   │   └── engine/              # ReZero_APKv3/src'den kopyalanıp web için sadeleştirilmiş çekirdek
│   │       ├── scraper.py           # SyosetuScraper + başlık temizleme
│   │       ├── translator.py        # GeminiTranslator (paragraf bazlı glossary match metadata'lı)
│   │       ├── glossary.py          # Glossary (SQLite + 3.004 terim tohumu uyumlu)
│   │       ├── character_voices.py  # 131 karakter sesi profili
│   │       ├── translation_qa.py    # Türkçe noktalama, CJK/EN sızıntı QA
│   │       ├── gemini_client.py     # HTTP/JSON Gemini istemcisi
│   │       └── api_manager.py       # Çoklu anahtar rotasyonu ve hız sınırı
│   ├── seeds/
│   │   ├── glossary.json        # ReZero_APKv3'ten kopyalanan 3.004 terimlik başlangıç sözlüğü
│   │   └── character_voices.json # 131 karakter sesi başlangıç verisi
│   ├── tests/                   # pytest + FastAPI TestClient test paketi
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── theme/               # 4 mat tema (Emilia, Rem, Beatrice, Subaru) CSS değişkenleri
│   │   ├── api/                 # Fetch + SSE istemci katmanı
│   │   ├── pages/               # Login/Setup, Chapters, Translate, Editor, Glossary, Settings
│   │   └── components/          # BlockEditor, GlossaryPopover, SpeakerBar, DiffDrawer, ExportModal
│   ├── package.json
│   └── vite.config.ts
├── docs/specs/
├── Dockerfile                   # Multi-stage: Node build → Python slim runtime
├── docker-compose.yml           # Tek servis, ./data:/app/data volume
├── .env.example
└── README.md
```

---

## 5. Veri Modeli (SQLite — WAL Modu)

1. **`users`**: `id`, `username` (unique), `display_name`, `password_hash`, `role` (`admin | editor | translator`), `is_active`, `preferred_theme` (`emilia | rem | beatrice | subaru`), `use_personal_keys_first` (bool), `created_at`.
2. **`invites`**: `id`, `token_hash` (unique), `role`, `created_by`, `expires_at`, `used_by`, `used_at`.
3. **`api_keys`**: `id`, `scope` (`shared | personal`), `owner_user_id` (nullable for shared), `label`, `encrypted_key` (Fernet), `key_masked` (ör. `AIza...9f2K`), `is_active`, `rpm_limit`, `daily_used`, `last_error`, `created_at`.
4. **`model_configs`**: `id`, `model_name`, `priority` (int), `rpm_limit`, `is_enabled`. (Mevcut uygulamadaki varsayılan Gemini model sırasıyla tohumlanır.)
5. **`chapters`**: `id`, `arc_number` (int/nullable), `chapter_key` (text — `0`, `11.5`, `75B` destekli), `source_url`, `source_title_jp`, `title_tr`, `status` (`draft | translating | translated | in_review | ready | published`), `translation_progress` (int), `total_paragraphs` (int), `translator_id`, `wp_post_id` (nullable), `wp_post_url` (nullable), `locked_by` (nullable user_id), `locked_at`, `created_at`, `updated_at`.
6. **`chapter_blocks`**: `id`, `chapter_id`, `position` (float veya sıralı int), `block_type` (`paragraph | scene_break | image | translator_note`), `source_jp` (text), `translated_tr` (text — güvenli hafif Markdown alt kümesi: `**kalın**`, `*italik*`, `__altı çizili__`), `is_dialogue` (bool), `speaker_name` (text, onaylanan/atanan nihai isim), `speaker_status` (`none | pending | approved | rejected`), `speaker_suggestion_json` (`{"speaker": "Subaru", "confidence": 0.92, "reason": "..."}`), `glossary_matches_json` (`[{"term_id": 12, "jp": "...", "tr": "...", "match_type": "preprocess|context"}]`), `image_url`, `image_local_path`, `image_credit_url`, `image_credit_label` (varsayılan `"Görsel Sahibi"`), `image_alt`, `note_style` (`inline | footer`), `version` (int, optimistik kilit), `updated_by`, `updated_at`.
7. **`block_revisions`**: `id`, `chapter_id`, `block_id`, `user_id`, `action` (`edit_text | approve_speaker | change_speaker | reject_speaker | insert_block | delete_block | restore`), `old_text`, `new_text`, `old_speaker`, `new_speaker`, `created_at`.
8. **`glossary_terms`**: `id`, `jp_term` (unique), `tr_term`, `category`, `status` (`unverified | verified | edited`), `notes`, `source` (`seed | manual | auto`), `updated_by`, `updated_at`. *(Karar: `ReZero_APKv3/glossary.json` içindeki 3.004 terimin 1.557'si eski İngilizce WCT anahtarı olduğundan, ekibin inceleme kuyruğunu şişirmemek için yalnız **1.447 Japonca anahtar** tohumlanır; Syosetu çevirilerinde yalnız Japonca anahtarlar eşleşir.)*
9. **`app_settings`**: `key` (PK), `value_plain` / `value_encrypted` — WordPress site URL, WP kullanıcı adı, şifreli WP Application Password, varsayılan WP kategori/etiket ID'leri.

---

## 6. Çekirdek İş Akışları

### 6.1. Bölüm Çekme ve Çeviri Motoru
- Kullanıcı **Syosetu URL'si** yapıştırabilir, **Syosetu Fihristinden (TOC)** bölüm seçebilir veya ham Japonca metin yapıştırabilir.
- Çeviri arka plan görevinde (`asyncio` / thread havuzu) çalışır; ilerleme, canlı log ve tamamlanan paragraflar **SSE (Server-Sent Events)** ile tarayıcıya akar.
- **API anahtarı seçimi (Hibrit):** Kullanıcının aktif kişisel anahtarı varsa ve *"Kişisel anahtarımı öncelikle kullan"* açıksa önce kişisel anahtarları dener, kota/hata durumunda ortak ekip havuzuna düşer (veya kullanıcı doğrudan "Ortak Havuz" seçebilir).
- **Kaldığı yerden devam & iptal:** Her tamamlanan batch SQLite'a atomik yazılır; iptal veya kopma sonrası yalnız çevrilmemiş paragraflardan devam edilir.
- **Sözlük eşleşme kaydı:** `Glossary` motoru her paragrafta hem `pre_process` hem `context` eşleşmelerini `(term_id, jp, tr, match_type)` olarak `chapter_blocks.glossary_matches_json` alanına kaydeder.

### 6.2. Konuşmacı Belirleme (Ayrı AI Geçişi & Tekil Onay)
- Bölüm çevrildikten sonra (otomatik veya editörün `"Konuşmacıları Öner"` düğmesiyle) ayrı bir AI geçişi çalışır.
- Yalnız diyalog içeren paragraflar (`“...”` / `"..."` / Japonca `「...」` kaynaklı), çevresindeki anlatım bağlamı ve bölümdeki bilinen karakter listesiyle batch halinde Gemini'ye gönderilir.
- Gemini her diyalog bloğu için bağımsız JSON önerisi döner: `{"block_id": 42, "speaker": "Subaru", "confidence": 0.94, "reason": "Önceki paragrafta Subaru'nun tepkisi"}`.
- **Kesin kural:** Editörde her konuşma bloğunun kendi öneri çubuğu vardır:
  - **`Onayla ✓`**: Yalnız o bloğun `speaker_name`'ini önerilen isim yapar ve `speaker_status = approved` işaretler. Başka hiçbir bloğu etkilemez.
  - **`Değiştir`**: Bölümdeki karakterler, `???` veya serbest metin seçtirir; yalnız o bloğu günceller (`approved`).
  - **`Reddet ✕`**: Öneriyi kapatır, konuşmacı adı eklemez (`rejected`).
- İkili satır içi konuşmalar (`Natsumi: “...” / ???: “...”`) metin içi düzenlemeyle doğal olarak desteklenir.

### 6.3. Paragraf Editörü, Sözlük Vurgulama ve Görsel/Blok Ekleme
- **Metin Biçimi ve Düzenleme Modeli *(Teknik Karar)*:** `translated_tr` düz metin + güvenli hafif Markdown alt kümesi (`**kalın**`, `*italik*`, `__altı çizili__`) olarak saklanır. Her paragraf bloğu varsayılan olarak **okuma/inceleme modunda** (biçimli metin + tıklanabilir mat sözlük vurguları + konuşmacı rozeti) görünür; bloğa tıklayınca sade bir `<textarea>` + hızlı biçim düğmeleri (`B`, `I`, `U`) açılır. İkili konuşmalar (`**Natsumi:** “...” / **???:** “...”`) bu sayede temiz yazılır ve `gutenberg.py` ham HTML'i kaçırarak yalnız bu 3 işareti (`<strong>`, `<em>`, `<u>`) dönüştürür.
- **Sözlük Vurgusu:** Metin içinde `glossary_matches_json` listesindeki Türkçe terimler (ekleri de kapsayan akıllı kelime başı eşleşmesiyle) yumuşak mat bir vurgu/alt çizgiyle görünür.
  - Editör vurgulu kelimeye tıklayınca küçük bir kart (popover) açılır: `JP → TR`, kategori, durum rozeti (`Doğrulanmamış` / `Onaylı`).
  - Karttan tek tıkla **"Terimi Onayla"** (`verified`) veya **"Karşılığı Düzenle"** yapılabilir (düzenlenince hem ana sözlük güncellenir hem kullanıcı isterse bu paragrafta/bölümde eski karşılığı yenisiyle değiştirir).
- **Japonca Orijinal Görünümü:** Üst araç çubuğunda `JP Kaynağı Göster` anahtarı vardır; masaüstünde iki sütun (sol JP, sağ TR), mobilde paragraf üstünde katlanabilir şerit olarak görünür.
- **Blok Ekleme:** Her bloğun arasında ince `+` menüsü bulunur:
  - **Görsel Ekle:** Dosya yükleme (`webp/png/jpg`, boyut/MIME doğrulamalı) veya harici görsel URL + `Görsel Sahibi` linki + alt metin.
  - **Sahne Ayırıcı Ekle:** `△▼△▼△▼△` bloğu.
  - **Çevirmen Notu Ekle:** Satır içi `Ç.N.` veya bölüm sonu `# ...` bloğu.
- **Ekip Geçmişi & Çakışma Koruması:**
  - Her blok kaydı `block_revisions` tablosuna eski/yeni metni ve kullanıcıyı yazar. Editördeki **"Geçmiş"** çekmecesi bölümdeki tüm değişiklikleri kronolojik ve kelime bazlı renkli diff olarak gösterir (isterse tek tıkla geri alınabilir).
  - Bir kullanıcı bölümü açtığında yumuşak kilit (`locked_by`, 2 dk heartbeat) alır; başka bir kullanıcı aynı bölümü açarsa üstte *"Bu bölümü şu an [Kullanıcı] düzenliyor"* uyarısı görür. Ayrıca her blok kaydı `version` kontrolü yapar; eski sürümden kayıt gelirse sessizce ezmez, çakışmayı bildirir.

### 6.4. Çıktı ve Yayınlama (`rezeroturkce.com` Uyumlu)
`gutenberg.py` servisi onaylanmış blokları doğrudan WordPress Gutenberg blok HTML'ine dönüştürür:
- **Düz paragraf:**
  ```html
  <!-- wp:paragraph -->
  <p>...</p>
  <!-- /wp:paragraph -->
  ```
- **Onaylı konuşmacılı paragraf** (tipografik çift tırnak `“...”` ile):
  ```html
  <!-- wp:paragraph -->
  <p><strong>Subaru:</strong> “...”</p>
  <!-- /wp:paragraph -->
  ```
- **Sahne ayırıcı:**
  ```html
  <!-- wp:paragraph {"align":"center"} -->
  <p class="has-text-align-center">△▼△▼△▼△</p>
  <!-- /wp:paragraph -->
  ```
- **Görsel bloğu:**
  ```html
  <!-- wp:image {"align":"center","sizeSlug":"large"} -->
  <figure class="wp-block-image aligncenter size-large"><img src="..." alt="..."/><figcaption class="wp-element-caption"><a href="...">Görsel Sahibi</a></figcaption></figure>
  <!-- /wp:image -->
  ```
- **Çevirmen Notları:**
  - Satır içi: `<!-- wp:paragraph --><p><em>(<strong>Ç.N:</strong> ...)</em></p><!-- /wp:paragraph -->`
  - Bölüm sonu: `<!-- wp:paragraph --><p># ...</p><!-- /wp:paragraph -->`

**Aktarım Seçenekleri:**
1. **Gutenberg HTML Kopyala / `.html` İndir** (her zaman aktif) + **`rezeroturkce.com` Okuyucu Önizlemesi**.
   - **Yerel Görsel Kuralı *(Teknik Karar)*:** Görsel harici/WP URL'si ile eklendiyse HTML içinde doğrudan o URL yer alır. Görsel yerel dosya olarak yüklendiyse ve kullanıcı WP API kullanmadan manuel kopyala/indir yapıyorsa, Studio'nun özel sunucu adresine kırık link basılmaz: HTML'de açık bir yer tutucu (`<!-- YEREL_GORSEL: dosya.webp -->` / `src="YUKLENECEK_GORSEL_dosya.webp"`) yer alır ve dışa aktarma penceresinde uyarı + yerel görselleri indirme bağlantısı sunulur. WP Taslak Gönder kullanıldığında ise bu görseller otomatik WP Medya'ya yüklenip gerçek WP URL'si ile değiştirilir.
2. **WordPress'e Taslak Gönder (Opsiyonel — Admin/yetkili):** Admin ayarlardan WP site URL + kullanıcı adı + Application Password tanımladıysa, yerel yüklenen görselleri önce `/wp-json/wp/v2/media` ucuna yükler, dönen medya URL/ID'sini görsel bloklarına yazar ve `/wp-json/wp/v2/posts` üzerinden `status: "draft"` oluşturur (bölüm daha önce gönderildiyse mevcut `wp_post_id` taslağını günceller). Yalnız Admin'in kaydettiği HTTPS URL'ye bağlanır (SSRF koruması).

---

## 7. Yetkilendirme, Güvenlik ve Self-Host

| İşlem | Admin | Editör | Çevirmen |
|---|:---:|:---:|:---:|
| Kullanıcı & davet yönetimi | ✓ | — | — |
| Ortak API havuzu & model sırası | ✓ | — | — |
| Kişisel API anahtarı ekleme | ✓ | ✓ | ✓ |
| WordPress bağlantı ayarları | ✓ | — | — |
| Syosetu'dan bölüm çekip çevirme | ✓ | ✓ | ✓ |
| Bölüm metni, konuşmacı, görsel, Ç.N. düzenleme | ✓ | ✓ | ✓ |
| Bölüm durumunu "Yayına Hazır" yapma | ✓ | ✓ | — |
| Gutenberg HTML kopyala / indir | ✓ | ✓ | ✓ |
| WordPress'e Taslak gönderme | ✓ | ✓ | — |
| Sözlük düzenleme / onaylama | ✓ | ✓ | ✓ |
| Sözlük terimi silme / toplu içe aktarma | ✓ | — | — |
| Bölüm silme | ✓ | — | — |

- **İlk Kurulum (Bootstrap):** Veritabanında hiç kullanıcı yokken ilk açılışta `/setup` ekranı yalnız bir kez açılır ve ilk **Admin** hesabı oluşturulur (veya `.env` üzerinden `INITIAL_ADMIN_*` verilebilir).
- **Sır Güvenliği:** Tüm API anahtarları ve WP Application Password `APP_SECRET_KEY` (yoksa ilk başlangıçta `data/.secret_key` olarak otomatik üretilen 32 baytlık Fernet anahtarı) ile şifrelenir. İstemciye yalnız maskeli özet döner.
- **Oturum:** `HttpOnly`, `SameSite=Lax` çerez içinde imzalı JWT; CSRF koruması için state değiştiren isteklerde özel başlık/origin kontrolü.

---

## 8. Arayüz ve Mat Renk Temaları

`ReZero_APKv3` içindeki 4 mat karakter teması (`EMTTheme.kt`) birebir CSS değişkenlerine aktarılır:
- **Emilia** — Mat Lavanta & Buz (`#15141B` / `#1E1C26` / `#A698D9`)
- **Rem** — Mat Gece Mavisi (`#14181F` / `#1C222C` / `#7FAFD4`)
- **Beatrice** — Mat Parşömen Sepya — Açık Tema (`#EFEAE0` / `#E5DFD3` / `#8C5A2B`)
- **Subaru** — Mat Grafit & Kehribar (`#171619` / `#201E23` / `#D99866`)

**5 Ana Ekran (Sade, Masaüstü + Mobil Duyarlı):**
1. **Bölümler (Ana Ekran):** Durum filtresi (`Tümü / Çevrildi / İncelemede / Yayına Hazır / Yayınlandı`), son düzenleyen, konuşmacı onay ilerlemesi (`42/100`), hızlı aç.
2. **Yeni Çeviri:** Syosetu URL yapıştır, Syosetu Fihristinden (Arc/Bölüm) seç veya ham JP metin gir; canlı çeviri ilerleme ve log akışı.
3. **Bölüm Editörü:** Üstte kompakt araç çubuğu (`JP Göster`, `Konuşmacı Öner`, `Geçmiş`, `Çıktı / WP Taslak`, `Durum`), ortada odaklanmış paragraf akışı, satır içi sözlük vurguları ve konuşmacı onay şeritleri.
4. **Sözlük:** 3.004+ terimde hızlı arama, `Doğrulanmamış / Onaylı / Düzenlenen` filtresi, satır içi hızlı onay/düzenleme, JSON dışa/içe aktarım.
5. **Ayarlar & Ekip:** Tema seçici, kişisel API anahtarı (herkes), ortak API havuzu + model sırası + ekip/davet + WordPress bağlantısı (Admin).

---

## 9. Builder'a Bırakılan Detaylar

Aşağıdaki uygulama ayrıntıları planlama/geliştirme aşamasına bırakılmıştır:
- Kesin Python/npm paket sürümleri, Alembic vs. hafif sürüm tablolu SQLite migrasyonu seçimi.
- React state yönetimi (Context/TanStack Query vb.) ve bileşen bölünmesi.
- Konuşmacı öneri prompt'unun kesin batch boyutu ve JSON kurtarma ayrıntıları.
- Test fixture'ları ve Docker imaj katman optimizasyonu.
