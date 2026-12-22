"""HUCRELER8 C2: endeks devam bulgusunun karşı sınavı. Giriş görülen fiyattan (geçen mumun kapanışı), açılış sıçraması ayrılır. Diskteki mumlar; ağ yok."""
import datetime as dt
import json
import pickle

import numpy as np

MAL = 3.0


def yukle(p):
    d = pickle.load(open(p, "rb")) if p.endswith("pkl") else json.load(open(p, encoding="utf-8"))
    z = [dt.datetime(1970, 1, 1) + dt.timedelta(seconds=int(x) + 10800) for x in d["t"]]; A = np.column_stack([np.asarray(d[k], float) for k in "ohlc"]); g = {}
    for i, t in enumerate(z):
        if t.strftime("%Y-%m-%d") != "2026-11-17":
            g.setdefault(t.strftime("%Y-%m-%d"), []).append((t.hour * 60 + t.minute, *A[i]))
    return {k: np.array(sorted(v)) for k, v in g.items()}


def oz(r):
    r = np.array(r, float)
    if len(r) < 10:
        return f"n{len(r)}"
    return f"n{len(r):4} net{r.mean():+6.1f} t{r.mean() / (r.std(ddof=1) / len(r) ** .5):+5.2f} isb{(r > 0).mean():.2f} med{np.median(r):+.0f}"


def kos(G, mum, k, acilis):
    """acilis 'ilk' = ilk mumun açılışı, '10' = 10:00 sonrası ilk mumun kapanışı (bayatlık yok). Dönüş: tür -> [(gün, yön, net bp)]."""
    s = {"seviyede doldu": [], "geçen mumun kapanışı": [], "ilk saat sonrası, seviyede": [], "ilk saat sonrası, kapanış": []}
    for g, m in G.items():
        m = m[m[:, 0] <= 18 * 60]; j0 = int(np.argmax(m[:, 0] >= 600))
        if len(m) < 5 or m[j0, 0] < 600:
            continue
        r = m[0, 1] if acilis == "ilk" else m[j0, 4]; bas = j0 if acilis == "ilk" else j0 + 1; son = np.log(m[-1, 4])
        for y in (1, -1):
            sv = np.log(r) + y * k; uc = np.log(m[:, 2 if y > 0 else 3]); w = [i for i in range(bas, len(m)) if y * (uc[i] - sv) >= 0]
            if not w or w[0] >= len(m) - 1:
                continue
            i = w[0]; a = y * (son - sv) * 1e4 - MAL; b = y * (son - np.log(m[i, 4])) * 1e4 - MAL
            s["seviyede doldu"].append((g, y, a)); s["geçen mumun kapanışı"].append((g, y, b))
            if m[i, 0] >= 660:
                s["ilk saat sonrası, seviyede"].append((g, y, a)); s["ilk saat sonrası, kapanış"].append((g, y, b))
    return s


if __name__ == "__main__":
    K = "C:/dev/akd30/veri/"
    for ad, p in (("1s 2024-01→", K + "_onbellek/f5_xu030_60m.json"), ("5dk 07.09→18.11", K + "oyun4_tv/XU030_5m.pkl")):
        G = yukle(p); print("==", ad, len(G), "gün")
        for ac in ("ilk", "10"):
            for k in (.005, .01):
                for t, r in kos(G, 0, k, ac).items():
                    v = np.array([x[2] for x in r]); y = np.array([x[1] for x in r]); q = np.array([x[0][:4] for x in r])
                    print(f"açılış={ac:3} %{k * 100:.1f} {t:28}", oz(v), "| yukarı", oz(v[y > 0]), "| aşağı", oz(v[y < 0]), "|", {a: round(float(v[q == a].mean()), 1) for a in sorted(set(q))})
    # günlük seri: açılış boşluğu ve dönem ayrımı
    d = pickle.load(open("C:/dev/efloud-kayit/veri/fibdizi_cache/XU030_1D.pkl", "rb")); L = np.log(np.column_stack([np.asarray(d[k], float) for k in "ohlc"])); g = np.array([(dt.datetime(1970, 1, 1) + dt.timedelta(seconds=int(x) + 10800)).strftime("%Y-%m-%d") for x in d["t"]])
    b = np.zeros(len(L)); b[1:] = (L[1:, 0] - L[:-1, 3]) * 1e4; oy = b == 0; v = []; gg = []; bb = []
    for y, uc in ((1, L[:, 1] - L[:, 0]), (-1, L[:, 0] - L[:, 2])):
        m = (uc >= .0103) & ~oy & (g < "2024-12-20"); v += list((y * (L[:, 3] - L[:, 0])[m] - .0106) * 1e4); gg += list(g[m]); bb += list(y * b[m])
    v, gg, bb = np.array(v), np.array(gg), np.array(bb); print("== günlük, %1, iki yön"); print("hepsi", oz(v))
    for a, c in (("2002", "2009"), ("2009", "2015"), ("2015", "2020"), ("2020", "2025")):
        print(a, c, oz(v[(gg >= a) & (gg < c)]))
    for ad, m in (("boşluk aynı yönde >30bp", bb > 30), ("küçük boşluk", np.abs(bb) <= 30), ("boşluk ters >30bp", bb < -30)):
        print(ad, oz(v[m]))
