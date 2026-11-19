"""tur7 A3 (19.11.2026): uc YENI, ON KAYITLI gun ici fikir (dakika verisi 02-19.11; 17.11 ve 16.11 deligi disarida).
  F1  emilim      : pencerede en buyuk 5 satici kurumun pay toplami <= -%25 AMA XU030'a gore itme >= 0 -> ileri (+); F1b ayna.
                    F1-D / F1b-D: 'agir' = eski donem (02-16.11) dagiliminin en agir %10'u (on gozlem: -%25 pencerelerin %92'sinde tutuyor).
  F2  PS surucusu : bt1511_sinyal.gun_sinyal PS olaylari; patlama penceresinde en buyuk net alicinin grubu MLB/TERS/YKR/DIGER -> 60 dk.
  F3  sessiz geri cekilme (Wyckoff 'arz yok'): son 60 dk fazla >= +%1, son 15 dk fazla ve ham fiyat geri, hacim hizi < 1x -> (+); F3b ayna.
On kayit (testten ONCE): C:/dev/_notlar/akd30/tur7_1911/A3_KAYIT.md · tanimlar: ORTAK.md · sonuc: A3_YENI_FIKIR.md
LLM yok, multiprocessing yok, dosya YAZMAZ (yalniz stdout). Kullanim (cwd C:/dev/akd30/araclar):
  C:/dev/takas-analiz/.venv/Scripts/python.exe tur7_a3_yeni.py
"""
from __future__ import annotations
import math, sys
from collections import Counter, defaultdict
import numpy as np
import bt1511_dakika_veri as DV
from bt1511_sinyal import gun_sinyal, TERS

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

W, KIRIM, MAL = 15, 60, 6.0
G = np.arange(615, 1026, 5)                          # g+61 <= 1090: 60 dk ufku kapanisa sigar
DISLA, DELIK_GUN, DELIK = "2026-11-17", "2026-11-16", (760, 883)
YENI = {"2026-11-18", "2026-11-19"}
TERS_G = set(TERS) | {"IYM"}
E_F1, E_F1B, KOSU = -0.25, 0.25, 0.010
SIRA = {"🟢": 2, "🟡": 1, "🔴": 0}


def delikte(gun, bas, son):
    return gun == DELIK_GUN and bas <= DELIK[1] and son >= DELIK[0]


def hazirla(s):
    P, X, Hh = (np.asarray(s[k], float) for k in ("P", "X", "H"))
    with np.errstate(all="ignore"):
        lp = np.log(P); e = lp - np.log(X)
    ok = np.isfinite(Hh[G]) & np.isfinite(Hh[G - W])
    for o in (0, -W, 1, 31, 61):
        ok &= np.isfinite(e[G + o])
    g = G[ok]
    if len(g) == 0:
        return None
    dH = Hh[g] - Hh[g - W]
    L = np.nan_to_num(np.asarray(s["L"], float))
    with np.errstate(all="ignore"):
        pay = np.clip(np.where(dH > 0, np.nan_to_num((L[:, g] - L[:, g - W]) * P[g] / dH), 0), -1, 1)   # K x n
        vr = np.nan_to_num((dH / W) / (Hh[g] / np.maximum(g - 600, 1)), nan=0)
    srt = np.sort(pay, axis=0); kur = list(s["kur"])
    kosu = np.full(len(g), np.nan); v = g - 75 >= 600
    kosu[v] = e[g[v] - W] - e[g[v] - 75]
    return {"hs": s["hs"], "gun": s["gun"], "s": s, "g": g, "dH": dH, "vr": vr, "kosu": kosu,
            "itme": e[g] - e[g - W], "ham": lp[g] - lp[g - W],
            "S5": np.minimum(srt[:5], 0).sum(0), "B5": np.maximum(srt[-5:], 0).sum(0),
            "alici": [kur[i] for i in pay.argmax(0)], "satici": [kur[i] for i in pay.argmin(0)],
            "f30": (e[g + 31] - e[g + 1]) * 1e4, "f60": (e[g + 61] - e[g + 1]) * 1e4}


def olay(h, i, **ek):
    return {"gun": h["gun"], "hs": h["hs"], "m": int(h["g"][i]), "f30": float(h["f30"][i]), "f60": float(h["f60"][i]),
            "vr": float(h["vr"][i]), "alici": h["alici"][i], "satici": h["satici"][i], **ek}


def tetik(h, kosul, bakis):
    """canli taklidi: once 60 dk tekrar kurali, sonra disari atma (16.11 deligi; 17.11 hic yuklenmez)."""
    out, son = [], -999
    for i in np.flatnonzero(kosul):
        m = int(h["g"][i])
        if m - son < KIRIM:
            continue
        son = m
        if not delikte(h["gun"], m - bakis, m + 61):
            out.append(olay(h, i))
    return out


def hepsi(h, kosul):
    return [{"gun": h["gun"], "f30": float(h["f30"][i]), "f60": float(h["f60"][i])}
            for i in np.flatnonzero(kosul) if not delikte(h["gun"], int(h["g"][i]) - W, int(h["g"][i]) + 61)]


# ---------- istatistik (gun kumeli) ----------
def gun_ort(ev, k="f60"):
    d = defaultdict(list)
    for r in ev:
        d[r["gun"]].append(r[k])
    return {g: float(np.mean(v)) for g, v in d.items()}


def tt(vals):
    x = np.asarray(list(vals), float); D = len(x)
    if D == 0:
        return np.nan, np.nan, 0
    if D == 1:
        return float(x[0]), np.nan, 1
    sd = x.std(ddof=1)
    return float(x.mean()), (float(x.mean() / (sd / math.sqrt(D))) if sd > 0 else np.nan), D


def seri(d30, d60, yon):
    r = {}
    r["m30"], r["t30"], _ = tt(d30.values())
    r["m60"], r["t60"], r["D"] = tt(d60.values())
    r["arti"] = int(sum(v > 0 for v in d60.values())); r["yonlu"] = int(sum(np.sign(v) == yon for v in d60.values()))
    for p, yeni in (("eski", False), ("yeni", True)):
        sub = [v for g, v in d60.items() if (g in YENI) == yeni]
        m, t, D = tt(sub)
        r[p] = {"m": m, "t": t, "D": D, "arti": int(sum(v > 0 for v in sub))}
    return r


def ozet(ev, yon):
    r = seri(gun_ort(ev, "f30"), gun_ort(ev), yon)
    ne = sum(e["gun"] not in YENI for e in ev)
    r.update(n=len(ev), nstr=str(len(ev)), nes=str(ne), nys=str(len(ev) - ne),
             isabet=float(np.mean([np.sign(e["f60"]) == yon for e in ev])) if ev else np.nan)
    return r


def fark(A, B, yon):
    """gun bazinda A - B (iki grubun da oldugu gunler)."""
    a30, b30, a60, b60 = gun_ort(A, "f30"), gun_ort(B, "f30"), gun_ort(A), gun_ort(B)
    ort = sorted(set(a60) & set(b60))
    r = seri({g: a30[g] - b30[g] for g in ort}, {g: a60[g] - b60[g] for g in ort}, yon)
    ae, be = sum(e["gun"] not in YENI for e in A), sum(e["gun"] not in YENI for e in B)
    r.update(n=min(len(A), len(B)), nstr=f"{len(A)}/{len(B)}", nes=f"{ae}/{be}", nys=f"{len(A) - ae}/{len(B) - be}", isabet=np.nan)
    return r


def _bcf(a, b, x):
    tiny = 1e-300; qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > tiny else tiny); h = d
    for m in range(1, 300):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)), -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1 + aa * d; d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + aa / c; c = c if abs(c) > tiny else tiny
            de = d * c; h *= de
        if abs(de - 1) < 1e-12:
            break
    return h


def betai(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x))
    return bt * _bcf(a, b, x) / a if x < (a + 1) / (a + b + 2) else 1 - bt * _bcf(b, a, 1 - x) / b


def p_tek(t, D, yon):
    """tek yonlu p (beklenen yon), Student t, sd = D-1."""
    if not np.isfinite(t) or D < 2:
        return 1.0
    p2 = betai((D - 1) / 2, 0.5, (D - 1) / ((D - 1) + t * t))
    return p2 / 2 if yon * t > 0 else 1 - p2 / 2


def bh(ps, q=0.10):
    p = np.asarray(ps, float); n = len(p); o = np.argsort(p); k = 0
    for r, i in enumerate(o, 1):
        if p[i] <= q * r / n:
            k = r
    gec = np.zeros(n, bool); gec[o[:k]] = True
    return gec


def etiket(r, yon):
    if r["n"] < 20:
        return "🔴 yetersiz(n<20)"
    t = r["t60"]
    if not np.isfinite(t):
        return "🔴"
    if yon * t >= 2.5 and r["yonlu"] >= 0.7 * r["D"] and np.sign(r["eski"]["m"]) == yon and np.sign(r["yeni"]["m"]) == yon:
        return "🟢"
    return "🟡" if yon * t >= 1.5 else "🔴"


def oneri(l, isabet):
    if l == "🟢":
        return "SAYFAYA GIRER (ara okuma; 04.12 hukmu) — " + ("bagirabilir: isabet >= %70" if isabet >= 0.7 else "sessiz etiket: isabet < %70, bagirmaz")
    if l == "🟡":
        return "sayfaya girmez; izle, 04.12'de (>= 20 gun) yeniden"
    return "kitapta KAPALI listeye"


def f(x, d=1):
    return "—" if x is None or not np.isfinite(x) else f"{x:+.{d}f}"


def fmt(ad, r, lbl, ek=""):
    isb = f" isabet %{100 * r['isabet']:.0f}" if np.isfinite(r["isabet"]) else ""
    es, ye = r["eski"], r["yeni"]
    return (f"{ad:<9} n={r['nstr']} gün={r['D']} | 30dk {f(r['m30'])} (t {f(r['t30'], 2)}) | 60dk {f(r['m60'])} bp (t {f(r['t60'], 2)}) "
            f"artı {r['arti']}/{r['D']}{isb} | eski n={r['nes']} {f(es['m'])} (t {f(es['t'], 2)}, artı {es['arti']}/{es['D']}) "
            f"yeni n={r['nys']} {f(ye['m'])} (artı {ye['arti']}/{ye['D']}) | {lbl}{ek}")


def kis(E, isaret=-1):
    return f"%{100 * np.mean([np.sign(e['f60']) == isaret for e in E]):.0f}" if E else "—"


def main():
    V = DV.kur()
    hz = [h for h in (hazirla(s) for s in V["sd"] if s["gun"] != DISLA) if h is not None]
    s5e, b5e = [], []
    for h in hz:                                       # F1-D esigi: yalniz ESKI gunler, islemli + delik disi pencereler
        if h["gun"] in YENI:
            continue
        m = (h["dH"] > 0) & np.array([not delikte(h["gun"], int(g) - W, int(g) + 61) for g in h["g"]], bool)
        s5e.append(h["S5"][m]); b5e.append(h["B5"][m])
    q10, q90 = float(np.percentile(np.concatenate(s5e), 10)), float(np.percentile(np.concatenate(b5e), 90))

    EV = defaultdict(list)
    for h in hz:
        it, ham, vr, ko, akt = h["itme"], h["ham"], h["vr"], h["kosu"], h["dH"] > 0
        with np.errstate(invalid="ignore"):
            k3 = akt & (ko >= KOSU) & (it < 0) & (ham < 0)
            k3b = akt & (ko <= -KOSU) & (it > 0) & (ham > 0)
            kos = (("F1", akt & (h["S5"] <= E_F1) & (it >= 0), W), ("F1b", akt & (h["B5"] >= E_F1B) & (it <= 0), W),
                   ("F1-D", akt & (h["S5"] <= q10) & (it >= 0), W), ("F1b-D", akt & (h["B5"] >= q90) & (it <= 0), W),
                   ("F3", k3 & (vr < 1), 75), ("F3K", k3 & (vr >= 1), 75), ("F3b", k3b & (vr < 1), 75), ("F3bK", k3b & (vr >= 1), 75))
            for ad, kosul, bak in kos:
                EV[ad] += tetik(h, kosul, bak)
            EV["K+"] += hepsi(h, akt & (it >= 0)); EV["K-"] += hepsi(h, akt & (it <= 0))
        for r in gun_sinyal([h["s"]]):                 # PS aynen canli tanimla
            if r["kural"] != "PS":
                continue
            m = int(r["saat"][:2]) * 60 + int(r["saat"][3:])
            ix = np.flatnonzero(h["g"] == m)
            if len(ix) == 0 or delikte(h["gun"], m - W, m + 61):
                continue
            a = h["alici"][ix[0]]
            EV["PS"].append(olay(h, ix[0], grp="MLB" if a == "MLB" else "TERS" if a in TERS_G else "YKR" if a == "YKR" else "DIGER"))

    gunler = sorted({h["gun"] for h in hz})
    print(f"A3 tur7 | gün {len(gunler)} ({gunler[0]}..{gunler[-1]}, 17.11 yok) hisse-gün {len(hz)} | F1-D eşik (eski Q10/Q90): "
          f"S5 <= {q10:.3f}, B5 >= {q90:.3f} | p kontrol t=2,228 sd=10 tek yön {p_tek(2.228, 11, 1):.4f} (0,0250 olmalı)")
    print("--- 60 dk ANA, 30 dk ikincil; bp, XU030'a göre fazla; gün kümeli t; 'kontrol farkı' = olay − kontrol (gün bazında)")
    ANA = {}
    for ad, yon, kont in (("F1", 1, "K+"), ("F1-D", 1, "K+"), ("F1b", -1, "K-"), ("F1b-D", -1, "K-"), ("F3", 1, "F3K"), ("F3b", -1, "F3bK")):
        ANA[ad] = (ozet(EV[ad], yon), yon, fark(EV[ad], EV[kont], yon))
    ps = EV["PS"]
    T = [e for e in ps if e["grp"] == "TERS"]; nT = [e for e in ps if e["grp"] != "TERS"]
    M = [e for e in ps if e["grp"] == "MLB"]; nM = [e for e in ps if e["grp"] != "MLB"]
    ANA["F2a"] = (fark(T, nT, -1), -1, None); ANA["F2b"] = (fark(M, nM, 1), 1, None)
    sira = ["F1", "F1-D", "F1b", "F1b-D", "F2a", "F2b", "F3", "F3b"]
    gec = dict(zip(sira, bh([p_tek(ANA[a][0]["t60"], ANA[a][0]["D"], ANA[a][1]) for a in sira])))
    LBL = {a: etiket(ANA[a][0], ANA[a][1]) for a in sira}

    for a in ("F1", "F1-D", "F1b", "F1b-D"):
        r, yon, rk = ANA[a]
        mvr = float(np.median([e["vr"] for e in EV[a]])) if EV[a] else np.nan
        print(fmt(a, r, LBL[a], f" BH{'✓' if gec[a] else '✗'} | maliyet sonrası {f(yon * r['m60'] - MAL)} | medyan vr {mvr:.2f}"
                                f" | kontrol farkı 60dk {f(rk['m60'])} (t {f(rk['t60'], 2)}, artı {rk['arti']}/{rk['D']})"))
    for a, alan in (("F1", "alici"), ("F1-D", "alici"), ("F1b", "satici"), ("F1b-D", "satici")):
        yon = ANA[a][1]
        hucre = [(k, ozet([e for e in EV[a] if e[alan] == k], yon)) for k, _ in Counter(e[alan] for e in EV[a]).most_common(5)]
        ok = bh([p_tek(r["t60"], r["D"], yon) if r["n"] >= 20 else 1.0 for _, r in hucre])
        print(f"  emen {a} ({'en büyük alıcı' if alan == 'alici' else 'en büyük satıcı'}): " + " · ".join(
            f"{k} n={r['n']} 60dk {f(r['m60'])} t {f(r['t60'], 1)} artı {r['arti']}/{r['D']} e/y {f(r['eski']['m'])}/{f(r['yeni']['m'])} "
            f"{etiket(r, yon)}{' BH✓' if g_ else ''}" for (k, r), g_ in zip(hucre, ok)))

    tum = ozet(ps, -1)
    print(fmt("PS-tüm", tum, etiket(tum, -1), " (mevcut kural = taban; isabet = kâr-al isabeti, 60 dk fazla < 0)"))
    G4 = {g: ozet([e for e in ps if e["grp"] == g], -1) for g in ("MLB", "TERS", "YKR", "DIGER")}
    ok4 = dict(zip(G4, bh([p_tek(r["t60"], r["D"], -1) if r["n"] >= 20 else 1.0 for r in G4.values()])))
    for g, r in G4.items():
        print(fmt(f"PS-{g}", r, etiket(r, -1), f" BH{'✓' if ok4[g] else '✗'}"))
    for a, A, B, ad in (("F2a", T, nT, "TERS − TERS dışı"), ("F2b", M, nM, "MLB − MLB dışı")):
        r = ANA[a][0]
        print(fmt(a, r, LBL[a], f" BH{'✓' if gec[a] else '✗'} | {ad} | kâr-al isabeti {kis(A)} vs {kis(B)}"))

    for a in ("F3", "F3b"):
        r, yon, rk = ANA[a]
        print(fmt(a, r, LBL[a], f" BH{'✓' if gec[a] else '✗'} | maliyet sonrası {f(yon * r['m60'] - MAL)} | kontrol (vr>=1, n {len(EV[a + 'K'])}) "
                                f"farkı 60dk {f(rk['m60'])} (t {f(rk['t60'], 2)}, artı {rk['arti']}/{rk['D']})"))

    print("--- HÜKÜM (fikir = testlerinin en iyisi; 🟢 için aile BH q=0,10 da şart, geçmezse 🟡)")
    for fk, testler in (("F1 emilim", ["F1", "F1-D", "F1b", "F1b-D"]), ("F2 PS sürücüsü", ["F2a", "F2b"]),
                        ("F3 sessiz geri çekilme", ["F3", "F3b"])):
        en, en_ad = "🔴", testler[0]
        for a in testler:
            l = LBL[a][0]
            if l == "🟢" and not gec[a]:
                l = "🟡"
            if SIRA[l] > SIRA[en]:
                en, en_ad = l, a
        isb = ANA[en_ad][0]["isabet"]
        if en_ad == "F2a":
            isb = float(np.mean([e["f60"] < 0 for e in T])) if T else np.nan
        if en_ad == "F2b":
            isb = float(np.mean([e["f60"] > 0 for e in M])) if M else np.nan
        print(f"{fk}: {en} (en iyi test {en_ad}: {LBL[en_ad]}, BH{'✓' if gec[en_ad] else '✗'}) → {oneri(en, isb)}")


if __name__ == "__main__":
    main()
