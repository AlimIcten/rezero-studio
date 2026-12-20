# Katkıda Bulunma

Re:Zero Studio'ya katkı sağlamadan önce aşağıdaki adımları izleyin:

## Geliştirme Ortamı

```bash
# Backend
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Frontend
cd ../frontend
npm ci
```

## Değişiklik Süreci

1. `main` dalından yeni bir dal açın (`feat/<konu>`, `fix/<konu>` veya `chore/<konu>`).
2. Backend değişiklikleri için `backend/tests/` altına birim/regresyon testi ekleyin.
3. PR açmadan önce doğrulama komutlarını çalıştırın:
   ```bash
   PYTHONPATH=backend backend/.venv/bin/pytest backend/tests -v
   npm --prefix frontend run build
   ```
4. API anahtarlarını, `.env` dosyalarını veya `data/` altındaki kullanıcı verilerini kesinlikle commit etmeyin.
