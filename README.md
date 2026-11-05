# akd30 — BIST30 AKD panosu (kod deposu)

Sitedeki `/akd30` sayfasının veri hattı. Site dosyaları Worker ile birlikte yayınlandığı için PORTAL'da kalır:
`PORTAL/public/akd30.html|js`, `PORTAL/src/akd30.js`, `PORTAL/scripts/akd30-kopyala.mjs`, `PORTAL/bulten/v11/akd30_oglen.py`.

- Kod: `araclar/akd30_*.py` (canlı döngü, alarm, karne, kurum profili, pano, strateji...). Testler: `tests/`.
- Veri ve ortak paket (`takas_radar`) `C:/dev/takas-analiz`'de kalır (`TAKAS_KOK` ile değişir): `data/raw/akd30_pano`, `data/raw/anlik`, `data/raw/akd`.
- Python: `C:/dev/takas-analiz/.venv/Scripts/python.exe`. Test: `cd C:/dev/akd30 && <python> -m pytest -q`.
- Görev `akd30-canli`: `araclar/akd30_canli_gorev.ps1` kurar (her dk, hafta içi 09:55-18:15). Log `logs/akd30_canli.log`.
- Notlar: `C:/dev/_notlar/akd30/` (eski yer: `_notlar/takas-analiz/AKD30_*`, `akd30_dunya`).
