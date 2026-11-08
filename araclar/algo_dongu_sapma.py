"""SAPMA-1 (sonradan, DONGU_KAYIT.md altına yazıldı): ilk koşuda tek-özellik AUC'si en uç çıkan 2 dakikalık iz,
önceden seçilmiş gibi değil SONRADAN seçildiği bilinerek sınanır: (a) mlb_ykr_birlikte=+1 (MLB ve YKR pay15 >= %2 aynı anda),
(b) YKR[-60,-30] >= eğitim q90. Hedef/işlem: giriş t+1, 30 dk, long, maliyet %0,10; sıfır = gün içi ortak-kesir kaydırma (1000).
Çıktı veri/algo_dongu_sapma.json."""
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bofa_sinyal_backtest as B
import algo_dongu as A
from bofa_sinyal_backtest import N, MM, NM, M_LO, ileri

V = B.Veri(); F, ad, L, p15 = A.ozellikler(V)
rng = np.random.default_rng(A.SEED + 1); nperm = 1000
r_ham = np.full((V.S, N), np.nan)
with np.errstate(all="ignore"):
    r_ham[:, : N - 31] = (np.log(V.P[:, 31:]) - np.log(V.P[:, 1:N - 30])) * 100
f30 = A.fwd(V, 30, bas=1)
out = {}
for ad_, sec in (("MLB+YKR birlikte alim", lambda te: F[..., ad.index("mlb_ykr_birlikte")] >= 1),
                 ("YKR[-60,-30] >= q90", None)):
    mask = np.zeros((V.S, N), bool)
    for te in range(len(V.gunler)):
        ts = V.gi == te
        if sec is None:
            x = F[..., ad.index("YKR[-60,-30]")]; q = np.nanquantile(x[V.gi != te][:, MM], 0.90)
            mask[ts] = x[ts] >= q
        else:
            mask[ts] = sec(te)[ts]
    ev = []
    for i in range(V.S):
        son = -999
        for m in MM:
            if mask[i, m] and m - son > 30 and np.isfinite(r_ham[i, m]): ev.append((i, m)); son = m
    ev = np.array(ev, int).reshape(-1, 2); ei, em = ev[:, 0], ev[:, 1]; eg = V.gi[ei]
    rh = r_ham[ei, em] - A.COST; ra = f30[ei, em] - A.COST
    nul = np.empty(nperm)
    for p in range(nperm):
        sh = (rng.random(len(V.gunler))[eg] * NM).astype(int); m2 = M_LO + ((em - M_LO + sh) % NM)
        nul[p] = np.nanmean(r_ham[ei, m2] - A.COST)
    gp = [float(np.mean(rh[eg == g])) for g in range(len(V.gunler)) if (eg == g).any()]
    hp = {}
    for i, v in zip(ei, rh): hp.setdefault(V.hs[i], []).append(v)
    out[ad_] = {"n": int(len(ev)), "ham_net_%": round(float(np.mean(rh)), 3), "xu_arin_net_%": round(float(np.nanmean(ra)), 3), "isabet_%": round(float((rh > 0).mean() * 100), 1),
                "gun_net_%": [round(x, 3) for x in gp], "hisse_pozitif": f"{sum(np.mean(v) > 0 for v in hp.values())}/{len(hp)}",
                "kaydirma_ort_%": round(float(nul.mean()), 3), "p_ust": round(float(((nul >= np.mean(rh)).sum() + 1) / (nperm + 1)), 4)}
    print(ad_, out[ad_])
(B.VERI / "algo_dongu_sapma.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
