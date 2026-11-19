# -*- coding: utf-8 -*-
"""tur7_a1_gunluk_etki: A1 (tur7, 19.11.2026) GÜNLÜK kurum × pay kovası × ufuk doz-yanıt + kalıcılık.

Ön kayıt : C:/dev/_notlar/akd30/tur7_1911/A1_KAYIT.md (tanımlar orada; sonuçtan sonra değişmez)
Koşu     : C:/dev/takas-analiz/.venv/Scripts/python.exe tur7_a1_gunluk_etki.py   (klasör: C:/dev/akd30/araclar)
Çıktı    : C:/dev/_notlar/akd30/tur7_1911/A1_etki_gunluk.json (≤15 KB; canlı sayfa notu)
           C:/dev/_notlar/akd30/tur7_1911/A1_GUNLUK_ETKI.md (yalnız OTOMATIK blok yeniden yazılır; dışı korunur)
Look-ahead: t günü AKD akşam yayımlanır → işlem edilebilir ilk ölçü f1 = t+1 açılış→kapanış. itme (t günü) öngörü değildir.
"""
import json, math, os, sys, warnings
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bt1511_gunluk as BG  # noqa: E402

warnings.filterwarnings('ignore')

XU = 'C:/dev/robot/data/kurum/fiyat/XU030.json'
NOT = 'C:/dev/_notlar/akd30/tur7_1911'
OUT_JSON = os.path.join(NOT, 'A1_etki_gunluk.json')
OUT_MD = os.path.join(NOT, 'A1_GUNLUK_ETKI.md')
THR = 0.095
GUN = 730
HARIC = ['2026-11-16', '2026-11-17']
ZORUNLU = ['MLB', 'IYM', 'GRM', 'AYX', 'MDS', 'YKR']
TERS3 = ['IYM', 'GRM', 'AYX']
KOVA = [('<=-10', -np.inf, -0.10), ('(-10,-5]', -0.10, -0.05), ('(-5,-2]', -0.05, -0.02), ('(-2,2)', -0.02, 0.02),
        ('[2,5)', 0.02, 0.05), ('[5,10)', 0.05, 0.10), ('>=10', 0.10, np.inf)]
ALIM = ['[2,5)', '[5,10)', '>=10']
SATIM = ['(-5,-2]', '(-10,-5]', '<=-10']
OLC = ['itme', 'f1', 'f1cc', 'f5']
LAG = {'itme': 1, 'f1': 1, 'f1cc': 1, 'f5': 5}
JSON_HEDEF = 14700
BAS_M, SON_M = '<!-- A1 OTOMATIK BAS -->', '<!-- A1 OTOMATIK SON -->'
YESIL, SARI, KIRMIZI = '\U0001F7E2', '\U0001F7E1', '\U0001F534'
GUC = {YESIL: 2, SARI: 1, KIRMIZI: 0}


class Ctx:
    pass


def kova_maske(S, ad, lo, hi):
    if ad == '(-2,2)':
        return (S > lo) & (S < hi)
    if hi <= -0.02:                       # satış tarafı (lo, hi]
        return (S > lo) & (S <= hi)
    return (S >= lo) & (S < hi)           # alım tarafı [lo, hi)


def xu_seri(cal):
    d = pd.DataFrame(json.load(open(XU, encoding='utf-8')))
    t = pd.to_datetime(d['t'])
    if t.dt.tz is not None:
        t = t.dt.tz_convert('Europe/Istanbul').dt.tz_localize(None)
    d['t'] = t.dt.normalize()
    d = d.drop_duplicates('t', keep='last').set_index('t').sort_index()
    return d['o'].astype(float).reindex(cal), d['c'].astype(float).reindex(cal)


def stat(M, V, lag, cx):
    """Gün kümeli özet: her olay gününün ortalaması tek gözlem."""
    ok = M & ~np.isnan(V)
    cnt = ok.sum(1)
    g = np.flatnonzero(cnt > 0)
    n = int(cnt.sum())
    r = dict(n=n, gun=int(len(g)), bp=np.nan, t=np.nan, p=np.nan, se=np.nan, ay='0/0', ay_oran=np.nan, y1=np.nan, y2=np.nan)
    if len(g) < 5:
        return r
    dm = np.where(ok, V, 0.0).sum(1)[g] / cnt[g]
    t, _ = BG.nw_t(dm, lag)
    t = float(t) if t is not None and np.isfinite(t) else np.nan
    m = float(dm.mean())
    ms = pd.Series(dm, index=cx.ay[g]).groupby(level=0).mean()
    ms = ms[ms.index.isin(cx.ay24)]
    ayni = int((np.sign(ms.values) == np.sign(m)).sum())
    dt = cx.cal[g]
    y1, y2 = dm[dt <= cx.yarim], dm[dt > cx.yarim]
    r.update(bp=m * 1e4, t=t, p=BG.p2(t), se=abs(m * 1e4 / t) if np.isfinite(t) and t != 0 else np.nan,
             ay=f'{ayni}/{len(ms)}', ay_oran=ayni / len(ms) if len(ms) else np.nan,
             y1=float(y1.mean() * 1e4) if len(y1) else np.nan, y2=float(y2.mean() * 1e4) if len(y2) else np.nan)
    return r


def etiket(st, bh_ok):
    t = st.get('t', np.nan)
    if not np.isfinite(t):
        return KIRMIZI
    s = np.sign(st['bp'])
    yar = bool(np.sign(st['y1']) == s and np.sign(st['y2']) == s)
    ay_ok = bool(np.isfinite(st['ay_oran']) and st['ay_oran'] >= 0.70)
    if abs(t) >= 2.5 and bh_ok and ay_ok and yar and st['gun'] >= 30:
        return YESIL
    return SARI if abs(t) >= 2.0 else KIRMIZI


def esik_bul(kv, sira):
    d = {c['k']: c for c in kv}
    for ad in sira:
        c = d[ad]
        if c['e1'] != KIRMIZI and c['e5'] != KIRMIZI and np.sign(c['f1']['bp']) == np.sign(c['f5']['bp']):
            return ad
    return None


def kalicilik(it, f5):
    ti, t5 = it.get('t', np.nan), f5.get('t', np.nan)
    oran = f5['bp'] / it['bp'] if np.isfinite(it['bp']) and it['bp'] != 0 and np.isfinite(f5['bp']) else np.nan
    if not np.isfinite(ti) or abs(ti) < 2 or not np.isfinite(oran):
        return 'notr', oran
    s = np.sign(it['bp'])
    if oran > 0.3 and np.isfinite(t5) and s * t5 >= 2:
        return 'kalici', oran
    if oran < 0 and np.isfinite(t5) and s * t5 <= -2:
        return 'geri', oran
    return 'notr', oran


def fm(x, d=0):
    try:
        if x is None or not np.isfinite(x):
            return '–'
    except TypeError:
        return '–'
    return f'{x:+.{d}f}'


def rj(x, d=0):
    if x is None or not np.isfinite(x):
        return None
    return int(round(x)) if d == 0 else round(float(x), d)


def _flip(a, b):
    return bool(np.isfinite(a) and np.isfinite(b) and np.sign(a) != np.sign(b))


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    akd, px = BG.yukle()
    P = BG.panel(akd, px, THR)
    cal, hisseler, kurumlar = P['cal'], P['hisseler'], P['kurumlar']
    S, A = P['S'], P['A']
    U = P['U'].values
    T, N = U.shape
    hx = np.asarray(cal.isin(pd.to_datetime(HARIC)))
    D = P['D'].values.astype(bool) | hx[:, None]
    Dd = pd.DataFrame(D.astype(float), index=cal, columns=hisseler)
    O = px.pivot_table(index='tarih', columns='hisse', values='acilis').reindex(index=cal, columns=hisseler)
    C = px.pivot_table(index='tarih', columns='hisse', values='kapanis').reindex(index=cal, columns=hisseler)
    R = {'itme': (C / C.shift(1) - 1).where(Dd == 0),
         'f1': (C.shift(-1) / O.shift(-1) - 1).where(Dd.shift(-1) == 0),
         'f1cc': (C.shift(-1) / C - 1).where(Dd.shift(-1) == 0),
         'f5': (C.shift(-5) / C - 1).where(Dd.rolling(5).max().shift(-5) == 0)}
    xo, xc = xu_seri(cal)
    XR = {'itme': xc / xc.shift(1) - 1, 'f1': (xc / xo - 1).shift(-1), 'f1cc': xc.shift(-1) / xc - 1, 'f5': xc.shift(-5) / xc - 1}

    son = cal[U.any(1)].max()
    bas = son - pd.Timedelta(days=GUN)
    tsel = np.asarray((cal >= bas) & (cal <= son)) & U.any(1) & ~hx
    cx = Ctx()
    cx.cal, cx.ay, cx.yarim = cal, cal.to_period('M'), son - pd.Timedelta(days=365)
    cx.ay24 = pd.period_range(son.to_period('M') - 23, son.to_period('M'), freq='M')
    d1, d2 = cal[tsel].min().date().isoformat(), cal[tsel].max().date().isoformat()

    E, X, EVX = {}, {}, {}
    for o in OLC:
        v = R[o].values
        mu = np.nanmean(np.where(U, v, np.nan), axis=1)
        E[o] = v - mu[:, None]
        xr = XR[o].values
        X[o] = v - xr[:, None]
        EVX[o] = float(np.nanmean((mu - xr)[tsel]) * 1e4)
    xu_kap = float(np.mean(np.isfinite(XR['f1'].values[tsel])))

    # ---- kurum seçimi ----
    ki = {k: i for i, k in enumerate(kurumlar)}
    ak = P['akd']
    ak = ak[ak.tarih.isin(cal[tsel])]
    toplam = ak.assign(a=ak.net_tl.abs()).groupby('kurum')['a'].sum().sort_values(ascending=False)
    sec = [k for k in toplam.index[:20]]
    eksik = [z for z in ZORUNLU if z not in ki]
    sec += [z for z in ZORUNLU if z in ki and z not in sec]

    # ---- kurum × kova × ölçü ----
    sonuc, pv, pref = {}, [], []
    for k in sec:
        j = ki[k]
        Sk = S[:, :, j]
        base = A[:, :, j] & U & tsel[:, None]
        kv = []
        for ad, lo, hi in KOVA:
            M = base & kova_maske(Sk, ad, lo, hi)
            hs = M.sum(0)
            c = dict(k=ad, n_olay=int(M.sum()), hs_n=int((hs > 0).sum()), hs_max=float(hs.max() / max(hs.sum(), 1)))
            for o in OLC:
                c[o] = stat(M, E[o], LAG[o], cx)
                c[o + 'x'] = stat(M, X[o], LAG[o], cx)
            kv.append(c)
            pv += [c['f1']['p'], c['f5']['p']]
            pref += [(k, ad, 'f1'), (k, ad, 'f5')]
        Sz = np.nan_to_num(Sk)
        Mb = base & (np.abs(Sz) >= 0.02)
        sg = np.sign(Sz)
        it = stat(Mb, sg * E['itme'], LAG['itme'], cx)
        f5 = stat(Mb, sg * E['f5'], LAG['f5'], cx)
        sonuc[k] = dict(kv=kv, it=it, f5=f5, toplam=float(toplam.get(k, np.nan)))

    gec = BG.bh(pv, 0.10)
    bhd = dict(zip(pref, [bool(x) for x in gec]))
    for k in sec:
        s = sonuc[k]
        for c in s['kv']:
            c['e1'] = etiket(c['f1'], bhd[(k, c['k'], 'f1')])
            c['e5'] = etiket(c['f5'], bhd[(k, c['k'], 'f5')])
            c['et'] = max([c['e1'], c['e5']], key=GUC.get)
            ib = c['itme']['bp']
            c['oran'] = (c['f5']['bp'] / ib) if (c['k'] != '(-2,2)' and np.isfinite(ib) and ib != 0) else np.nan
            c['flip'] = (c['e1'] != KIRMIZI and _flip(c['f1']['bp'], c['f1x']['bp'])) or \
                        (c['e5'] != KIRMIZI and _flip(c['f5']['bp'], c['f5x']['bp']))
        s['esik'] = esik_bul(s['kv'], ALIM)
        s['esik_sat'] = esik_bul(s['kv'], SATIM)
        s['kal'], s['oran'] = kalicilik(s['it'], s['f5'])

    # ---- kombinasyon (H6) ----
    km = ki['MLB']
    St = np.zeros((T, N))
    for z in TERS3:
        if z in ki:
            St = St + np.nan_to_num(S[:, :, ki[z]])
    Mm = U & tsel[:, None] & (np.nan_to_num(S[:, :, km]) >= 0.02)
    gr = {'catisma': Mm & (St >= 0.05), 'orta': Mm & (St > -0.02) & (St < 0.05), 'temiz': Mm & (St <= -0.02)}
    kom = {}
    for g, M in gr.items():
        kom[g] = {o: stat(M, E[o], LAG[o], cx) for o in ('itme', 'f1', 'f5')}
        kom[g].update({o + 'x': stat(M, X[o], LAG[o], cx) for o in ('f1', 'f5')})
    fark = {}
    for o in ('f1', 'f5', 'f1x', 'f5x'):
        a, b = kom['temiz'][o], kom['catisma'][o]
        dd = a['bp'] - b['bp']
        se = math.sqrt(a['se'] ** 2 + b['se'] ** 2) if np.isfinite(a['se']) and np.isfinite(b['se']) else np.nan
        tt = dd / se if np.isfinite(se) and se > 0 else np.nan
        y1, y2 = a['y1'] - b['y1'], a['y2'] - b['y2']
        if np.isfinite(tt) and tt >= 2.5 and y1 > 0 and y2 > 0:
            et = YESIL
        elif np.isfinite(tt) and dd > 0 and tt >= 2:
            et = SARI
        else:
            et = KIRMIZI
        fark[o] = dict(bp=dd, t=tt, y1=y1, y2=y2, et=et)

    # ---- hizalama sınaması (KITABI §1: MLB>=2% -> +14 bp, t 2,9) ----
    r1 = P['ret'][1].values
    ev = np.argwhere((np.nan_to_num(S[:, :, km]) >= 0.02) & U)
    v = r1[ev[:, 0], ev[:, 1]]
    okk = ~np.isnan(v)
    ev, v = ev[okk], v[okk]
    trep, _ = BG.nw_t(pd.Series(v).groupby(ev[:, 0]).mean().values, 0)
    rep = dict(n=int(len(v)), olay_bp=float(v.mean() * 1e4), t=float(trep))
    # ---- hizalama ayrıştırması: ölçü farkı (yeni hipotez değil) ----
    Mp = (np.nan_to_num(S[:, :, km]) >= 0.02) & U & tsel[:, None]
    ayr = {}
    for ad, V in (('med', r1), ('ort', E['f1']), ('xu', X['f1'])):
        okp = Mp & ~np.isnan(V)
        ayr[ad + '_olay'] = float(np.where(okp, V, 0.0).sum() / max(int(okp.sum()), 1) * 1e4)
        ayr[ad + '_gun'] = stat(Mp, V, LAG['f1'], cx)
    EVXmed = {}
    for o in ('f1', 'f1cc'):
        vv = R[o].values
        mdn = np.nanmedian(np.where(U, vv, np.nan), axis=1)
        EVXmed[o] = float(np.nanmean((mdn - XR[o].values)[tsel]) * 1e4)

    # ---- kayıp payı (kirli/eksik nedeniyle f1'i olmayan olay) ----
    kayip = {}
    for ad, _, _ in KOVA:
        no = sum(c['n_olay'] for k in sec for c in sonuc[k]['kv'] if c['k'] == ad)
        nf = sum(c['f1']['n'] for k in sec for c in sonuc[k]['kv'] if c['k'] == ad)
        kayip[ad] = (1 - nf / no) if no else np.nan

    # ---- JSON ----
    kur_json = {}
    for k in sec:
        s = sonuc[k]
        lst = [dict(k=c['k'], n=c['f1']['n'], itme_bp=rj(c['itme']['bp']), f1_bp=rj(c['f1']['bp']), f1x_bp=rj(c['f1x']['bp']),
                    f5_bp=rj(c['f5']['bp']), t1=rj(c['f1']['t'], 1), t5=rj(c['f5']['t'], 1), ay_ayni=c['f1']['ay'], etiket=c['et'])
               for c in s['kv']]
        kur_json[k] = dict(kovalar=lst, esik=s['esik'], esik_sat=s['esik_sat'], kalicilik=s['kal'])

    def kj(s):
        return dict(n=s['f1']['n'], gun=s['f1']['gun'], itme_bp=rj(s['itme']['bp']), f1_bp=rj(s['f1']['bp']), t1=rj(s['f1']['t'], 1),
                    f1x_bp=rj(s['f1x']['bp']), f5_bp=rj(s['f5']['bp']), t5=rj(s['f5']['t'], 1), f5x_bp=rj(s['f5x']['bp']))
    out = dict(surum=1, olcu='gunluk', tarih_araligi=[d1, d2],
               tanim=dict(pay='kurum net TL / hisse gunluk islem TL', itme='t gunu C/C(t-1), evrene gore; ongoru degil',
                          f1='t+1 acilis->kapanis, evrene gore (esit agirlik)', f1x='f1, XU030a gore',
                          f5='C(t)->C(t+5), evrene gore', etiket='e1/e5 gucluusu; gun kumeli NW t, BH, 24 ay, ilk/son 12 ay',
                          ay_ayni='f1 son 24 ay ayni isaret'),
               evren_eksi_xu030_bp={o: rj(EVX[o], 1) for o in OLC},
               kurumlar=kur_json,
               kombinasyon=dict(tanim='MLB pay>=%2; ters=IYM+GRM+AYX pay toplami; catisma ters>=+%5, temiz ters<=-%2',
                                catisma=kj(kom['catisma']), orta=kj(kom['orta']), temiz=kj(kom['temiz']),
                                fark_temiz_eksi_catisma={o: dict(bp=rj(fark[o]['bp']), t=rj(fark[o]['t'], 1), etiket=fark[o]['et'])
                                                         for o in ('f1', 'f5', 'f1x', 'f5x')}))

    def boyut(o):
        return len(json.dumps(o, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))
    adim = ['kisa ayrac, bp tamsayi, t 1 ondalik']
    if boyut(out) > JSON_HEDEF:
        for k in out['kurumlar']:
            out['kurumlar'][k]['kovalar'] = [c for c in out['kurumlar'][k]['kovalar'] if c['k'] != '(-2,2)']
        adim.append('(-2,2) kovasi cikti (md de var)')
    if boyut(out) > JSON_HEDEF:
        for k in out['kurumlar']:
            out['kurumlar'][k]['kovalar'] = [c for c in out['kurumlar'][k]['kovalar'] if (c['n'] or 0) >= 30]
        adim.append('n<30 kova girdileri cikti')
    # sunum tutarlılığı (sonradan eklendi; test sonucunu değiştirmez): JSON'da olmayan kovaya işaret eden eşik null
    nul = []
    for k, vk in out['kurumlar'].items():
        var = {c['k'] for c in vk['kovalar']}
        for e in ('esik', 'esik_sat'):
            if vk[e] is not None and vk[e] not in var:
                nul.append(f'{k}.{e}={vk[e]}')
                vk[e] = None
    if nul:
        adim.append('n<30 kovaya isaret eden esik null (md de kural sonucu durur): ' + ','.join(nul))
    if boyut(out) > JSON_HEDEF:
        cik = []
        for k in reversed(sec):
            if boyut(out) <= JSON_HEDEF:
                break
            if k in ZORUNLU:
                continue
            out['kurumlar'].pop(k)
            cik.append(k)
        adim.append('cikan kurum: ' + ','.join(cik))
    out['kucultme'] = adim
    js = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
    with open(OUT_JSON, 'w', encoding='utf-8') as fh:
        fh.write(js)
    jb = len(js.encode('utf-8'))

    # ---- md (otomatik blok) ----
    L = []
    L.append(f"Kapsam: {d1} → {d2} ({int(tsel.sum())} işlem günü; {N} hisse; {len(sec)} kurum). 16-17.11.2026 dışarıda (ORTAK). "
             f"Kirli hisse-gün eşiği %9,5 (panel). Ön kayıt: A1_KAYIT.md.")
    L.append(f"Evren − XU030 (pencere ort., bp): itme {fm(EVX['itme'], 1)} · f1 {fm(EVX['f1'], 1)} · f1cc {fm(EVX['f1cc'], 1)} · "
             f"f5 {fm(EVX['f5'], 1)} (5 günlük). XU030 f1 kapsama %{xu_kap * 100:.0f}.")
    L.append(f"Hizalama (KİTAP §1): MLB ≥%2 → t+1 açılış→kapanış, medyan fazla, olay ort., tüm örnek: {fm(rep['olay_bp'], 1)} bp, "
             f"t {fm(rep['t'], 2)}, n {rep['n']} (bilinen +14, t 2,9).")
    L.append(f"Hizalama ayrıştırması (MLB ≥%2 havuz, f1, 730 gün; ölçü farkı, yeni test değil): medyan-evren olay ort. {fm(ayr['med_olay'], 1)} · "
             f"gün kümeli {fm(ayr['med_gun']['bp'], 1)} (t {fm(ayr['med_gun']['t'], 2)}) → ortalama-evren olay ort. {fm(ayr['ort_olay'], 1)} · "
             f"gün kümeli {fm(ayr['ort_gun']['bp'], 1)} (t {fm(ayr['ort_gun']['t'], 2)}) → XU030'a göre gün kümeli {fm(ayr['xu_gun']['bp'], 1)} "
             f"(t {fm(ayr['xu_gun']['t'], 2)}). Medyan evren − XU030: f1 {fm(EVXmed['f1'], 1)}, f1cc {fm(EVXmed['f1cc'], 1)} bp.")
    L.append(f"BH q=0,10 (aile {len(pv)} hücre: kurum×kova×f1/f5): {int(np.sum(gec))} geçti. Eksik zorunlu kurum: {', '.join(eksik) or 'yok'}. "
             f"JSON {jb} bayt; küçültme: {'; '.join(adim)}.")
    L.append("f1'i olmayan (kirli/eksik) olay payı: " + ' · '.join(f"{ad} %{kayip[ad] * 100:.0f}" for ad, _, _ in KOVA))
    L.append('')
    L.append("### Zorunlu kurumlar: kova × ufuk (bp, evrene göre; x = XU030'a göre; (t) = NW gün kümeli; oran = f5/itme; "
             "e1e5 = f1/f5 etiketi; × = XU030'a göre işaret döner)")
    L.append('| kurum | kova | n (gün) | hisse/maks | itme | f1 (t) | f1x (t) | f1cc | f5 (t) | f5x | oran | ay f1·f5 | ilk12/son12 f1 · f5 | e1e5 |')
    L.append('|' + '---|' * 14)
    for k in [z for z in ZORUNLU if z in sonuc]:
        for c in sonuc[k]['kv']:
            a1, a5 = c['f1'], c['f5']
            L.append('| ' + ' | '.join([k, c['k'], f"{a1['n']} ({a1['gun']})", f"{c['hs_n']}/{c['hs_max'] * 100:.0f}%", fm(c['itme']['bp']),
                                         f"{fm(a1['bp'])} ({fm(a1['t'], 1)})", f"{fm(c['f1x']['bp'])} ({fm(c['f1x']['t'], 1)})",
                                         fm(c['f1cc']['bp']), f"{fm(a5['bp'])} ({fm(a5['t'], 1)})", fm(c['f5x']['bp']),
                                         fm(c['oran'], 2), f"{a1['ay']}·{a5['ay']}", f"{fm(a1['y1'])}/{fm(a1['y2'])} · {fm(a5['y1'])}/{fm(a5['y2'])}",
                                         c['e1'] + c['e5'] + (' ×' if c['flip'] else '')]) + ' |')
    L.append('')
    L.append('### Tüm seçili kurumlar: eşik, kalıcılık, alım dozu (bp: [2,5) / [5,10) / ≥10)')
    L.append('| # | kurum | mutlak net (mlr TL) | eşik alım | eşik satış | kalıcılık (oran; itme t; f5 t) | f1 doz | f5 doz | 🟢 hücre |')
    L.append('|' + '---|' * 9)
    for i, k in enumerate(sec, 1):
        s = sonuc[k]
        d = {c['k']: c for c in s['kv']}
        doz1 = '/'.join(fm(d[a]['f1']['bp']) for a in ALIM)
        doz5 = '/'.join(fm(d[a]['f5']['bp']) for a in ALIM)
        ny = sum(int(c['e1'] == YESIL) + int(c['e5'] == YESIL) for c in s['kv'])
        L.append(f"| {i} | {k} | {s['toplam'] / 1e9:.1f} | {s['esik'] or '–'} | {s['esik_sat'] or '–'} | "
                 f"{s['kal']} ({fm(s['oran'], 2)}; {fm(s['it']['t'], 1)}; {fm(s['f5']['t'], 1)}) | {doz1} | {doz5} | {ny} |")
    L.append('')
    L.append('### 🟢 hücreler (zorunlu dışı kurumlar; t, ay tutarlılığı, ilk/son 12 ay, x = XU030\'a göre)')
    say = 0
    for k in sec:
        if k in ZORUNLU:
            continue
        parca = []
        for c in sonuc[k]['kv']:
            for o, e in (('f1', c['e1']), ('f5', c['e5'])):
                if e == YESIL:
                    a = c[o]
                    parca.append(f"{c['k']} {o} {fm(a['bp'])} (t {fm(a['t'], 1)}, ay {a['ay']}, {fm(a['y1'])}/{fm(a['y2'])}; x {fm(c[o + 'x']['bp'])}; {c['hs_n']} hisse)")
        if parca:
            L.append(f"- {k}: " + '; '.join(parca))
            say += 1
    if not say:
        L.append('- yok')
    L.append('')
    L.append('### Kombinasyon (ön kayıtlı H6): MLB ≥%2 alıcı × ters grup (IYM+GRM+AYX) payı')
    L.append('| grup | n (gün) | itme | f1 (t) | f1x (t) | f5 (t) | f5x (t) | ilk12/son12 f1 |')
    L.append('|' + '---|' * 8)
    for g, ad in (('catisma', 'çatışma (ters ≥ +%5)'), ('orta', 'orta'), ('temiz', 'temiz (ters ≤ −%2)')):
        s = kom[g]
        L.append(f"| {ad} | {s['f1']['n']} ({s['f1']['gun']}) | {fm(s['itme']['bp'])} | {fm(s['f1']['bp'])} ({fm(s['f1']['t'], 1)}) | "
                 f"{fm(s['f1x']['bp'])} ({fm(s['f1x']['t'], 1)}) | {fm(s['f5']['bp'])} ({fm(s['f5']['t'], 1)}) | "
                 f"{fm(s['f5x']['bp'])} ({fm(s['f5x']['t'], 1)}) | {fm(s['f1']['y1'])}/{fm(s['f1']['y2'])} |")
    L.append('Fark temiz − çatışma: ' + ' · '.join(
        f"{o} {fm(fark[o]['bp'])} bp (t {fm(fark[o]['t'], 2)}; ilk/son {fm(fark[o]['y1'])}/{fm(fark[o]['y2'])}) {fark[o]['et']}"
        for o in ('f1', 'f5', 'f1x', 'f5x')))
    blok = '\n'.join(L)
    govde = f'{BAS_M}\n{blok}\n{SON_M}'
    if os.path.exists(OUT_MD):
        s0 = open(OUT_MD, encoding='utf-8').read()
        if BAS_M in s0 and SON_M in s0:
            a = s0.index(BAS_M)
            b = s0.index(SON_M) + len(SON_M)
            s0 = s0[:a] + govde + s0[b:]
        else:
            s0 = govde + '\n\n' + s0
    else:
        s0 = ('# A1: Günlük kurum × pay kovası × ufuk etkisi (tur7, 19.11.2026; ara okuma)\n\n' + govde +
              '\n\n## Yorum (elle)\n- (koşudan sonra yazılır)\n\nEğitim amaçlıdır, yatırım tavsiyesi değildir.\n')
    with open(OUT_MD, 'w', encoding='utf-8') as fh:
        fh.write(s0)

    # ---- konsol özeti ----
    print(f'Kapsam {d1}->{d2} gun={int(tsel.sum())} hisse={N} kurum={len(sec)} eksik={eksik}')
    print(f"Evren-XU030 bp: " + ' '.join(f'{o}={EVX[o]:+.1f}' for o in OLC) + f' xu_kapsama={xu_kap:.2f}')
    print(f"Hizalama MLB>=2% medyan o->c: {rep['olay_bp']:+.1f} bp t={rep['t']:.2f} n={rep['n']}")
    print(f"BH gecen {int(np.sum(gec))}/{len(pv)}  JSON {jb} bayt  kucultme: {adim}")
    print('Ilk20: ' + ' '.join(f'{k}:{toplam[k] / 1e9:.0f}' for k in toplam.index[:20]))
    for k in sec:
        s = sonuc[k]
        d = {c['k']: c for c in s['kv']}
        print(f"{k:4s} esik={s['esik']} sat={s['esik_sat']} kal={s['kal']}({s['oran']:+.2f}) "
              + ' '.join(f"{a}:{d[a]['f1']['bp']:+.0f}/{d[a]['f5']['bp']:+.0f}({d[a]['e1']}{d[a]['e5']})" for a in ALIM + SATIM))
    print('Komb fark temiz-catisma: ' + ' '.join(f"{o}={fark[o]['bp']:+.1f}(t{fark[o]['t']:+.2f}){fark[o]['et']}" for o in fark))


if __name__ == '__main__':
    main()
