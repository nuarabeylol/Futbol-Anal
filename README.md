# Football Excel Otomatik Güncelleyici (Her 60 Dakika)

Bu paket, mevcut `football_final.xlsx` dosyasındaki 21.083 geçmiş maç verisini, formülleri ve biçimlendirmeyi koruyarak **GitHub Actions** üzerinde her 60 dakikada bir (`Europe/Istanbul`) otomatik güncelleme yapar.

## Dosya Yapısı
- `config.py` — Ortam değişkenlerinden okunan yapılandırma (`FOOTBALL_API_KEY` kodda yoktur).
- `api_client.py` — SofaScore v1 istemcisi (429 rate-limit bekleme, üstel geri çekilme, yeniden deneme).
- `excel_updater.py` — `Event_ID` / bileşik anahtar tekilleştirme, canlı skor/durum güncelleme, tamamlanan maç kaydı, `Today Fixtures` oran yazımı, yedekleme ve `fullCalcOnLoad`.
- `main.py` — `fcntl` kilit mekanizması (eşzamanlı çalışmayı engeller), günlük log kaydı, isteğe bağlı S3 bulut yedeği.
- `requirements.txt` — Bağımlılıklar.
- `.github/workflows/update-football.yml` — Her 60 dakikada bir çalışan iş akışı (`concurrency` korumalı).
- `data/football_final.xlsx` — Korunan Excel dosyası.

## Gerekli Ortam Değişkenleri / GitHub Secrets & Variables
- **Secrets:**
  - `FOOTBALL_API_KEY` (opsiyonel/varsa API anahtarı)
  - `CLOUD_S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (opsiyonel S3 bulut yedeği için)
- **Variables:**
  - `FOOTBALL_API_BASE_URL` (varsayılan: `https://api.sofascore.com/api/v1`)
  - `FOOTBALL_API_KEY_HEADER` (varsayılan: `X-API-Key`)
  - `CLOUD_S3_PREFIX` (varsayılan: `football-updater`)

## Kurulum ve Test
1. Paket içeriğini GitHub deponuza yükleyin.
2. **Settings → Secrets and variables → Actions** altında gerekli anahtarları tanımlayın.
3. **Actions** sekmesinden *Update Football Excel Every 60 Minutes* iş akışını **Run workflow** ile manuel tetikleyin.
4. Yerel test için:
   ```bash
   pip install -r requirements.txt
   TZ=Europe/Istanbul python main.py --dry-run
   ```
