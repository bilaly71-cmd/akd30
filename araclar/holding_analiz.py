"""Holding hisseleri (KCHOL, SAHOL 1 dk; AGHOL ALARK DOHOL GLYHO PAHOL TKFEN BINHO 5 dk) için dakikalık AKD x fiyat x GERÇEK hacim çalışması.
LLM'siz; token maliyeti ≈ 0. Kullanım: python holding_analiz.py [--perm 2000]

ÖN KAYIT (koşudan önce yazıldı, 07.11.2026):
  Birim: hisse-gün-an. Pay = kurum net TL / aynı penceredeki GERÇEK işlem hacmi TL (seri_hacim; vekil değil).
    pencere payı = Δlot × fiyat(t) / Δhacim(t0→t); kümüle pay = lot(t) × fiyat(t) / hacim(t). Kurum seti = o hissede en yüksek brüt akışlı 10.
  Hedefler: eşzamanlı getiri (pencere içi), ileri getiri +5/+15/+30/+60 dk, kapanış; giriş = SONRAKİ dakika (t+δ), XU030'a göre arındırılmış.
  İstatistik: rank-korelasyon (Pearson on ranks) ve doz-cevap kovaları; sıfır dağılımı = her gün için fiyat serisini rastgele DAİRESEL KAYDIRMA
    (otokorelasyonu ve günün sürüklenmesini korur; 2000 perm). Aile başına Benjamini-Hochberg FDR. Etkin n ≈ gün sayısı (5): hüküm değil KEŞİF.
  Ana hipotezler (yalnız bunlar 'sınama'; gerisi keşif): H1 pay yükseldikçe EŞZAMANLI getiri artar (doz-cevap). H2 baskın alıcı/satıcı sonrası
    +15/+30/+60 dk getiri sıfırdan farklıdır. H3 kurumlar trend-takipçi/karşı-trend diye ayrışır (önceki pencere getirisiyle ilişki).
  H4 (holding): aynı kurum KCHOL ve SAHOL'da ters yönde ise KCHOL−SAHOL farkı sonraki 30 dk'da kapanır/açılır.
"""
from __future__ import annotations
import json, os, sys, math
from pathlib import Path
import numpy as np

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw/anlik"
CIKTI = Path(__file__).resolve().parents[1] / "veri"
BIST30_H = ["KCHOL", "SAHOL"]
DIGER_H = ["AGHOL", "ALARK", "DOHOL", "GLYHO", "PAHOL", "TKFEN", "BINHO"]
WIN = (5, 15, 30, 60)
UFUK = (5, 15, 30, 60, "kapanis")
RNG_SEED = 20261107
M0, M1 = 10 * 60 + 30, 17 * 60 + 30          # sinyal penceresi 10:30-17:30
KAPANIS_M = 18 * 60 + 8
MALIYET = 0.10                               # % gidiş-dönüş varsayımı (komisyon + fark)


def dk(s):
    s = s.replace(":", ""); return int(s[:2]) * 60 + int(s[2:4])


def gunler():
    return sorted(p.name for p in KOK.iterdir() if p.is_dir() and len(p.name) == 10 and (p / "seri").exists() and (p / "fiyat_1dk.json").exists())


def dakika_vektor(d):
    v = np.full(1100, np.nan)
    for k, x in d.items():
        m = dk(k)
        if m < 1100: v[m] = x
    last, age = np.nan, 99
    for m in range(1100):
        if not np.isnan(v[m]): last, age = v[m], 0
        else:
            age += 1
            if age <= 3: v[m] = last
    return v


def ffill_tam(d):
    v = dakika_vektor(d)
    last = np.nan
    for m in range(1091):
        if not np.isnan(v[m]): last = v[m]
        elif not np.isnan(last): v[m] = last
    return v


def yukle(hisse):
    """[{gun, t(np), P, X, H, kur[list], L(K×T)}] — hissenin her günü."""
    uz = hisse in BIST30_H
    out = []
    for gun in gunler():
        g = KOK / gun
        fj = json.loads((g / "fiyat_1dk.json").read_text(encoding="utf-8"))["f"]
        if hisse not in fj: continue
        pm, xm = dakika_vektor(fj[hisse]), dakika_vektor(fj.get("XU030", {}))
        snaps = []
        for p in sorted((g / ("seri" if uz else "seri100")).glob("*.json")):
            try: j = json.loads(p.read_text(encoding="utf-8"))
            except Exception: continue
            if uz:
                rows = j.get(hisse); hac = None
                hp = g / "seri_hacim" / p.name
                if hp.exists():
                    try: hac = json.loads(hp.read_text(encoding="utf-8")).get(hisse)
                    except Exception: pass
            else:
                rows = (j.get("seri") or {}).get(hisse); hac = (j.get("hacim") or {}).get(hisse)
            if not rows or not hac: continue
            snaps.append((dk(p.stem), {r[0]: r[1] for r in rows}, float(hac)))
        if len(snaps) < 30: continue
        snaps.sort(key=lambda s: s[0])
        t, H, last = [], [], 0
        kur = sorted({k for s in snaps for k in s[1]})
        ki = {k: i for i, k in enumerate(kur)}
        L = np.zeros((len(kur), len(snaps)))
        sel = []
        for i, (m, lots, h) in enumerate(snaps):
            if h < last: continue                      # kümülatif hacim geri gitmez: bozuk kayıt
            last = h; sel.append(i)
        snaps = [snaps[i] for i in sel]
        L = np.zeros((len(kur), len(snaps)))
        for i, (m, lots, h) in enumerate(snaps):
            for k, v in lots.items(): L[ki[k], i] = v
        out.append({"pmf": ffill_tam(fj[hisse]), "xmf": ffill_tam(fj.get("XU030", {})), "gun": gun, "t": np.array([s[0] for s in snaps]), "H": np.array([s[2] for s in snaps]), "kur": kur, "L": L, "pm": pm, "xm": xm,
                    "step": 1 if uz else 5, "tol": 2 if uz else 6})
    return out


def idx_onceki(t, hedef, tol):
    j = np.searchsorted(t, hedef, side="right") - 1
    ok = (j >= 0)
    jj = np.where(ok, j, 0)
    ok &= (hedef - t[jj] <= tol)
    return np.where(ok, jj, -1)


def ozellik(d, W):
    """K×T pay, T eşzamanlı getiri (XU'ya göre arındırılmış %), T önceki-pencere getirisi, T maske."""
    t, H, L, pm, xm = d["t"], d["H"], d["L"], d["pm"], d["xm"]
    T = len(t)
    P = pm[t]; X = xm[t]
    pay = np.full((L.shape[0], T), np.nan); conc = np.full(T, np.nan); onc = np.full(T, np.nan)
    if W == "cum":
        sig = (H > 0) & (t >= M0)
        pay[:, sig] = L[:, sig] * P[sig] / H[sig]
        return pay, conc, onc
    j = idx_onceki(t, t - W, d["tol"])
    ok = (j >= 0) & (t >= M0)
    ii = np.where(ok)[0]; jj = j[ii]
    dH = H[ii] - H[jj]
    good = dH > 0
    ii, jj, dH = ii[good], jj[good], dH[good]
    pay[:, ii] = (L[:, ii] - L[:, jj]) * P[ii] / dH
    conc[ii] = ((P[ii] / pm[t[jj]] - 1) - (X[ii] / xm[t[jj]] - 1)) * 100
    j2 = idx_onceki(t, t - 2 * W, d["tol"])
    k2 = np.where(ok & (j2 >= 0))[0]
    onc[k2] = ((pm[t[j[k2]]] / pm[t[j2[k2]]] - 1) - (xm[t[j[k2]]] / xm[t[j2[k2]]] - 1)) * 100
    return pay, conc, onc


def ileri(d, h):
    t, pm, xm = d["t"], d["pm"], d["xm"]
    e = t + d["step"]
    out = np.full(len(t), np.nan)
    c = (t <= M1) & (t >= M0)
    x = (e + (0 if h == "kapanis" else h))
    with np.errstate(all="ignore"):
        if h == "kapanis":
            a, b = pm[e], np.full(len(t), d["pmf"][1090])
            ax, bx = xm[e], np.full(len(t), d["xmf"][1090])
        else:
            a, b = pm[e], pm[np.minimum(x, 1099)]
            ax, bx = xm[e], xm[np.minimum(x, 1099)]
        r = ((b / a - 1) - (bx / ax - 1)) * 100
    out[c] = r[c]
    return out


def rank(x):
    o = np.full(x.shape, np.nan); m = ~np.isnan(x)
    if m.sum() < 2: return o
    r = np.argsort(np.argsort(x[m])).astype(float)
    o[m] = (r - r.mean()) / (r.std() + 1e-12)
    return o


def corr_ranks(xr, yr):
    m = ~np.isnan(xr) & ~np.isnan(yr)
    n = m.sum()
    if n < 40: return np.nan, n
    a, b = xr[m], yr[m]
    a = a - a.mean(); b = b - b.mean()
    return float((a * b).sum() / (math.sqrt((a * a).sum() * (b * b).sum()) + 1e-12)), n


class Perm:
    """Gün içi dairesel kaydırma; aynı kaydırmalar tüm testlerde (aile içi bağımlılığı korur)."""
    def __init__(self, uzunluklar, n):
        rng = np.random.default_rng(RNG_SEED)
        self.kes = np.cumsum([0] + list(uzunluklar)); self.n = n
        self.kay = [[int(rng.integers(max(10, u // 8), max(11, u - u // 8))) for u in uzunluklar] for _ in range(n)]

    def kaydir(self, y, p):
        out = np.empty_like(y)
        for g, s in enumerate(self.kay[p]):
            a, b = self.kes[g], self.kes[g + 1]
            out[a:b] = np.roll(y[a:b], s)
        return out


def pval(stat, nulls):
    nulls = np.array([v for v in nulls if not np.isnan(v)])
    if np.isnan(stat) or len(nulls) < 50: return np.nan, np.nan
    return float((np.abs(nulls) >= abs(stat)).mean() * (len(nulls)) / len(nulls)), float((stat - nulls.mean()) / (nulls.std() + 1e-12))


def bh(pl, q=0.10):
    idx = [i for i, p in enumerate(pl) if not np.isnan(p)]
    o = sorted(idx, key=lambda i: pl[i]); m = len(o); cut = -1
    for r, i in enumerate(o, 1):
        if pl[i] <= q * r / m: cut = r
    return {i for r, i in enumerate(o, 1) if r <= cut}


def analiz_hisse(hisse, nperm):
    D = yukle(hisse)
    if not D: return None
    uz = [len(d["t"]) for d in D]
    perm = Perm(uz, nperm)
    # kurum seti: brüt akışı en yüksek 10
    br = {}
    for d in D:
        for i, k in enumerate(d["kur"]):
            br[k] = br.get(k, 0) + float(np.abs(np.diff(d["L"][i])).sum())
    top = [k for k, _ in sorted(br.items(), key=lambda x: -x[1])[:10]]
    def stack(fn):
        return [fn(d) for d in D]
    def kmat(d, a, top=top):
        idx = {k: i for i, k in enumerate(d["kur"])}
        o = np.full((len(top), a.shape[1]), np.nan)
        for r, k in enumerate(top):
            if k in idx: o[r] = a[idx[k]]
        return o
    Y = {h: np.concatenate([ileri(d, h) for d in D]) for h in UFUK}
    Yr = {h: rank(Y[h]) for h in UFUK}
    sonuc = {"hisse": hisse, "gunler": [d["gun"] for d in D], "n_an": int(sum(uz)), "kurumlar": top, "adim_dk": D[0]["step"], "pencere": {}}
    for W in ("cum",) + WIN:
        pays, concs, oncs = zip(*[ozellik(d, W) for d in D])
        PAY = np.concatenate([kmat(d, p) for d, p in zip(D, pays)], axis=1)
        CONC = np.concatenate(concs); ONC = np.concatenate(oncs)
        hedefler = dict(Y)
        hedefler_r = dict(Yr)
        if W != "cum":
            hedefler["esz"] = CONC; hedefler_r["esz"] = rank(CONC)
        res = {"kurum": {}, "doz": {}, "stil": {}, "kural": {}}
        # --- kurum bazlı korelasyon (aile: kurum × hedef)
        fam = []
        for r, k in enumerate(top):
            xr = rank(PAY[r])
            for hname, yr in hedefler_r.items():
                stat, n = corr_ranks(xr, yr)
                ytmp = perm_ranks_cache(perm, hedefler[hname], nperm)
                p_, z = pval(stat, [corr_ranks(xr, ytmp[p])[0] for p in range(nperm)])
                fam.append((k, hname, stat, n, p_, z))
        keep = bh([f[4] for f in fam])
        for i, (k, hname, stat, n, p_, z) in enumerate(fam):
            res["kurum"].setdefault(k, {})[hname] = {"rho": round(stat, 3) if not np.isnan(stat) else None, "n": int(n), "p": round(p_, 3) if not np.isnan(p_) else None,
                                                    "z": round(z, 2) if not np.isnan(z) else None, "fdr": i in keep}
        # --- doz-cevap (havuz: tüm top kurumlar; işaretli getiri = kurum yönünde)
        kovalar = [(0.02, 0.05), (0.05, 0.10), (0.10, 0.20), (0.20, 9.0)] if W != "cum" else [(0.01, 0.03), (0.03, 0.06), (0.06, 0.12), (0.12, 9.0)]
        for hname in ("esz", 5, 15, 30, 60, "kapanis"):
            if W == "cum" and hname == "esz": continue
            base = hedefler[hname]
            for tar, isr in (("alici", 1), ("satici", -1)):
                for lo, hi in kovalar:
                    mask = (isr * PAY >= lo) & (isr * PAY < hi)
                    cols = np.where(mask)[1]
                    raws = perm_raw_cache(perm, base, nperm)
                    def stat_f(y):
                        v = y[cols]; v = v[~np.isnan(v)]
                        return (isr * v.mean(), len(v)) if len(v) >= 15 else (np.nan, len(v))
                    st, n = stat_f(base)
                    nl = [stat_f(raws[p])[0] for p in range(nperm)] if n >= 15 else []
                    p_, z = pval(st, nl) if n >= 15 else (np.nan, np.nan)
                    pos = None
                    if n >= 15:
                        v = base[cols]; v = v[~np.isnan(v)]
                        pos = round(float((isr * v > 0).mean() * 100), 1)
                    res["doz"].setdefault(f"{hname}", {}).setdefault(tar, []).append(
                        {"pay": f"{lo:.2f}-{hi:.2f}" if hi < 9 else f">={lo:.2f}", "n": int(n), "ort": None if np.isnan(st) else round(st, 3),
                         "isabet": pos, "p": None if np.isnan(p_) else round(p_, 3), "z": None if np.isnan(z) else round(z, 2)})
        # --- stil (trend-takip / karşı-trend): pay(t) ile ÖNCEKİ pencere getirisi
        if W != "cum":
            fam2 = []
            for r, k in enumerate(top):
                xr = rank(PAY[r]); stat, n = corr_ranks(xr, rank(ONC))
                ytmp = perm_ranks_cache(perm, ONC, nperm)
                p_, z = pval(stat, [corr_ranks(xr, ytmp[p])[0] for p in range(nperm)])
                res["stil"][k] = {"rho": None if np.isnan(stat) else round(stat, 3), "n": int(n), "p": None if np.isnan(p_) else round(p_, 3)}
        sonuc["pencere"][str(W)] = res
    return sonuc


_CACHE = {}
def perm_ranks_cache(perm, base, nperm):
    key = (id(perm), base.tobytes()[:64], len(base), float(np.nansum(base)))
    if key not in _CACHE:
        raw = [perm.kaydir(base, p) for p in range(nperm)]
        _CACHE[key] = ([rank(r) for r in raw], raw)
    return _CACHE[key][0]


def perm_raw_cache(perm, base, nperm):
    perm_ranks_cache(perm, base, nperm)
    key = (id(perm), base.tobytes()[:64], len(base), float(np.nansum(base)))
    return _CACHE[key][1]


def main():
    nperm = 2000
    if "--perm" in sys.argv: nperm = int(sys.argv[sys.argv.index("--perm") + 1])
    hisseler = BIST30_H + DIGER_H
    if "--hisse" in sys.argv: hisseler = sys.argv[sys.argv.index("--hisse") + 1].split(",")
    CIKTI.mkdir(exist_ok=True)
    for h in hisseler:
        r = analiz_hisse(h, nperm)
        if not r: print(h, "veri yok"); continue
        (CIKTI / f"holding_{h}.json").write_text(json.dumps(r, ensure_ascii=False), encoding="utf-8")
        print(h, "tamam", r["n_an"], "an", len(r["gunler"]), "gün")


if __name__ == "__main__":
    main()
