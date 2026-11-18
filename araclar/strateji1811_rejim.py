"""strateji1811_rejim: BofA/IYM günlük sinyalleri × piyasa rejimi (ön kayıt: _notlar/akd30/strateji_1811/D_REJIM_KAYIT.md).

bt1511_gunluk.py değiştirilmez; yukle/panel/nw_t import edilir. Çıktı: veri/strateji1811_rejim.json + D_REJIM.md (tablolar).
"""
import json, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bt1511_gunluk import yukle, panel, nw_t, p2  # noqa: E402

XU = 'C:/dev/robot/data/kurum/fiyat/XU030.json'
USD = 'C:/dev/robot/data/kurum/fiyat/USDTRY.json'
OUT_JSON = 'C:/dev/akd30/veri/strateji1811_rejim.json'
OUT_MD = 'C:/dev/_notlar/akd30/strateji_1811/D_REJIM.md'
SECIM = ('2024-10-28', '2025-10-31')
SINAV = ('2025-11-01', '2026-11-13')
AY19 = ('2025-05-01', '2026-11-13')
NW_LAG = 3
MIN_GUN = 40

SINYAL = {  # ad: (kurum, eşik, yön_karşılaştırma, işlem yönü)
    'S1_MLB>=2%': ('MLB', 0.02, 'ge', +1),
    'S2_MLB>=5%': ('MLB', 0.05, 'ge', +1),
    'S3_IYM>=2%_ters': ('IYM', 0.02, 'ge', -1),
    'S4_MLB<=-2%_kisa': ('MLB', -0.02, 'le', -1),
}
REJIM_AD = {'R1': ('XU030 dün yukarı', 'XU030 dün aşağı'), 'R2': ('SMA20 üstü', 'SMA20 altı'),
            'R3': ('oynaklık yüksek', 'oynaklık düşük'), 'R4': ('USDTRY 5g yüksek', 'USDTRY 5g düşük')}


def _seri(path):
    d = pd.DataFrame(json.load(open(path, encoding='utf-8')))
    d['t'] = pd.to_datetime(d['t'])
    return d.set_index('t').sort_index()


def rejimler(cal):
    x = _seri(XU); c = x['c']
    r1 = (c / c.shift(1) - 1) > 0
    r2 = c > c.rolling(20).mean()
    vol = np.log(c).diff().rolling(20).std()
    r3 = vol > vol.expanding(min_periods=120).median()
    ok = c.shift(1).notna() & c.rolling(20).mean().notna() & vol.expanding(min_periods=120).median().notna()
    R = pd.DataFrame({'R1': r1, 'R2': r2, 'R3': r3}).where(ok)
    R = R.reindex(cal)
    u = _seri(USD)['c']
    ch = u / u.shift(5) - 1
    med = ch.expanding(min_periods=120).median()
    r4 = (ch > med).where(med.notna() & ch.notna())
    # katı: t günü kararında USDTRY'nin t'den ÖNCEKİ son kapanışı (t-1) kullanılır
    pos = np.searchsorted(r4.index.values, cal.values, side='left') - 1
    R['R4'] = [r4.iloc[p] if p >= 0 else np.nan for p in pos]
    # XU030 t+1 açılış→kapanış (kontrol sütunu)
    xo = (x['c'] / x['o'] - 1).reindex(cal).shift(-1)
    return R, xo.values, x


def istat(x, idx, cal, cnt):
    v = x[idx]; ok = np.isfinite(v); v = v[ok]; ii = idx[ok]
    if len(v) < 5:
        return dict(gun=int(len(v)))
    t, n = nw_t(v, NW_LAG)
    ay = pd.Series(v).groupby(cal[ii].to_period('M')).mean()
    return dict(gun=int(n), olay=int(cnt[ii].sum()), ort_bp=float(v.mean() * 1e4), t=float(t), p=float(p2(t)),
                gun_isabet=float((v > 0).mean()), ay_n=int(len(ay)), ay_poz=int((ay > 0).sum()))


def main():
    akd, px = yukle()
    P = panel(akd, px, 0.095)
    cal = P['cal']; U = P['U'].values
    RAW = P['raw'][1].values; RX = P['ret'][1].values
    valid = U & ~np.isnan(RAW)
    um = np.where(valid, RAW, np.nan)
    with np.errstate(all='ignore'):
        umean = np.nanmean(um, 1)
    REJ, xu_next, _ = rejimler(cal)
    rej_ok = REJ.notna().all(axis=1).values
    gun_var = valid.any(1) & rej_ok
    D = {k: np.where(gun_var & (cal >= pd.Timestamp(a)) & (cal <= pd.Timestamp(b)))[0]
         for k, (a, b) in dict(SECIM=SECIM, SINAV=SINAV, TUM=(SECIM[0], SINAV[1]), AY19=AY19).items()}
    filtreler = [('yok', np.ones(len(cal), bool))]
    for r, (a1, a0) in REJIM_AD.items():
        s = REJ[r].values
        filtreler.append((f'{r}={a1}', s == 1))
        filtreler.append((f'{r}={a0}', s == 0))
    out = dict(kayit='D_REJIM_KAYIT.md', nw_lag=NW_LAG, donem=dict(SECIM=SECIM, SINAV=SINAV),
               gun=dict({k: int(len(v)) for k, v in D.items()}), rejim_pay={}, sinyal={})
    for r in REJIM_AD:
        out['rejim_pay'][r] = {k: float(np.nanmean(REJ[r].values[D[k]])) for k in ('SECIM', 'SINAV')}
    for ad, (kur, esik, cmp, yon) in SINYAL.items():
        k = P['kurumlar'].index(kur); S = P['S'][:, :, k]
        M = ((S >= esik) if cmp == 'ge' else (S <= esik)) & valid
        cnt = M.sum(1)
        with np.errstate(all='ignore'):
            sig = np.where(cnt > 0, np.where(M, RAW, 0).sum(1) / np.maximum(cnt, 1), np.nan)
            sigx = np.where(cnt > 0, np.where(M, RX, 0).sum(1) / np.maximum(cnt, 1), np.nan)
        x = yon * (sig - umean)          # birincil: sepet − evren ort.
        xxu = yon * (sig - xu_next)      # kontrol: sepet − XU030
        res = dict(yon=yon, kurum=kur, esik=esik, hucre={})
        for fad, fm in filtreler:
            h = {}
            for dk, idx in D.items():
                ii = idx[fm[idx] & (cnt[idx] > 0)]
                h[dk] = istat(x, ii, cal, cnt)
                if dk in ('SECIM', 'SINAV'):
                    q = istat(xxu, ii, cal, cnt); h[dk]['xu030_bp'] = q.get('ort_bp'); h[dk]['xu030_t'] = q.get('t')
                    q = istat(yon * sig, ii, cal, cnt); h[dk]['ham_bp'] = q.get('ort_bp'); h[dk]['ham_t'] = q.get('t')
                    ev = M[ii]; vv = RX[ii][ev]
                    h[dk]['bt1511_olay_bp'] = float(np.nanmean(yon * vv) * 1e4) if ev.any() else None
            res['hucre'][fad] = h
        # seçim (yalnız SECIM)
        aday = [(f, res['hucre'][f]['SECIM']) for f, _ in filtreler]
        aday = [(f, s) for f, s in aday if s.get('gun', 0) >= MIN_GUN and np.isfinite(s.get('t', np.nan))]
        best = max(aday, key=lambda z: z[1]['t'])[0]
        res['secilen'] = best
        f0 = res['hucre']['yok']['SINAV']; f1 = res['hucre'][best]['SINAV']
        c1 = f1.get('ort_bp', -1e9) > f0.get('ort_bp', 1e9) if best != 'yok' else False
        c2 = f1.get('t', 0) >= 2
        res['sinav'] = dict(filtresiz_bp=f0.get('ort_bp'), filtresiz_t=f0.get('t'), filtreli_bp=f1.get('ort_bp'),
                            filtreli_t=f1.get('t'), sart_gecer=bool(c1), sart_t2=bool(c2),
                            hukum='🟢' if (c1 and c2) else ('🟡' if (c1 or c2) else '🔴'))
        if best != 'yok':
            r, durum = best.split('=')
            ters = [f for f, _ in filtreler if f.startswith(r + '=') and f != best][0]
            res['sinav']['atlanan'] = ters
            res['sinav']['atlanan_bp'] = res['hucre'][ters]['SINAV'].get('ort_bp')
            res['sinav']['atlanan_t'] = res['hucre'][ters]['SINAV'].get('t')
            for dk in ('SECIM', 'SINAV'):  # durum farkı t (ayrık gün kümeleri, NW se'leri birleşik)
                a, b = res['hucre'][best][dk], res['hucre'][ters][dk]
                se = np.hypot(a['ort_bp'] / a['t'], b['ort_bp'] / b['t'])
                res['sinav'][f'fark_t_{dk}'] = float((a['ort_bp'] - b['ort_bp']) / se)
        # son 25 gün izi (S1 için anlatı)
        res['son_gunler'] = [dict(tarih=str(cal[i].date()), olay=int(cnt[i]), x_bp=(float(x[i] * 1e4) if np.isfinite(x[i]) else None),
                                  **{r: (None if pd.isna(REJ[r].iloc[i]) else int(REJ[r].iloc[i])) for r in REJIM_AD})
                             for i in np.where(gun_var)[0][-25:]]
        out['sinyal'][ad] = res
        print(ad, 'secilen', best, res['sinav'], flush=True)
    json.dump(out, open(OUT_JSON, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=float)
    yaz_md(out)


def _f(v, d=1):
    return '-' if v is None or (isinstance(v, float) and not np.isfinite(v)) else f'{v:.{d}f}'.replace('.', ',')


def yaz_md(o):
    L = ['## Tablolar (betik çıktısı: araclar/strateji1811_rejim.py → veri/strateji1811_rejim.json)\n',
         f"Gün sayısı (rejimi bilinen, AKD'li): SEÇİM {o['gun']['SECIM']}, SINAV {o['gun']['SINAV']}. "
         'Rejim payı (1. durumun oranı) SEÇİM/SINAV: ' +
         '; '.join(f"{r} {_f(v['SECIM']*100,0)}%/{_f(v['SINAV']*100,0)}%" for r, v in o['rejim_pay'].items()) + '.\n',
         'Ölçü: gün başı (sinyal sepeti − evren ortalaması) t+1 açılış→kapanış, yön düzeltilmiş (kısa sinyalde + = hisse geride kaldı); t = Newey-West(3).\n']
    for ad, r in o['sinyal'].items():
        L.append(f"\n### {ad} (yön {'+' if r['yon'] > 0 else '−'})\n")
        L.append('| filtre | SEÇİM gün | bp | t | ay + | SINAV gün | bp | t | ay + | SINAV XU030\'a göre bp | 19 ay + |')
        L.append('|---|---|---|---|---|---|---|---|---|---|---|')
        for f, h in r['hucre'].items():
            a, b, c = h['SECIM'], h['SINAV'], h['AY19']
            isr = ' **←seçilen**' if f == r['secilen'] else ''
            L.append(f"| {f}{isr} | {a.get('gun', 0)} | {_f(a.get('ort_bp'))} | {_f(a.get('t'), 2)} | {a.get('ay_poz', '-')}/{a.get('ay_n', '-')} | "
                     f"{b.get('gun', 0)} | {_f(b.get('ort_bp'))} | {_f(b.get('t'), 2)} | {b.get('ay_poz', '-')}/{b.get('ay_n', '-')} | "
                     f"{c.get('ay_poz', '-')}/{c.get('ay_n', '-')} | {_f(a.get('xu030_bp'))} ({_f(a.get('xu030_t'), 2)}) / {_f(b.get('xu030_bp'))} ({_f(b.get('xu030_t'), 2)}) | "
                     f"{_f(a.get('ham_bp'))} / {_f(b.get('ham_bp'))} |")
        s = r['sinav']
        L.append(f"\nSeçilen: **{r['secilen']}** → SINAV filtreli {_f(s['filtreli_bp'])} bp (t {_f(s['filtreli_t'], 2)}) vs filtresiz "
                 f"{_f(s['filtresiz_bp'])} bp (t {_f(s['filtresiz_t'], 2)}); geçer={s['sart_gecer']}, t≥2={s['sart_t2']} → {s['hukum']}"
                 + (f"; atlanan durum ({s['atlanan']}) {_f(s['atlanan_bp'])} bp (t {_f(s['atlanan_t'], 2)}); durum farkı t SEÇİM {_f(s['fark_t_SECIM'], 2)} / SINAV {_f(s['fark_t_SINAV'], 2)}." if 'atlanan' in s else '.'))
    s1 = o['sinyal']['S1_MLB>=2%']['son_gunler']
    L.append('\n### S1 son 25 gün izi (x = sepet − evren, bp; R=1 ilk durum)\n')
    L.append('| sinyal günü | olay | x bp | R1 yukarı | R2 SMA üstü | R3 oyn. yüksek | R4 USD yüksek |\n|---|---|---|---|---|---|---|')
    for g in s1:
        L.append(f"| {g['tarih']} | {g['olay']} | {_f(g['x_bp'])} | {g['R1']} | {g['R2']} | {g['R3']} | {g['R4']} |")
    govde = '\n'.join(L) + '\n'
    bas = ''
    if os.path.exists(OUT_MD):
        t = open(OUT_MD, encoding='utf-8').read()
        if '## Tablolar' in t:
            bas = t.split('## Tablolar')[0]
    son = '\nEğitim amaçlıdır, yatırım tavsiyesi değildir.\n'
    open(OUT_MD, 'w', encoding='utf-8').write((bas or '# D: Rejim filtresi sonucu\n\n') + govde + son)


if __name__ == '__main__':
    main()
