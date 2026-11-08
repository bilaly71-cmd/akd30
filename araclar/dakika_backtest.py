"""Dakika dakika AKD x fiyat olay çalışması (LLM'siz; token maliyeti ≈ 0). Tek hisse: python dakika_backtest.py KCHOL

Veri: TAKAS_KOK/data/raw/anlik/<GUN>/seri/<HHMM>.json  {hisse: [[kurum, net_lot, net_tl], ...]} gün başından KÜMÜLATİF
      TAKAS_KOK/data/raw/anlik/<GUN>/fiyat_1dk.json    {"f": {hisse: {"HH:MM": kapanış}}} (+ XU030 varsa arındırma)
Soru 1 (kim aldığında YÜKSELİYOR, eşzamanlı): pencerede (5/15/30/60 dk) kurumun net TL'si ve fiyat değişimi aynı pencerede.
Soru 2 (kim aldıktan SONRA yükseliyor, öngörü): aynı olaydan sonra +5/+15/+30/+60 dk ve kapanışa getiri.
Pay = kurumun pencere neti / pencere brüt akışı (Σ|net|/2). GERÇEK işlem hacmi seride yok → bu bir VEKİL (hacim payı değil).
Olaylar örtüşmez: aynı kurum için pencere kadar ileriden örneklenir. Etkin n = gün sayısı küçüktür; çıktıda gün bazlı yön tutarlılığı verilir.
Çıktı: stdout özet + akd30/veri/dakika_<HISSE>.json
"""
from __future__ import annotations
import json, os, sys, statistics as st
from pathlib import Path

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw/anlik"
CIKTI = Path(__file__).resolve().parents[1] / "veri"
PENCERE = (5, 15, 30, 60)
UFUK = (5, 15, 30, 60, "kapanis")
PAY_ESIK = (0.10, 0.25)     # pencere brüt akışının payı


def dk(s: str) -> int:   # "HH:MM" / "HHMM" -> dakika
    s = s.replace(":", "")
    return int(s[:2]) * 60 + int(s[2:4])


def gun_yukle(gun: str, hisse: str):
    g = KOK / gun
    fj = json.loads((g / "fiyat_1dk.json").read_text(encoding="utf-8"))["f"]
    fiyat = {dk(k): v for k, v in fj.get(hisse, {}).items()}
    xu = {dk(k): v for k, v in fj.get("XU030", {}).items()}
    seri = {}
    for p in sorted((g / "seri").glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8")).get(hisse)
        except Exception:
            continue
        if d:
            seri[dk(p.stem)] = {k: (lot, tl) for k, lot, tl in d}
    return fiyat, xu, seri


def son_fiyat(f: dict, t: int, geri: int = 3):
    for x in range(t, t - geri - 1, -1):
        if x in f:
            return f[x]
    return None


def getiri(f, t0, t1):
    a, b = son_fiyat(f, t0), son_fiyat(f, t1)
    return None if not a or not b else (b / a - 1) * 100


def gun_olaylari(gun: str, hisse: str):
    fiyat, xu, seri = gun_yukle(gun, hisse)
    if not seri or not fiyat:
        return []
    anlar = sorted(seri)
    kapanis = max(fiyat)
    out = []
    for W in PENCERE:
        son_olay = {}
        for t in anlar:
            t0 = t - W
            if t0 not in seri:
                continue
            a, b = seri[t0], seri[t]
            net = {k: b[k][1] - a.get(k, (0, 0))[1] for k in b}
            brut = sum(abs(v) for v in net.values()) / 2
            if brut <= 0:
                continue
            gec = getiri(fiyat, t0, t)
            gx = getiri(xu, t0, t) if xu else None
            for k, v in sorted(net.items(), key=lambda x: -abs(x[1]))[:2]:   # penceredeki 2 baskın kurum
                pay = v / brut
                if abs(pay) < PAY_ESIK[0]:
                    continue
                if t - son_olay.get((k, pay > 0), -999) < W:   # örtüşme yok
                    continue
                son_olay[(k, pay > 0)] = t
                ileri = {}
                for u in UFUK:
                    t1 = kapanis if u == "kapanis" else t + u
                    if t1 > kapanis or t1 <= t:
                        ileri[str(u)] = None
                        continue
                    r = getiri(fiyat, t, t1)
                    rx = getiri(xu, t, t1) if xu else None
                    ileri[str(u)] = None if r is None else round(r - (rx or 0), 4)
                out.append({"gun": gun, "W": W, "t": t, "kurum": k, "yon": 1 if pay > 0 else -1, "pay": round(abs(pay), 3),
                            "esz": None if gec is None else round(gec - (gx or 0), 4), "ileri": ileri})
    return out


def ozet(olaylar, anahtar, filtre):
    """Yön-işaretli ortalama (alıcı: +getiri, satıcı: −getiri = 'kurum haklı çıktı') + isabet + gün tutarlılığı."""
    x = [(o["yon"] * (o["esz"] if anahtar == "esz" else o["ileri"][anahtar]), o["gun"]) for o in olaylar
         if filtre(o) and (o["esz"] if anahtar == "esz" else o["ileri"][anahtar]) is not None]
    if len(x) < 5:
        return None
    v = [a for a, _ in x]
    gunler = {}
    for a, g in x:
        gunler.setdefault(g, []).append(a)
    gun_pozitif = sum(1 for g in gunler.values() if st.mean(g) > 0)
    return {"n": len(v), "ort": round(st.mean(v), 3), "isabet": round(sum(1 for a in v if a > 0) / len(v) * 100, 1),
            "gun_pozitif": f"{gun_pozitif}/{len(gunler)}"}


def main(hisse: str):
    gunler = sorted(p.name for p in KOK.iterdir() if p.is_dir() and (p / "seri").exists() and len(p.name) == 10)
    olaylar = []
    for g in gunler:
        olaylar += gun_olaylari(g, hisse)
    sonuc = {"hisse": hisse, "gunler": gunler, "olay_n": len(olaylar), "tablo": []}
    for W in PENCERE:
        for esik in PAY_ESIK:
            for yon, ad in ((1, "ALICI"), (-1, "SATICI")):
                f = lambda o, W=W, esik=esik, yon=yon: o["W"] == W and o["pay"] >= esik and o["yon"] == yon
                satir = {"W": W, "pay>=": esik, "taraf": ad}
                for a in ("esz",) + tuple(str(u) for u in UFUK):
                    satir[a] = ozet(olaylar, a, f)
                sonuc["tablo"].append(satir)
    # kurum bazı (W=15, pay>=0.10): hangi kurum aldığında fiyat eşzamanlı + sonra ne yaptı
    kurumlar = {}
    for o in olaylar:
        if o["W"] == 15:
            kurumlar.setdefault(o["kurum"], []).append(o)
    sonuc["kurum_W15"] = {k: {"n": len(v), "esz": ozet(v, "esz", lambda o: True), "+30": ozet(v, "30", lambda o: True),
                              "kapanis": ozet(v, "kapanis", lambda o: True)}
                          for k, v in sorted(kurumlar.items(), key=lambda x: -len(x[1])) if len(v) >= 8}
    CIKTI.mkdir(exist_ok=True)
    (CIKTI / f"dakika_{hisse}.json").write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{hisse}: {len(gunler)} gün {gunler[0]}..{gunler[-1]} · {len(olaylar)} olay")
    print("W   pay   taraf   eşzamanlı(n/ort/isabet)   +15dk              +30dk              kapanış            gün+")
    for s in sonuc["tablo"]:
        def c(a):
            r = s.get(a)
            return "-".ljust(19) if not r else f"{r['n']}/{r['ort']:+.2f}/%{r['isabet']:.0f}".ljust(19)
        e = s["esz"]
        print(f"{s['W']:<3} {s['pay>=']:<5} {s['taraf']:<7} {c('esz')} {c('15')} {c('30')} {c('kapanis')} {(s['30'] or {}).get('gun_pozitif', '-')}")
    print("kurum W15 (n>=8): " + "; ".join(f"{k} n{v['n']} esz {v['esz']['ort'] if v['esz'] else '-'} +30 {v['+30']['ort'] if v['+30'] else '-'}"
                                          for k, v in sonuc["kurum_W15"].items()))


if __name__ == "__main__":
    main((sys.argv[1] if len(sys.argv) > 1 else "KCHOL").upper())
