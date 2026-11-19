"""bt1511_gunluk: günlük AKD -> ileri fazla getiri backtest'i (yürüyen-ileri).

Ön kayıt: C:/dev/_notlar/akd30/backtest_1511/GUNLUK_KAYIT.md
Koşu: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/bt1511_gunluk.py
Çıktı: C:/dev/akd30/veri/bt1511_gunluk.json + _notlar/akd30/backtest_1511/GUNLUK_RAPOR_govde.md
Look-ahead: t günü AKD -> giriş t+1 açılış; kurum sınıfı yalnız hedefi ay başından önce kapanmış günlerle.
"""
import json, math, os, sys
import numpy as np
import pandas as pd

AKD_STORE = 'C:/dev/takas-analiz/data/store/akd.csv'
AKD_TUM = 'C:/dev/akd-backtest/veri/akd_tum.csv'
PX = 'C:/dev/takas-analiz/data/store/evren_ohlcv.csv'
CACHE = 'C:/dev/akd30/_tmp/bt1511'
OUT_JSON = 'C:/dev/akd30/veri/bt1511_gunluk.json'
OUT_MD = 'C:/dev/_notlar/akd30/backtest_1511/GUNLUK_RAPOR_govde.md'
HS = [1, 3, 5, 10]
SEED = 1511
MDS = 'MDS'


# ---------------- yükleme ----------------
def _pk(path, name, **kw):
    p = os.path.join(CACHE, name)
    if os.path.exists(p) and os.path.getmtime(p) > os.path.getmtime(path):
        return pd.read_pickle(p)
    d = pd.read_csv(path, **kw)
    os.makedirs(CACHE, exist_ok=True)
    d.to_pickle(p)
    return d


def yukle():
    a = _pk(AKD_STORE, 'akd.pkl', parse_dates=['tarih'])
    b = _pk(AKD_TUM, 'akd_tum.pkl', parse_dates=['tarih'])
    b = b.drop(columns=[c for c in b.columns if c == 'kaynak'])
    a['_s'] = 1; b['_s'] = 0
    akd = pd.concat([b, a], ignore_index=True).sort_values('_s')
    akd = akd.drop_duplicates(['tarih', 'hisse', 'kurum'], keep='last').drop(columns='_s')
    px = _pk(PX, 'px.pkl', parse_dates=['tarih'])
    return akd, px


# ---------------- istatistik ----------------
def nw_t(x, lag):
    x = np.asarray(x, float); x = x[~np.isnan(x)]
    n = len(x)
    if n < 5:
        return np.nan, n
    m = x.mean(); e = x - m
    v = (e @ e) / n
    for j in range(1, lag + 1):
        if j >= n:
            break
        v += 2 * (1 - j / (lag + 1)) * (e[j:] @ e[:-j]) / n
    if v <= 0:
        return np.nan, n
    return m / math.sqrt(v / n), n


def p2(t):
    if t is None or not np.isfinite(t):
        return np.nan
    return math.erfc(abs(t) / math.sqrt(2))


def bh(pvals, q=0.10):
    p = np.array([np.inf if not np.isfinite(x) else x for x in pvals])
    n = len(p); o = np.argsort(p); passed = np.zeros(n, bool)
    k = 0
    for r, i in enumerate(o, 1):
        if p[i] <= q * r / n:
            k = r
    passed[o[:k]] = True
    return passed


# ---------------- panel kurulumu ----------------
def panel(akd, px, thr):
    hisseler = sorted(akd.hisse.unique())
    px = px[px.hisse.isin(hisseler)]
    d0 = akd.tarih.min() - pd.Timedelta(days=40)
    cal = pd.DatetimeIndex(sorted(px.loc[px.tarih >= d0, 'tarih'].unique()))
    O = px.pivot_table(index='tarih', columns='hisse', values='acilis').reindex(index=cal, columns=hisseler)
    C = px.pivot_table(index='tarih', columns='hisse', values='kapanis').reindex(index=cal, columns=hisseler)
    cp = C.shift(1)
    D = ((C / cp - 1).abs() >= thr) | ((O / cp - 1).abs() >= thr)
    # AKD
    akd = akd[akd.tarih.isin(cal)].copy()
    fiy = akd.maliyet.where(akd.maliyet > 0)
    yed = (akd.islem_tl / akd.islem_lot.replace(0, np.nan))
    akd['net_tl'] = akd.net_lot * fiy.fillna(yed).fillna(0)
    V = akd.groupby(['tarih', 'hisse']).islem_tl.sum() / 2
    akd['pay'] = akd.net_tl / (akd.groupby(['tarih', 'hisse']).islem_tl.transform('sum') / 2)
    kurumlar = sorted(akd.kurum.unique())
    U = pd.DataFrame(False, index=cal, columns=hisseler)
    for (t, h) in V.index:
        U.at[t, h] = True
    ti = cal.get_indexer(akd.tarih); hi = pd.Index(hisseler).get_indexer(akd.hisse); ki = pd.Index(kurumlar).get_indexer(akd.kurum)
    T, N, K = len(cal), len(hisseler), len(kurumlar)
    S = np.full((T, N, K), np.nan); NT = np.full((T, N, K), np.nan); A = np.zeros((T, N, K), bool)
    um = U.values
    S[um] = 0.0; NT[um] = 0.0
    S[ti, hi, ki] = akd.pay.values; NT[ti, hi, ki] = akd.net_tl.values; A[ti, hi, ki] = akd.islem_tl.values > 0
    # getiriler
    ret, raw, drop = {}, {}, {}
    for h in HS:
        r = C.shift(-h) / O.shift(-1) - 1
        dw = D.astype(float).rolling(h).max().shift(-h)
        rr = r.where(dw == 0)
        drop[h] = int((U & r.notna() & rr.isna()).values.sum())
        raw[h] = rr
        ret[h] = rr.sub(rr.where(U).median(axis=1), axis=0)
    cc1 = (C.shift(-1) / C - 1).where(D.shift(-1) == 0)
    cc1x = cc1.sub(cc1.where(U).median(axis=1), axis=0)
    d0r = (C / cp - 1).where(~D)
    d0x = d0r.sub(d0r.where(U).median(axis=1), axis=0)
    cc5 = (C.shift(-5) / C - 1).where(D.astype(float).rolling(5).max().shift(-5) == 0)
    cc5x = cc5.sub(cc5.where(U).median(axis=1), axis=0)
    vol_chk = (V.groupby('hisse').median() / px.groupby('hisse').hacim_tl.median()).dropna()
    return dict(cal=cal, hisseler=hisseler, kurumlar=kurumlar, U=U, S=S, NT=NT, A=A, ret=ret, raw=raw,
                drop=drop, cc1x=cc1x, d0x=d0x, cc5x=cc5x, D=D, vol_chk=vol_chk, akd=akd)


# ---------------- kurum IC ----------------
def ic_tablo(P, h):
    S, A, U = P['S'], P['A'], P['U'].values
    R = P['ret'][h].values
    T, N, K = S.shape
    IC = np.full((T, K), np.nan)
    for t in range(T):
        idx = np.where(U[t] & ~np.isnan(R[t]))[0]
        if len(idx) < 8:
            continue
        X = pd.DataFrame(S[t, idx, :]).rank().values
        y = pd.Series(R[t, idx]).rank().values
        act = A[t, idx, :].sum(0) >= 5
        xs = X.std(0); ys = y.std()
        ok = act & (xs > 0)
        if ys == 0 or not ok.any():
            continue
        zx = (X[:, ok] - X[:, ok].mean(0)) / xs[ok]
        zy = (y - y.mean()) / ys
        IC[t, ok] = (zx * zy[:, None]).mean(0)
    return IC


def siniflandir(IC5, rows, K):
    cls = np.zeros(K, int); tt = np.full(K, np.nan)
    for k in range(K):
        x = IC5[rows, k]; x = x[~np.isnan(x)]
        if len(x) < 60:
            continue
        t, n = nw_t(x, 5)
        tt[k] = t
        if t >= 2: cls[k] = 1
        elif t <= -2: cls[k] = -1
    return cls, tt


def yuruyen(P, IC5):
    cal = P['cal']; U = P['U'].values
    akdgun = np.where(U.any(1))[0]
    aylar = pd.Series(akdgun, index=cal[akdgun]).groupby(cal[akdgun].to_period('M')).min()
    K = len(P['kurumlar'])
    ay_cls = {}
    for per, p0 in aylar.items():
        once = akdgun[akdgun < p0]
        if len(once) < 120:
            continue
        rows = once[once + 5 < p0]
        ay_cls[str(per)] = siniflandir(IC5, rows, K)
    gun_cls = {}
    for p in akdgun:
        key = str(cal[p].to_period('M'))
        if key in ay_cls:
            gun_cls[p] = ay_cls[key]
    return ay_cls, gun_cls


# ---------------- skor ve olay ----------------
def skorlar(P, gun_cls):
    S = P['S']; T, N, K = S.shape
    S1 = np.full((T, N), np.nan); S2 = np.full((T, N), np.nan); B = np.full((T, N), np.nan); Pr = np.full((T, N), np.nan)
    mi = P['kurumlar'].index(MDS) if MDS in P['kurumlar'] else None
    for p, (cls, tt) in gun_cls.items():
        s = S[p]
        inf = cls == 1; ters = cls == -1
        S1[p] = s[:, inf].sum(1) - s[:, ters].sum(1)
        w = np.where(cls != 0, np.clip(np.nan_to_num(tt), -5, 5), 0)
        S2[p] = (s * w).sum(1)
        B[p] = s[:, inf].sum(1)
        pm = ters.copy()
        if mi is not None and cls[mi] != 1:
            pm[mi] = True
        Pr[p] = s[:, pm].sum(1)
    return S1, S2, B, Pr


def dilim_test(P, SC, gunler, h, cost_bps=(10, 20)):
    R = P['ret'][h].values; U = P['U'].values
    top, ls, dates, uo = [], [], [], []
    for p in gunler:
        ok = U[p] & ~np.isnan(SC[p]) & ~np.isnan(R[p])
        idx = np.where(ok)[0]
        if len(idx) < 10:
            continue
        r = pd.Series(SC[p, idx]).rank(method='first')
        q = pd.qcut(r, 5, labels=False).values
        uo.append(R[p, idx][q == 4].mean() - R[p, idx].mean())
        top.append(R[p, idx][q == 4].mean()); ls.append(R[p, idx][q == 4].mean() - R[p, idx][q == 0].mean()); dates.append(P['cal'][p])
    top = np.array(top); ls = np.array(ls); uo = np.array(uo); lag = max(h - 1, 0)
    out = dict(n_gun=len(top))
    if len(top) < 20:
        return out
    tt, _ = nw_t(top, lag); tl, _ = nw_t(ls, lag)
    hf = len(top) // 2
    ser = pd.Series(top, index=pd.DatetimeIndex(dates))
    ay = ser.groupby(ser.index.to_period('M')).mean(); cy = ser.groupby(ser.index.to_period('Q')).mean()
    tu, _ = nw_t(uo, lag)
    out.update(ust_ort_bp=uo.mean() * 1e4, ust_ort_t=tu, ust_ort_net20=uo.mean() * 1e4 - 20,
               ust_ort_y1=uo[:hf].mean() * 1e4, ust_ort_y2=uo[hf:].mean() * 1e4,
               ust_bp=top.mean() * 1e4, ust_t=tt, ust_isabet=float((top > 0).mean()),
               ls_bp=ls.mean() * 1e4, ls_t=tl, ust_y1=top[:hf].mean() * 1e4, ust_y2=top[hf:].mean() * 1e4,
               ls_y1=ls[:hf].mean() * 1e4, ls_y2=ls[hf:].mean() * 1e4,
               ay_pozitif=f"{int((ay > 0).sum())}/{len(ay)}", ceyrek_pozitif=f"{int((cy > 0).sum())}/{len(cy)}")
    for c in cost_bps:
        out[f'ust_net{c}'] = top.mean() * 1e4 - c
        out[f'ls_net{c}'] = ls.mean() * 1e4 - 2 * c
    return out


def olay_stat(P, M, gunler_set, rng, etiket):
    """M: (T,N) bool olay matrisi. Döner: ufuk başına istatistik."""
    U = P['U'].values; cal = P['cal']
    M = M & U
    ev = np.argwhere(M)
    ev = ev[np.isin(ev[:, 0], list(gunler_set))]
    res = dict(olay=etiket, n=int(len(ev)), n_gun=int(len(np.unique(ev[:, 0]))) if len(ev) else 0)
    if len(ev) == 0:
        return res
    oos = np.array(sorted(gunler_set)); mid = oos[len(oos) // 2]
    for h in HS:
        R = P['ret'][h].values; RW = P['raw'][h].values
        v = R[ev[:, 0], ev[:, 1]]; ok = ~np.isnan(v)
        e = ev[ok]; v = v[ok]
        if len(v) < 5:
            res[f'h{h}'] = dict(n=int(len(v))); continue
        dm = pd.Series(v).groupby(e[:, 0]).mean()
        t, ng = nw_t(dm.values, max(h - 1, 0))
        # eşleşik kontrol: aynı hisse, olay dışı OOS günü, 3 adet
        taban = float(np.nanmean(np.where(U[oos], R[oos], np.nan)))
        diffs, dd = [], []
        for (p, i), x in zip(e, v):
            cand = oos[(~M[oos, i]) & U[oos, i] & ~np.isnan(R[oos, i])]
            if len(cand) < 3:
                continue
            c = rng.choice(cand, 3, replace=False)
            diffs.append(x - R[c, i].mean()); dd.append(p)
        if diffs:
            dfm = pd.Series(diffs).groupby(np.array(dd)).mean()
            tc, _ = nw_t(dfm.values, max(h - 1, 0)); kfark = float(np.mean(diffs)) * 1e4
            dfa = np.array(diffs); dda = np.array(dd)
            k1 = float(dfa[dda < mid].mean() * 1e4) if (dda < mid).any() else np.nan
            k2 = float(dfa[dda >= mid].mean() * 1e4) if (dda >= mid).any() else np.nan
        else:
            tc, kfark, k1, k2 = np.nan, np.nan, np.nan, np.nan
        y1 = v[e[:, 0] < mid]; y2 = v[e[:, 0] >= mid]
        res[f'h{h}'] = dict(n=int(len(v)), gun=int(ng), ort_bp=float(v.mean() * 1e4), med_bp=float(np.median(v) * 1e4),
                            ham_bp=float(np.nanmean(RW[e[:, 0], e[:, 1]]) * 1e4), isabet=float((v > 0).mean()), t=t, p=p2(t),
                            kontrol_fark_bp=kfark, kontrol_t=tc, kontrol_p=p2(tc), kontrol_y1_bp=k1, kontrol_y2_bp=k2,
                            taban_bp=taban * 1e4, taban_fark_bp=float(v.mean() * 1e4 - taban * 1e4),
                            y1_bp=float(y1.mean() * 1e4) if len(y1) else np.nan, y2_bp=float(y2.mean() * 1e4) if len(y2) else np.nan,
                            net20_bp=float(v.mean() * 1e4 - 20))
    return res


def olaylar(P, gun_cls, B, Pr):
    S, NT = P['S'], P['NT']; T, N, K = S.shape
    d0x = P['d0x'].values
    # önceki 10 gün net_tl toplamı (10 günün hepsinde AKD şart)
    nt2 = NT.reshape(T, N * K)
    pr10 = pd.DataFrame(nt2).rolling(10, min_periods=10).sum().shift(1).values.reshape(T, N, K)
    Ma = np.zeros((T, N), bool); Mb1 = np.zeros((T, N), bool); Mb2 = np.zeros((T, N), bool)
    Mc = np.zeros((T, N), bool); Md = np.zeros((T, N), bool)
    for p, (cls, tt) in gun_cls.items():
        inf = cls == 1
        if not inf.any():
            continue
        s = S[p][:, inf]
        Ma[p] = ((s >= 0.02) & (pr10[p][:, inf] <= 0)).any(1)
        b = B[p]
        Mb1[p] = (b >= 0.03) & (d0x[p] <= 0)
        Mb2[p] = (b >= 0.03) & (d0x[p] >= 0.02)
        Mc[p] = ((s >= 0.01).sum(1) >= 2) & (b >= 0.03)
        Md[p] = (b >= 0.03) & (Pr[p] <= -0.02)
    return {'a_birikim_baslangici': Ma, 'b1_emilim': Mb1, 'b2_kovalama': Mb2, 'c_esgudum': Mc, 'd_perakende_satarken': Md}


def replikasyon(P):
    S, U = P['S'], P['U'].values
    k = P['kurumlar'].index('MLB')
    out = {}
    tum = np.where(U.any(1))[0]
    for ad, esik, ser in [('R1_MLB>=2%_acilis-kapanis', 0.02, P['ret'][1].values),
                          ('R1_MLB>=2%_kapanis-kapanis', 0.02, P['cc1x'].values),
                          ('R2_MLB>=5%_acilis-kapanis', 0.05, P['ret'][1].values)]:
        M = (S[:, :, k] >= esik) & U
        ev = np.argwhere(M); v = ser[ev[:, 0], ev[:, 1]]; ok = ~np.isnan(v); ev = ev[ok]; v = v[ok]
        dm = pd.Series(v).groupby(ev[:, 0]).mean(); t, ng = nw_t(dm.values, 0)
        mid = tum[len(tum) // 2]
        taban = np.nanmean(np.where(U, ser, np.nan))
        out[ad] = dict(n=int(len(v)), gun=int(ng), ort_bp=float(v.mean() * 1e4), taban_bp=float(taban * 1e4), t=t, p=p2(t),
                       isabet=float((v > 0).mean()), y1_bp=float(v[ev[:, 0] < mid].mean() * 1e4), y2_bp=float(v[ev[:, 0] >= mid].mean() * 1e4),
                       net20_bp=float(v.mean() * 1e4 - 20))
    return out


def yukselis_profil(P, rng, top_k=30):
    S, U = P['S'], P['U'].values; cal = P['cal']
    X = P['cc5x'].values
    akd = P['akd']
    aktif = akd.groupby('kurum').islem_tl.sum().sort_values(ascending=False).index[:top_k]
    kidx = [P['kurumlar'].index(k) for k in aktif]
    T, N = U.shape
    rally = []
    for i in range(N):
        last = -99
        for p in range(T):
            if U[p, i] and X[p, i] >= 0.07 and p - last > 10:
                rally.append((p, i)); last = p
    prof, ctrl = [], []
    for (p, i) in rally:
        pre = [q for q in range(max(0, p - 9), p + 1) if U[q, i]]
        if len(pre) < 5:
            continue
        rs = [r for (r, j) in rally if j == i]
        cand = [q for q in range(9, T) if U[q, i] and all(abs(q - r) > 10 for r in rs) and sum(U[q - 9:q + 1, i]) >= 5]
        if not cand:
            continue
        c = rng.choice(cand)
        cpre = [q for q in range(c - 9, c + 1) if U[q, i]]
        prof.append(np.nanmean(S[pre][:, i, :][:, kidx], 0)); ctrl.append(np.nanmean(S[cpre][:, i, :][:, kidx], 0))
    prof = np.array(prof); ctrl = np.array(ctrl); d = prof - ctrl
    rows = []
    for j, k in enumerate(aktif):
        x = d[:, j]; x = x[~np.isnan(x)]
        t = x.mean() / (x.std(ddof=1) / math.sqrt(len(x))) if len(x) > 2 and x.std() > 0 else np.nan
        rows.append(dict(kurum=k, n=int(len(x)), yukselis_once_pay_bp=float(np.nanmean(prof[:, j]) * 1e4),
                         kontrol_pay_bp=float(np.nanmean(ctrl[:, j]) * 1e4), fark_bp=float(x.mean() * 1e4), t=float(t),
                         alici_orani=float((prof[:, j] > 0).mean())))
    return dict(n_yukselis=len(rally), n_kullanilan=len(prof), kurumlar=sorted(rows, key=lambda r: -abs(r['t']) if np.isfinite(r['t']) else 0))


def karne_tam(P, IC1, IC5):
    U = P['U'].values; akdgun = np.where(U.any(1))[0]; mid = akdgun[len(akdgun) // 2]
    akd = P['akd']; rows = []
    for k, kur in enumerate(P['kurumlar']):
        x5 = IC5[:, k]; x1 = IC1[:, k]
        n5 = int((~np.isnan(x5)).sum())
        if n5 < 60:
            continue
        t5, _ = nw_t(x5, 5); t1, _ = nw_t(x1, 0)
        a = np.nanmean(x5[:mid]); b = np.nanmean(x5[mid:])
        rows.append(dict(kurum=kur, n_gun=n5, ic5=float(np.nanmean(x5)), t5=t5, ic1=float(np.nanmean(x1)), t1=t1,
                         ic5_y1=float(a), ic5_y2=float(b), istikrar=bool(np.sign(a) == np.sign(b)),
                         sinif='BILGILI' if t5 >= 2 else ('TERS' if t5 <= -2 else 'GURULTU'),
                         islem_mn_tl=float(akd.loc[akd.kurum == kur, 'islem_tl'].sum() / 1e6)))
    return rows


def ozet_kosu(P):
    IC5 = ic_tablo(P, 5)
    ay_cls, gun_cls = yuruyen(P, IC5)
    S1, S2, B, Pr = skorlar(P, gun_cls)
    g = sorted(gun_cls)
    return IC5, ay_cls, gun_cls, S1, S2, B, Pr, g


def main():
    rng = np.random.default_rng(SEED)
    akd, px = yukle()
    P = panel(akd, px, 0.095)
    U = P['U'].values; cal = P['cal']
    kap = dict(akd_satir=int(len(P['akd'])), gun=int(U.any(1).sum()), hisse=len(P['hisseler']), kurum=len(P['kurumlar']),
               ilk=str(cal[U.any(1)][0].date()), son=str(cal[U.any(1)][-1].date()), hisse_gun=int(U.sum()),
               gun_basi_hisse_medyan=float(np.median(U.sum(1)[U.any(1)])),
               kirli_atilan=P['drop'], kirli_gun_sayisi=int((P['D'] & P['U']).values.sum()),
               hacim_orani_medyan=float(P['vol_chk'].median()))
    print('KAPSAM', kap, flush=True)
    IC1 = ic_tablo(P, 1)
    IC5, ay_cls, gun_cls, S1, S2, B, Pr, g = ozet_kosu(P)
    print('OOS gun', len(g), 'ilk', cal[g[0]].date() if g else None, flush=True)
    karne = karne_tam(P, IC1, IC5)
    # yürüyen sınıf istikrarı: son aydaki sınıf + kaç ayda bilgili/ters
    K = len(P['kurumlar'])
    nb = np.zeros(K, int); nt_ = np.zeros(K, int)
    for c, t in ay_cls.values():
        nb += c == 1; nt_ += c == -1
    for r in karne:
        k = P['kurumlar'].index(r['kurum'])
        r['wf_bilgili_ay'] = int(nb[k]); r['wf_ters_ay'] = int(nt_[k]); r['wf_ay'] = len(ay_cls)
    rep = replikasyon(P)
    dil = {}
    for ad, SC in [('S1_esit', S1), ('S2_t_agirlik', S2)]:
        for h in (1, 5):
            dil[f'{ad}_h{h}'] = dilim_test(P, SC, g, h)
    ev = olaylar(P, gun_cls, B, Pr)
    gs = set(g)
    ol = [olay_stat(P, M, gs, rng, ad) for ad, M in ev.items()]
    # BH ailesi: 5 olay x 4 ufuk + 3 replikasyon
    fam = []
    for o in ol:
        for h in HS:
            fam.append((o['olay'], h, o.get(f'h{h}', {}).get('p', np.nan)))
    for ad, r in rep.items():
        fam.append((ad, 1, r['p']))
    ps = bh([f[2] for f in fam])
    bhmap = {(f[0], f[1]): bool(x) for f, x in zip(fam, ps)}
    for o in ol:
        for h in HS:
            d = o.get(f'h{h}')
            if not d or 'ort_bp' not in d:
                continue
            d['bh'] = bhmap[(o['olay'], h)]
            ayni = np.sign(d['y1_bp']) == np.sign(d['y2_bp']) == np.sign(d['ort_bp'])
            d['etiket'] = 'kanit' if (d['bh'] and ayni and d['net20_bp'] > 0) else ('ipucu' if d['p'] < 0.05 else 'yok')
    for ad, r in rep.items():
        r['bh'] = bhmap[(ad, 1)]
        ayni = np.sign(r['y1_bp']) == np.sign(r['y2_bp']) == np.sign(r['ort_bp'])
        r['etiket'] = 'kanit' if (r['bh'] and ayni and r['net20_bp'] > 0) else ('ipucu' if r['p'] < 0.05 else 'yok')
    # SAPMA-1: eşleşik kontrol farkına BH (v2); R1/R2 kontrolü tüm günlerde
    tumg = set(np.where(U.any(1))[0]); k_mlb = P['kurumlar'].index('MLB')
    repk = {'R1_MLB>=2%_acilis-kapanis': olay_stat(P, P['S'][:, :, k_mlb] >= 0.02, tumg, rng, 'R1k').get('h1', {}),
            'R2_MLB>=5%_acilis-kapanis': olay_stat(P, P['S'][:, :, k_mlb] >= 0.05, tumg, rng, 'R2k').get('h1', {})}
    fam2 = [(o['olay'], h, o.get(f'h{h}', {}).get('kontrol_p', np.nan)) for o in ol for h in HS]
    fam2 += [(ad, 1, x.get('kontrol_p', np.nan)) for ad, x in repk.items()]
    fam2 += [('R1_MLB>=2%_kapanis-kapanis', 1, np.nan)]
    ps2 = bh([f[2] for f in fam2]); bh2 = {(f[0], f[1]): bool(x) for f, x in zip(fam2, ps2)}
    def v2(d, key):
        d['bh_v2'] = bh2[key]
        poz = (d.get('kontrol_y1_bp') or -1) > 0 and (d.get('kontrol_y2_bp') or -1) > 0
        d['etiket_v2'] = 'kanit' if (d['bh_v2'] and poz and d['taban_fark_bp'] > 20) else ('ipucu' if (d.get('kontrol_p') or 1) < 0.05 else 'yok')
    for o in ol:
        for h in HS:
            d = o.get(f'h{h}')
            if d and 'ort_bp' in d:
                v2(d, (o['olay'], h))
    for ad, x in repk.items():
        if 'ort_bp' in x:
            v2(x, (ad, 1)); rep[ad]['kontrol'] = x
    bh2_gecen = int(ps2.sum())
    prof = yukselis_profil(P, rng)
    # duyarlılık: eşik %10,5
    P2 = panel(akd, px, 0.105)
    _, _, gc2, S1b, _, Bb, Prb, g2 = ozet_kosu(P2)
    ev2 = olaylar(P2, gc2, Bb, Prb)
    duy = dict(drop=P2['drop'], S1_h1=dilim_test(P2, S1b, g2, 1), S1_h5=dilim_test(P2, S1b, g2, 5),
               olay_h5={ad: {k: v for k, v in olay_stat(P2, M, set(g2), np.random.default_rng(SEED), ad).get('h5', {}).items()
                             if k in ('n', 'ort_bp', 't')} for ad, M in ev2.items()})
    # bugün: tüm gerçekleşmiş geçmişle sınıf
    son = int(np.where(U.any(1))[0][-1])
    akdgun = np.where(U.any(1))[0]
    rows = akdgun[akdgun + 5 <= len(cal) - 1]
    rows = rows[~np.isnan(P['ret'][5].values[rows]).all(1)]
    cls, tt = siniflandir(IC5, rows, K)
    s = P['S'][son]; inf = cls == 1; ters = cls == -1
    pm = ters.copy(); mi = P['kurumlar'].index(MDS)
    if cls[mi] != 1: pm[mi] = True
    b = s[:, inf].sum(1); pr = s[:, pm].sum(1); sc = b - s[:, ters].sum(1)
    pr10 = np.nansum(P['NT'][son - 10:son], 0)
    full10 = U[son - 10:son].all(0)
    d0 = P['d0x'].values[son]
    bug = []
    okidx = np.where(U[son])[0]
    rk = pd.Series(sc[okidx]).rank(method='first'); q = pd.qcut(rk, 5, labels=False).values
    for j, i in enumerate(okidx):
        si = s[i]
        a_k = [P['kurumlar'][k] for k in np.where(inf & (si >= 0.02) & (pr10[i] <= 0))[0]] if full10[i] else []
        bug.append(dict(hisse=P['hisseler'][i], skor_S1=float(sc[i]), besli=int(q[j]) + 1, bilgili_pay=float(b[i]), perakende_pay=float(pr[i]),
                        gun_fazla=float(d0[i]) if np.isfinite(d0[i]) else None,
                        a=bool(a_k), a_kurum=a_k, b1=bool(b[i] >= 0.03 and np.isfinite(d0[i]) and d0[i] <= 0),
                        b2=bool(b[i] >= 0.03 and np.isfinite(d0[i]) and d0[i] >= 0.02),
                        c=bool(((si[inf] >= 0.01).sum() >= 2) and b[i] >= 0.03), d=bool(b[i] >= 0.03 and pr[i] <= -0.02),
                        bilgili_alicilar=[f"{P['kurumlar'][k]} {si[k]*100:.1f}%" for k in np.where(inf & (si >= 0.01))[0]]))
    bug.sort(key=lambda r: -r['skor_S1'])
    bugun = dict(tarih=str(cal[son].date()), bilgili=[P['kurumlar'][k] for k in np.where(inf)[0]],
                 ters=[P['kurumlar'][k] for k in np.where(ters)[0]], liste=bug)
    son_ay = list(ay_cls)[-1]
    sonuc = dict(kapsam=kap, oos_gun=len(g), oos_ilk=str(cal[g[0]].date()), oos_son=str(cal[g[-1]].date()),
                 yuruyen_ay=len(ay_cls), son_ay=son_ay,
                 son_ay_bilgili=[P['kurumlar'][k] for k in np.where(ay_cls[son_ay][0] == 1)[0]],
                 son_ay_ters=[P['kurumlar'][k] for k in np.where(ay_cls[son_ay][0] == -1)[0]],
                 kurum_karne=sorted(karne, key=lambda r: -r['t5']), replikasyon=rep, skor_dilim=dil, kurallar=ol,
                 bh_aile=len(fam), bh_gecen=int(ps.sum()), bh_v2_gecen=bh2_gecen, yukselis_profil=prof, duyarlilik_esik_10_5=duy, bugun_listesi=bugun)

    def cl(o):
        if isinstance(o, dict): return {k: cl(v) for k, v in o.items()}
        if isinstance(o, (list, tuple)): return [cl(v) for v in o]
        if isinstance(o, (np.floating, float)): return None if not np.isfinite(o) else round(float(o), 5)
        if isinstance(o, (np.integer,)): return int(o)
        if isinstance(o, np.bool_): return bool(o)
        return o
    sonuc = cl(sonuc)
    with open(OUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(sonuc, f, ensure_ascii=False, indent=1)
    rapor_govde(sonuc)
    print('BITTI', OUT_JSON)


def f(x, d=1):
    return '-' if x is None else f"{x:.{d}f}"


def rapor_govde(r):
    L = []
    k = r['kapsam']
    L.append(f"## Kapsam\n{k['ilk']} → {k['son']}, {k['gun']} AKD günü, {k['hisse']} hisse, {k['kurum']} kurum, {k['hisse_gun']} hisse-gün (gün başı medyan {f(k['gun_basi_hisse_medyan'],0)} hisse). "
             f"Kirli gün (|getiri| veya |boşluk| ≥ %9,5, AKD evreninde): {k['kirli_gun_sayisi']}; atılan ileri getiri gözlemi h1/h3/h5/h10: {k['kirli_atilan']}. "
             f"AKD hacmi / evren hacim_tl medyan oranı: {f(k['hacim_orani_medyan'],2)}. OOS: {r['oos_ilk']} → {r['oos_son']} ({r['oos_gun']} gün, {r['yuruyen_ay']} yürüyen ay).\n")
    L.append("## SAPMA-1 v2 hüküm (eşleşik kontrol farkı; BH q=0,10, 23 test, geçen " + str(r['bh_v2_gecen']) + ")\n| test | ufuk | n | ort bp | taban bp | ort−taban | kontrol farkı bp | t | yarı1/yarı2 kontrol | BH v2 | etiket v2 | etiket v1 |\n|---|---|---|---|---|---|---|---|---|---|---|---|")
    for o in r['kurallar']:
        for h in HS:
            x = o.get(f'h{h}')
            if x and 'ort_bp' in x:
                L.append(f"| {o['olay']} | {h} | {x['n']} | {f(x['ort_bp'])} | {f(x['taban_bp'])} | {f(x['taban_fark_bp'])} | {f(x['kontrol_fark_bp'])} | {f(x['kontrol_t'],2)} | {f(x['kontrol_y1_bp'])}/{f(x['kontrol_y2_bp'])} | {x['bh_v2']} | {x['etiket_v2']} | {x['etiket']} |")
    for ad, rr in r['replikasyon'].items():
        x = rr.get('kontrol')
        if x:
            L.append(f"| {ad} (tüm örneklem) | 1 | {x['n']} | {f(x['ort_bp'])} | {f(x['taban_bp'])} | {f(x['taban_fark_bp'])} | {f(x['kontrol_fark_bp'])} | {f(x['kontrol_t'],2)} | {f(x['kontrol_y1_bp'])}/{f(x['kontrol_y2_bp'])} | {x['bh_v2']} | {x['etiket_v2']} | {rr['etiket']} |")
    L.append("\n| skor/ufuk | üst − kesit ORT bp | t | 20bp sonrası | yarı1/yarı2 |\n|---|---|---|---|---|")
    for ad, x in r['skor_dilim'].items():
        if 'ust_ort_bp' in x:
            L.append(f"| {ad} | {f(x['ust_ort_bp'])} | {f(x['ust_ort_t'],2)} | {f(x['ust_ort_net20'])} | {f(x['ust_ort_y1'])}/{f(x['ust_ort_y2'])} |")
    L.append("\n## Önceki bulguların yeniden üretimi (tam örneklem, h=1)\n| kural | n | gün | ort bp | taban bp | t | isabet | yarı1/yarı2 bp | 20bp sonrası | BH | etiket |\n|---|---|---|---|---|---|---|---|---|---|---|")
    for ad, x in r['replikasyon'].items():
        L.append(f"| {ad} | {x['n']} | {x['gun']} | {f(x['ort_bp'])} | {f(x['taban_bp'])} | {f(x['t'],2)} | {f(x['isabet']*100,0)}% | {f(x['y1_bp'])}/{f(x['y2_bp'])} | {f(x['net20_bp'])} | {x['bh']} | {x['etiket']} |")
    kk = r['kurum_karne']
    hdr = "| kurum | n gün | IC5 | t5 | IC1 | t1 | yarı1/yarı2 IC5 | istikrar | WF bilgili/ters ay | işlem mn TL |\n|---|---|---|---|---|---|---|---|---|---|"
    L.append(f"\n## Kurum karnesi (tam örneklem betimleyici; karar yürüyen-ileri)\nSon ay ({r['son_ay']}) yürüyen-ileri BİLGİLİ: {', '.join(r['son_ay_bilgili']) or 'yok'}; TERS: {', '.join(r['son_ay_ters']) or 'yok'}.\n\n### İlk 15 (bilgili yön, t5 büyükten)\n" + hdr)
    for x in kk[:15]:
        L.append(f"| {x['kurum']} | {x['n_gun']} | {f(x['ic5'],3)} | {f(x['t5'],2)} | {f(x['ic1'],3)} | {f(x['t1'],2)} | {f(x['ic5_y1'],3)}/{f(x['ic5_y2'],3)} | {x['istikrar']} | {x['wf_bilgili_ay']}/{x['wf_ters_ay']} (/{x['wf_ay']}) | {f(x['islem_mn_tl'],0)} |")
    L.append("\n### İlk 10 ters (t5 küçükten)\n" + hdr)
    for x in kk[::-1][:10]:
        L.append(f"| {x['kurum']} | {x['n_gun']} | {f(x['ic5'],3)} | {f(x['t5'],2)} | {f(x['ic1'],3)} | {f(x['t1'],2)} | {f(x['ic5_y1'],3)}/{f(x['ic5_y2'],3)} | {x['istikrar']} | {x['wf_bilgili_ay']}/{x['wf_ters_ay']} (/{x['wf_ay']}) | {f(x['islem_mn_tl'],0)} |")
    L.append("\n## Akıllı para skoru: OOS beşlik testi (fazla getiri, bp)\n| skor/ufuk | gün | üst | t | isabet | üst net10/net20 | üst−alt | t | ÜA net10/net20 | yarı1/yarı2 üst | ay + | çeyrek + |\n|---|---|---|---|---|---|---|---|---|---|---|---|")
    for ad, x in r['skor_dilim'].items():
        if 'ust_bp' not in x:
            L.append(f"| {ad} | {x['n_gun']} | yetersiz |"); continue
        L.append(f"| {ad} | {x['n_gun']} | {f(x['ust_bp'])} | {f(x['ust_t'],2)} | {f(x['ust_isabet']*100,0)}% | {f(x['ust_net10'])}/{f(x['ust_net20'])} | {f(x['ls_bp'])} | {f(x['ls_t'],2)} | {f(x['ls_net10'])}/{f(x['ls_net20'])} | {f(x['ust_y1'])}/{f(x['ust_y2'])} | {x['ay_pozitif']} | {x['ceyrek_pozitif']} |")
    L.append(f"\n## Olaylar (OOS, yürüyen-ileri sınıflarla; BH ailesi {r['bh_aile']} test, geçen {r['bh_gecen']})\n| olay | ufuk | n | gün | ort bp | medyan | ham bp | isabet | t | kontrol farkı bp (t) | yarı1/yarı2 | 20bp sonrası | BH | etiket |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for o in r['kurallar']:
        for h in HS:
            x = o.get(f'h{h}')
            if not x or 'ort_bp' not in x:
                L.append(f"| {o['olay']} | {h} | {o['n']} | yetersiz |"); continue
            L.append(f"| {o['olay']} | {h} | {x['n']} | {x['gun']} | {f(x['ort_bp'])} | {f(x['med_bp'])} | {f(x['ham_bp'])} | {f(x['isabet']*100,0)}% | {f(x['t'],2)} | {f(x['kontrol_fark_bp'])} ({f(x['kontrol_t'],2)}) | {f(x['y1_bp'])}/{f(x['y2_bp'])} | {f(x['net20_bp'])} | {x['bh']} | {x['etiket']} |")
    p = r['yukselis_profil']
    L.append(f"\n## Büyük yükseliş öncesi profil (betimleyici; {p['n_yukselis']} yükseliş, {p['n_kullanilan']} eşleşik)\n| kurum | n | önce pay bp | kontrol bp | fark bp | t | alıcı oranı |\n|---|---|---|---|---|---|---|")
    for x in p['kurumlar'][:12]:
        L.append(f"| {x['kurum']} | {x['n']} | {f(x['yukselis_once_pay_bp'])} | {f(x['kontrol_pay_bp'])} | {f(x['fark_bp'])} | {f(x['t'],2)} | {f(x['alici_orani']*100,0)}% |")
    d = r['duyarlilik_esik_10_5']
    L.append(f"\n## Duyarlılık (eşik %10,5)\natılan h1/h3/h5/h10: {d['drop']}; S1 h1 üst {f(d['S1_h1'].get('ust_bp'))} bp (t {f(d['S1_h1'].get('ust_t'),2)}), üst−alt {f(d['S1_h1'].get('ls_bp'))}; S1 h5 üst {f(d['S1_h5'].get('ust_bp'))} (t {f(d['S1_h5'].get('ust_t'),2)}), üst−alt {f(d['S1_h5'].get('ls_bp'))}.")
    for ad, x in d['olay_h5'].items():
        L.append(f"- {ad} h5: n {x.get('n')}, {f(x.get('ort_bp'))} bp, t {f(x.get('t'),2)}")
    b = r['bugun_listesi']
    L.append(f"\n## Bugün ({b['tarih']} AKD → ertesi açılış)\nBilgili: {', '.join(b['bilgili']) or 'yok'}; Ters: {', '.join(b['ters']) or 'yok'}.\n\n| hisse | S1 | beşlik | bilgili pay | perakende pay | gün fazla | olaylar | bilgili alıcılar |\n|---|---|---|---|---|---|---|---|")
    for x in b['liste']:
        ev = ','.join(k for k in ('a', 'b1', 'b2', 'c', 'd') if x[k])
        if x['besli'] == 5 or ev:
            L.append(f"| {x['hisse']} | {f(x['skor_S1']*100,2)}% | {x['besli']} | {f(x['bilgili_pay']*100,2)}% | {f(x['perakende_pay']*100,2)}% | {f((x['gun_fazla'] or 0)*100,2)}% | {ev or '-'} | {'; '.join(x['bilgili_alicilar'])} |")
    with open(OUT_MD, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(L) + '\n')


if __name__ == '__main__':
    main()
