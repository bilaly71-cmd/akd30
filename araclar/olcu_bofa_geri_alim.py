"""BofA geri alım ölçüsü (kart AKD30-BOFA-GERIALIM-2212). Soru: ekrandaki "BofA satıştan alışa döndü" alarmından sonra hisse 60 dakika
BIST30'un geri kalanından iyi mi? Kullanım yeri: elindekini SATACAKSAN bekle (ek işlem yok, maliyet yok) → ölçü brüt.
Olay = raw/akd30_karne/<gün>.json satırı: tip satis_alisa, kurum MLB, hisse BIST30 (günün dönem listesi), ekranda görünen ve canlıda üretilmiş (rp=0), an 10:15-17:09;
aynı hisse 60 dk içinde tek olay (ilki). Giriş an+1, çıkış an+61. r = hisse − kontrol ortalaması (bp).
Kontrol = son 60 dk'da bu alarmı (tekilleme öncesi, her görünen satır) almamış BIST30 hisseleri (≥ 20). Fiyatı pencere sonuna ulaşmayan hisse düşer. Gün değeri = günün olay ortalaması.
Kullanım: python olcu_bofa_geri_alim.py            ileri sayım; plan bakışına ulaşılmadıysa GETİRİ BASMAZ
          python olcu_bofa_geri_alim.py --gecmis   mühürden önceki günler (görülmüş veri). Hüküm vermez.
Canlı zincir bunu import etmez."""
from __future__ import annotations

import datetime as dt
import json
import sys

import numpy as np

import akd30_karne as K
import akd30_kitap as A
import karne_olcu as KO
import olcu_d18t as D18

BASLANGIC = "2026-12-23"
PLAN = (20, 40, 60, 80)          # olaylı gün
KART = "AKD30-BOFA-GERIALIM-2212"
ILK, SON, UFUK, MIN_KONTROL = 615, 1029, 60, 20
ALARM_SABIT = {"DONUS_MIN_TL": 150e6, "DONUS_HACIM": 0.03, "DONUS_ILK": 0.2, "KADEMELER": [0.2, 0.4, 0.6]}   # kartla aynı; değişirse kart BELİRSİZ kapanır


def donem_b30(gun: str) -> set[str]:
    """Olay gününün donmuş BIST30 listesi; dönem listesi yoksa hata (sessizce güncel listeye düşmez)."""
    for bas, bit, _, kod in D18.EVREN_DONEM:
        if bas <= gun <= bit:
            return set(kod)
    raise ValueError(f"{gun}: dönem listesi yok → olcu_d18t.EVREN_DONEM'e ekle")


def gorunen(sonuclar: list[dict], b30) -> list[tuple[int, str, bool]]:
    """Ekranda görünen bütün BofA geri alım alarmları: (dakika, hisse, sonradan üretildi mi)."""
    return sorted({(K.dk(a["an"]), a["hisse"], bool(a.get("rp"))) for a in sonuclar if a.get("tip") == "satis_alisa" and a.get("kurum") == "MLB"
                   and a.get("hisse") in b30 and a.get("kyn", "durum") in K.KYN_GORUNEN})


def alarm_sec(sonuclar: list[dict], b30) -> list[tuple[int, str]]:
    """(dakika, hisse); ekranda görünen BofA geri alım alarmları, hisse başına 60 dk'da bir."""
    out, son = [], {}
    for m, h, rp in gorunen(sonuclar, b30):
        if not rp and ILK <= m <= SON and m - son.get(h, -999) >= UFUK:
            son[h] = m; out.append((m, h))
    return out


def olay_getiri(V: dict, m: int, h: str, isaretli: set) -> dict | None:
    """V: {hisse: dakika vektörü}. Yalnız m+1 … m+61 fiyatları."""
    a, b = m + 1, m + 1 + UFUK
    ks = [x for x in V if x != h and x not in isaretli and np.isfinite(V[x][a]) and np.isfinite(V[x][b])]
    if h not in V or len(ks) < MIN_KONTROL or not (np.isfinite(V[h][a]) and np.isfinite(V[h][b])):
        return None
    y = (V[h][a:b + 1] / V[h][a] - np.nanmean([V[x][a:b + 1] / V[x][a] for x in ks], 0)) * 1e4
    return {"r": float(y[-1]), "mfe": float(np.nanmax(y)), "mae": float(np.nanmin(y))}


def olaylar(bas: str | None = None, son: str | None = None, getiri: bool = True) -> list[dict]:
    out = []
    for f in sorted(K.ARSIV.glob("20*.json")):
        g = f.stem
        if g in A.HARIC_GUN or (bas and g < bas) or (son and g >= son):
            continue
        b30 = donem_b30(g); sn = (A._oku(f) or {}).get("sonuclar") or []; ham = gorunen(sn, b30)
        al = [(m, h) for m, h in alarm_sec(sn, b30) if not A._haric_mi(g, m, UFUK)]
        fj = A.fiyat(g, bugun="-") if getiri and al else {}; V = {h: A._vek(fj[h], 1090) for h in b30 if h in fj}
        bit = {h: max((A._dk(q) for q, x in fj[h].items() if x), default=0) for h in V}   # gerçek son fiyat (ileri doldurma sayılmaz)
        for m, h in al:
            o = {"gun": g, "hs": h, "an": A._an(m)}
            if getiri:
                w = olay_getiri({x: v for x, v in V.items() if bit[x] >= min(m + 1 + UFUK, 1080)}, m, h, {x for n, x, _ in ham if m - UFUK <= n <= m})
                if not w:
                    continue
                o.update(w)
            out.append(o)
    return out


def ozet(ol: list[dict]) -> dict:
    x = np.array(list(KO.gun_portfoyu(ol, "r").values())) if ol else np.array([])
    if len(x) < 3:
        return {"olay": len(ol), "gun": len(x)}
    r = np.array([o["r"] for o in ol]); y = [float(v.mean()) for v in np.array_split(x, 2)]
    return {"olay": len(ol), "gun": len(x), "ort": round(float(x.mean()), 1), "sdG": round(float(x.std(ddof=1)), 1), "tG": round(KO.t_ort(x), 2),
            "poz_gun": round(float((x > 0).mean()), 2), "isabet": round(float((r > 0).mean()), 2), "medyan_olay": round(float(np.median(r)), 1),
            "top3_gunsuz": round(float(np.sort(x)[:-3].mean()), 1), "yari": [round(v, 1) for v in y], "_ham": {"ort": float(x.mean()), "tG": KO.t_ort(x), "yari": y}}


def hukum(o: dict, b: int, esik: float) -> str:
    h = o.get("_ham") or {}
    if h.get("tG") is None or o["olay"] < 30:
        return "BELİRSİZ"
    if h["ort"] > 0 and h["tG"] >= esik and min(h["yari"]) > 0:
        return "KABUL"
    return "RED" if (b >= 40 and h["ort"] <= 0) or (b >= PLAN[-1] and h["tG"] < 1) else "BELİRSİZ"


def _bas(o: dict) -> str:
    return json.dumps({k: v for k, v in o.items() if k != "_ham"}, ensure_ascii=False)


def main() -> None:
    import akd30_alarm as AL
    simdi = {k: (list(v) if isinstance(v, tuple) else v) for k, v in ((k, getattr(AL, k)) for k in ALARM_SABIT)}
    if simdi != ALARM_SABIT:
        print(f"{KART}: ALARM TANIMI DEĞİŞTİ {simdi} → kart BELİRSİZ kapanır, hüküm yok"); return
    if "--gecmis" in sys.argv:
        ol = olaylar(son=BASLANGIC)
        for ad, s in (("02.11-21.12", ol), ("Kasım", [o for o in ol if o["gun"] < "2026-12-01"]), ("Aralık", [o for o in ol if o["gun"] >= "2026-12-01"])):
            print(ad, _bas(ozet(s)))
        for ad, q in (("kazanan", [o for o in ol if o["r"] > 0]), ("kaybeden", [o for o in ol if o["r"] <= 0])):
            print(ad, len(q), {k: round(float(np.median([o[k] for o in q])), 1) for k in ("r", "mfe", "mae")}, "ort saat", round(float(np.mean([A._dk(o["an"]) for o in q])) / 60, 1))
        return
    bugun = dt.datetime.now(); sinir = bugun.date().isoformat() if bugun.hour * 60 + bugun.minute < 1110 else (bugun.date() + dt.timedelta(1)).isoformat()
    n = olaylar(bas=BASLANGIC, son=sinir, getiri=False); gun = sorted({o["gun"] for o in n})
    print(f"{KART}: ileri olaylı gün {len(gun)}, olay {len(n)}; sıradaki bakış {next((p for p in PLAN if p > len(gun)), 'bitti')}")
    if len(gun) < PLAN[0]:
        return
    ol = olaylar(bas=BASLANGIC, son=sinir); gun = sorted({o["gun"] for o in ol})
    import onkayit as O
    for b in (p for p in PLAN if p <= len(gun)):     # her bakış kendi kesimiyle; ilk KABUL/RED nihaidir
        z = ozet([o for o in ol if o["gun"] <= gun[b - 1]]); h = hukum(z, b, O.bakis_esigi(O.kart_oku(KART), b)["t"]); print(f"bakış {b} (kesim {gun[b - 1]}) → {h}", _bas(z))
        if h != "BELİRSİZ":
            return


if __name__ == "__main__":
    main()
