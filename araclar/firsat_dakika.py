"""FIRSAT motoru, dakika katmani (10.11.2026). 30 hisse x dakika AKD: akis payi (hacme oranla), alici-satici dengesi, ALGO imzasi, ileri getiri.
LLM yok. Veri: TAKAS_KOK/data/raw/anlik/<GUN>/{seri,seri_hacim}/<HHMM>.json (gun basindan KUMULATIF), fiyat_1dk.json.
Ozellik (pencere W dk): kons = (en buyuk 5 alicinin Dnet_tl - en buyuk 5 saticinin |Dnet_tl|) / Dhacim_tl   [hacim payi, isaretli]
  algo = bir kurumun pencerede >=%70 dakikada AYNI yonde birikmesi + pay >= %8 (TWAP/VWAP imzasi) ; ilerleme = kurumun gunluk payi.
Hedef: +15/+30/+60 dk ve kapanis getirisi, BIST30 esit agirlikli sepete gore FAZLA. Orneklem pencere kadar aralikla (ortusme yok).
Durustluk: yalniz 7-8 islem gunu -> hukum degil IPUCU; esik 'bir gun disarida' (leave-one-day-out); rastgele kaydirma (permutation) p;
gun bazli yon tutarliligi. Canli kullanim icin skor(seri,hacim,fiyat,t) fonksiyonu (firsat_canli) ayni mantigi tek dakikaya uygular.
Cikti: veri/firsat_dakika.json ; python firsat_dakika.py [--yaz]
"""
from __future__ import annotations

import json
import math
import os
import sys
from array import array
from pathlib import Path

import numpy as np

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw/anlik"
AKD = Path(__file__).resolve().parents[1]
CIKTI = AKD / "veri/firsat_dakika.json"
W_LIST = (15, 30)
UFUK = (15, 30, 60, "kapanis")
TOPK = 5
ALGO_SURE, ALGO_ORAN, ALGO_PAY = 15, 0.70, 0.08
RNG = np.random.default_rng(31)


def dk(s: str) -> int:
    s = s.replace(":", "")
    return int(s[:2]) * 60 + int(s[2:4])


def _r(x, n=4):
    return None if x is None or not np.isfinite(x) else round(float(x), n)


def gunler() -> list[str]:
    return sorted(p.name for p in KOK.iterdir() if p.is_dir() and (p / "seri").is_dir() and len(list((p / "seri").glob("*.json"))) > 100)


_KOD: dict = {}
_GUN: dict = {"g": None, "d": {}}   # 23.12: canlı döngü her turda günün ~970 dosyasını baştan okuyordu; yalnız SON okunan gün bellekte durur, değişen dosya (imza) yeniden okunur


def _dosya(p: Path):
    try:
        st = p.stat()
    except OSError:
        return None
    im, k = (st.st_mtime_ns, st.st_size), (p.parent.name, p.name)
    e = _GUN["d"].get(k)
    if e is None or e[0] != im:
        d = json.loads(p.read_text(encoding="utf-8"))
        if p.parent.name == "seri":   # sıkı biçim: {hisse: (kurum kodları, net TL dizisi)}; kod demeti dakikalar arasında ortak
            d = {h: (_KOD.setdefault(t := tuple(r[0] for r in x), t), array("d", (r[2] for r in x))) for h, x in d.items()}
        e = _GUN["d"][k] = (im, d)
    return e[1]


def gun_yukle(g: str):
    """-> t (dk dizisi), fiyat[h]: dizi t'ye hizali (ffill), hacim[h]: kumulatif TL, net[h]: {kurum: dizi kumulatif net TL}"""
    d = KOK / g
    fj = json.loads((d / "fiyat_1dk.json").read_text(encoding="utf-8"))["f"]
    dosyalar = sorted((d / "seri").glob("*.json"))
    ts = [dk(p.stem) for p in dosyalar]
    seri, hac = [], []
    if _GUN["g"] != g:
        _GUN.update(g=g, d={})
        _KOD.clear()
    for p in dosyalar:
        q = d / "seri_hacim" / p.name
        seri.append(_dosya(p) or {})
        hac.append(_dosya(q) or {})
    hisseler = sorted(set().union(*[set(s) for s in seri]))
    T = np.array(ts)
    out = {}
    for h in hisseler:
        f = {dk(k): v for k, v in fj.get(h, {}).items()}
        if len(f) < 100:
            continue
        fa = np.full(len(T), np.nan)
        last = np.nan
        for i, t in enumerate(T):
            last = f.get(int(t), last)
            fa[i] = last
        hv = np.array([x.get(h, np.nan) for x in hac], float)
        kur = {}
        for i, s in enumerate(seri):
            for k, tl in zip(*s.get(h, ((), ()))):
                if k not in kur:   # 23.12: setdefault her satırda boş dizi üretiyordu (günde ~630 bin)
                    kur[k] = np.full(len(T), np.nan)
                kur[k][i] = tl
        for k in kur:   # bosluklari doldur (kurum listeden dustuyse son deger)
            a = kur[k]
            m = np.isnan(a)
            idx = np.where(~m, np.arange(len(a)), 0)
            np.maximum.accumulate(idx, out=idx)
            kur[k] = np.where(np.arange(len(a)) >= np.argmax(~m), a[idx], np.nan) if (~m).any() else a
        out[h] = {"fiyat": fa, "hacim": hv, "net": kur}
    return T, out


def ozellik(net: dict, hv: np.ndarray, i: int, W: int):
    """i anindaki W dk'lik pencere: kons, algo (kurum, oran, pay)."""
    if i - W < 0 or np.isnan(hv[i]) or np.isnan(hv[i - W]) or hv[i] - hv[i - W] <= 0:
        return None
    dh = hv[i] - hv[i - W]
    dn = {}
    for k, a in net.items():
        if np.isnan(a[i]):
            continue
        b = a[i - W] if not np.isnan(a[i - W]) else 0.0   # pencere basinda listede degildi -> 0 varsay
        dn[k] = a[i] - b
    if not dn:
        return None
    v = np.array(list(dn.values()))
    pos = np.sort(v[v > 0])[::-1]
    neg = np.sort(-v[v < 0])[::-1]
    kons = (pos[:TOPK].sum() - neg[:TOPK].sum()) / dh
    # algo: dakika dakika artislarinda ayni yon orani (son ALGO_SURE dk)
    algo = None
    if W >= ALGO_SURE:
        en = None
        for k, a in net.items():
            seg = a[i - ALGO_SURE:i + 1]
            if np.isnan(seg).any():
                continue
            dif = np.diff(seg)
            nz = dif[dif != 0]
            if len(dif) == 0:
                continue
            yon = np.sign(dif.sum())
            if yon == 0:
                continue
            oran = float((np.sign(dif) == yon).mean())
            pay = abs(seg[-1] - seg[0]) / max(hv[i] - hv[i - ALGO_SURE], 1)
            if oran >= ALGO_ORAN and pay >= ALGO_PAY and (en is None or pay > en[2]):
                en = (k, oran, pay, int(yon))
        algo = en
    return kons, algo


def ileri(fa: np.ndarray, i: int, h) -> float | None:
    j = len(fa) - 1 if h == "kapanis" else i + h
    if j >= len(fa) or j <= i or np.isnan(fa[i]) or np.isnan(fa[j]):
        return None
    return fa[j] / fa[i] - 1


def topla() -> list[dict]:
    satir = []
    for g in gunler():
        T, D = gun_yukle(g)
        if len(D) < 10:
            continue
        # esit agirlikli sepet fiyat serisi (sepet getirisi = hisse getirilerinin ortalamasi)
        P = np.vstack([v["fiyat"] for v in D.values()])
        for W in W_LIST:
            for i in range(max(W, 30), len(T) - 1, W):           # ortusmeyen
                if T[i] < 10 * 60 + 15 or T[i] > 17 * 60 + 30:      # acilis gurultusu ve kapanis ayni
                    continue
                # sepet ileri getirisi
                bench = {}
                for h in UFUK:
                    r = [ileri(v["fiyat"], i, h) for v in D.values()]
                    r = [x for x in r if x is not None]
                    bench[h] = np.mean(r) if len(r) > 10 else None
                for hs, v in D.items():
                    o = ozellik(v["net"], v["hacim"], i, W)
                    if o is None:
                        continue
                    kons, algo = o
                    gp = v["fiyat"][i] / v["fiyat"][i - W] - 1 if not np.isnan(v["fiyat"][i - W]) else np.nan
                    row = {"gun": g, "hisse": hs, "W": W, "t": int(T[i]), "kons": kons, "gp": gp,
                           "algo": None if algo is None else {"k": algo[0], "oran": algo[1], "pay": algo[2], "yon": algo[3]}}
                    for h in UFUK:
                        f = ileri(v["fiyat"], i, h)
                        row[f"r{h}"] = None if f is None or bench[h] is None else f - bench[h]
                    satir.append(row)
    return satir


def tut(satir, W, h, esik_q=0.8):
    """Leave-one-day-out: her gun icin esikler DIGER gunlerden; yuksek kons -> uzun, dusuk -> kisa; ort. fazla getiri (kisa isaret cevrik)."""
    d = [s for s in satir if s["W"] == W and s[f"r{h}"] is not None]
    gl = sorted({s["gun"] for s in d})
    sig, gun_sonuc = [], {}
    for g in gl:
        egit = np.array([s["kons"] for s in d if s["gun"] != g])
        hi, lo = np.quantile(egit, esik_q), np.quantile(egit, 1 - esik_q)
        t = [s for s in d if s["gun"] == g]
        a = [s[f"r{h}"] for s in t if s["kons"] >= hi] + [-s[f"r{h}"] for s in t if s["kons"] <= lo]
        gun_sonuc[g] = float(np.mean(a)) if a else None
        sig += a
    sig = np.array(sig)
    return sig, gun_sonuc


def perm_p(satir, W, h, b=300, esik_q=0.8):
    """Kontrol: her (gun,hisse) icinde kons'u zaman ekseninde dairesel kaydir -> ayni istatistik; gercek >= kaydirilmis oranı."""
    d = [s for s in satir if s["W"] == W and s[f"r{h}"] is not None]
    if len(d) < 50:
        return float("nan")
    kons = np.array([s["kons"] for s in d])
    ret = np.array([s[f"r{h}"] for s in d])
    hi, lo = np.quantile(kons, esik_q), np.quantile(kons, 1 - esik_q)
    gercek = np.r_[ret[kons >= hi], -ret[kons <= lo]].mean()
    grup = {}
    for ix, s in enumerate(d):
        grup.setdefault((s["gun"], s["hisse"]), []).append(ix)
    sp = []
    for _ in range(b):
        k2 = kons.copy()
        for ixs in grup.values():
            if len(ixs) > 3:
                k2[ixs] = np.roll(kons[ixs], int(RNG.integers(1, len(ixs))))
        sp.append(np.r_[ret[k2 >= hi], -ret[k2 <= lo]].mean())
    return float((np.array(sp) >= gercek).mean())


def algo_calisma(satir, h):
    """Algo imzasi gorulunce kurum yonunde ileri getiri (fazla) ; kontrol: ayni pencerede kons'a gore esdeger yon."""
    d = [s for s in satir if s["algo"] and s[f"r{h}"] is not None]
    if not d:
        return {"n": 0}
    g = np.array([s["algo"]["yon"] * s[f"r{h}"] for s in d])
    gl = {}
    for s, x in zip(d, g):
        gl.setdefault(s["gun"], []).append(x)
    return {"n": int(len(g)), "ort": _r(g.mean()), "isabet": _r((g > 0).mean(), 3), "gun_sayisi": len(gl),
            "gun_pozitif": int(sum(np.mean(v) > 0 for v in gl.values())),
            "alici_algo_ort": _r(np.mean([x for s, x in zip(d, g) if s["algo"]["yon"] > 0]) if any(s["algo"]["yon"] > 0 for s in d) else None),
            "satici_algo_ort": _r(np.mean([x for s, x in zip(d, g) if s["algo"]["yon"] < 0]) if any(s["algo"]["yon"] < 0 for s in d) else None)}


def ayrisma(satir, W=15, h=30, b=300):
    """Fiyat-akis AYRISMASI: kons yuksek ama fiyat ayni pencerede dusuk/yatay (emilim) -> uzun; tersi -> kisa.
    skor = z(kons) - z(gp) (pencere basina kesit z). Leave-one-day-out ust/alt %20; permutation: gp'yi kaydir."""
    d = [s for s in satir if s["W"] == W and s[f"r{h}"] is not None and np.isfinite(s["gp"])]
    if len(d) < 100:
        return {}
    kk = np.array([s["kons"] for s in d]); gg = np.array([s["gp"] for s in d]); rr = np.array([s[f"r{h}"] for s in d])
    z = lambda a: (a - a.mean()) / (a.std() or 1)
    sk = z(kk) - z(gg)
    gunx = np.array([s["gun"] for s in d])
    sig, gunsonuc = [], {}
    for g in sorted(set(gunx)):
        m = gunx == g
        hi, lo = np.quantile(sk[~m], 0.8), np.quantile(sk[~m], 0.2)
        a = np.r_[rr[m][sk[m] >= hi], -rr[m][sk[m] <= lo]]
        gunsonuc[g] = float(a.mean()) if len(a) else None
        sig += list(a)
    sig = np.array(sig)
    hi, lo = np.quantile(sk, 0.8), np.quantile(sk, 0.2)
    gercek = np.r_[rr[sk >= hi], -rr[sk <= lo]].mean()
    grup = {}
    for ix, s in enumerate(d):
        grup.setdefault((s["gun"], s["hisse"]), []).append(ix)
    sp = []
    for _ in range(b):
        g2 = gg.copy()
        for ixs in grup.values():
            if len(ixs) > 3:
                g2[ixs] = np.roll(gg[ixs], int(RNG.integers(1, len(ixs))))
        s2 = z(kk) - z(g2)
        sp.append(np.r_[rr[s2 >= hi], -rr[s2 <= lo]].mean())
    gk = [v for v in gunsonuc.values() if v is not None]
    return {"n": int(len(sig)), "ort": _r(sig.mean()), "isabet": _r((sig > 0).mean(), 3),
            "gun_pozitif": f"{sum(v > 0 for v in gk)}/{len(gk)}", "perm_p": _r(float((np.array(sp) >= gercek).mean()), 3)}


def hisse_dakika_profil(satir) -> dict:
    """Hisse basina: akis payi tepkisi (ayni pencere kons ~ fiyat) ve ileri egim (+30dk), gun tutarliligi."""
    out = {}
    for hs in sorted({s["hisse"] for s in satir}):
        d = [s for s in satir if s["hisse"] == hs and s["W"] == 15 and s["r30"] is not None and np.isfinite(s["gp"])]
        if len(d) < 40:
            continue
        k = np.array([s["kons"] for s in d]); r = np.array([s["r30"] for s in d]); gp = np.array([s["gp"] for s in d])
        rk = lambda a: np.argsort(np.argsort(a))
        ic_t = float(np.corrcoef(rk(k), rk(r))[0, 1]); ic_e = float(np.corrcoef(rk(k), rk(gp))[0, 1])
        gl = {}
        for s in d:
            gl.setdefault(s["gun"], []).append((s["kons"], s["r30"]))
        gun_isaret = [np.sign(np.corrcoef(rk([a for a, _ in v]), rk([b for _, b in v]))[0, 1]) for v in gl.values() if len(v) >= 8]
        out[hs] = {"n": len(d), "ic_esanli": _r(ic_e, 3), "ic_ileri30": _r(ic_t, 3),
                   "gun_tutarli": _r(float(np.mean(np.array(gun_isaret) == np.sign(ic_t))) if gun_isaret else None, 2)}
    return out


def main(argv=None) -> int:
    arg = list(argv if argv is not None else sys.argv[1:])
    satir = topla()
    gl = sorted({s["gun"] for s in satir})
    rapor = {"gun": gl, "satir": len(satir), "sinama": {}, "algo": {}}
    for W in W_LIST:
        for h in UFUK:
            sig, gs = tut(satir, W, h)
            if len(sig) < 20:
                continue
            gk = [v for v in gs.values() if v is not None]
            rapor["sinama"][f"W{W}_{h}"] = {
                "n": int(len(sig)), "ort": _r(sig.mean()), "isabet": _r((sig > 0).mean(), 3),
                "gun_pozitif": f"{sum(v > 0 for v in gk)}/{len(gk)}", "perm_p": _r(perm_p(satir, W, h), 3)}
    for h in UFUK:
        rapor["algo"][str(h)] = algo_calisma(satir, h)
    rapor["ayrisma"] = {f"W{W}_{h}": ayrisma(satir, W, h) for W in W_LIST for h in (15, 30, 60)}
    rapor["profil"] = hisse_dakika_profil(satir)
    print(json.dumps({k: rapor[k] for k in ("ayrisma",)}, ensure_ascii=False, indent=1))
    if "--yaz" in arg:
        CIKTI.write_text(json.dumps(rapor, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print("yazildi", CIKTI)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
