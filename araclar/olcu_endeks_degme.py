"""Endeks açılıştan ±k uzaklaşınca kapanışa kadar devam eder mi (22.12.2026, HUCRELER8.md C). Diskteki XU030 günlük mumları; ağ yok. Salt okur."""
import json
import pickle
import sys
from pathlib import Path

import numpy as np

YOL = [Path("C:/dev/efloud-kayit/veri/kilitpa_cache/XU030_1D.pkl"), Path("C:/dev/efloud-kayit/veri/fibdizi_cache/XU030_1D.pkl"), Path("C:/dev/efloud-kayit/veri/tarihli/diyagonal_tv_BIST_XU030_1D.json")]
SON = "2024-12-20"


def bak():
    for p in YOL:
        d = pickle.loads(p.read_bytes()) if p.suffix == ".pkl" else json.loads(p.read_text(encoding="utf-8")); print(p.name, p.parent.name, type(d).__name__, len(d))
        print(d.head(2) if hasattr(d, "head") else str(d)[:300]); print(d.tail(1) if hasattr(d, "tail") else str(d)[-150:])


def t1(x):
    return float(x.mean()), float(x.mean() / (x.std(ddof=1) / len(x) ** .5))


def olc(g, A):
    """g tarih dizisi, A [gün, OHLC]."""
    O, Y, D, K = A.T; ok = np.isfinite(A).all(1) & (Y >= np.maximum(O, K)) & (D <= np.minimum(O, K)) & (Y > D); oy = np.zeros(len(O), bool); oy[1:] = O[1:] == K[:-1]
    print("gün", len(g), g[0], g[-1], "bozuk", int((~ok).sum()), "açılış=önceki kapanış", int(oy.sum())); ok &= ~oy
    L = np.log(A); r = np.where(ok, L[:, 1] - L[:, 2], np.nan); s = np.full(len(r), np.nan)
    for t in range(20, len(r)):
        s[t] = np.nanmean(r[t - 20:t]) if np.isfinite(r[t - 20:t]).sum() >= 15 else np.nan
    son = {}
    for yon, ad in ((1, "yukarı"), (-1, "aşağı")):
        uc = L[:, 1] - L[:, 0] if yon > 0 else L[:, 0] - L[:, 2]; ka = yon * (L[:, 3] - L[:, 0])
        for sv, e in (("%0,5", np.full(len(r), .005)), ("%1", np.full(len(r), .01)), ("1s", s)):
            m = ok & np.isfinite(e) & (uc >= e + .0003); x = (ka - e - .0006) * 1e4; k = m & (g < SON); b, t = t1(x[k]); d = np.array_split(x[k], 3); y = m & (g >= SON); bt = np.sort(x[k])[::-1]
            v = dict(n=int(k.sum()), net=round(b, 1), t=round(t, 2), isabet=round(float((x[k] > 0).mean()), 3), medyan=round(float(np.median(x[k])), 1), ucte=[round(float(q.mean()), 1) for q in d], en_iyi10suz=round(float(bt[10:].mean()), 1),
                     mfe=[round(float(((uc - e) * 1e4)[k & (x > 0)].mean())), round(float(((uc - e) * 1e4)[k & (x <= 0)].mean()))], sonrasi=[int(y.sum()), *(round(q, 2) for q in t1(x[y]))])
            v["geçti"] = bool(t >= 2.64 and min(v["ucte"]) > 0); son[f"{ad} {sv}"] = v; print(f"{ad} {sv}", v)
    return son


if __name__ == "__main__":
    if "--bak" in sys.argv:
        bak()
    else:
        import datetime as dt
        d = pickle.loads(YOL[1].read_bytes()); g = np.array([(dt.datetime(1970, 1, 1) + dt.timedelta(seconds=int(x) + 10800)).strftime("%Y-%m-%d") for x in d["t"]])
        s = olc(g, np.column_stack([np.asarray(d[k], float) for k in "ohlc"]))
        Path("C:/dev/_notlar/akd30/dakika_2212/endeks_degme8.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
