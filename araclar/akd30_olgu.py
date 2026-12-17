"""B06 yeni oyuncu + B16 takas teyidi: YALNIZ OLGU satırları (17.12.2026, Bilal: "B16 ve B06 rozetini yalnız olgu yap").

İki ön kayıt G testinde BELİRSİZ çıktı: B16 (onkayit/AKD30-B16-TAKAS-1712) D +87 bp, NW t 1,80 < 2,879; B06
(onkayit/AKD30-B06-YENIOYUNCU-1712) D +52 bp, NW t 1,73 < 2,884. Kartların 'Kullanım' maddesi: BELİRSİZ/RED'de rozet/satır
YALNIZ OLGU olarak gösterilir, getiri iddiası taşımaz. Bu dosya olguyu kartların tanımıyla üretir; fiyat ve getiri okumaz.

- yeni_oyuncu (B06): T günü ilk 3 net alıcıdan (net lot sırası) biri, o hissede önceki 60 AKD gününün hiçbirinde ilk 5 net
  alıcıda değilse. olcu_b06.akd_yapisi + hisse_gun (G tanımı birebir; (gün, hisse) SON dosya kuralı, tüm veri).
- takas (B16): T günü en büyük net alıcı yüksek saklama kurumuysa (olcu_b16.YB, β ≥ ,75): Δtakas(T+2) / AKD net lot;
  ≥ 0,5 teyitli. Δtakas olcu_b16.takas_zinciri ile (a) T+2 takas geçmişi, (b) Fintables takas dosyası, (c) sonraki
  takas dosyası; T+2 takası henüz yoksa satır yazılmaz.

Çıktı satırı: {hisse, gun, tur: 'yeni_oyuncu'|'takas', metin (çip), aciklama (ipucu), …ham alanlar}. akd30_pano.py
yazar → akd30_pano/olgu.json → akd30-kopyala → /arsiv/akd30/olgu.json → /akd30 10 gün paneli, kesik çerçeveli çip.
sinyal.json'a YAZILMAZ: orada kart noktası (kp-sg) ve takas-akd/piyasa sayfalarında 'ipucu' dili yanar.
Geri alma: bu dosya + akd30_pano.py 'olgu' bloğu + PORTAL akd30.js / akd30-kopyala.mjs / iki HTML'deki 'olgu' satırları.
"""
from __future__ import annotations

import datetime as dt
import glob
import os
from pathlib import Path

import olcu_b06 as b06
import olcu_b16 as b16

DEGIL = "Olgu, sinyal değil."
NOT_B06 = ("Ön kayıtlı test (B06, 17.12): getiri farkı kanıt eşiğini geçmedi (BELİRSİZ); getiri iddiası yok, "
           "al-sat kuralı değil.")
NOT_B16 = ("Ön kayıtlı test (B16, 17.12): teyitli ile teyitsiz arasında getiri farkı kanıt eşiğini geçmedi (BELİRSİZ); "
           "getiri iddiası yok, al-sat kuralı değil.")
KAYNAK = {"a": "T+2 takas geçmişi", "b": "Fintables T+2 takas tablosu", "c": "sonraki günün takas geçmişi (T+2 satırı)"}
GUN_AD = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")


def _ad(kod: str) -> str:
    try:
        from takas_radar.kurum_adi import kisa_ad30
        return kisa_ad30(kod) or kod
    except Exception:  # takas_radar yolu yoksa (test) kod kalır
        return kod


def _lot(x: float) -> str:
    x = abs(x)
    if x >= 1e6:
        return f"{x / 1e6:.1f} mn".replace(".", ",")
    if x >= 1e3:
        return f"{x / 1e3:.0f} bin"
    return f"{x:.0f}"


def _yuzde(x: float) -> str:
    v = x * 100
    s = f"{v:.1f}" if abs(v) < 10 else f"{v:.0f}"
    return ("%" + s).replace(".", ",").replace("%-", "%−")


def _gun(d: str) -> str:
    g = dt.date.fromisoformat(d)
    return f"{GUN_AD[g.weekday()]} {g.day}.{g.month:02d}"


def akd_yukle(hisseler, raw: Path | None = None) -> dict:
    """{(gün, hisse): [(kod, net_lot, işlem_lot|None)]}: kartların yükleyicisi (olcu_b16.akd_yukle; JSON'da (gün, hisse) SON
    dosya, JSON'da olmayan gün CSV'den). Dondurma yok: olgu en güncel veriyle."""
    raw = b16.RAW if raw is None else raw
    js = []
    for h in sorted(hisseler):
        js += glob.glob(f"{raw}/akd/{h}_akd_*.json")
    akd, _ = b16.akd_yukle(js, b16.AKD_CSV)
    return akd


def gecmis_indeks(hisseler, raw: Path | None = None) -> dict:
    raw = b16.RAW if raw is None else raw
    out = {}
    for h in hisseler:
        out[h] = {}
        for f in sorted(glob.glob(f"{raw}/gecmis/{h}_gecmis_*.json")):
            t = b16._tarih(f)
            out[h][f"{t[:4]}-{t[4:6]}-{t[6:]}"] = f
    return out


def yeni_oyuncu(akd: dict, gunler, hisseler) -> list[dict]:
    """B06 olgusu: hisse_gun durumu 'B' olan (sıra ≤ 3 yeni oyuncusu olan) her hisse-gün için bir satır."""
    Y = b06.akd_yapisi(akd, hisseler)
    endeks = b06.ENDEKS_G | b06.ENDEKS_I
    out = []
    for h in hisseler:
        for T in gunler:
            if T in b06.HARIC_T or T not in Y["ci"]:
                continue
            x = b06.hisse_gun(Y, h, T)
            if x["durum"] != "B":
                continue
            yeni = [y for y in x["yeni"] if y["sira"] <= b06.BAYRAK_SIRA]
            adlar = [_ad(y["kurum"]) for y in yeni]
            parca = []
            for y, a in zip(yeni, adlar):
                p = f"{a} {y['sira']}. sırada, net {_lot(y['net_lot'])} lot"
                if y.get("hacim_payi_akd"):
                    p += f", işlem hacmine oranı {_yuzde(y['hacim_payi_akd'])}"
                parca.append(p)
            ac = (f"{DEGIL} {', '.join(adlar)} bu hissede önceki 60 AKD gününün hiçbirinde ilk 5 net alıcıda değildi; "
                  f"{_gun(T)}: {'; '.join(parca)}.")
            if T in endeks:
                ac += " Bu gün endeks dengeleme günü: yeni alıcı çoğu zaman pasif fon akışıdır."
            out.append({"hisse": h, "gun": T, "tur": "yeni_oyuncu", "metin": "Yeni oyuncu · " + ", ".join(adlar),
                        "aciklama": ac + " " + NOT_B06,
                        "kurum": [y["kurum"] for y in yeni], "sira": [y["sira"] for y in yeni]})
    return out


def takas_teyidi(akd: dict, gunler, hisseler, takvim: list[str], gidx: dict, bugun: str, raw: Path | None = None) -> list[dict]:
    """B16 olgusu: en büyük net alıcı YB kurumuysa ve T+2 takası okunabiliyorsa bir satır (teyitli ya da teyitsiz)."""
    raw = b16.RAW if raw is None else raw
    ix = {d: i for i, d in enumerate(takvim)}
    arife = b16.arife_T(takvim, tuple(h for h in b16.ARIFE_H_G + b16.ARIFE_H_I if h in ix))
    onb, out = {}, []
    for h in hisseler:
        for T in gunler:
            if T in b16.HARIC_T or T in arife or T not in ix or ix[T] + 4 >= len(takvim):
                continue
            kod, x, d0 = b16.ust_alici(akd.get((T, h)) or [])
            if d0 or kod not in b16.YB:
                continue
            i = ix[T]
            T1, T2, T4 = takvim[i + 1], takvim[i + 2], takvim[i + 4]
            z = b16.takas_zinciri(h, kod, T1, T2, T4, gidx, raw, bugun, onb)
            if z["durum"] != "ok":
                continue
            oran = z["delta"] / x
            teyit = z["delta"] >= b16.TEYIT_ORAN * x
            a = _ad(kod)
            ac = (f"{DEGIL} {_gun(T)} en büyük net alıcı {a} (yüksek saklama kurumu): net {_lot(x)} lot. {_gun(T2)} takasında "
                  f"(T+2) {a} bakiyesi {'+' if z['delta'] >= 0 else '−'}{_lot(z['delta'])} lot değişti; saklamada kalan pay "
                  f"{_yuzde(oran)} (%50 ve üstü = teyitli). Kaynak: {KAYNAK[z['kaynak']]}.")
            out.append({"hisse": h, "gun": T, "tur": "takas", "metin": f"Takas {'teyitli' if teyit else 'teyitsiz'} · {a} {_yuzde(oran)}",
                        "aciklama": ac + " " + NOT_B16, "kurum": kod, "oran": round(oran, 3), "teyit": bool(teyit),
                        "T2": T2, "kaynak": z["kaynak"]})
    return out


def uret(gunler, hisseler, gercek_takvim, bugun: str | None = None) -> list[dict]:
    """gunler: pano günleri (olgu bu günler için); gercek_takvim: gerçekleşen XU030 işlem günleri (sonrası öngörü)."""
    bugun = bugun or dt.date.today().isoformat()
    hisseler = [h for h in hisseler if h != "XU030"]
    akd = akd_yukle(hisseler)
    takvim = b16.takvim_birlesik([d for d in gercek_takvim if d <= bugun],
                                 (dt.date.fromisoformat(max(bugun, gunler[-1])) + dt.timedelta(days=30)).isoformat())
    out = yeni_oyuncu(akd, gunler, hisseler) + takas_teyidi(akd, gunler, hisseler, takvim, gecmis_indeks(hisseler), bugun)
    out.sort(key=lambda r: (r["gun"], r["hisse"], r["tur"]))
    return out


if __name__ == "__main__":   # deneme: son 10 pano günü için sayım (yazmaz)
    import json
    import sys
    import evren
    P = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw/akd30_pano"
    oz = json.load(open(P / "gun_ozet.json", encoding="utf-8"))
    gl = sorted({r["gun"] for r in oz})
    fy = json.load(open(Path(__file__).resolve().parent / "akd30_fiyat.json", encoding="utf-8"))
    r = uret(gl, list(evren.BIST30), sorted(fy["XU030"]), sys.argv[1] if len(sys.argv) > 1 else None)
    from collections import Counter
    print(len(r), Counter((x["tur"], x.get("teyit")) for x in r))
    for x in r[-6:]:
        print(x["gun"], x["hisse"], x["metin"], "|", x["aciklama"][:160])
