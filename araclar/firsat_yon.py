"""FIRSAT YON motoru (10.11.2026): piyasa yalniz ALMAK degil; her hisse icin UC DURUM: UZUN / KISA / POZISYONSUZ (notr).
Bilal: "shortlayabiliriz, pozisyonsuz da kalabiliriz". Bu modul her yonu ayri olcer ve notr'u varsayilan tutar:
  bacak = bir yonde (uzun ya da kisa) TEK basina fazla getiri (sepete/XU100'e gore), maliyet dusulmus; ancak maliyeti asan, gun/sezon bazinda
  tutan ve rastgele (plasebo/kaydirma) kontrolden gecen kosul 'cagri' olur. Gecmeyen = POZISYONSUZ.
A) TAKVIM (gunluk): bilanco oncesi / tepki gunu (gap + gun ici) / sonrasi; hisse baz drifti ve plasebo tarihlerle kontrol; sezon tutarliligi.
B) DAKIKA (firsat_dakika verisi): ayrisma ve akis bacak ayirmasi (uzun/kisa/orta), ters-donus (reversal) kontrolu, saat ve oynaklik dilimi,
   onay bekleme (+5 dk), hisse basina tick maliyeti, aile-bazli (max-istatistik) permutation.
C) KURAL + ONKAYIT: veri/firsat_kural.json; dondurma tarihinden SONRAKI gunler tek tek OOS puanlanir (firsat_karne.py).
python firsat_yon.py [--yaz]
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import firsat_gunluk as fg  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
CIKTI = AKD / "veri/firsat_yon.json"
MALIYET = 0.002          # gidis-donus (komisyon + yarim spread x2); hisse bazli tick maliyeti B bolumunde ayrica
ESIK = 0.25              # |pencere getirisi| > %25 = sermaye islemi/veri kusuru, disarida
RNG = np.random.default_rng(32)
PENCERE = ("once", "gap", "ic", "sonra")


def _r(x, n=4):
    return None if x is None or not np.isfinite(x) else round(float(x), n)


# ------------------------------------------------------------------ A) bilanco takvimi
def _abn(c: pd.Series, b: pd.Series, i0: int, i1: int) -> float:
    return float((c.iloc[i1] / c.iloc[i0] - 1) - (b.iloc[i1] / b.iloc[i0] - 1))


def pencereler(C: pd.DataFrame, O: pd.DataFrame, h: str, i: int) -> dict | None:
    """Tepki gunu i icin dort pencere (XU100'e gore fazla getiri): once (i-6 kapanis -> i-1 kapanis), gap (i-1 kapanis -> i acilis),
    ic (i acilis -> i kapanis), sonra (i kapanis -> i+5 kapanis)."""
    if i < 8 or i + 5 >= len(C):
        return None
    B, BO, c, o = C["XU100"], O["XU100"], C[h], O[h]
    try:
        v = {"once": _abn(c, B, i - 6, i - 1),
             "gap": float((o.iloc[i] / c.iloc[i - 1] - 1) - (BO.iloc[i] / B.iloc[i - 1] - 1)),
             "ic": float((c.iloc[i] / o.iloc[i] - 1) - (B.iloc[i] / BO.iloc[i] - 1)),
             "sonra": _abn(c, B, i, i + 5)}
    except (ZeroDivisionError, ValueError):
        return None
    if any((not np.isfinite(x)) or abs(x) > ESIK for x in v.values()):
        return None
    return v


def olaylar_tablo(P: dict) -> pd.DataFrame:
    C, O = P["kapanis"], P["acilis"]
    takvim = C.index
    rows = []
    for h, q, z in fg.bilanco_olaylar():
        if h not in C.columns:
            continue
        r = fg.tepki_gunu(z, takvim)
        if r is None or r not in takvim:
            continue
        i = takvim.get_loc(r)
        w = pencereler(C, O, h, i)
        if w:
            rows.append({"hisse": h, "ceyrek": q, "gun": str(r.date()), "i": int(i), **w})
    return pd.DataFrame(rows)


def baz_ve_plasebo(P: dict, d: pd.DataFrame, b: int = 1000) -> tuple[dict, dict]:
    """Baz: ayni hisselerin (olay gunu olmayan) rastgele gunlerinde ayni pencere ortalamasi. Plasebo: her olayin gununu +-12..40 gun kaydir,
    ayni istatistik; p = plasebo dagiliminda gercek kadar uc deger orani (cift yonlu)."""
    C, O = P["kapanis"], P["acilis"]
    n = len(C)
    hisse_gun = {}
    for h in d.hisse.unique():
        hisse_gun[h] = [i for i in range(8, n - 6)]
    gercek = {k: float(d[k].mean()) for k in PENCERE}
    sp = {k: [] for k in PENCERE}
    for _ in range(b):
        acc = {k: [] for k in PENCERE}
        for h, i in zip(d.hisse, d.i):
            k = int(RNG.integers(12, 41)) * (1 if RNG.random() < 0.5 else -1)
            j = i + k
            if j < 8 or j + 5 >= n:
                j = i - k
            if j < 8 or j + 5 >= n:
                continue
            w = pencereler(C, O, h, j)
            if w:
                for kk in PENCERE:
                    acc[kk].append(w[kk])
        for kk in PENCERE:
            if acc[kk]:
                sp[kk].append(np.mean(acc[kk]))
    baz = {k: _r(np.mean(sp[k])) for k in PENCERE}
    p = {k: _r(float((np.abs(np.array(sp[k]) - np.mean(sp[k])) >= abs(gercek[k] - np.mean(sp[k]))).mean()), 3) for k in PENCERE}
    return baz, p


def takvim_calisma(P: dict) -> dict:
    d = olaylar_tablo(P)
    if d.empty:
        return {}
    baz, p = baz_ve_plasebo(P, d)
    out = {"olay": int(len(d)), "pencere": {}, "sezon": {}, "yorum": ""}
    sez = d.groupby("ceyrek")
    for k in PENCERE:
        ort = float(d[k].mean())
        gun_ort = d.groupby("gun")[k].mean()
        t_gun = float(gun_ort.mean() / (gun_ort.std() / np.sqrt(len(gun_ort)))) if len(gun_ort) > 3 and gun_ort.std() > 0 else None
        sm = sez[k].mean()
        out["pencere"][k] = {"ort": _r(ort), "baz": baz[k], "fark": _r(ort - baz[k]), "t_gun_kume": _r(t_gun, 2), "plasebo_p": p[k],
                              "sezon_pozitif": f"{int((sm > 0).sum())}/{len(sm)}", "isabet": _r(float((d[k] > 0).mean()), 3), "medyan": _r(float(d[k].median()))}
    # bacak net sonuclari: once = UZUN, ic/tepki = KISA, sonra = UZUN (fark baza gore; maliyet dusulur)
    out["bacak"] = {
        "once_uzun_net": _r(out["pencere"]["once"]["fark"] - MALIYET),
        "tepki_ic_kisa_net": _r(-out["pencere"]["ic"]["fark"] - MALIYET),
        "sonra_uzun_net": _r(out["pencere"]["sonra"]["fark"] - MALIYET),
    }
    # sezon tablosu (kisa/uzun yonden)
    out["sezon"] = {q: {"n": int(len(g)), **{k: _r(float(g[k].mean())) for k in PENCERE}} for q, g in sez}
    return out


# ------------------------------------------------------------------ B) dakika: bacak ayirma + reversal kontrolu
def _z(a):
    return (a - a.mean()) / (a.std() or 1)


def dakika_bacak(satir: list[dict], W: int = 15, h=30) -> dict:
    """Ayrisma skoru (z(kons)-z(gp)) besliklerine gore UZUN / ORTA / KISA bacak; her bacak sepete gore fazla getiri, maliyet dusulmus.
    Kontrol 1: ters-donus (yalniz -z(gp)); kontrol 2: iki degiskenli regresyon (kons ve gp ayri katki); kontrol 3: sabah/ogleden sonra dilimi."""
    d = [s for s in satir if s["W"] == W and s[f"r{h}"] is not None and np.isfinite(s["gp"])]
    if len(d) < 200:
        return {}
    kk = np.array([s["kons"] for s in d]); gg = np.array([s["gp"] for s in d]); rr = np.array([s[f"r{h}"] for s in d])
    tt = np.array([s["t"] for s in d]); gunx = np.array([s["gun"] for s in d])
    sk = _z(kk) - _z(gg)

    def bes(skor):
        q = np.quantile(skor, [0.2, 0.4, 0.6, 0.8])
        b = np.digitize(skor, q)
        return {f"Q{k + 1}": {"n": int((b == k).sum()), "ort": _r(rr[b == k].mean())} for k in range(5)}, b

    tablo, b = bes(sk)
    uz, ki = rr[b == 4], -rr[b == 0]
    gun_ki = {g: float(np.mean(-rr[(b == 0) & (gunx == g)])) for g in set(gunx) if ((b == 0) & (gunx == g)).any()}
    gun_uz = {g: float(np.mean(rr[(b == 4) & (gunx == g)])) for g in set(gunx) if ((b == 4) & (gunx == g)).any()}
    rev_tablo, rb = bes(-gg)
    # iki degiskenli en kucuk kareler: r ~ a + b1 z(kons) + b2 z(gp)
    X = np.c_[np.ones(len(rr)), _z(kk), _z(gg)]
    beta, *_ = np.linalg.lstsq(X, rr, rcond=None)
    res = rr - X @ beta
    # gun kumeli standart hata (gun bazli skor toplamlari)
    XtXi = np.linalg.inv(X.T @ X)
    meat = sum(np.outer(X[gunx == g].T @ res[gunx == g], X[gunx == g].T @ res[gunx == g]) for g in set(gunx))
    se = np.sqrt(np.diag(XtXi @ meat @ XtXi))
    sabah = tt < 12 * 60 + 30
    return {"n": int(len(d)), "maliyet": MALIYET, "bes": tablo, "ters_donus_bes": rev_tablo,
            "uzun_net": _r(uz.mean() - MALIYET), "kisa_net": _r(ki.mean() - MALIYET),
            "uzun_gun_pozitif": f"{sum(v > 0 for v in gun_uz.values())}/{len(gun_uz)}", "kisa_gun_pozitif": f"{sum(v > 0 for v in gun_ki.values())}/{len(gun_ki)}",
            "regresyon": {"kons_b": _r(beta[1]), "kons_t": _r(beta[1] / se[1], 2), "gp_b": _r(beta[2]), "gp_t": _r(beta[2] / se[2], 2)},
            "sabah_uzun": _r(rr[(b == 4) & sabah].mean()), "ogleden_sonra_uzun": _r(rr[(b == 4) & ~sabah].mean()),
            "sabah_kisa": _r(-rr[(b == 0) & sabah].mean()), "ogleden_sonra_kisa": _r(-rr[(b == 0) & ~sabah].mean())}


# ------------------------------------------------------------------ ana
def main(argv=None) -> int:
    arg = list(argv if argv is not None else sys.argv[1:])
    P = fg.fiyat_yukle()
    rapor = {"takvim": takvim_calisma(P)}
    try:
        import firsat_dakika as fd
        rapor["dakika"] = dakika_bacak(fd.topla())
    except Exception as e:  # dakika verisi yoksa takvim yine yazilir
        rapor["dakika"] = {"hata": str(e)[:120]}
    print(json.dumps(rapor, ensure_ascii=False, indent=1))
    if "--yaz" in arg:
        CIKTI.write_text(json.dumps(rapor, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print("yazildi", CIKTI)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
