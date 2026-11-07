"""oyun3_sim.py: OYUN-SIM-0711 kör simülatör (07.11.2026, LLM'siz). Bilal: "veri yokmuş gibi yap; hangi dakikada hangi hisseyi alırdın?"

ÖN KAYIT (sonuçlara bakmadan yazıldı; değiştirilirse burada tarihli not düşülür)
Veri: TradingView 1m OHLC (splits düzeltmeli; 09:55 açılış seansı mumu, 10:00-17:59 sürekli), TV 5m (26.08'den, bölge geçmişi),
      AKD dakikalık NET lot (oyun2_ortak.kur(): 14 kurum; MLB=BofA, YKR=Yapı Kredi robot kabul edilir, FNY=QNB), 02-06.11, BIST30.
Kör kural: t dakikasının kapanışında karar; yalnız <=t fiyat, <=t-1 dakikasının AKD'si (AKD 1 dk gecikmeli kabul: kare t,
      t-1 mumunu kapsar), t'den önce kapanmış 5m mumlardan çizilmiş bölgeler. Giriş t+1 açılışı. Maliyet 0 (Bilal: komisyon yok).
Bölgeler (talep = long, arz = short; 5m'den, sırayla oluşur, 5m kapanışı uzak kenarın ötesinde → bölge ölür; yaş <= 10 işlem günü):
  Z1 dürtü tabanı (OB): gövde >= 1,2 ATR14 ve son 5 mumun tepesini aşan 5m dürtü; önceki 3 mumdaki son ters mum = bölge (tüm mum,
     yükseklik > %0,5 ise gövde; > %0,6 ise yok).
  Z2 FVG/imbalance: a.h < c.l (yukarı), orta mum gövdesi >= 1,0 ATR, boşluk >= %0,08 → [a.h, c.l].
  Z3 likidite süpürme (SFP): onaylı 5m fraktal dip (k=3, son 2 gün) ya da önceki gün dibi altına fitil + üstünde kapanış → [fitil, seviye]
     (en az %0,1 yükseklik); yaş <= 2 gün.
  Z4 seviye: önceki gün dibi/tepesi ve bugünün açılış (09:55) fiyatı, ±%0,15 bant.
  Z5 VWAP bandı: gün içi VWAP −2σ…−1σ (long), +1σ…+2σ (short); σ hacim ağırlıklı, <=t.
  Z6 Fib 0,559-0,702 (Bilal bandı): onaylı 5m fraktal tepe (k=3), son 60 mumun dibinden >= %1,2 bacak, tepe dipten önceki 24 mumun
     tepesini aşmış (yapı kırılımı); stop referansı 0,786.
Dokunuş: mum dibi bölge üstüne değer, önceki mum kapanışı bölgenin üstündeydi (yukarıdan gelir); aynı bölgeye en çok 3 dokunuş
      (5m geçmiş dokunuşları dahil). Silah süresi dokunuştan 10 dk; fiyat bölge altına kapanırsa ya da üst kenarın %0,3 üstüne kaçarsa düşer.
Tetikler (yön = bölge yönü; z = o hissenin <=t geçmişindeki tüm dakikalardan genişleyen std ile ölçeklenmiş akış, >=120 gözlem):
  a yok (dokunuş mumunun kapanışı bölge içinde/üstünde) · b BofA: z(son 3 dk net) >= 1 · c YKR dönüş: z(t-17..t-3 net) <= −0,5 ve
  z(son 3 dk) >= 1 · d QNB+YKR ön iz: z(son 5 dk FNY+YKR) >= 1 · e robot herhangi (b|c|d) · f birlikte: b ve (c|d).
Stop: bölgenin uzak kenarı (Z6: 0,786) − %0,1 tampon; en az %1; > %2 ise işlem yok (pas). Hedef (3 tür): "yapi" = giriş yönündeki en yakın
      likidite (önceki gün tepe/dip, gün içi tepe/dip, son 2 günün alınmamış 5m fraktalları, karşı Z1/Z2 bölgesi, VWAP) >= %0,6 uzakta,
      önüne %0,05; %4 içinde yoksa 1R · "s060" = %0,60 · "1R" = stop%.
Çıkış: aynı mumda stop ve hedef → stop; açılış boşluğu → açılış fiyatı; 17:59 kapanışında açık pozisyon kapanır. Yeni giriş en geç 17:30.
Konum kapısı (HTF): son 30 günün 1H fraktalları (k=2) + son 10 günün gün tepe/dipleri; long, girişin %0,6 üstüne kadar HTF direnç varsa yok;
      short ayna. (Kapı açık ana sonuç; kapısız sonuç ayrıca raporlanır.)
Hücre içinde hisse başına aynı anda tek pozisyon. Rastgele kontrol: aynı hisse-gün, aynı yön, aynı stop%/hedef%, 100 rastgele giriş dakikası
      (10:01-17:31) → ortalama R'nin z'si. Çoklu test: 6 bölge × 6 tetik × 3 hedef × 2 yön = 216 hücre; Bonferroni |z| >= 3,55.
Doğrulama: gün-dışı 5 kat (4 günde n>=15 hücreler içinde ortalama R'si en iyi hücre/ilk 5 hücre seçilir, 5. günde oynanır);
      hisse-dışı (alfabetik tek/çift A/B, iki yön).
Bilal politikası (perşembe anlatımı, ön kayıt): bölge Z1/Z2/Z3/Z6, tetik e (robot herhangi), hedef yapi, kapı açık, aynı anda en çok
      3 pozisyon, hisse başına günde en çok 2 işlem, aynı dakikada çok aday → bölge önceliği Z3 > Z1 > Z2 > Z6, sonra BofA z büyük olan.
"""
from __future__ import annotations
import pickle, sys, time, json, math
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oyun2_ortak as O

N = O.N
TV = Path("C:/dev/akd30/veri/oyun3_tv")
NOT = Path("C:/dev/_notlar/akd30/dakika/oyun_backtest")
ONB = TV / "oyun3_hazir.pkl"
TZ = 10800
B30 = sorted({p.name.split("_")[0] for p in TV.glob("*_1m.pkl")} - {"XU030"})
BOLGE = ["Z1", "Z2", "Z3", "Z4", "Z5", "Z6"]
BAD = {"Z1": "dürtü tabanı", "Z2": "FVG", "Z3": "süpürme", "Z4": "gün seviyesi", "Z5": "VWAP bandı", "Z6": "Fib 0,56-0,70"}
TETIK = ["a", "b", "c", "d", "e", "f"]
TAD = {"a": "robotsuz", "b": "BofA", "c": "YKR dönüş", "d": "QNB+YKR", "e": "robot herhangi", "f": "BofA+(YKR|QNB)"}
HEDEF = ["yapi", "s060", "1R"]
SON_GIRIS, SEANS_SON = 1050, 1079
NRND = 100


# ---------------- veri ----------------
def _gun(ts):
    return [time.strftime("%Y-%m-%d", time.gmtime(t + TZ)) for t in ts]


def hazirla():
    if ONB.exists(): return pickle.loads(ONB.read_bytes())
    out = {}
    for s in B30 + ["XU030"]:
        d1 = pickle.loads((TV / f"{s}_1m.pkl").read_bytes()); d5 = pickle.loads((TV / f"{s}_5m.pkl").read_bytes())
        m1 = {}
        lt = d1["t"] + TZ; g = _gun(d1["t"]); md = (lt % 86400) // 60
        for k in range(len(lt)):
            a = m1.setdefault(g[k], np.full((5, N), np.nan))
            if md[k] < N: a[:, md[k]] = [d1["o"][k], d1["h"][k], d1["l"][k], d1["c"][k], d1["v"][k]]
        em = (d5["t"] + TZ) // 60  # yerel epoch dakika (mum başı)
        out[s] = dict(m1=m1, t5=em, o5=d5["o"], h5=d5["h"], l5=d5["l"], c5=d5["c"], v5=d5["v"], g5=np.array(_gun(d5["t"])))
    ONB.write_bytes(pickle.dumps(out)); return out


def gun_epoch(g):
    import calendar
    y, m, d = map(int, g.split("-")); return calendar.timegm((y, m, d, 0, 0, 0)) // 60


# ---------------- bölge motoru (5m, sıralı, nedensel) ----------------
def bolgeler_5m(x):
    """x: hazirla()[sembol]. -> bölge listesi (Z1,Z2,Z3,Z6) + gün tepe/dip tablosu + HTF seviyeleri."""
    t, o, h, l, c = x["t5"], x["o5"], x["h5"], x["l5"], x["c5"]
    md = t % 1440
    sur = (md >= 600) & (md <= 1075)
    gunler = sorted(set(x["g5"]))
    gix = {g: i for i, g in enumerate(gunler)}
    gi = np.array([gix[g] for g in x["g5"]])
    # gün tepe/dip/kapanış (kapanış seansı dahil)
    GH, GL, GC = {}, {}, {}
    for g in gunler:
        m = x["g5"] == g; GH[g] = float(h[m].max()); GL[g] = float(l[m].min()); GC[g] = float(c[m][-1])
    n = len(t)
    tr = np.r_[h[0] - l[0], np.maximum(h[1:], c[:-1]) - np.minimum(l[1:], c[:-1])]
    atr = np.full(n, np.nan)
    cs = np.cumsum(tr); atr[15:] = (cs[14:-1] - cs[:-15]) / 14  # j için j-14..j-1
    Z = []
    def ekle(tur, yon, lo, hi, j, bilgi, sref=None, yas=10):
        Z.append(dict(tur=tur, yon=yon, lo=float(lo), hi=float(hi), olus=int(t[j] + 5), gi=int(gi[j]), bitis=10 ** 12, bilgi=bilgi,
                      sref=float(sref) if sref is not None else None, yas=yas, dokunus=0))
    ix = np.flatnonzero(sur)
    pos = {j: k for k, j in enumerate(ix)}  # sürekli seans mumları sırası
    hh, ll, cc, oo = h[ix], l[ix], c[ix], o[ix]
    K = 3
    fr_h, fr_l = [], []  # (onay_k, k, seviye, süpürüldü)
    for k in range(len(ix)):
        j = ix[k]; a = atr[j]
        if not np.isfinite(a) or a <= 0: continue
        zaman = time.strftime("%d.%m %H:%M", time.gmtime(t[j] * 60))
        # fraktal onayı (k-K merkez)
        cK = k - K
        if cK >= K:
            if hh[cK] > hh[cK - K:cK].max() and hh[cK] > hh[cK + 1:k + 1].max(): fr_h.append([k, cK, hh[cK], False])
            if ll[cK] < ll[cK - K:cK].min() and ll[cK] < ll[cK + 1:k + 1].min(): fr_l.append([k, cK, ll[cK], False])
            # Z6 fib: yeni onaylı tepe
            if fr_h and fr_h[-1][1] == cK and cK >= 60:
                w0 = cK - 60; iL = w0 + int(np.argmin(ll[w0:cK])); L = ll[iL]; H = hh[cK]
                if (H - L) / L >= 0.012 and iL >= 24 and H > hh[iL - 24:iL].max():
                    leg = H - L
                    ekle("Z6", 1, H - 0.702 * leg, H - 0.559 * leg, j, f"{zaman} bacağı {L:.2f}→{H:.2f}", sref=H - 0.786 * leg, yas=3)
            if fr_l and fr_l[-1][1] == cK and cK >= 60:
                w0 = cK - 60; iH = w0 + int(np.argmax(hh[w0:cK])); H = hh[iH]; L = ll[cK]
                if (H - L) / L >= 0.012 and iH >= 24 and L < ll[iH - 24:iH].min():
                    leg = H - L
                    ekle("Z6", -1, L + 0.559 * leg, L + 0.702 * leg, j, f"{zaman} bacağı {H:.2f}→{L:.2f}", sref=L + 0.786 * leg, yas=3)
        if k < 6: continue
        # Z1 dürtü tabanı
        for yon in (1, -1):
            gv = yon * (cc[k] - oo[k])
            kir = cc[k] > hh[k - 5:k].max() if yon == 1 else cc[k] < ll[k - 5:k].min()
            if gv >= 1.2 * a and kir:
                b = None
                for q in (k - 1, k - 2, k - 3):
                    if yon * (cc[q] - oo[q]) < 0: b = q; break
                if b is None: b = k - 1
                lo, hi = ll[b], hh[b]
                if (hi - lo) / lo > 0.005:
                    lo, hi = (ll[b], max(oo[b], cc[b])) if yon == 1 else (min(oo[b], cc[b]), hh[b])
                if (hi - lo) / lo <= 0.006 and hi > lo:
                    ekle("Z1", yon, lo, hi, j, f"{zaman} dürtüsünün tabanı")
        # Z2 FVG
        a_, b_ = k - 2, k - 1
        if x["g5"][ix[a_]] == x["g5"][j]:
            if ll[k] > hh[a_] and (cc[b_] - oo[b_]) >= 1.0 * a and (ll[k] - hh[a_]) / hh[a_] >= 0.0008:
                ekle("Z2", 1, hh[a_], ll[k], j, f"{zaman} FVG")
            if hh[k] < ll[a_] and (oo[b_] - cc[b_]) >= 1.0 * a and (ll[a_] - hh[k]) / hh[k] >= 0.0008:
                ekle("Z2", -1, hh[k], ll[a_], j, f"{zaman} FVG")
        # Z3 SFP: son 2 gün içindeki onaylı fraktallar + önceki gün dip/tepe
        g = gi[j]
        adaylar_l = [f for f in fr_l[-40:] if not f[3] and f[0] < k and gi[ix[f[1]]] >= g - 2]
        adaylar_h = [f for f in fr_h[-40:] if not f[3] and f[0] < k and gi[ix[f[1]]] >= g - 2]
        pg = gunler[g - 1] if g >= 1 else None
        for f in adaylar_l:
            if ll[k] < f[2] and cc[k] > f[2]:
                f[3] = True
                ekle("Z3", 1, min(ll[k], f[2] * 0.999), f[2], j, f"{zaman} {f[2]:.2f} dibi süpürüldü", yas=2)
        for f in adaylar_h:
            if hh[k] > f[2] and cc[k] < f[2]:
                f[3] = True
                ekle("Z3", -1, f[2], max(hh[k], f[2] * 1.001), j, f"{zaman} {f[2]:.2f} tepesi süpürüldü", yas=2)
        for f in adaylar_l:
            if not f[3] and ll[k] < f[2] and cc[k] <= f[2]: f[3] = True  # kapanışla kırıldı: süpürme değil
        for f in adaylar_h:
            if not f[3] and hh[k] > f[2] and cc[k] >= f[2]: f[3] = True
        if pg:
            if ll[k] < GL[pg] and cc[k] > GL[pg] and (k == 0 or ll[k - 1] >= GL[pg]):
                ekle("Z3", 1, min(ll[k], GL[pg] * 0.999), GL[pg], j, f"{zaman} önceki gün dibi süpürüldü", yas=1)
            if hh[k] > GH[pg] and cc[k] < GH[pg] and (k == 0 or hh[k - 1] <= GH[pg]):
                ekle("Z3", -1, GH[pg], max(hh[k], GH[pg] * 1.001), j, f"{zaman} önceki gün tepesi süpürüldü", yas=1)
    # ölüm (5m kapanış uzak kenar ötesi), yaş, geçmiş dokunuş
    for z in Z:
        s0 = np.searchsorted(t, z["olus"])  # oluştan sonraki ilk mum
        if s0 >= n: continue
        cc_ = c[s0:]; uzak = (z["sref"] if z["sref"] is not None else (z["lo"] if z["yon"] == 1 else z["hi"]))
        if z["tur"] == "Z6": uzak = z["sref"]
        bad = np.flatnonzero(cc_ < uzak) if z["yon"] == 1 else np.flatnonzero(cc_ > uzak)
        oldu = int(t[s0 + bad[0]] + 5) if len(bad) else 10 ** 12
        gson = z["gi"] + z["yas"]
        yasbit = gun_epoch(gunler[gson + 1]) if gson + 1 < len(gunler) else 10 ** 12
        z["bitis"] = min(oldu, yasbit)
        # 5m dokunuş zamanları (geçmiş dokunuş sayımı için)
        e = np.searchsorted(t, z["bitis"]) if z["bitis"] < 10 ** 12 else n
        hh_, ll_ = h[s0:e], l[s0:e]
        if z["yon"] == 1: dk = (ll_ <= z["hi"]) & np.r_[True, ll_[:-1] > z["hi"]]
        else: dk = (hh_ >= z["lo"]) & np.r_[True, hh_[:-1] < z["lo"]]
        z["dk5"] = (t[s0:e][dk] + 5).astype(np.int64)
    # HTF: 1H kovaları + günlük
    hk = t // 60
    HTF = {}
    for gidx, g in enumerate(gunler):
        m = (x["g5"] == g) & sur
        HTF[g] = []
    hb = {}
    for j in np.flatnonzero(sur):
        key = (x["g5"][j], int(md[j] // 60)); v = hb.setdefault(key, [h[j], l[j]]); v[0] = max(v[0], h[j]); v[1] = min(v[1], l[j])
    keys = sorted(hb, key=lambda kk: (gix[kk[0]], kk[1])); HH = np.array([hb[kk][0] for kk in keys]); LL = np.array([hb[kk][1] for kk in keys])
    kg = np.array([gix[kk[0]] for kk in keys])
    fh = [(kg[i], HH[i]) for i in range(2, len(keys) - 2) if HH[i] > HH[i - 2:i].max() and HH[i] > HH[i + 1:i + 3].max()]
    fl = [(kg[i], LL[i]) for i in range(2, len(keys) - 2) if LL[i] < LL[i - 2:i].min() and LL[i] < LL[i + 1:i + 3].min()]
    for gidx, g in enumerate(gunler):
        # g gününden önce bilinen: g-1 ve öncesi (fraktal onayı en geç önceki günün son 2 saatinde, güvenli taraf: kg <= gidx-1 ve son 2 kova hariç yok sayılmaz)
        lv_r = [v for (q, v) in fh if gidx - 30 <= q <= gidx - 1] + [GH[gunler[q]] for q in range(max(0, gidx - 10), gidx)]
        lv_s = [v for (q, v) in fl if gidx - 30 <= q <= gidx - 1] + [GL[gunler[q]] for q in range(max(0, gidx - 10), gidx)]
        HTF[g] = (np.array(lv_r), np.array(lv_s))
    # fraktal alınma zamanı (onaydan sonra ilk aşan 5m mumunun bitişi)
    for L_, isr in ((fr_h, 1), (fr_l, -1)):
        for f in L_:
            j0 = ix[f[0]] + 1
            seg = (h[j0:] > f[2]) if isr == 1 else (l[j0:] < f[2])
            w = np.flatnonzero(seg); f.append(int(t[j0 + w[0]] + 5) if len(w) else 10 ** 12)
    return dict(Z=Z, GH=GH, GL=GL, GC=GC, gunler=gunler, HTF=HTF, fr_h=fr_h, fr_l=fr_l, ix=ix, t=t)


# ---------------- akış z (nedensel, genişleyen) ----------------
def akis_z(D):
    """-> dict anahtar (hs,gun) -> {'b','c1','c2','d'} z dizileri (N), <=t-1 bilgisi (F index t = t-1 mumu)."""
    K = D["K14"]; F = np.nan_to_num(D["F"])  # nan → 0 (veri yok dakikası akışsız)
    var = ~np.isnan(D["F"][0])
    iM, iY, iQ = K.index("MLB"), K.index("YKR"), K.index("FNY")
    out = {}
    for h in sorted(set(D["hs"])):
        rows = sorted([i for i in range(len(D["hs"])) if D["hs"][i] == h], key=lambda i: D["gun"][i])
        seri = {}
        for ad, kur, w, gecik in [("b", [iM], 3, 0), ("c2", [iY], 3, 0), ("c1", [iY], 15, 3), ("d", [iY, iQ], 5, 0)]:
            vals = []
            for i in rows:
                f = F[kur].sum(0)[i]; f[~var[i]] = np.nan
                r = O.roll(f[None], w)[0]
                if gecik: r = O.geri(r[None], gecik)[0]
                vals.append(r)
            Vv = np.array(vals)  # (gün, N)
            flat = Vv.reshape(-1); ok = np.isfinite(flat)
            x = np.where(ok, flat, 0.0); c1 = np.cumsum(ok); s1 = np.cumsum(x); s2 = np.cumsum(x * x)
            with np.errstate(all="ignore"):
                mu = s1 / c1; sd = np.sqrt(np.maximum(s2 / c1 - mu * mu, 0))
                z = np.where((c1 >= 120) & (sd > 0) & ok, flat / sd, np.nan)  # merkezsiz ölçek (yön işareti korunur)
            seri[ad] = z.reshape(Vv.shape)
        for k, i in enumerate(rows):
            out[(h, D["gun"][i])] = {ad: seri[ad][k] for ad in seri}
    return out


# ---------------- çıkış ----------------
def cikis(o, hgh, low, cl, e, yon, giris, stop_p, hedef_p):
    """e: giriş mumu (açılışta giriş). stop_p/hedef_p yüzde. -> (sonuc, cikis_fiyat, cikis_dk, mfe, mae)."""
    hs_ = slice(e, SEANS_SON + 1)
    H = hgh[hs_]; L = low[hs_]; Op = o[hs_]
    ok = np.isfinite(H)
    H = np.where(ok, H, -np.inf if yon == 1 else np.inf); L = np.where(ok, L, np.inf if yon == 1 else -np.inf)
    if yon == 1:
        sp = giris * (1 - stop_p / 100); tp = giris * (1 + hedef_p / 100)
        ist = np.flatnonzero(L <= sp); ith = np.flatnonzero(H >= tp)
    else:
        sp = giris * (1 + stop_p / 100); tp = giris * (1 - hedef_p / 100)
        H2 = np.where(ok, hgh[hs_], -np.inf); L2 = np.where(ok, low[hs_], np.inf)
        ist = np.flatnonzero(H2 >= sp); ith = np.flatnonzero(L2 <= tp)
    a = ist[0] if len(ist) else 10 ** 6; b = ith[0] if len(ith) else 10 ** 6
    if a == 10 ** 6 and b == 10 ** 6:
        cc = cl[e:SEANS_SON + 1]; kk = np.flatnonzero(np.isfinite(cc)); son = kk[-1]
        sonuc, px, k = "seans", cc[son], son
    elif a <= b:
        k = a; px = sp
        if np.isfinite(Op[k]) and ((yon == 1 and Op[k] < sp) or (yon == -1 and Op[k] > sp)): px = Op[k]
        sonuc = "stop"
    else:
        k = b; px = tp
        if np.isfinite(Op[k]) and ((yon == 1 and Op[k] > tp) or (yon == -1 and Op[k] < tp)): px = Op[k]
        sonuc = "hedef"
    hh = np.nanmax(hgh[e:e + k + 1]); ll = np.nanmin(low[e:e + k + 1])
    if yon == 1: mfe, mae = (hh / giris - 1) * 100, (ll / giris - 1) * 100
    else: mfe, mae = (1 - ll / giris) * 100, (1 - hh / giris) * 100
    return sonuc, float(px), int(e + k), float(mfe), float(mae)


def rastgele_R(o, hgh, low, cl, yon, stop_p, hedef_p, eler):
    out = np.zeros(len(eler))
    for q, e in enumerate(eler):
        g = o[e]
        if not np.isfinite(g): out[q] = np.nan; continue
        s, px, _, _, _ = cikis(o, hgh, low, cl, e, yon, g, stop_p, hedef_p)
        out[q] = yon * (px / g - 1) * 100 / stop_p
    return out


# ---------------- simülasyon ----------------
def simule():
    X = hazirla(); D = O.kur(); Zs = akis_z(D)
    gunler_sim = D["gunler"]
    XU = X["XU030"]["m1"]
    rng = np.random.default_rng(711)
    kayit = []
    t0 = time.time()
    for h in B30:
        x = X[h]; BZ = bolgeler_5m(x)
        for g in gunler_sim:
            if g not in x["m1"] or (h, g) not in Zs: continue
            Mo, Mh, Ml, Mc, Mv = x["m1"][g]
            ep = gun_epoch(g)
            gi_ = BZ["gunler"].index(g); pg = BZ["gunler"][gi_ - 1]
            PDH, PDL = BZ["GH"][pg], BZ["GL"][pg]
            Rr, Ss = BZ["HTF"][g]
            z = Zs[(h, g)]
            # gün içi diziler (<=t)
            ok = np.isfinite(Mc)
            v = np.where(ok, Mv, 0.0); tp_ = np.where(ok, (Mh + Ml + Mc) / 3, 0.0)
            cv = np.cumsum(v); cpv = np.cumsum(v * tp_); cpv2 = np.cumsum(v * tp_ * tp_)
            with np.errstate(all="ignore"):
                vw = cpv / cv; vsd = np.sqrt(np.maximum(cpv2 / cv - vw * vw, 0))
            gh = np.fmax.accumulate(np.where(ok, Mh, -np.inf)); gl = np.fmin.accumulate(np.where(ok, Ml, np.inf))
            acilis = Mo[595] if np.isfinite(Mo[595]) else Mo[600]
            xo, xh, xl, xc, _ = XU.get(g, np.full((5, N), np.nan))
            xac = xo[595] if np.isfinite(xo[595]) else xo[600]
            # gün içi bölge listesi: aktif ve bugün kullanılabilir
            gunZ = []
            for zz in BZ["Z"]:
                if zz["olus"] >= ep + 1440 or zz["bitis"] <= ep + 595: continue
                gunZ.append(zz)
            # Z4 seviyeleri (statik) + açılış bandı
            for yon, lvl, ad in [(1, PDL, "önceki gün dibi"), (-1, PDH, "önceki gün tepesi"), (1, acilis, "açılış"), (-1, acilis, "açılış")]:
                gunZ.append(dict(tur="Z4", yon=yon, lo=lvl * 0.9985, hi=lvl * 1.0015, olus=ep + 595 + (5 if ad == "açılış" else 0), bitis=10 ** 12,
                                 bilgi=f"{ad} {lvl:.2f}", sref=None, dk5=np.array([], np.int64), dokunus=0))
            # aday hedef seviyeleri (yapı): fraktallar (son 2 gün, onaylı ve henüz alınmamış: oluşum anında hesaplanır)
            fr_h = [(BZ["t"][BZ["ix"][f[0]]] + 5, f[2], BZ["t"][BZ["ix"][f[1]]], f[4]) for f in BZ["fr_h"]]
            fr_l = [(BZ["t"][BZ["ix"][f[0]]] + 5, f[2], BZ["t"][BZ["ix"][f[1]]], f[4]) for f in BZ["fr_l"]]
            fr_h = [f for f in fr_h if ep - 3 * 1440 <= f[2] < ep + 1440]; fr_l = [f for f in fr_l if ep - 3 * 1440 <= f[2] < ep + 1440]
            # dokunuş epizotları
            epi = []
            for zz in gunZ:
                yon = zz["yon"]
                # vektörel: aktif dakikalar
                tt = np.arange(N); akt = (ep + tt >= zz["olus"]) & (ep + tt + 1 <= zz["bitis"]) & ok & (tt >= 595) & (tt <= SON_GIRIS)
                if zz["tur"] == "Z5": continue
                if yon == 1:
                    onc_ust = np.r_[False, Mc[:-1] > zz["hi"]]
                    dok = akt & (Ml <= zz["hi"]) & onc_ust
                else:
                    onc_alt = np.r_[False, Mc[:-1] < zz["lo"]]
                    dok = akt & (Mh >= zz["lo"]) & onc_alt
                gecmis = int(np.sum(zz["dk5"] < ep + 595)) if len(zz["dk5"]) else 0
                for k_, t in enumerate(np.flatnonzero(dok)):
                    no = gecmis + k_ + 1
                    if no > 3: break
                    epi.append((t, zz, no))
            # Z5 VWAP bandı (dinamik): <=t-1 bandına t mumu değer
            for yon in (1, -1):
                durum = True; no = 0
                for t in range(605, SON_GIRIS + 1):
                    if not ok[t] or not np.isfinite(vw[t - 1]): continue
                    lo, hi = (vw[t - 1] - 2 * vsd[t - 1], vw[t - 1] - vsd[t - 1]) if yon == 1 else (vw[t - 1] + vsd[t - 1], vw[t - 1] + 2 * vsd[t - 1])
                    if hi - lo < vw[t - 1] * 0.0005: continue
                    if (yon == 1 and Mc[t] >= vw[t]) or (yon == -1 and Mc[t] <= vw[t]): durum = True
                    if durum and ((yon == 1 and Ml[t] <= hi and Mc[t - 1] > hi) or (yon == -1 and Mh[t] >= lo and Mc[t - 1] < lo)):
                        no += 1; durum = False
                        epi.append((t, dict(tur="Z5", yon=yon, lo=lo, hi=hi, sref=None, bilgi=f"VWAP {vw[t-1]:.2f} ±σ {vsd[t-1]:.2f}", olus=ep + t), min(no, 3)))
            # tetik değerlendirme
            for (t0_, zz, no) in epi:
                yon = zz["yon"]; lo, hi = zz["lo"], zz["hi"]
                for tk in TETIK:
                    tsec = None
                    for t in range(t0_, min(t0_ + 10, SON_GIRIS) + 1):
                        if not ok[t]: continue
                        if yon == 1 and (Mc[t] < lo or Mc[t] > hi * 1.003): break
                        if yon == -1 and (Mc[t] > hi or Mc[t] < lo * 0.997): break
                        zb, zc1, zc2, zd = (yon * z["b"][t], yon * z["c1"][t], yon * z["c2"][t], yon * z["d"][t])
                        cb = zb >= 1; cc_ = (zc1 <= -0.5) & (zc2 >= 1); cd = zd >= 1
                        kos = {"a": t == t0_, "b": cb, "c": cc_, "d": cd, "e": cb or cc_ or cd, "f": cb and (cc_ or cd)}[tk]
                        if kos: tsec = t; break
                        if tk == "a": break
                    if tsec is None or tsec + 1 > SON_GIRIS + 1: continue
                    e = tsec + 1
                    if not np.isfinite(Mo[e]): continue
                    giris = Mo[e]
                    uzak = zz["sref"] if zz.get("sref") is not None else (lo if yon == 1 else hi)
                    stp = uzak * (1 - 0.001) if yon == 1 else uzak * (1 + 0.001)
                    sp = yon * (giris - stp) / giris * 100
                    if sp <= 0: continue
                    sp_ham = sp; sp = max(sp, 1.0)
                    if sp > 2.0:
                        continue
                    # yapı hedefi
                    tm = ep + tsec + 1  # karar anı (saat)
                    if yon == 1:
                        cand = [PDH, gh[tsec] if np.isfinite(gh[tsec]) else np.nan, vw[tsec]]
                        cand += [f[1] for f in fr_h if f[0] <= tm and f[3] > tm and f[1] > giris and np.nanmax(np.r_[Mh[595:tsec + 1], -np.inf]) < f[1]]
                        cand += [q["lo"] for q in gunZ if q["yon"] == -1 and q["tur"] in ("Z1", "Z2") and q["olus"] <= tm < q["bitis"]]
                        cand = sorted(cc for cc in cand if np.isfinite(cc) and cc >= giris * 1.006)
                        hy = (cand[0] * 0.9995 / giris - 1) * 100 if cand and cand[0] <= giris * 1.04 else None
                    else:
                        cand = [PDL, gl[tsec] if np.isfinite(gl[tsec]) else np.nan, vw[tsec]]
                        cand += [f[1] for f in fr_l if f[0] <= tm and f[3] > tm and f[1] < giris and np.nanmin(np.r_[Ml[595:tsec + 1], np.inf]) > f[1]]
                        cand += [q["hi"] for q in gunZ if q["yon"] == 1 and q["tur"] in ("Z1", "Z2") and q["olus"] <= tm < q["bitis"]]
                        cand = sorted((cc for cc in cand if np.isfinite(cc) and cc <= giris * 0.994), reverse=True)
                        hy = (1 - cand[0] * 1.0005 / giris) * 100 if cand and cand[0] >= giris * 0.96 else None
                    hedefler = {"yapi": (hy if hy is not None else sp, "likidite" if hy is not None else "1R-yedek"), "s060": (0.6, "%0,6"), "1R": (sp, "1R")}
                    # kapı
                    if yon == 1: kapi = bool(len(Rr) and np.any((Rr > giris) & (Rr < giris * 1.006)))
                    else: kapi = bool(len(Ss) and np.any((Ss < giris) & (Ss > giris * 0.994)))
                    xu15 = (xc[tsec] / xc[tsec - 15] - 1) * 100 if tsec >= 610 else np.nan
                    xug = (xc[tsec] / xac - 1) * 100
                    v5 = np.nansum(Mv[tsec - 4:tsec + 1]); vavg = cv[tsec] / max(tsec - 594, 1) * 5
                    for hd in HEDEF:
                        hp, htur = hedefler[hd]
                        s, px, kdk, mfe, mae = cikis(Mo, Mh, Ml, Mc, e, yon, giris, sp, hp)
                        getiri = yon * (px / giris - 1) * 100
                        kayit.append(dict(gun=g, hs=h, saat=f"{tsec//60:02d}:{tsec%60:02d}", t=tsec, e=e, yon=yon, bolge=zz["tur"], tetik=tk, hedef=hd,
                                          hedef_tur=htur, bilgi=zz["bilgi"], lo=round(lo, 4), hi=round(hi, 4), dokunus=no, t0=t0_,
                                          giris=giris, stop_p=round(sp, 3), stop_ham=round(sp_ham, 3), hedef_p=round(hp, 3), sonuc=s, cikis=px,
                                          cikis_dk=kdk, tut=kdk - e + 1, getiri=getiri, R=getiri / sp, mfe=mfe, mae=mae, kapi=kapi,
                                          zB=z["b"][tsec] * yon, zYd=z["c2"][tsec] * yon, zYo=z["c1"][tsec] * yon, zQY=z["d"][tsec] * yon,
                                          xu15=xu15 * yon if np.isfinite(xu15) else np.nan, xug=xug * yon, gunR=yon * (Mc[tsec] / acilis - 1) * 100,
                                          vwapu=yon * (Mc[tsec] / vw[tsec] - 1) * 100, hac5=v5 / vavg if vavg > 0 else np.nan,
                                          yas=(ep + tsec - zz["olus"]), yuk=(hi - lo) / lo * 100))
        print(h, len(kayit), f"{time.time()-t0:.0f}sn", flush=True)
    return kayit


def tek_pozisyon(df):
    """hücre içinde hisse-gün başına aynı anda tek pozisyon."""
    df = df.sort_values(["bolge", "tetik", "hedef", "yon", "hs", "gun", "e"])
    keep = np.zeros(len(df), bool); son = {}
    for q, (k, e, c) in enumerate(zip(zip(df.bolge, df.tetik, df.hedef, df.yon, df.hs, df.gun), df.e, df.cikis_dk)):
        if e > son.get(k, -1): keep[q] = True; son[k] = c
    return df[keep]


if __name__ == "__main__":
    import pandas as pd
    k = simule()
    df = pd.DataFrame(k)
    df.to_pickle(TV / "oyun3_ham.pkl")
    print("ham", len(df))
