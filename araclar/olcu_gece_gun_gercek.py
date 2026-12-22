"""Gece/gün içi etkisinin gerçekçi sınaması (22.12.2026): ilk 100, fark20 en yüksek 10, giriş 10:30, çıkış 18:00.
Tavandaysa (≥ +%9,4) alım yok; kapanış tabandaysa (≤ −%9,4) satılamadı sayılır, tabanda kapanmayan ilk günün kapanışında çıkılır.
Ölçü iki türlü: evrene göre fark ve HAM getiri (Bilal hissenin kendisini taşır). Kullanım: python olcu_gece_gun_gercek.py"""
import numpy as np
import pandas as pd

import olcu_gece_gun as G
from olcu_gece_gun_giris import SAAT


def main() -> None:
    h = pd.read_csv(SAAT, usecols=["tarih", "c", "hisse"]); h["gun"] = h.tarih.str[:10]; h["s"] = h.tarih.str[11:16]
    d0 = pd.read_csv(G.YOL); pv = {k: d0.pivot_table(index="tarih", columns="hisse", values=k) for k in ("acilis", "kapanis")}
    for tur in ("tum", "sakin"):
        d = G.veri(tur=tur); g = d["gun"]; al = lambda s: s[~s.index.duplicated()].unstack().reindex(index=g, columns=d["hs"]).to_numpy(float)
        c1 = al(h[h.s == "09:30"].set_index(["gun", "hisse"]).c); k = al(h[h.s >= "16:30"].groupby(["gun", "hisse"]).c.last()); D = pv["kapanis"].to_numpy(float); O = pv["acilis"].to_numpy(float)
        olc = D / k; giris = c1 * olc   # saatlik dosyayı günlük fiyat düzeltmesine getir (bölünme)
        on = np.vstack([np.full(D.shape[1], np.nan), D[:-1]]); q = D / on - 1; cik = D.copy(); gec = np.zeros_like(D)
        for i in range(len(g) - 2, -1, -1):   # tabanda kapandıysa ertesi günkü çıkışa bağlan
            t = q[i] <= -.094; cik[i] = np.where(t, cik[i + 1], D[i]); gec[i] = np.where(t, gec[i + 1] + 1, 0)
        r = (cik / giris - 1) * 1e4; r0 = (D / giris - 1) * 1e4; al_ = (giris / on - 1 < .094) & (np.abs(olc - 1) < .9)
        _, a, M = G.sec(d, "fark20", True, "gun_ici"); ev = d["ev"] & np.isfinite(d["S"]["fark20"]); T = M & al_ & np.isfinite(r)
        ert = np.vstack([O[1:], np.full(D.shape[1], np.nan)]); ra = (np.where(q <= -.094, ert, D) / giris - 1) * 1e4; ara = np.nanmean(np.where(T & np.isfinite(ra), ra, np.nan), 1)
        ham = np.nanmean(np.where(T, r, np.nan), 1); kagit = np.nanmean(np.where(M, r0, np.nan), 1); piy = np.nanmean(np.where(ev, r0, np.nan), 1); ok = np.isfinite(ham) & np.isfinite(piy); n = ok.sum()
        print(f"\n{tur}: {n} gün, {T.sum()} işlem · tavanda alınamayan %{100 * (M & ~al_ & np.isfinite(r)).sum() / max((M & np.isfinite(r)).sum(), 1):.1f} · tabanda kilitlenen {int((gec[T] > 0).sum())} işlem, en uzun {int(gec[T].max())} gün")
        for ad, y in (("kâğıt fark", (kagit - piy)[ok]), ("ara: tabandaysa ertesi açılışta çık", (ara - piy)[ok & np.isfinite(ara)]), ("gerçekçi fark", (ham - piy)[ok]), ("gerçekçi HAM", ham[ok]), ("evren HAM", piy[ok])):
            print(f"   {ad}: {y.mean():+.1f} bp (t {G.t(y):+.2f}) · medyan gün {np.median(y):+.1f} · en iyi 5 gün çıkınca {np.sort(y)[:-5].mean():+.1f} · en kötü gün {y.min():+.0f} · net {y.mean() - np.nanmean(a[ok]):+.1f}")
        v = r[T]; print(f"   tek işlem: artı %{100 * (v > 0).mean():.0f}, medyan {np.median(v):+.0f}, yüzdelik 5/95 {np.percentile(v, [5, 95]).round(0)}, en kötü {v.min():.0f}")
        s = pd.DataFrame({"h": np.broadcast_to(d["hs"], T.shape)[T], "x": (r - piy[:, None])[T]}); z = s.groupby("h").x.agg(["sum", "count", "mean"]).sort_values("sum", ascending=False)
        print("   toplam katkıda ilk 8 hisse payı %", round(100 * z["sum"].head(8).sum() / z["sum"].sum()), {i: (int(q["count"]), round(q["mean"])) for i, q in z.head(8).iterrows()}, "| hisse", len(z), "artı ortalamalı", int((z["mean"] > 0).sum()))
        kal = s[~s.h.isin(z.head(8).index)]; print(f"   ilk 8 hisse çıkınca tek işlem fark {kal.x.mean():+.1f} bp (hisse kümeli t {G.t(kal.groupby('h').x.mean().to_numpy()):+.2f})")
        f, _, _ = G.sec(d, "fark20", True, "gun_ici"); ay = pd.Series(f, pd.to_datetime(g)).resample("ME").mean(); print("   açılış→kapanış fark, son 6 ay:", {i.strftime("%y-%m"): round(x) for i, x in ay.tail(6).items()})
        if tur == "tum":
            son = np.where(M.sum(1) > 0)[0][-1]; print("   son gün seçilenler:", g[son], list(d["hs"][M[son]]))


if __name__ == "__main__":
    main()
