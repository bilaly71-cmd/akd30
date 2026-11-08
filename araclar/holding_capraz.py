"""Holding ÇAPRAZ çalışması (H4 + sepet + gün tablosu). Ön kayıt holding_analiz.py başlığında. python holding_capraz.py
H4: aynı kurum KCHOL'de net alıcı (pay>=%5, W=15) ve SAHOL'de net satıcı (ya da tersi) -> KCHOL-SAHOL göreli getirisi sonraki 15/30/60 dk
    kurum yönünde mi? Sıfır: göreli getiri serisini gün içinde dairesel kaydırma (1000 perm).
SEPET: kurum başına 9 holdingte hacim ağırlıklı net pay (5 dk ızgara) -> sepet ortalama getirisi (XU030 arındırmalı) sonraki 15/30/60 dk.
GÜN: her gün KCHOL/SAHOL'de kurumun kümülatif payı (17:30) ve günün getirisi: etkin n'nin 5 olduğunu açık gösterir.
"""
from __future__ import annotations
import sys, numpy as np
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
import holding_analiz as HA

NP = 1000
THETA = 0.05


def zaman_izgara(D):
    return {d["gun"]: d for d in D}


def pay_w(d, W):
    pay, _, _ = HA.ozellik(d, W)
    return pay


def kurum_pay(d, kur, W):
    pay = pay_w(d, W)
    if kur not in d["kur"]: return np.full(len(d["t"]), np.nan)
    return pay[d["kur"].index(kur)]


def getiri(d, t, h):
    """t dizisi için ileri (entry t+5) getiri %, XU arındırmasız (göreli hesapta fark alınır)."""
    pm = d["pm"]; e = np.minimum(t + 5, 1099); x = np.minimum(t + 5 + h, 1099)
    with np.errstate(all="ignore"):
        return (pm[x] / pm[e] - 1) * 100


def h4():
    K, S = HA.yukle("KCHOL"), HA.yukle("SAHOL")
    kS = {d["gun"]: d for d in S}
    rows = {h: [] for h in (15, 30, 60)}
    gun_len = []
    kurumlar = ["MLB", "YKR", "AKM", "IYM", "GRM", "YAT", "ACP", "DZY"]
    # 5 dk ızgara: KCHOL zamanları içinden 5'in katları
    seri = {h: [] for h in (15, 30, 60)}   # (sinyal(+1 K al/S sat, -1 ters, 0), göreli getiri)
    sig_all, rel_all = {h: [] for h in (15, 30, 60)}, {h: [] for h in (15, 30, 60)}
    per_day = []
    for dk_ in K:
        if dk_["gun"] not in kS: continue
        ds = kS[dk_["gun"]]
        tk = dk_["t"]; ts = ds["t"]
        m = np.isin(tk, ts) & (tk % 5 == 0) & (tk >= HA.M0) & (tk <= HA.M1)
        tg = tk[m]
        ik = np.searchsorted(tk, tg); is_ = np.searchsorted(ts, tg)
        sig = np.zeros(len(tg))
        for kur in kurumlar:
            pk = kurum_pay(dk_, kur, 15)[ik]; ps = kurum_pay(ds, kur, 15)[is_]
            ok = ~np.isnan(pk) & ~np.isnan(ps)
            sig += np.where(ok & (pk >= THETA) & (ps <= -THETA), 1, 0) - np.where(ok & (pk <= -THETA) & (ps >= THETA), 1, 0)
        per_day.append((tg, sig))
        for h in (15, 30, 60):
            rel = getiri(dk_, tg, h) - getiri(ds, tg, h)
            sig_all[h].append(sig); rel_all[h].append(rel)
        gun_len.append(len(tg))
    perm = HA.Perm(gun_len, NP)
    print("H4 KCHOL-SAHOL göreli (sinyal = kurum KCHOL'de alıcı & SAHOL'de satıcı (+) ya da ters (−); yön işaretli ortalama)")
    for h in (15, 30, 60):
        s = np.concatenate(sig_all[h]); r = np.concatenate(rel_all[h])
        mask = (s != 0) & ~np.isnan(r)
        st = float((np.sign(s[mask]) * r[mask]).mean()) if mask.sum() >= 10 else np.nan
        nl = []
        for p in range(NP):
            rp = perm.kaydir(r, p); mk = (s != 0) & ~np.isnan(rp)
            nl.append(float((np.sign(s[mk]) * rp[mk]).mean()) if mk.sum() >= 10 else np.nan)
        pv, z = HA.pval(st, nl)
        poz = float((np.sign(s[mask]) * r[mask] > 0).mean() * 100) if mask.sum() else np.nan
        print(f"  +{h}dk: olay n={int(mask.sum())} ort {st:+.3f}% isabet %{poz:.0f} p={pv:.3f} z={z:.2f}")
    return None


def sepet():
    ad = HA.BIST30_H + HA.DIGER_H
    Dd = {h: {d["gun"]: d for d in HA.yukle(h)} for h in ad}
    gunler = sorted(set.intersection(*[set(v) for v in Dd.values()]))
    kurumlar = ["MLB", "YKR", "AKM", "IYM", "GRM", "TAC", "DZY"]
    gun_len, S, R = [], {k: [] for k in kurumlar}, {h: [] for h in (15, 30, 60)}
    for g in gunler:
        ref = Dd["AGHOL"][g]
        tg = ref["t"][(ref["t"] >= HA.M0) & (ref["t"] <= HA.M1) & (ref["t"] % 5 == 0)]
        num = {k: np.zeros(len(tg)) for k in kurumlar}; den = np.zeros(len(tg)); okc = np.ones(len(tg), bool)
        rets = {h: [] for h in (15, 30, 60)}
        for h_ in ad:
            d = Dd[h_][g]
            idx = HA.idx_onceki(d["t"], tg, 3)
            okh = idx >= 0
            j0 = HA.idx_onceki(d["t"], tg - 15, 3)
            okh &= j0 >= 0
            okc &= okh
            ii, jj = np.where(okh, idx, 0), np.where(okh, j0, 0)
            P = d["pm"][d["t"][ii]]
            dH = d["H"][ii] - d["H"][jj]
            for k in kurumlar:
                if k in d["kur"]:
                    r = d["kur"].index(k)
                    num[k] += np.where(okh & (dH > 0), (d["L"][r, ii] - d["L"][r, jj]) * P, 0)
            den += np.where(okh & (dH > 0), dH, 0)
            for h in (15, 30, 60):
                e = np.minimum(tg + 5, 1099); x = np.minimum(tg + 5 + h, 1099)
                with np.errstate(all="ignore"):
                    rr = (d["pm"][x] / d["pm"][e] - 1) - (d["xm"][x] / d["xm"][e] - 1)
                rets[h].append(rr * 100)
        for k in kurumlar:
            with np.errstate(all="ignore"):
                S[k].append(np.where(okc & (den > 0), num[k] / den, np.nan))
        for h in (15, 30, 60):
            R[h].append(np.nanmean(np.vstack(rets[h]), axis=0))
        gun_len.append(len(tg))
    perm = HA.Perm(gun_len, NP)
    print("\nSEPET (9 holding, hacim ağırlıklı kurum net payı W=15 -> sepet XU-arındırmalı ileri getiri; rank-korelasyon, perm p)")
    fam = []
    for k in kurumlar:
        x = HA.rank(np.concatenate(S[k]))
        for h in (15, 30, 60):
            y = np.concatenate(R[h]); st, n = HA.corr_ranks(x, HA.rank(y))
            nl = [HA.corr_ranks(x, HA.rank(perm.kaydir(y, p)))[0] for p in range(NP)]
            pv, z = HA.pval(st, nl); fam.append((k, h, st, n, pv, z))
    keep = HA.bh([f[4] for f in fam])
    for i, (k, h, st, n, pv, z) in enumerate(fam):
        print(f"  {k:4} +{h:>2}dk rho {st:+.3f} n={n} p={pv:.3f} z={z:+.2f} {'FDR✓' if i in keep else ''}")


def gun_tablosu():
    print("\nGÜN TABLOSU (kümülatif pay son ≤17:30 → gün sonuna kadar XU-arındırmalı getiri %, 17:30→kapanış)")
    for h in ("KCHOL", "SAHOL"):
        for d in HA.yukle(h):
            t = d["t"]; i = np.where(t <= HA.M1)[0][-1]
            P = d["pm"][t[i]]; kap = d["pmf"][1090]; xk = d["xmf"][1090]
            gun_get = ((kap / d["pm"][t[0]] - 1) - (xk / d["xm"][t[0]] - 1)) * 100
            pay = {k: d["L"][r, i] * P / d["H"][i] * 100 for r, k in enumerate(d["kur"]) if k in ("MLB", "YKR", "AKM", "IYM", "GRM")}
            print(f"  {h} {d['gun']} (ilk an {t[0]//60}:{t[0]%60:02d}) XU-arınd. getiri {gun_get:+.2f}% | cum pay% " + " ".join(f"{k}{v:+.1f}" for k, v in pay.items()))


if __name__ == "__main__":
    gun_tablosu(); h4(); sepet()
