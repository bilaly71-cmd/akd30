# kıyas tabanı: kısa kuralların farkı XU030'a mı, aynı anda aynı pencerede işaretsiz hisselere mi karşı?
import sys,json,numpy as np
sys.path.insert(0,r'C:\dev\akd30\araclar'); import akd30_kitap as A
gl=A.islem_gunleri(); R={k:[] for k in('L1','L2','G1','G2')}
def t(v): v=np.array(v); return (round(v.mean(),1),round(v.mean()/(v.std(ddof=1)/len(v)**.5),2)) if len(v)>2 else None
for p in sorted(A.ARSIV.glob('*.json')):
    a=A._oku(p); D=a['gun']
    if D in A.HARIC_GUN: continue
    for k in('L1','L2'):
        x=[o for o in ((a.get('liste') or {}).get(k) or []) if o.get('fz_bp') is not None and not o.get('haric')]
        if not x: continue
        f=A.fiyat(x[0]['sonuc_gun']); al={o['hs'] for o in x}
        ev=[A._oc(f,h) for h in (a.get('mlb') or {}) if h!='XU030' and h not in al]; ev=[v for v in ev if v is not None]
        r=[A._oc(f,o['hs']) for o in x]; r=[v for v in r if v is not None]; xu=A._oc(f,'XU030')
        if ev and r: R[k].append((D,A.YON[k]*(np.mean(r)-xu)*1e4,A.YON[k]*(np.mean(r)-np.mean(ev))*1e4))
    f=A.fiyat(D); V=None
    for k in('G1','G2'):
        ol=[o for o in a.get('gunici') or [] if o['k']==k and o.get('fz_bp') is not None and not o.get('haric')]
        if not ol: continue
        if V is None: V={h:A._vek(d,1090) for h,d in f.items()}
        u=[]
        for o in ol:
            m=A._dk(o['an'])+1; j=min(m+A.UFUK[k],1090); g=lambda h: V[h][j]/V[h][m]-1
            uni=[h for h in (a.get('mlb') or V) if h in V and h not in('XU030',o['hs'])]
            e=[g(h) for h in uni]; e=[v for v in e if np.isfinite(v)]
            if o['hs'] in V and e and np.isfinite(g(o['hs'])): u.append((-(g(o['hs'])-g('XU030'))*1e4,-(g(o['hs'])-np.mean(e))*1e4))
        if u: R[k].append((D,*np.mean(u,0)))
for k,v in R.items():
    o=[x for x in v if x[0]>A.KESIF_BITIS[k]]
    print(k,'tüm gün',len(v),'XU',t([x[1] for x in v]),'evren',t([x[2] for x in v]),'| ileri',len(o),'XU',t([x[1] for x in o]),'evren',t([x[2] for x in o]))
