"""BIST30 evreni: TEK KAYNAK (A20, 4x20 Oturum 15, 16.12.2026).

Listeyi buradan alanlar: akd30_anlik, akd30_pano (canlı yol), akd30_ta_bolge (canlının alt süreci), bofa_davranis;
akd30_kanit ve akd30_sinyal onlar üzerinden. Hepsi KOPYA alır (`list(evren.BIST30)`): buradaki demet değiştirilemez.

Borsa İstanbul endeks dönemi değişince (çeyreklik; sıradaki 2027-01-01) YALNIZ bu dosya güncellenir:
  1) BIST30'u yeni listeyle değiştir (Fintables: `SELECT hisse_senedi_kodu FROM hisse_senetleri WHERE 'XU030' = ANY(endeksler)`),
  2) DOGRULANDI = doğrulama günü, DONEM_SON = yeni dönemin son günü,
  3) `python -m pytest tests/test_evren.py` + tüm takım (canlı yol manifesti değişmez).
  4) biten dönemin listesi olcu_d18t.EVREN_DONEM'e eklenir (D18T nokta-zaman evreni; test_olcu_d18t::test_evren_donem_bosluksuz
     2027-Ç1 → Ç2 geçişinden itibaren zorlar; Ç4 → Ç1 geçişinde tablo zaten bitişik).
DONEM_SON geçince akd30_nabiz günde bir kez "evren_donem" uyarısı verir (liste yeni dönemde doğrulanmadı demek; liste yanlış demek DEĞİL).

Doğrulama 16.12.2026 (O14 ön ölçüm): Fintables 'XU030' = ANY(endeksler) 30 hisse = 4 kopya birebir (fark 0).
Bilinen sınır: geçmişe dönük sınamalar bugünkü listeyi kullanır (hayatta kalan yanlılığı); dönem geçmişi tutulmuyor. İstisna: D18T ileri testi
(olcu_d18t: veri/d18t_liste.jsonl defteri + EVREN_DONEM) T'nin listesini dondurur.
olcu_b17_yabanci_vwap.py ölçtüğü evreni belgeleyen donmuş kopyasını bilerek korur.
"""
from __future__ import annotations

import datetime as dt

BIST30: tuple[str, ...] = tuple(
    ("AEFES AKBNK ASELS ASTOR BIMAS EKGYO ENKAI EREGL FROTO GARAN GUBRF ISCTR KCHOL KRDMD MGROS "
     "PETKM PGSUS SAHOL SASA SISE TAVHL TCELL THYAO TOASO TRALT TRMET TTKOM TUPRS VAKBN YKBNK").split())
DOGRULANDI = "2026-12-16"   # listenin Fintables 'XU030' ile karşılaştırıldığı gün
DONEM_SON = "2026-12-31"    # listenin geçerli olduğu endeks döneminin son günü


def donem_gecti(gun: dt.date | dt.datetime | str | None = None) -> bool:
    """gun (yoksa bugün) DONEM_SON'dan SONRAysa True: liste yeni dönemde henüz doğrulanmadı."""
    if gun is None:
        g = dt.date.today()
    elif isinstance(gun, dt.datetime):
        g = gun.date()
    elif isinstance(gun, dt.date):
        g = gun
    else:
        g = dt.date.fromisoformat(str(gun)[:10])
    return g > dt.date.fromisoformat(DONEM_SON)
