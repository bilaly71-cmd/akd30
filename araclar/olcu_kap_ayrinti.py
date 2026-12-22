import numpy as np, sys, warnings; warnings.filterwarnings('ignore')
import olcu_dakika6 as O, olcu_d19_kap as K, panel_dakika as PD, datetime as dt
G,hs,P,kes=O.yukle(True);L=np.log(P);b30=PD.oku()['b30'];X=np.full(L.shape,np.nan)
for k in (b30,~b30):
    l=L[:,k]-L[:,k][:,:,5:6];X[:,k]=(l-np.nanmean(l,1,keepdims=True))*1e4
son={};ol=[]
for x in sorted(K.kap_yukle()[0],key=lambda x:x['t']):
    if not K.TANIM['icerik'](x) or x['kodlar'][0] not in hs or x['t'].date().isoformat() not in G: continue
    m=x['t'].hour*60+x['t'].minute;h=x['kodlar'][0]
    if not 605<=m<=1025 or (h in son and x['t']-son[h]<dt.timedelta(minutes=60)): continue
    son[h]=x['t'];ol.append((G.index(x['t'].date().isoformat()),hs.index(h),m-595,x['konu'],x['t'].second))
g,h,m=(np.array([o[k] for o in ol]) for k in range(3));sn=np.array([o[4] for o in ol])
print('saniye medyani',np.median(sn))
for a in range(0,12):
    v=np.abs(X[g,h,m+a+1]-X[g,h,m+a]);pl=np.array([np.nanmean(np.abs(X[:,hh,mm+a+1]-X[:,hh,mm+a])) for hh,mm in zip(h,m)])
    print(f'dakika {a}..{a+1}: ort {np.nanmean(v):.1f} medyan {np.nanmedian(v):.1f} plasebo {np.nanmean(pl):.1f} · ≥3 kat plasebo olan olay {int(np.nansum(v>=3*pl))}')
f5=X[g,h,m+5]-X[g,h,m];pl5=np.array([np.nanmean(np.abs(X[:,hh,mm+5]-X[:,hh,mm])) for hh,mm in zip(h,m)]);tep=np.abs(f5)>=3*pl5
print('5 dkda tepki veren (>=3 kat plasebo)',tep.sum(),'/',len(ol))
s=np.sign(f5)
for u in (1,2,3,5,10,15,30,60): print(f'tepkili olaylar, tepki yonunde yol 0..{u}: ort {np.nanmean((s*(X[g,h,m+u]-X[g,h,m]))[tep]):+.0f} medyan {np.nanmedian((s*(X[g,h,m+u]-X[g,h,m]))[tep]):+.0f}')
from collections import defaultdict
z=defaultdict(list)
for i,o in enumerate(ol): z[o[3]].append(i)
for k,ii in sorted(z.items(),key=lambda q:-len(q[1])):
    ii=np.array(ii);r=lambda a,b:X[g[ii],h[ii],np.minimum(m[ii]+b,485)]-X[g[ii],h[ii],m[ii]+a]
    print(f"{k[:45]:45s} n {len(ii)} tepkili {tep[ii].sum()} · 0..5 {np.nanmean(r(0,5)):+.0f} · giris 2.dk→15 {np.nanmean(r(2,17)):+.0f} (arti {int((r(2,17)>0).sum())}) · →60 {np.nanmean(r(2,62)):+.0f}")
for i in np.where(tep)[0]: print(G[g[i]],hs[h[i]],b30[h[i]],ol[i][3][:30],sn[i],[int(X[g[i],h[i],m[i]+u]-X[g[i],h[i],m[i]]) for u in (1,2,3,5,10,15,60)])
