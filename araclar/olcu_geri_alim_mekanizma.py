"""BofA geri alım etkisinin kaynağı: yön mü, yoğun işlem mi (22.12.2026, HUCRELER9.md). Yalnız mühürden önceki günler; mühürlü kartı değiştirmez, hüküm vermez."""
import numpy as np

import akd30_kitap as A
import olcu_bofa_geri_alim as Q
import olcu_degme as D
import panel_dakika as PD

SON = "2026-12-22"
KURAL = {"1 BofA satış→alış": ("satis_alisa", True), "2 BofA alış→satış": ("alis_satisa", True), "3 öbür satış→alış": ("satis_alisa", False), "4 öbür alış→satış": ("alis_satisa", False)}


def saglam(z):
    """Tek güne / tek hisseye dayanıyor mu; saat dilimi; kazanan ↔ kaybeden otopsisi."""
    g, v, h, m = (np.array([x[i] for x in z]) for i in (0, 1, 5, 4)); up, dn = (np.array([x[i] for x in z]) for i in (2, 3))
    for ad, a in (("gün", g), ("hisse", h)):
        t = {q: v[a == q].sum() for q in np.unique(a)}; en = sorted(t, key=t.get)[::-1][:3]; k = ~np.isin(a, en); o = D.tislem(v[k], g[k])
        tek = min((D.tislem(v[a != q], g[a != q])[0], str(q)) for q in t); print(f"   en iyi 3 {ad} ({', '.join(map(str, en))}) çıkınca {o[0]:+.1f} t{o[1]:+.2f} · tek {ad} çıkınca en düşük {tek[0]:+.1f} ({tek[1]}) · {ad} sayısı {len(t)}, artı olan {np.mean([q > 0 for q in t.values()]):.2f}")
    for a, b in ((615, 720), (720, 840), (840, 1030)):
        k = (m >= a) & (m < b); o = D.tislem(v[k], g[k]); print(f"   saat {a // 60}:{a % 60:02d}-{b // 60}:{b % 60:02d} n{k.sum()} {o[0]:+.1f} t{o[1]:+.2f}")
    w = v > 0; print(f"   kazanan n{w.sum()} ort {v[w].mean():+.0f} MFE {up[w].mean():+.0f} MAE {dn[w].mean():+.0f} | kaybeden n{(~w).sum()} ort {v[~w].mean():+.0f} MFE {up[~w].mean():+.0f} MAE {dn[~w].mean():+.0f}")


def ana():
    p = PD.oku(); H = p["H"]; F = p["F"][..., 0]; gi = {g: i for i, g in enumerate(p["gun"])}; hi = {h: i for i, h in enumerate(p["hs"])}; R = {k: [] for k in KURAL}; pl = []; oncesi, sonrasi, buyuk = [], [], []; es = {k: [] for k in KURAL}
    for f in sorted(Q.K.ARSIV.glob("20*.json")):
        g = f.stem
        if g in A.HARIC_GUN or g >= SON or g not in gi:
            continue
        b30 = Q.donem_b30(g); sn = (A._oku(f) or {}).get("sonuclar") or []; fj = A.fiyat(g, bugun="-"); V = {h: A._vek(fj[h], 1090) for h in b30 if h in fj}
        bit = {h: max((A._dk(q) for q, x in fj[h].items() if x), default=0) for h in V}
        ham = {(Q.K.dk(a["an"]), a["hisse"]) for a in sn if a.get("tip") in ("satis_alisa", "alis_satisa") and a.get("hisse") in b30}
        for ad, (tip, mlb) in KURAL.items():
            son = {}
            for a in sorted(sn, key=lambda x: x["an"]):
                m, h = Q.K.dk(a["an"]), a.get("hisse")
                if a.get("tip") != tip or (a.get("kurum") == "MLB") != mlb or h not in V or a.get("rp") or a.get("kyn", "durum") not in Q.K.KYN_GORUNEN or not Q.ILK <= m <= Q.SON or m - son.get(h, -999) < 60 or A._haric_mi(g, m, 60):
                    continue
                son[h] = m; isr = {x for n, x in ham if m - 60 <= n <= m}; W = {x: v for x, v in V.items() if bit[x] >= min(m + 61, 1080)}; w = Q.olay_getiri(W, m, h, isr - {h})
                if not w:
                    continue
                R[ad].append((g, w["r"], w["mfe"], w["mae"], m, h)); ks = [x for x in W if x != h and x not in isr and np.isfinite(W[x][m + 1]) and np.isfinite(W[x][m + 61])]; fr = lambda x: (W[x][m + 61] / W[x][m + 1] - 1) * 1e4   # noqa: E731
                if ad[0] in "12":
                    i = m - PD.M0; o = np.mean([fr(x) for x in ks]); buyuk += [(g, fr(x) - o) for x in ks if x in hi and abs(F[gi[g], hi[x], i]) >= 150e6]
                    for n in range(615, 1020, 15):
                        if abs(n - m) >= 60 and (n < m or not any(x == h and n - 60 <= q <= n for q, x in ham)):
                            y = Q.olay_getiri(W, n, h, set())
                            if y:
                                (oncesi if n < m else sonrasi).append((g, y["r"]))
                if m - 60 >= 601:
                    on = lambda x: W[x][m] / W[x][m - 60] - 1   # noqa: E731
                    ya = sorted(ks, key=lambda x: abs(on(x) - on(h)))[:5]; es[ad].append((g, fr(h) - np.mean([fr(x) for x in ya])))
                    if ad[0] in "12":
                        i = m - PD.M0; art = {x: H[gi[g], hi[x], i] / max(H[gi[g], hi[x], i - 60], 1) for x in ks if x in hi and np.isfinite(H[gi[g], hi[x], i]) and np.isfinite(H[gi[g], hi[x], i - 60])}
                        yo = sorted(art, key=art.get)[-3:]; o = np.mean([fr(x) for x in ks]); pl += [(g, fr(x) - o) for x in yo]
    def yaz(ad, z):
        g = np.array([x[0] for x in z]); v = np.array([x[1] for x in z], float); a = D.tislem(v, g); b = D.B.tgun(v, g); k = g <= "2026-11-30"
        print(f"{ad:34} n{len(v):4} gün{a[2]:3} olay-eşit {a[0]:+6.1f} t{a[1]:+5.2f} | gün-eşit {b[0]:+6.1f} t{b[1]:+5.2f} | medyan {np.median(v):+5.1f} isb {(v > 0).mean():.2f} | kasım {v[k].mean():+.1f} aralık {v[~k].mean():+.1f}")
        return v, g
    d = {k: yaz(k, z) for k, z in R.items()}
    for ad, a, b in (("BofA", "1 BofA satış→alış", "2 BofA alış→satış"), ("öbür", "3 öbür satış→alış", "4 öbür alış→satış")):
        (v1, g1), (v2, g2) = d[a], d[b]; ug = np.unique(np.r_[g1, g2]); r = np.random.default_rng(1); s1 = {q: v1[g1 == q] for q in ug}; s2 = {q: v2[g2 == q] for q in ug}; z = []
        for _ in range(4000):
            c = r.choice(ug, len(ug)); x, y = np.concatenate([s1[q] for q in c]), np.concatenate([s2[q] for q in c])
            if len(x) and len(y):
                z.append(x.mean() - y.mean())
        f = v1.mean() - v2.mean(); print(f"5 YÖN FARKI {ad}: {f:+.1f} bp, z {f / np.std(z):+.2f}, %95 [{np.quantile(z, .025):+.1f}, {np.quantile(z, .975):+.1f}]")
    yaz("8 aynı hisse-gün, alarmdan önce", oncesi); yaz("8 aynı hisse-gün, alarmdan sonra", sonrasi); v9, g9 = yaz("9 BofA büyük, alarm yok", buyuk)
    v0 = np.r_[d["1 BofA satış→alış"][0], d["2 BofA alış→satış"][0]]; g0 = np.r_[d["1 BofA satış→alış"][1], d["2 BofA alış→satış"][1]]; ug = np.unique(g0); r = np.random.default_rng(2); z = []
    for _ in range(4000):
        c = r.choice(ug, len(ug)); x = [v9[g9 == q] for q in c]; z.append(np.concatenate([v0[g0 == q] for q in c]).mean() - np.concatenate(x).mean())
    f = v0.mean() - v9.mean(); print(f"   alarm − 9: {f:+.1f} bp, z {f / np.std(z):+.2f}, %95 [{np.quantile(z, .025):+.1f}, {np.quantile(z, .975):+.1f}]")
    yaz("6 yoğun işlem plasebosu", pl)
    for k, z in es.items():
        yaz("7 eşleşmiş " + k, z)
    hep = R["1 BofA satış→alış"] + R["2 BofA alış→satış"]; yaz("1+2 birlikte (yönsüz)", hep); saglam(hep); yaz("1+2+3+4 birlikte", sum(R.values(), []))


if __name__ == "__main__":
    ana()
