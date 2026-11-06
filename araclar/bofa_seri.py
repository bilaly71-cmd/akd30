"""BofA seri durumu (06.11.2026): /pilot/akd30 'BofA ne yapar?' göstergeleri için günlük dosya.

Tanım bofa_davranis.py ile BİREBİR (ön kayıt _notlar/akd30/tasarim2026/BOFA_KAYIT.md):
  pay = MLB net TL / hisse işlem TL; yön: pay >= +%1 alıcı, <= -%1 satıcı, arası nötr; seri = art arda aynı yön.
Çıktı: takas-analiz/data/raw/akd30_pano/bofa_seri.json (DİZİ; akd30-kopyala.mjs seçmeli listede → /arsiv/akd30/bofa_seri.json).
  ilk eleman {"hisse":"_meta", ...}: devam tablosu (A4, 13 hisse) + gösterge 1 ve 3 kanıtı (BOFA_BACKTEST.md).
  sonra her hisse: son gün yön, k, son 10 gün pay %, biten satış serisi uzunluğu.
Sayfa bugünü canlı veriden ekler (dosya tarihi < bugün ise).
Kullanım: <takas venv python> C:/dev/akd30/araclar/bofa_seri.py [--cikti JSON]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_kanit as K  # noqa: E402
from bofa_davranis import BIST30, a4_seri, gunluk_panel, seri_ekle  # noqa: E402

# Kanıt (BOFA_BACKTEST.md, 06.11.2026; değişirse betik yeniden koşulup buraya yazılır)
KANIT = {
    "g1": {"ad": "Seri >= 2. gün ve fiyat BofA'ya ters kapandı -> yarın da aynı yön", "ters_%": 60.1, "n": 627,
           "geri_%": 57.8, "geri_n": 256, "ayni_%": 43.7, "k1_%": 43.0, "guc": "y"},
    "g3": {"ad": "En az 3 günlük satış serisi bitti -> 5 gün XU030'a göre", "fark_%": 0.81, "n": 323,
           "geri_fark_%": 0.74, "geri_n": 108, "isabet_%": 55, "guc": "y"},
    "g4": {"ad": "İlk saat yönü -> gün sonu yönü (pilot)", "isabet_%": 75, "n": 60, "gun": 2, "guc": "b"},
}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cikti", default=str(K.KOK / "data/raw/akd30_pano/bofa_seri.json"))
    ar = ap.parse_args(argv)
    a = K.akd_yukle()
    d = seri_ekle(gunluk_panel(a, BIST30))
    devam = a4_seri(seri_ekle(gunluk_panel(a, [h for h in BIST30 if h in set(a.hisse)])))
    son = d.tarih.max()
    out = [{"hisse": "_meta", "tarih": str(son.date()), "olu_bolge_%": 1.0, "kanit": KANIT,
            "devam": {t: {k: v.get("devam_%") for k, v in devam[t]["devam"].items()} for t in ("alici", "satici")},
            "devam_n": {t: {k: v.get("n") for k, v in devam[t]["devam"].items()} for t in ("alici", "satici")},
            "medyan_gun": devam["alici"]["medyan"]}]
    for h, g in d.groupby("hisse"):
        g = g.sort_values("tarih")
        r = g.iloc[-1]
        biten = int(r.k_onceki) if (r.yon_onceki == -1 and r.yon != -1) else 0
        out.append({"hisse": h, "tarih": str(r.tarih.date()), "yon": int(r.yon), "k": int(r.k), "pay_%": round(100 * float(r.pay), 2),
                    "biten_satis": biten, "on": [[str(t.date()), round(100 * float(p), 2)] for t, p in zip(g.tarih.tail(10), g.pay.tail(10))]})
    Path(ar.cikti).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(f"bofa_seri: {len(out) - 1} hisse, son gün {son.date()} -> {ar.cikti}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
