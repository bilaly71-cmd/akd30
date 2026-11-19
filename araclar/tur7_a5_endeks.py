"""tur7_a5_endeks (tur 7, 19.11.2026): kurum akışlarının TOPLAMI -> XU030'un SONRAKİ yönü.

Ön kayıt: C:/dev/_notlar/akd30/tur7_1911/A5_KAYIT.md (koşudan önce yazıldı; tanım/eşik/etiket oradan).
Mevcut dosyalar değiştirilmez: bt1511_gunluk (yukle, nw_t, p2, bh) ve bt1511_dakika_veri (kur) yalnız import edilir.
Çıktı: _notlar/akd30/tur7_1911/A5_ENDEKS_YON.md ('## Tablolar' bölümü; üstündeki yorum korunur) + kısa stdout.
Kullanım (cwd C:/dev/akd30/araclar): C:/dev/takas-analiz/.venv/Scripts/python.exe tur7_a5_endeks.py

Koşu 1'den sonra eklenenler (sonuca değil KAPSAMA bakılarak; md'de "keşif/kapsam" diye etiketli):
- Günlük AKD kapsamı: 2024-10→2025-09 yalnız 14 hisse, 2025-10→2026-06 24, 2026-09'dan beri ~85. Ön kayıtlı 'ev'/'30'
  (≥20 hisse) bu yüzden yalnız son 13 ay (BIST30: 80 gün). 'c' = çekirdek: CEK_BAS'tan beri günlerin ≥%95'inde AKD'si olan
  sabit hisse kümesi (bileşim kaymasız, ≈2 yıl; BIST30 hacminin ≈%51-64'ü, 2026-07'den sonra daha fazla).
- 24 aydan kısa seride 12 ay yarıları örtüşür → orta noktadan "ilk/son yarı" (md'de * işareti).
- Gün içi kontrol: XU030'un kendi son 30 dk işareti ve m'nin endeksle aynı/ters yön pencerelerine bölünmesi.
"""
import json, math, os, sys, warnings
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bt1511_gunluk import yukle, nw_t, p2, bh  # noqa: E402
import bt1511_dakika_veri as DV  # noqa: E402

warnings.filterwarnings('ignore', category=RuntimeWarning)
XU = 'C:/dev/robot/data/kurum/fiyat/XU030.json'
OUT_MD = 'C:/dev/_notlar/akd30/tur7_1911/A5_ENDEKS_YON.md'
TERS = ('IYM', 'GRM', 'AYX')
NW_LAG = 5
DISARI = '2026-11-17'
YENI = ('2026-11-18', '2026-11-19')
EX16, EXA, EXB = '2026-11-16', 760, 883
MIN_H = 20
CEK_BAS = '2024-10-30'          # evren_ohlcv başlangıcı = günlük örneklem başı
SINYAL1 = ('M_ev', 'T_ev', 'F_ev', 'M_30', 'T_30', 'F_30', 'M_c', 'T_c', 'F_c')
RJS = ('M_c', 'F_c')            # rejim kıyası: ön kayıttaki M_30/F_30'un kapsam düzeltmesi (M_30/F_30 80 gün)
YON = {'M': 1, 'T': -1, 'F': 1, 'm': 1, 'tr': -1, 'f': 1, 'gen': 1, 'xu': 1}
AY12 = pd.DateOffset(months=12)

try:
    from scipy.stats import t as _td

    def pt(t, df):
        return float(2 * _td.sf(abs(t), df)) if (np.isfinite(t) and df > 0) else np.nan
except Exception:  # scipy yoksa normal yaklaşım
    def pt(t, df):
        return p2(t)


def fm(v, d=1):
    try:
        return '-' if v is None or not np.isfinite(v) else f'{v:.{d}f}'.replace('.', ',')
    except TypeError:
        return str(v)


# ------------------------------------------------------------------ Test 1: günlük
def gunluk_sinyaller(akd, b30):
    a = akd[['tarih', 'hisse', 'kurum', 'net_lot', 'maliyet', 'islem_lot', 'islem_tl']].copy()
    fiy = a.maliyet.where(a.maliyet > 0)
    yed = a.islem_tl / a.islem_lot.replace(0, np.nan)
    a['net_tl'] = a.net_lot * fiy.fillna(yed).fillna(0)
    vol = a.groupby(['tarih', 'hisse']).islem_tl.sum() / 2
    ab = a[a.tarih >= CEK_BAS]
    pres = ab.groupby('hisse').tarih.nunique() / ab.tarih.nunique()
    core = set(pres[pres >= 0.95].index)
    S, NH = {}, {}
    for ev, hs, mn in (('ev', None, MIN_H), ('30', set(b30), MIN_H), ('c', core, max(1, int(0.8 * len(core))))):
        aa = a if hs is None else a[a.hisse.isin(hs)]
        vv = vol if hs is None else vol[vol.index.get_level_values('hisse').isin(hs)]
        V = vv.groupby(level='tarih').sum(); nh = vv.groupby(level='tarih').size()
        m = aa[aa.kurum == 'MLB'].groupby('tarih').net_tl.sum().reindex(V.index).fillna(0) / V
        t = aa[aa.kurum.isin(TERS)].groupby('tarih').net_tl.sum().reindex(V.index).fillna(0) / V
        ok = (nh >= mn) & (V > 0)
        S[f'M_{ev}'] = m[ok]; S[f'T_{ev}'] = t[ok]; S[f'F_{ev}'] = (m - t)[ok]; NH[ev] = nh[ok]
    return pd.DataFrame(S), NH, sorted(core)


def gunluk_cerceve(S, px):
    x = pd.DataFrame(json.load(open(XU, encoding='utf-8'))); x['t'] = pd.to_datetime(x['t'])
    x = x.set_index('t').sort_index(); x = x[~x.index.duplicated(keep='last')]
    cal = pd.DatetimeIndex(sorted(px.tarih.unique()))
    nxt = pd.Series(cal[1:], index=cal[:-1])
    d = S[S.index.isin(nxt.index)].copy()
    d['t1'] = nxt.reindex(d.index).values
    dis = pd.Timestamp(DISARI)
    d = d[(d.index != dis) & (d['t1'] != dis)]
    c, o = x['c'], x['o']; t1 = pd.DatetimeIndex(d['t1'])
    d['y1'] = c.reindex(t1).values / o.reindex(t1).values - 1
    d['y2'] = c.reindex(t1).values / c.reindex(d.index).values - 1
    d['gap'] = o.reindex(t1).values / c.reindex(d.index).values - 1
    d['r0'] = (c / c.shift(1) - 1).reindex(d.index).values   # D_REJIM R1 tanımı (t günü)
    return d[np.isfinite(d['y1'])], x.index.max()


def dstat(v):
    v = v.dropna()
    if len(v) < 10:
        return dict(n=int(len(v)), bp=np.nan, t=np.nan, poz=np.nan, ayp=np.nan, ay='-', p=np.nan)
    t, n = nw_t(v.values, NW_LAG)
    ay = v.groupby(v.index.to_period('M')).mean()
    return dict(n=int(n), bp=float(v.mean() * 1e4), t=float(t), poz=float((v > 0).mean()),
                ayp=float((ay > 0).mean()), ay=f'{int((ay > 0).sum())}/{len(ay)}', p=float(p2(t)))


def ls(sig, y, lo, hi, yon):
    s = sig.values
    pos = np.where(s >= hi, 1.0, np.where(s <= lo, -1.0, 0.0)) * yon
    a = pos != 0
    return pd.Series(pos[a] * np.asarray(y)[a], index=sig.index[a])


def etiket_g(r):
    f = r['full']; t = f['t']
    iki = r['ilk']['bp'] > 0 and r['son']['bp'] > 0
    if np.isfinite(t) and t >= 2.5 and f['ayp'] >= 0.70 and iki and r['bh']:
        return '🟢'
    if np.isfinite(t) and t >= 1.5 and iki:
        return '🟡'
    if np.isfinite(t) and t <= -2:
        return '🟡 ters yön'
    return '🔴'


def test1(d):
    rows, kova = [], []
    for s in SINYAL1:
        yon = YON[s[0]]
        dd = d[np.isfinite(d[s])]; sg = dd[s]
        a0, a1 = sg.index.min(), sg.index.max()
        yari = bool(a0 + AY12 > a1 - AY12)
        c1 = a0 + (a1 - a0) / 2 if yari else a0 + AY12
        c2 = c1 if yari else a1 - AY12
        lo, hi = sg.quantile(0.2), sg.quantile(0.8)
        q = pd.qcut(sg, 5, labels=False, duplicates='drop').values
        kova.append(dict(s=s, n=int(len(sg)), y1=[float(dd['y1'].values[q == k].mean() * 1e4) for k in range(5)],
                         gap=[float(dd['gap'].values[q == k].mean() * 1e4) for k in range(5)],
                         y2=[float(dd['y2'].values[q == k].mean() * 1e4) for k in range(5)]))
        m1 = np.asarray(sg.index < c1); m2 = np.asarray(sg.index >= c2)
        lo1, hi1 = sg[m1].quantile(0.2), sg[m1].quantile(0.8)
        for yk in ('y1', 'y2'):
            y = dd[yk].values
            v = ls(sg, y, lo, hi, yon)
            r = dict(s=s, y=yk, yari=yari, full=dstat(v), ilk=dstat(v[v.index < c1]), son=dstat(v[v.index >= c2]),
                     od=dstat(ls(sg[m2], y[m2], lo1, hi1, yon)))
            if yk == 'y2':
                r['gap'] = dstat(ls(sg, dd['gap'].values, lo, hi, yon))
            rows.append(r)
    for r, b in zip(rows, bh([r['full']['p'] for r in rows], 0.10)):
        r['bh'] = bool(b); r['etiket'] = etiket_g(r)
    return rows, kova


def ols_nw(y, X, lag=NW_LAG):
    X = np.column_stack([np.ones(len(y)), X])
    b = np.linalg.lstsq(X, y, rcond=None)[0]; e = y - X @ b
    Q = np.linalg.inv(X.T @ X); u = X * e[:, None]; S = u.T @ u
    for j in range(1, lag + 1):
        G = u[j:].T @ u[:-j]; S += (1 - j / (lag + 1)) * (G + G.T)
    return b, b / np.sqrt(np.diag(Q @ S @ Q))


def test1b(d):
    e0 = d[np.isfinite(d['r0'])]; R = (e0['r0'] < 0).values
    out = dict(baz=dstat(e0['y1']), eksi=dstat(e0['y1'][R]), arti=dstat(e0['y1'][~R]))
    a, b = out['eksi'], out['arti']
    out['fark_t'] = (a['bp'] - b['bp']) / math.hypot(a['bp'] / a['t'], b['bp'] / b['t'])
    for s in RJS:
        e = e0[np.isfinite(e0[s])]; RR = (e['r0'] < 0).values; up = (e[s] >= e[s].median()).values
        a0, a1 = e.index.min(), e.index.max()
        out['k_' + s] = {k: dstat(e['y1'][m]) for k, m in (('eksi·üst', RR & up), ('eksi·alt', RR & ~up),
                                                           ('artı·üst', ~RR & up), ('artı·alt', ~RR & ~up))}
        z = ((e[s] - e[s].mean()) / e[s].std()).values; y = e['y1'].values * 1e4; r0 = e['r0'].values * 1e4
        reg = {}
        for ad, m in (('tüm', np.ones(len(e), bool)), ('ilk 12 ay', np.asarray(e.index < a0 + AY12)),
                      ('son 12 ay', np.asarray(e.index > a1 - AY12))):
            X1 = np.column_stack([RR[m].astype(float), z[m]])
            b1, t1 = ols_nw(y[m], X1)
            b2, t2 = ols_nw(y[m], np.column_stack([X1, r0[m]]))
            reg[ad] = dict(n=int(m.sum()), bR=b1[1], tR=t1[1], bz=b1[2], tz=t1[2], bzk=b2[2], tzk=t2[2])
        out['r_' + s] = reg
        out['c_' + s] = dict(ayni=float(np.corrcoef(e[s], e['r0'])[0, 1]), ertesi=float(np.corrcoef(e[s], e['y1'])[0, 1]))
        g = reg['tüm']
        out['ek_' + s] = bool(g['tz'] >= 2 and np.sign(reg['ilk 12 ay']['bz']) == np.sign(reg['son 12 ay']['bz']) == np.sign(g['bz']))
    return out


# ------------------------------------------------------------------ Test 2 + 3: gün içi
def gunici_veri(V):
    sd = [s for s in V['sd'] if s['step'] == 1 and s['gun'] != DISARI]
    rows, acil = [], []
    for g in sorted({s['gun'] for s in sd}):
        ss = [s for s in sd if s['gun'] == g]
        X = pd.Series(np.nanmedian(np.vstack([np.asarray(s['X'], float) for s in ss]), 0)).ffill(limit=5).values
        lx = np.log(X)
        Hm = np.vstack([np.asarray(s['H'], float) for s in ss]); Pm = np.vstack([np.asarray(s['P'], float) for s in ss])

        def kl(s, kods):
            ix = [s['kur'].index(k) for k in kods if k in s['kur']]
            return np.nan_to_num(np.asarray(s['L'], float)[ix]).sum(0) if ix else np.zeros(Hm.shape[1])
        LM = np.vstack([kl(s, ('MLB',)) for s in ss]); LT = np.vstack([kl(s, TERS) for s in ss])

        def pen(a, b):
            Ha, Ma, Ta = (0.0, 0.0, 0.0) if a < 0 else (Hm[:, a], LM[:, a], LT[:, a])
            dH = Hm[:, b] - Ha
            ok = np.isfinite(dH) & np.isfinite(Pm[:, b]) & (dH > 0)
            if ok.sum() < MIN_H:
                return None
            nm = (LM[:, b] - Ma) * Pm[:, b]; nt = (LT[:, b] - Ta) * Pm[:, b]
            sH = dH[ok].sum(); m = nm[ok].sum() / sH; tr = nt[ok].sum() / sH
            pay = np.clip(nm[ok] / dH[ok], -1, 1)
            return dict(m=m, tr=tr, f=m - tr, gen=float((pay >= 0.02).sum() - (pay <= -0.02).sum()), nh=int(ok.sum()))

        for b in range(660, 1051, 30):
            w = pen(b - 30, b)
            if w is None:
                continue
            con = lx[b] - lx[b - 30]
            for h in (30, 60):
                e1, e2 = b + 1, b + 1 + h
                if e2 > 1090 or (g == EX16 and (b - 30) <= EXB and e2 >= EXA):
                    continue
                fw = lx[e2] - lx[e1]
                if np.isfinite(fw):
                    rows.append(dict(gun=g, b=b, h=h, fwd=fw, con=con, **w))
        w = pen(-1, 630); kp = np.where(np.isfinite(lx[:1091]))[0]
        if w is not None and g != EX16 and len(kp) and np.isfinite(lx[631]):
            acil.append(dict(gun=g, fwd=lx[kp[-1]] - lx[631], con=lx[630] - lx[600], kap=int(kp[-1]), **w))
    return pd.DataFrame(rows), pd.DataFrame(acil)


def gstat(df, s, ycol='fwd', maske=None):
    d = df if maske is None else df[maske]
    yv = d[ycol].values.astype(float)
    pos = np.sign(d[s].values.astype(float)) * YON[s]
    a = (pos != 0) & np.isfinite(yv)
    r = pd.DataFrame({'gun': d['gun'].values[a], 'r': pos[a] * yv[a] * 1e4})

    def st(r):
        gm = r.groupby('gun').r.mean(); n = len(gm)
        sdv = gm.std(ddof=1) if n > 1 else np.nan
        t = gm.mean() / (sdv / math.sqrt(n)) if (n > 1 and sdv > 0) else np.nan
        return dict(n=int(len(r)), gun=n, bp=float(gm.mean()) if n else np.nan, t=float(t), pg=int((gm > 0).sum()),
                    isabet=float((r.r > 0).mean()) if len(r) else np.nan, p=pt(t, n - 1) if n > 1 else np.nan)
    return dict(tum=st(r), eski=st(r[~r.gun.isin(YENI)]), yeni=st(r[r.gun.isin(YENI)]))


def etiket_i(r):
    a = r['tum']; t = a['t']
    if np.isfinite(t) and t >= 2.5 and a['pg'] >= 0.7 * a['gun'] and r['eski']['bp'] > 0 and r['yeni']['bp'] > 0:
        return '🟢'
    if np.isfinite(t) and t >= 1.5:
        return '🟡'
    if np.isfinite(t) and t <= -2:
        return '🟡 ters yön'
    return '🔴'


def test2(G):
    out = []
    for s in ('m', 'tr', 'f', 'gen'):
        thr = G[(G.h == 30) & ~G.gun.isin(YENI)][s].abs().quantile(0.67)
        for h in (30, 60):
            d = G[G.h == h].reset_index(drop=True)
            r = gstat(d, s); r['guclu'] = gstat(d, s, maske=(d[s].abs() >= thr).values)['tum']
            r.update(s=s, h=h, thr=thr); out.append(r)
    for r, b in zip(out, bh([r['tum']['p'] for r in out], 0.10)):
        r['bh'] = bool(b); r['etiket'] = etiket_i(r)
    es = {s: gstat(G[G.h == 30].reset_index(drop=True), s, 'con')['tum'] for s in ('m', 'tr', 'f', 'gen')}
    kon = []   # KONTROL (keşif): sonraki pencere etkisi akıştan mı, endeksin kendi dönüşünden mi?
    for h in (30, 60):
        d = G[G.h == h].reset_index(drop=True); d['xu'] = d['con']
        ayni = (np.sign(d['m']) == np.sign(d['con'])).values
        kon.append(('XU030 kendi son 30 dk işareti', h, gstat(d, 'xu')))
        kon.append(('m · endeksle aynı yön pencere', h, gstat(d, 'm', maske=ayni)))
        kon.append(('m · endekse ters yön pencere', h, gstat(d, 'm', maske=~ayni)))
        # tanısal (işlem kuralı değil): işaret dağılımı çarpıksa sonuç günün sürüklenmesini taşır → gün ortalaması çıkarılır
        d['fdm'] = d['fwd'] - d.groupby('gun')['fwd'].transform('mean')
        for s in ('m', 'gen'):
            kon.append((f"{s} · gün içi sürüklenme çıkarılmış (tanısal; {s}>0 payı %{(d[s] > 0).mean() * 100:.0f})", h, gstat(d, s, 'fdm')))
    return out, es, kon


def test3(A):
    out = []
    for s in ('m', 'tr', 'f', 'gen'):
        r = gstat(A, s); r.update(s=s, etiket=etiket_i(r), es=gstat(A, s, 'con')['tum']); out.append(r)
    return out


# ------------------------------------------------------------------ çıktı
def _gs(x):
    return f"{fm(x['bp'])} ({fm(x['t'], 2)}; {x['pg']}/{x['gun']})"


def md(G1, kova, RJ, T2, ES2, T3, M):
    L = ['## Tablolar (betik: araclar/tur7_a5_endeks.py; tanımlar A5_KAYIT.md)\n',
         f"### 1. Günlük: akış t → XU030 t+1 (sinyal günleri {M['g_aralik']}, {M['g_n']} gün; XU030 günlük dosyası {M['xu_son']} bitiyor; "
         f"hisse/gün medyanı evren {M['nh_ev']}, BIST30 {M['nh_30']}, çekirdek {M['nh_c']})\n",
         'İşlem: Q5 günü ertesi gün long, Q1 günü short (T için tersi); bp = yön düzeltilmiş aktif gün ortalaması; NW t (lag 5). '
         'ÖD = ilk dönemin %20/%80 sınırlarıyla son dönem (örnek dışı). y1 = t+1 açılış→kapanış (işlenebilir), y2 = kapanış→kapanış. '
         '`_ev`/`_30` = ön kayıt (veri yalnız son 13 ay; * = 12 ay yarıları örtüştüğü için orta noktadan bölündü); `_c` = çekirdek (kapsam düzeltmesi, ≈2 yıl).\n',
         '| sinyal | hedef | aktif gün | bp | t | artı gün | artı ay | ilk 12 ay bp (t) | son 12 ay bp (t) | ÖD bp (t) | BH | etiket |',
         '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for r in G1:
        f = r['full']
        L.append(f"| {r['s']}{'*' if r['yari'] else ''} | {r['y']} | {f['n']} | {fm(f['bp'])} | {fm(f['t'], 2)} | {fm(f['poz'] * 100, 0)}% | {f['ay']} | "
                 f"{fm(r['ilk']['bp'])} ({fm(r['ilk']['t'], 2)}) | {fm(r['son']['bp'])} ({fm(r['son']['t'], 2)}) | "
                 f"{fm(r['od']['bp'])} ({fm(r['od']['t'], 2)}) | {'✓' if r['bh'] else '✗'} | {r['etiket']} |")
        if 'gap' in r:
            g = r['gap']
            L.append(f"| ↳ {r['s']} | gap (işlenemez) | {g['n']} | {fm(g['bp'])} | {fm(g['t'], 2)} | {fm(g['poz'] * 100, 0)}% | {g['ay']} | | | | | |")
    L += ['\nBeşli kova (tam örneklem; ham XU030 getirisi, bp/gün; Q1 = en düşük akış):\n',
          '| sinyal | gün | y1 Q1 | Q2 | Q3 | Q4 | Q5 | gap Q1 | gap Q5 | y2 Q1 | y2 Q5 |', '|---|---|---|---|---|---|---|---|---|---|---|']
    for k in kova:
        L.append(f"| {k['s']} | {k['n']} | " + ' | '.join(fm(v) for v in k['y1']) +
                 f" | {fm(k['gap'][0])} | {fm(k['gap'][4])} | {fm(k['y2'][0])} | {fm(k['y2'][4])} |")
    b, e, a = RJ['baz'], RJ['eksi'], RJ['arti']
    L += ['\n#### 1b. Mevcut rejim kuralıyla kıyas (R = XU030 t günü eksi kapattı) → XU030 t+1 açılış→kapanış\n',
          f"Baz (tüm günler) {fm(b['bp'])} bp (t {fm(b['t'], 2)}, {b['n']} gün) · R eksi {fm(e['bp'])} (t {fm(e['t'], 2)}, {e['n']}) · "
          f"R artı {fm(a['bp'])} (t {fm(a['t'], 2)}, {a['n']}) · fark t {fm(RJ['fark_t'], 2)}.\n",
          '| akış | eksi gün · akış medyan üstü | eksi · altı | artı · üstü | artı · altı | b_R bp (t) | b_akış bp/1sd (t) | + t günü getirisi kontrol | ilk 12 ay b_akış (t) | son 12 ay b_akış (t) | aynı gün kor. | ertesi gün kor. | ek değer |',
          '|---|---|---|---|---|---|---|---|---|---|---|---|---|']
    for s in RJS:
        k = RJ['k_' + s]; rg = RJ['r_' + s]; c = RJ['c_' + s]; t_ = rg['tüm']
        L.append(f"| {s} | " + ' | '.join(f"{fm(v['bp'])} ({fm(v['t'], 1)}; {v['n']})" for v in k.values()) +
                 f" | {fm(t_['bR'])} ({fm(t_['tR'], 2)}) | {fm(t_['bz'])} ({fm(t_['tz'], 2)}) | {fm(t_['bzk'])} ({fm(t_['tzk'], 2)}) | "
                 f"{fm(rg['ilk 12 ay']['bz'])} ({fm(rg['ilk 12 ay']['tz'], 2)}) | {fm(rg['son 12 ay']['bz'])} ({fm(rg['son 12 ay']['tz'], 2)}) | "
                 f"{fm(c['ayni'], 2)} | {fm(c['ertesi'], 2)} | {'evet' if RJ['ek_' + s] else 'hayır'} |")
    L += [f"\n### 2. Gün içi: BIST30 30 dk akış → XU030 sonraki 30/60 dk ({M['i_gun']} gün; pencere/gün medyanı {M['i_pen']}; "
          f"pencerede hisse medyanı {M['i_nh']})\n",
          'bp = gün ortalamalarının ortalaması (brüt; net = −6 bp/işlem); t gün kümeli; parantez (t; artı gün/gün). '
          'Güçlü = |sinyal| ≥ eski günlerin %67 dilimi.\n',
          '| sinyal | ufuk | pencere | bp | t | artı gün | pencere isabet | eski | yeni | güçlü bp (t; gün) [n] | BH | etiket |',
          '|---|---|---|---|---|---|---|---|---|---|---|---|']
    for r in T2:
        a, gu = r['tum'], r['guclu']
        L.append(f"| {r['s']} | {r['h']} dk | {a['n']} | {fm(a['bp'])} | {fm(a['t'], 2)} | {a['pg']}/{a['gun']} | {fm(a['isabet'] * 100, 0)}% | "
                 f"{_gs(r['eski'])} | {_gs(r['yeni'])} | {_gs(gu)} [{gu['n']}] | {'✓' if r['bh'] else '✗'} | {r['etiket']} |")
    L.append('\nEşzamanlı (aynı 30 dk penceredeki XU030, ÖNGÖRÜ DEĞİL): ' +
             ' · '.join(f"{s} {fm(v['bp'])} bp (t {fm(v['t'], 1)}; {v['pg']}/{v['gun']})" for s, v in ES2.items()) + '.\n')
    L += ['Kontrol (keşif, ön kayıtta yok): sonraki pencere etkisi akıştan mı, endeksin kendi dönüşünden mi?\n',
          '| kural | ufuk | pencere | bp | t | artı gün | eski | yeni |', '|---|---|---|---|---|---|---|---|']
    for ad, h, r in M['kon']:
        a = r['tum']
        L.append(f"| {ad} | {h} dk | {a['n']} | {fm(a['bp'])} | {fm(a['t'], 2)} | {a['pg']}/{a['gun']} | {_gs(r['eski'])} | {_gs(r['yeni'])} |")
    L += [f"\n### 3. Açılış: 10:00-10:30 akış → XU030 10:31→kapanış ({M['a_gun']} gün)\n",
          '| sinyal | bp | t | artı gün | eski | yeni | eşzamanlı 10:00→10:30 bp (t; artı gün) | etiket |', '|---|---|---|---|---|---|---|---|']
    for r in T3:
        a = r['tum']
        L.append(f"| {r['s']} | {fm(a['bp'])} | {fm(a['t'], 2)} | {a['pg']}/{a['gun']} | {_gs(r['eski'])} | {_gs(r['yeni'])} | {_gs(r['es'])} | {r['etiket']} |")
    L.append(f"\nGün izi (XU030 10:31→kapanış bp; m işareti): {M['a_gunluk']}.")
    L.append(f"\nKapsam: çekirdek {len(M['cek'])} hisse ({', '.join(M['cek'])}).")
    return '\n'.join(L) + '\n'


def yaz(govde):
    bas = '# A5: Kurum akışı TOPLAMI → XU030 sonraki yönü (tur 7, 19.11.2026; ön kayıt A5_KAYIT.md)\n\n## Kısaca\n(yorum koşudan sonra)\n\n'
    if os.path.exists(OUT_MD):
        t = open(OUT_MD, encoding='utf-8').read()
        if '## Tablolar' in t:
            bas = t.split('## Tablolar')[0]
    open(OUT_MD, 'w', encoding='utf-8').write(bas + govde + '\nEğitim amaçlıdır, yatırım tavsiyesi değildir.\n')


def ozet(G1, kova, RJ, T2, ES2, T3, M):
    p = lambda *a: print(*a, flush=True)  # noqa: E731
    p(f"G1 {M['g_aralik']} n{M['g_n']} XUson {M['xu_son']} hisse/gun ev{M['nh_ev']} 30:{M['nh_30']} c:{M['nh_c']} cek {len(M['cek'])}")
    for r in G1:
        f, i, s_, o = r['full'], r['ilk'], r['son'], r['od']
        ek = f" | gap {fm(r['gap']['bp'])}({fm(r['gap']['t'], 1)})" if 'gap' in r else ''
        p(f"{r['s']} {r['y']}: n{f['n']} {fm(f['bp'])}bp t{fm(f['t'], 2)} +g{fm(f['poz'] * 100, 0)} ay{f['ay']} | ilk {fm(i['bp'])}({fm(i['t'], 1)}) "
          f"son {fm(s_['bp'])}({fm(s_['t'], 1)}) OD {fm(o['bp'])}({fm(o['t'], 1)}) BH{int(r['bh'])} {r['etiket']}{ek}")
    for k in kova:
        p(f"kova {k['s']} y1 " + '/'.join(fm(v, 0) for v in k['y1']) + ' gap ' + '/'.join(fm(v, 0) for v in k['gap']))
    b, e, a = RJ['baz'], RJ['eksi'], RJ['arti']
    p(f"R baz {fm(b['bp'])}({fm(b['t'], 1)};{b['n']}) eksi {fm(e['bp'])}({fm(e['t'], 1)};{e['n']}) arti {fm(a['bp'])}({fm(a['t'], 1)};{a['n']}) fark t {fm(RJ['fark_t'], 2)}")
    for s in RJS:
        k = RJ['k_' + s]; rg = RJ['r_' + s]; c = RJ['c_' + s]
        p(f"2x2 {s}: " + ' '.join(f"{n}={fm(v['bp'])}({fm(v['t'], 1)};{v['n']})" for n, v in k.items()) + f" | kor ayni {fm(c['ayni'], 2)} ertesi {fm(c['ertesi'], 2)}")
        p(f"reg {s}: " + ' '.join(f"{ad}: bR {fm(v['bR'])}({fm(v['tR'], 1)}) bz {fm(v['bz'])}({fm(v['tz'], 2)}) bz|r0 {fm(v['bzk'])}({fm(v['tzk'], 2)})" for ad, v in rg.items()) + f" EK={RJ['ek_' + s]}")
    p(f"G2 gun {M['i_gun']} pen/gun {M['i_pen']} nh {M['i_nh']} | G3 gun {M['a_gun']}")
    for r in T2:
        a, gu = r['tum'], r['guclu']
        p(f"{r['s']} h{r['h']}: n{a['n']} {fm(a['bp'])}bp t{fm(a['t'], 2)} +g{a['pg']}/{a['gun']} is{fm(a['isabet'] * 100, 0)} | eski {_gs(r['eski'])} yeni {_gs(r['yeni'])} | guclu {_gs(gu)}[{gu['n']}] BH{int(r['bh'])} {r['etiket']}")
    p('es: ' + ' '.join(f"{s} {fm(v['bp'])}({fm(v['t'], 1)};{v['pg']}/{v['gun']})" for s, v in ES2.items()))
    for ad, h, r in M['kon']:
        p(f"kon {ad} h{h}: {_gs(r['tum'])} eski {_gs(r['eski'])} yeni {_gs(r['yeni'])}")
    for r in T3:
        a = r['tum']
        p(f"acil {r['s']}: {fm(a['bp'])}bp t{fm(a['t'], 2)} +g{a['pg']}/{a['gun']} | eski {_gs(r['eski'])} yeni {_gs(r['yeni'])} | es {_gs(r['es'])} {r['etiket']}")
    p('acil gun izi: ' + M['a_gunluk'])


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    V = DV.kur()
    b30 = sorted({s['hs'] for s in V['sd'] if s['step'] == 1})
    akd, px = yukle()
    S, NH, core = gunluk_sinyaller(akd, b30)
    d, xu_son = gunluk_cerceve(S, px)
    G1, kova = test1(d)
    RJ = test1b(d)
    G, A = gunici_veri(V)
    T2, ES2, KON = test2(G)
    T3 = test3(A)
    M = dict(g_aralik=f'{d.index.min().date()}→{d.index.max().date()}', g_n=len(d), xu_son=str(xu_son.date()),
             nh_ev=int(NH['ev'].median()), nh_30=int(NH['30'].median()), nh_c=int(NH['c'].median()), cek=core,
             i_gun=int(G.gun.nunique()), i_pen=int(G[G.h == 30].groupby('gun').size().median()), i_nh=int(G.nh.median()),
             a_gun=len(A), kon=KON,
             a_gunluk=' · '.join(f"{r.gun[5:]} {fm(r.fwd * 1e4, 0)} ({'+' if r.m > 0 else '−'})" for r in A.itertuples()))
    yaz(md(G1, kova, RJ, T2, ES2, T3, M))
    ozet(G1, kova, RJ, T2, ES2, T3, M)


if __name__ == '__main__':
    main()
