"""Gece freni (22.12.2026): son 20 günde 'gece düşüp gün içinde çıkan' 10 hisseyi (fark20 en yüksek) geceye taşımak ne kaybettirir?
Kaçınma ölçüsü: işlem yok, maliyet yok. Seçim t gününden ÖNCEKİ 20 günden; taşıma t kapanışı → t+1 açılışı. olcu_gece_gun.py hücresi
'fark20 · en yüksek 10 · gece' aynen; burada yalnız sağlamlık: HAM getiri, taban günleri hariç, son aylar, hisse yığılması. BIST30'da etki yok.
Kullanım: python olcu_gece_freni.py"""
import numpy as np
import pandas as pd

import olcu_gece_gun as G


def main() -> None:
    for tur in ("tum", "sakin"):
        d = G.veri(tur=tur); g = d["gun"]; R = d["R"]["gece"]; Gi = d["R"]["gun_ici"]; _, _, M = G.sec(d, "fark20", True, "gece"); ev = d["ev"] & np.isfinite(d["S"]["fark20"]); T = M & np.isfinite(R)
        gunluk = np.vstack([np.full(R.shape[1], np.nan), ((1 + R[:-1] / 1e4) * (1 + Gi[1:] / 1e4) - 1)]); taban = gunluk <= -.094   # t günü tabanda kapandı
        print(f"\n{tur}: {T.sum()} hisse-gece, {(T.sum(1) > 0).sum()} gece")
        for ad, m in (("hepsi", T), ("tabanda kapananlar hariç", T & ~taban)):
            e = ev & np.isfinite(R) & (~taban if "hariç" in ad else True); ham = np.nanmean(np.where(m, R, np.nan), 1); f = ham - np.nanmean(np.where(e, R, np.nan), 1); ok = np.isfinite(f); y, h = f[ok], ham[ok]; k = g[ok]
            print(f"   {ad}: fark {y.mean():+.1f} (t {G.t(y):+.2f}) · HAM {h.mean():+.1f} (t {G.t(h):+.2f}) medyan gece {np.median(h):+.1f} · en kötü 5 gece çıkınca fark {np.sort(y)[5:].mean():+.1f} · eksi gece %{100 * (y < 0).mean():.0f}")
            print("      dönem:", {q: f"{y[(k >= a) & (k < b)].mean():+.0f} (t {G.t(y[(k >= a) & (k < b)]):+.1f})" for q, a, b in (("2025 ilk yarı", "2025", "2025-07"), ("2025 ikinci", "2025-07", "2026"), ("2026 ilk yarı", "2026", "2026-07"), ("Tem-Eyl", "2026-07", "2026-10"), ("Eki-Ara", "2026-10", "2027"))})
            s = pd.DataFrame({"h": np.broadcast_to(d["hs"], m.shape)[m], "x": (R - np.nanmean(np.where(e, R, np.nan), 1)[:, None])[m]}); z = s.groupby("h").x.agg(["sum", "count", "mean"]).sort_values("sum"); kal = s[~s.h.isin(z.head(10).index)]
            print(f"      en çok kaybettiren 10 hisse çıkınca {kal.x.mean():+.1f} · hisse sayısı {len(z)}, ortalaması eksi olan %{100 * (z['mean'] < 0).mean():.0f} · hisse kümeli t {G.t(z['mean'][z['count'] >= 5].to_numpy()):+.2f}")
        ev30 = {h for h in __import__('evren').BIST30}; i = np.where(ev.sum(1) > 0)[0][-1]; x = np.where(ev[i], d["S"]["fark20"][i], -np.inf); print("   dosyanın son günü", g[i], "listesi:", [f"{d['hs'][q]}{'*' if d['hs'][q] in ev30 else ''}" for q in np.argsort(-x)[:10]], "(* BIST30)")


if __name__ == "__main__":
    main()
