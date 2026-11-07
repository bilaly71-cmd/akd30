"""oyun3_persembe.py: OYUN-SIM-0711 perşembe (05.11) kör anlatımı + grafik3 (LLM'siz).
Bilal politikası (oyun3_sim.py başlığında ön kayıtlı): Z1/Z2/Z3/Z6, tetik e (robot herhangi), hedef yapi, kapı açık, aynı anda <=3 pozisyon,
hisse başına günde <=2 işlem, aynı dakikada öncelik Z3 > Z1 > Z2 > Z6, sonra BofA z. Ek: tüm 5 gün aynı politika ile oynanır (karne)."""
from __future__ import annotations
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oyun3_sim as S, oyun2_ortak as O

NOT = S.NOT
GR = NOT / "grafik3"
ONC = {"Z3": 0, "Z1": 1, "Z2": 2, "Z6": 3}


def politika(ham, gun):
    d = ham[(ham.gun == gun) & ham.bolge.isin(list(ONC)) & (ham.tetik == "e") & (ham.hedef == "yapi") & (~ham.kapi)].copy()
    d["onc"] = d.bolge.map(ONC); d = d.sort_values(["e", "onc", "zB"], ascending=[True, True, False])
    acik, sayi, al, pas = [], {}, [], []
    for _, r in d.iterrows():
        acik = [a for a in acik if a[1] >= r.e]  # çıkış dakikası >= giriş → hâlâ açık
        if any(a[0] == r.hs for a in acik): continue
        if sayi.get(r.hs, 0) >= 2: continue
        if len(acik) >= 3: pas.append(r); continue
        acik.append((r.hs, r.cikis_dk)); sayi[r.hs] = sayi.get(r.hs, 0) + 1; al.append(r)
    return pd.DataFrame(al), pas


def tl(D, hs, gun, kur, t, w):
    i = [k for k in range(len(D["hs"])) if D["hs"][k] == hs and D["gun"][k] == gun][0]
    j = D["K14"].index(kur)
    return float(np.nansum(D["F"][j, i, t - w + 1:t + 1])) / 1e6


def hhmm(t): return f"{t//60:02d}:{t%60:02d}"


def satir(r, D):
    yon = "long" if r.yon == 1 else "short"
    tur = {"Z1": "talep" if r.yon == 1 else "arz", "Z2": "FVG", "Z3": "süpürme", "Z6": "Fib bandı"}[r.bolge]
    stop = r.giris * (1 - r.yon * r.stop_p / 100); hdf = r.giris * (1 + r.yon * r.hedef_p / 100)
    b = tl(D, r.hs, r.gun, "MLB", r.t, 3); y = tl(D, r.hs, r.gun, "YKR", r.t, 3); q = tl(D, r.hs, r.gun, "FNY", r.t, 5) + tl(D, r.hs, r.gun, "YKR", r.t, 5)
    onay = []
    if r.zB * 1 >= 1: onay.append(f"BofA son 3 dk {b:+.1f} mn")
    if r.zYo <= -0.5 and r.zYd >= 1: onay.append(f"YKR döndü (son 3 dk {y:+.1f} mn)")
    if r.zQY >= 1: onay.append(f"QNB+YKR son 5 dk {q:+.1f} mn")
    sonuc = {"hedef": "hedef", "stop": "stop", "seans": "seans sonu"}[r.sonuc]
    return (f"| {hhmm(r.t)} | {r.hs} {yon} | {tur} {r.lo:.2f}-{r.hi:.2f} ({r.bilgi}), {r.dokunus}. dokunuş | {'; '.join(onay)} | "
            f"{r.giris:.2f} | {stop:.2f} (%{r.stop_p:.2f}) | {hdf:.2f} (%{r.hedef_p:.2f}, {r.hedef_tur}) | {hhmm(r.cikis_dk)} {sonuc} {r.R:+.2f}R ({r.getiri:+.2f}%) |")


def grafik(r, X, D, ad):
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    Mo, Mh, Ml, Mc, _ = X[r.hs]["m1"][r.gun]
    a, b = max(600, r.t - 90), min(1079, max(r.cikis_dk + 30, r.t + 60))
    i = [k for k in range(len(D["hs"])) if D["hs"][k] == r.hs and D["gun"][k] == r.gun][0]
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True, gridspec_kw={"height_ratios": [3, 1.2]})
    for t in range(a, b + 1):
        if not np.isfinite(Mo[t]): continue
        c = "#26a69a" if Mc[t] >= Mo[t] else "#ef5350"
        ax.vlines(t, Ml[t], Mh[t], color=c, lw=0.8); ax.vlines(t, min(Mo[t], Mc[t]), max(Mo[t], Mc[t]), color=c, lw=3)
    renk = "#2e7d32" if r.yon == 1 else "#c62828"
    ax.axhspan(r.lo, r.hi, xmin=0, xmax=1, color=renk, alpha=0.15)
    ax.text(a + 1, r.hi, f" {r.bolge} {r.bilgi}", fontsize=8, color=renk, va="bottom")
    stop = r.giris * (1 - r.yon * r.stop_p / 100); hdf = r.giris * (1 + r.yon * r.hedef_p / 100)
    ax.hlines([stop], r.e, r.cikis_dk, colors="#c62828", linestyles="--", lw=1); ax.hlines([hdf], r.e, r.cikis_dk, colors="#1565c0", linestyles="--", lw=1)
    ax.annotate("giriş", (r.e, r.giris), xytext=(r.e - 12, r.giris), arrowprops=dict(arrowstyle="->"), fontsize=8)
    ax.plot([r.cikis_dk], [r.cikis], marker="x", color="k", ms=9)
    ax.set_title(f"{r.hs} {r.gun} {hhmm(r.t)} {'long' if r.yon==1 else 'short'} · stop %{r.stop_p:.2f} · hedef %{r.hedef_p:.2f} ({r.hedef_tur}) → {r.sonuc} {r.R:+.2f}R", fontsize=10)
    for kur, cl in [("MLB", "#6a1b9a"), ("YKR", "#ef6c00"), ("FNY", "#00838f")]:
        j = D["K14"].index(kur); f = np.nan_to_num(D["F"][j, i]); cs = np.cumsum(f[a:b + 1]) / 1e6
        ax2.plot(range(a, b + 1), cs, color=cl, lw=1.2, label={"MLB": "BofA", "YKR": "Yapı Kredi", "FNY": "QNB"}[kur])
    ax2.axvline(r.t, color="grey", lw=0.8, ls=":"); ax2.axhline(0, color="k", lw=0.5); ax2.legend(fontsize=8, loc="upper left"); ax2.set_ylabel("kümülatif net mn TL", fontsize=8)
    tk = list(range((a // 15 + 1) * 15, b + 1, 30)); ax2.set_xticks(tk); ax2.set_xticklabels([hhmm(t) for t in tk], fontsize=8)
    fig.text(0.99, 0.01, "Kör simülasyon: karar anında yalnız geçmiş veri. Eğitim amaçlıdır, yatırım tavsiyesi değildir.", ha="right", fontsize=7, color="grey")
    fig.tight_layout(); GR.mkdir(exist_ok=True); fig.savefig(GR / ad, dpi=110); plt.close(fig)


if __name__ == "__main__":
    X = S.hazirla(); D = O.kur()
    ham = pd.read_pickle(S.TV / "oyun3_ham.pkl")
    karne = []
    for g in sorted(ham.gun.unique()):
        al, pas = politika(ham, g); al["gun"] = g; karne.append(al)
        print(g, "işlem", len(al), "pas(3 dolu)", len(pas), "toplam %", round(al.getiri.sum(), 2), "ortR", round(al.R.mean(), 3), "isabet", round((al.getiri > 0).mean() * 100))
    K = pd.concat(karne); K.to_pickle(S.TV / "oyun3_politika.pkl")
    print("5 gün politika", len(K), round(K.getiri.sum(), 2), round(K.R.mean(), 3), round((K.getiri > 0).mean() * 100))
    p = K[K.gun == "2026-11-05"].sort_values("e")
    print("ANLATIM")
    for _, r in p.iterrows(): print(satir(r, D))
    # grafik: 2 kazanan, 1 kaybeden, 1 short, 1 seans
    sec = []
    for kosul in [p.sonuc == "hedef", p.sonuc == "stop", p.yon == -1, p.sonuc == "seans"]:
        q = p[kosul & ~p.index.isin([s.name for s in sec])]
        if len(q): sec.append(q.iloc[0])
    w = p[(p.sonuc == "hedef") & ~p.index.isin([s.name for s in sec])]
    if len(w): sec.append(w.iloc[-1])
    for n, r in enumerate(sec[:5]):
        ad = f"{n+1}_{r.hs}_{hhmm(r.t).replace(':','')}_{r.sonuc}.png"; grafik(r, X, D, ad); print("grafik", ad)
