"""Çözünürlük kontrolü: BIST30 1 dk verisini 5 dk ızgaraya indir; MLB/pasif ρ ve B kovaları 5 dk'lık 70 hisseyle kıyaslanır (yalnız gözlem, perm yok)."""
import sys, json
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import holding_analiz as H, evrensel_analiz as E
DATA = E.yukle_hepsi()
b30 = {h for h, D in DATA.items() if D[0]["step"] == 1}
def sub5(d):
    m = (d["t"] % 5 == 0); e = dict(d); e["t"] = d["t"][m]; e["H"] = d["H"][m]; e["L"] = d["L"][:, m]; e["step"] = 5; e["tol"] = 6; return e
def rhos(hs, D, W, kur):
    top = kur
    PAY = []; Y = []
    for d in D:
        pay, conc, onc = H.ozellik(d, W); idx = {k: i for i, k in enumerate(d["kur"])}
        PAY.append((pay, idx)); Y.append(conc)
    out = {}
    y = np.concatenate(Y)
    for k in kur:
        x = np.concatenate([(p[idx[k]] if k in idx else np.full(p.shape[1], np.nan)) for p, idx in PAY])
        r, n = H.corr_ranks(H.rank(x), H.rank(y)); out[k] = r
    return out
kur = ["MLB", "YKR", "GRM", "DZY", "MDS", "IYM", "AKM"]
res = {"b30_1dk": {}, "b30_5dk": {}, "diger70_5dk": {}}
for W in (15, 30):
    for ad, hl, fn in (("b30_1dk", sorted(b30), lambda D: D), ("b30_5dk", sorted(b30), lambda D: [sub5(d) for d in D]), ("diger70_5dk", sorted(set(DATA) - b30), lambda D: D)):
        acc = {k: [] for k in kur}
        for h in hl:
            r = rhos(h, fn(DATA[h]), W, kur)
            for k in kur:
                if not np.isnan(r[k]): acc[k].append(r[k])
        res[ad][W] = {k: (round(float(np.mean(v)), 3), len(v)) for k, v in acc.items()}
for ad in res:
    for W in (15, 30): print(ad, "W", W, {k: v[0] for k, v in res[ad][W].items()}, "n", res[ad][W]["MLB"][1])
# B: kucuk(2-10) ve buyuk(>=20) havuz, W15/30, BIST30 5dk ızgara vs 1dk vs diğer
def bstat(D, W):
    n = {"k": [0.0, 0.0], "b": [0.0, 0.0]}
    for d in D:
        pay, conc, onc = H.ozellik(d, W)
        ok = ~np.isnan(conc)
        for nm, lo, hi in (("k", .02, .10), ("b", .20, 9)):
            for s in (1, -1):
                m = (s * np.nan_to_num(pay, nan=-9) >= lo) & (s * np.nan_to_num(pay, nan=-9) < hi) & ok[None, :]
                n[nm][0] += s * (m * np.nan_to_num(conc)[None, :]).sum(); n[nm][1] += m.sum()
    return {k: round(v[0] / v[1], 3) if v[1] else None for k, v in n.items()}
for W in (15, 30):
    for ad, hl, fn in (("b30_1dk", sorted(b30), lambda D: D), ("b30_5dk", sorted(b30), lambda D: [sub5(d) for d in D]), ("diger70_5dk", sorted(set(DATA) - b30), lambda D: D)):
        # hisse-ağırlıksız ortalama
        v = [bstat(fn(DATA[h]), W) for h in hl]
        print("B", ad, "W", W, {k: round(float(np.mean([x[k] for x in v if x[k] is not None])), 3) for k in ("k", "b")})
Path("C:/dev/akd30/veri/evrensel_cozunurluk.json").write_text(json.dumps(res), encoding="utf-8")
