"""BIST30 evreni: TEK KAYNAK (A20, 4x20 Oturum 15, 16.12.2026).

Listeyi buradan alanlar: akd30_anlik, akd30_pano (canlı yol), akd30_ta_bolge (canlının alt süreci), bofa_davranis;
akd30_kanit ve akd30_sinyal onlar üzerinden. Hepsi KOPYA alır (`list(evren.BIST30)`): buradaki demet değiştirilemez.

Dönemler TARİHLİ (23.12.2026): DONEMLER tablosu; BIST30 süreç başlarken bugünün dönemine göre seçilir, geçiş kendiliğinden olur
(31.12 akşam zinciri eski listeyle, 04.01 sabahı canlı döngü yeni listeyle koşar). Çeyreklik duyuru çıkınca YALNIZ:
  1) DONEMLER'e yeni satır ekle (bas, bit, doğrulama günü, 30 kod; kaynak: borsaistanbul.com duyurusu, dönem başlayınca Fintables
     `SELECT hisse_senedi_kodu FROM hisse_senetleri WHERE 'XU030' = ANY(endeksler)`),
  2) aynı listeyi olcu_d18t.EVREN_DONEM'e ekle (donmuş kopya; test_evren.py ikisinin aynı olmasını zorlar),
  3) araclar/akd30_fiyat.json yeni kodu akd30_fiyat_doldur.py ile kendisi alır; takas-analiz/araclar/bist100.json "sonraki" alanı BIST100 içindir,
  4) `python -m pytest tests/test_evren.py` + tüm takım.
Tablonun son günü geçince akd30_nabiz günde bir kez "evren_donem" uyarısı verir (yeni dönem girilmedi demek).

Doğrulama 16.12.2026 (O14 ön ölçüm): Fintables 'XU030' = ANY(endeksler) 30 hisse = 4 kopya birebir (fark 0).
Bilinen sınır: geçmişe dönük sınamalar bugünkü listeyi kullanır (hayatta kalan yanlılığı); dönem geçmişi 2026Q4'ten başlar. İstisna: D18T ileri testi
(olcu_d18t: veri/d18t_liste.jsonl defteri + EVREN_DONEM) T'nin listesini dondurur.
olcu_b17_yabanci_vwap.py ölçtüğü evreni belgeleyen donmuş kopyasını bilerek korur.
"""
from __future__ import annotations

import datetime as dt

_2026Q4 = ("AEFES AKBNK ASELS ASTOR BIMAS EKGYO ENKAI EREGL FROTO GARAN GUBRF ISCTR KCHOL KRDMD MGROS "
           "PETKM PGSUS SAHOL SASA SISE TAVHL TCELL THYAO TOASO TRALT TRMET TTKOM TUPRS VAKBN YKBNK")
# 2027Q1: HALKB girdi, ASTOR çıktı (Borsa İstanbul duyurusu 15665, 19.12.2026; 23.12'de ikinci kez okundu)
_2027Q1 = ("AEFES AKBNK ASELS BIMAS EKGYO ENKAI EREGL FROTO GARAN GUBRF HALKB ISCTR KCHOL KRDMD MGROS "
           "PETKM PGSUS SAHOL SASA SISE TAVHL TCELL THYAO TOASO TRALT TRMET TTKOM TUPRS VAKBN YKBNK")
DONEMLER: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (      # (ilk gün, son gün, listenin doğrulandığı gün, kodlar)
    ("2026-10-01", "2026-12-31", "2026-12-16", tuple(_2026Q4.split())),
    ("2027-01-01", "2027-03-31", "2026-12-23", tuple(_2027Q1.split())))
TABLO_SON = DONEMLER[-1][1]


def _iso(gun) -> str:
    return dt.date.today().isoformat() if gun is None else gun.isoformat()[:10] if isinstance(gun, dt.date) else str(gun)[:10]


def donem(gun=None) -> tuple[str, str, str, tuple[str, ...]]:
    """gun'ün (yoksa bugünün) dönem satırı. Tablodan önce ilk, tablodan sonra son satır (sonrası için donem_gecti uyarır)."""
    g = _iso(gun)
    return next((d for d in reversed(DONEMLER) if d[0] <= g), DONEMLER[0])


def liste(gun=None) -> tuple[str, ...]:
    return donem(gun)[3]


_, DONEM_SON, DOGRULANDI, BIST30 = donem()      # süreç başındaki dönem: son günü, doğrulama günü, 30 kod


def donem_gecti(gun: dt.date | dt.datetime | str | None = None) -> bool:
    """gun (yoksa bugün) tablonun son gününden SONRAysa True: yeni dönemin listesi girilmedi."""
    return _iso(gun) > TABLO_SON
