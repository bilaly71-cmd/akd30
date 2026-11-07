"""oyun2_senaryo.py: OYUN-HAZINE-0711 — büyük hareketin öncesi/sırası/sonrası 14 kurum (07.11.2026). LLM'siz.
ÖN KAYIT: hareket = t->t+15 arındırılmış getiri hisse içi q95 üstü (YUKARI) / q05 altı (AŞAĞI), 10:30-17:30, 30 dk çakışmasız (ilk dakika).
Pencereler: ÖNCE [-30,-6], SON5 [-5,0], SIRA [+1,+15], SONRA [+16,+30]. Kurum akışı = pencere neti / hisse içi pencere neti sd'si
(kontrol ortalaması ~0 olacak biçimde: kontrol = aynı hissede hareket olmayan tüm dakikalar; olay - kontrol farkı).
z = fark / (kontrol sd / sqrt(n)); gün tutarlılığı: 5 günün kaçında aynı işaret. 30 hisse ve 3 hisse.
Ek: grafik2/senaryo_<yon>.png (MLB, YKR, COL, TAC, MDS, GRM kümülatif akış yolu -30..+30, fiyat)."""
from __future__ import annotations
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oyun2_ortak as O
from oyun2_ortak import T0, T1, roll, geri

PEN = {"ONCE": (-30, -6), "SON5": (-5, 0), "SIRA": (1, 15), "SONRA": (16, 30)}
GRAF = Path("C:/dev/_notlar/akd30/dakika/oyun_backtest/grafik2")


def main():
    D = O.kur(); K = D["K14"]; S = len(D["hs"]); rbh = O.hisse_satirlari(D["hs"]); A = D["A"]; F = D["F"].astype(float)
    r15 = np.full(A.shape, np.nan); r15[:, :-15] = A[:, 15:] - A[:, :-15]
    gi = np.array([D["gunler"].index(g) for g in D["gun"]])
    out = {}
    W = {p: {j: None for j in range(len(K))} for p in PEN}
    for p, (a, b) in PEN.items():
        for j in range(len(K)):
            s = roll(F[j], b - a + 1)  # [t-(b-a), t]
            W[p][j] = np.full(s.shape, np.nan); W[p][j][:, :s.shape[1] - b] = s[:, b:] if b > 0 else s[:, :s.shape[1]]
            if b <= 0: W[p][j] = geri(s, -b)
    for yon, ad in [(1, "YUKARI"), (-1, "ASAGI")]:
        ev = []; ctrl = np.zeros((S, A.shape[1]), bool)
        for h, ix in rbh.items():
            v = r15[ix][:, 630:1050]; v = v[np.isfinite(v)]; q = np.quantile(v, 0.95 if yon > 0 else 0.05)
            for i in ix:
                son = -999
                for t in range(630, 1051):
                    if np.isfinite(r15[i, t]) and yon * r15[i, t] >= yon * q and t > son + 30 and t + 30 <= T1:
                        ev.append((i, t)); son = t
                ctrl[i, 630:1051] = True
        evset = {(i, t) for i, t in ev}
        for i, t in ev: ctrl[i, max(t - 30, 0):t + 31] = False
        res = {}
        for grup, sel in [("30", lambda i: True), ("3", lambda i: D["hs"][i] in O.DERIN)]:
            e = [(i, t) for i, t in ev if sel(i)]; cm = ctrl & np.array([sel(i) for i in range(S)])[:, None]
            rr = {"n": len(e)}
            for p in PEN:
                for j, k in enumerate(K):
                    X = W[p][j]; sd = np.full(S, np.nan)
                    for h, ix in rbh.items(): sd[ix] = np.nanstd(X[ix][ctrl[ix]])
                    Z = X / sd[:, None]
                    c = Z[cm]; c = c[np.isfinite(c)]
                    v = np.array([Z[i, t] for i, t in e]); g = np.array([gi[i] for i, t in e]); ok = np.isfinite(v)
                    if ok.sum() < 5: continue
                    fark = v[ok].mean() - c.mean(); z = fark / (c.std() / np.sqrt(ok.sum()))
                    gs = [v[ok & (g == x)].mean() - c.mean() for x in range(5) if (ok & (g == x)).sum() >= 3]
                    tl = np.nanmean([np.nansum(F[j, i, t + PEN[p][0]:t + PEN[p][1] + 1]) for i, t in e]) / 1e6
                    rr[f"{k}_{p}"] = dict(fark=float(fark), z=float(z), gun=int(sum(np.sign(gs) == np.sign(fark))), gun_n=len(gs), tl_mn=float(tl))
            fp = np.nanmean([A[i, t - 30:t + 31] - A[i, t] for i, t in e], 0); rr["fiyat"] = fp.tolist()
            res[grup] = rr
        out[ad] = res
        # grafik
        try:
            import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
            GRAF.mkdir(parents=True, exist_ok=True)
            fig, ax = plt.subplots(2, 1, figsize=(9, 7), sharex=True)
            x = np.arange(-30, 31)
            ax[0].plot(x, res["30"]["fiyat"], color="k"); ax[0].axvline(0, ls=":"); ax[0].axvline(15, ls=":")
            ax[0].set_title(f"{ad} hareket (30 hisse, n={res['30']['n']}): arındırılmış fiyat % (0 = hareket başı)")
            for k, c in [("MLB", "tab:red"), ("YKR", "tab:blue"), ("COL", "tab:green"), ("TAC", "tab:olive"), ("MDS", "tab:purple"), ("GRM", "tab:orange"), ("AKM", "tab:brown"), ("IYM", "tab:gray")]:
                j = K.index(k)
                cum = np.nanmean([np.cumsum(np.nan_to_num(F[j, i, t - 30:t + 31])) / 1e6 for i, t in ev], 0)
                ax[1].plot(x, cum, label=f"{O.AD.get(k, k)}", color=c)
            ax[1].axvline(0, ls=":"); ax[1].axvline(15, ls=":"); ax[1].legend(fontsize=8, ncol=4); ax[1].set_ylabel("kümülatif net, mn TL (olay ort.)")
            ax[1].set_xlabel("dakika")
            fig.tight_layout(); fig.savefig(GRAF / f"senaryo_{ad.lower()}.png", dpi=110); plt.close(fig)
        except Exception as ex:
            print("grafik hata", ex)
    Path(O.VERI / "oyun2_senaryo.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    for ad in out:
        r = out[ad]["30"]
        print(f"\n{ad} n={r['n']} fiyat -30/-5/0/+15/+30: {[round(r['fiyat'][i], 3) for i in (0, 25, 30, 45, 60)]}")
        for k in K:
            print(f"  {k:4} " + " | ".join(f"{p} {r[f'{k}_{p}']['fark']:+.2f}(z{r[f'{k}_{p}']['z']:+.1f},{r[f'{k}_{p}']['gun']}/{r[f'{k}_{p}']['gun_n']},{r[f'{k}_{p}']['tl_mn']:+.1f}mn)" for p in PEN if f"{k}_{p}" in r))
    for ad in out:
        r = out[ad]["3"]
        print(f"\n3 HİSSE {ad} n={r['n']}: " + "; ".join(f"{k} {p} {r[f'{k}_{p}']['fark']:+.2f}(z{r[f'{k}_{p}']['z']:+.1f})" for k in K for p in PEN if f"{k}_{p}" in r and abs(r[f'{k}_{p}']['z']) >= 2.5))


if __name__ == "__main__":
    main()
