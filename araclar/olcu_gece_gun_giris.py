"""Gece/gün içi etkisi alınabilir mi? (22.12.2026) Açılış → 10:30 ile 10:30 → 18:00 ayrı ölçülür (saatlik dosya 06.2025-10.2026).
olcu_gece_gun.py'nin iki seçimi aynen (fark20 ve gunici20 en yüksek 10), yeni hücre aramaz. Kullanım: python olcu_gece_gun_giris.py"""
import numpy as np
import pandas as pd

import olcu_gece_gun as G

SAAT = "C:/dev/takas-analiz/data/store/evren_saatlik.csv.gz"


def main() -> None:
    h = pd.read_csv(SAAT, usecols=["tarih", "o", "c", "v", "hisse"]); h["gun"] = h.tarih.str[:10]; h["s"] = h.tarih.str[11:16]
    ilk = h[h.s == "09:30"].set_index(["gun", "hisse"]); son = h[h.s >= "16:30"].groupby(["gun", "hisse"]).c.last()
    for tur in ("tum", "sakin", "b30"):
        d = G.veri(tur=tur); g = d["gun"]; al = lambda s: s[~s.index.duplicated()].unstack().reindex(index=g, columns=d["hs"]).to_numpy(float)
        o, c1, k = al(ilk.o), al(ilk.c), al(son); R = {"açılış→18:00": (k / o - 1) * 1e4, "açılış→10:30": (c1 / o - 1) * 1e4, "10:30→18:00": (k / c1 - 1) * 1e4}
        for s in ("fark20", "gunici20"):
            _, a, M = G.sec(d, s, True, "gun_ici"); ev = d["ev"] & np.isfinite(d["S"][s]); print(f"\n{tur} · {s} · en yüksek {d['k']} · adım {np.nanmean(a):.0f} bp")
            for ad, r in R.items():
                r = np.where(np.abs(r) > 2100, np.nan, r); v = np.where(M, r, np.nan); f = np.nanmean(v, 1) - np.nanmean(np.where(ev, r, np.nan), 1); ok = np.isfinite(f); y = f[ok]; n = len(y) // 2
                sr = np.sort(y); print(f"   {ad}: gün {len(y)} fark {y.mean():+.1f} (t {G.t(y):+.2f}) · ilk yarı {y[:n].mean():+.1f} ikinci {y[n:].mean():+.1f} · medyan gün {np.median(y):+.1f} · en iyi 5 gün çıkınca {sr[:-5].mean():+.1f} · tek hisse artı %{100 * np.nanmean(v[np.isfinite(v)] > 0):.0f} · net {y.mean() - np.nanmean(a[ok]):+.1f}")


if __name__ == "__main__":
    main()
