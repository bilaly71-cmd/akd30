"""oyun2_sinyal.py: OYUN-HAZINE-0711 — akış döngüsünden sinyal üretimi ve gün-dışı + hisse-dışı doğrulama (07.11.2026). LLM'siz.

ÖN KAYIT (sonuçlara bakmadan yazıldı; aday sayısı stdout'a basılır):
 Getiri: XU030 beta-arındırılmış log %, giriş sinyal dakikası t'den SONRA t+1, çıkış t+1+h (seans 17:59'u aşan sinyal yok). Maliyet %0,20 gidiş-dönüş.
 Ham (arındırılmamış) getiri de raporlanır.
 Aileler (14 kurum, BIST30):
  F1 dönüş: [t-B-L+1, t-B] net yon*<= -qL ve [t-B+1, t] net yon*>= +qB; L{10,25,60} B{1,5,15} q{.7,.9}; işlem yönü = yeni akış yönü (yon).
  F2 patlama: W dk net yon*>= q-kantil; W{1,5,15,30} q{.9,.95,.99}; işlem yönü = +yon (devam) ya da -yon (sön/ters).
  F0 yalnız teknik: 15 filtre x yön (kıyas tabanı: akış bir şey katıyor mu?).
  F4 akış+teknik: eğitimde en iyi 30 F1/F2 kuralı x 15 filtre.
  Filtreler (t anı): fiyat EMA21(1dk) üstü/altı, VWAP üstü/altı, RSI14(5dk) <50/>50, RSI14(15dk) <50/>50, XU030 son 5 dk +/-, BofA son 5 dk net
  işlem yönünde / ters, 5 dk hacim >= 1,5x gün ortalaması, EMA21(5dk) üstü/altı.
  Tutma h{1,5,15,30,60}.
 Kantil eşikleri hisse başına YALNIZ eğitim günlerinden (canlıda da geçmişten bilinir).
 Seçim (eğitim): n_etkin >= 20 (çakışmasız olay) kurallar arasında (a) en yüksek ortalama, (b) en yüksek t. Aile başına + genel.
 Doğrulama: G = 5 kat gün-dışı (test günü seçimde ve eşikte yok); GH = gün-dışı x hisse-dışı (30 hisse A/B ikiye; A'da seç, B'nin
 test gününde sına; ve tersi; 10 kat). Test olayları çakışmasız (h boşluk). z = aynı hisse-günde rastgele girişe göre (2000 çekiliş).
 Ayrıca: tam veride en iyi 10 sabit kural -> her birinin G sonucu (seçim içerde olduğu için "iyimser" etiketli).
 Ön kayıtlı tekil hipotezler (seçimsiz, G): H1 YKR dönüş L25 B5 q.7 h15 long; H2 BofA 5 dk q.95 patlama devam h30; H3 Kuzey(COL)
 alış patlaması sön h30 (envanter çevirici); H4 Tacirler alış patlaması sön h30; H5 Midas 5 dk q.95 alış -> ters (short) h30.
Çıktı: akd30/veri/oyun2_sinyal.json + stdout özet."""
from __future__ import annotations
import json, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oyun2_ortak as O
from oyun2_ortak import N, T0, T1, roll, geri, ileri

SEED = 20261108
COST = 0.20
L_SET, B_SET, QF = [10, 25, 60], [1, 5, 15], [0.7, 0.9]
W_SET, QP = [1, 5, 15, 30], [0.9, 0.95, 0.99]
NMIN = 20


class Ctx:
    def __init__(s):
        D = O.kur(); s.D = D; s.K = D["K14"]; s.S = len(D["hs"]); s.rbh = O.hisse_satirlari(D["hs"])
        F = D["F"].astype(float)
        wins = sorted(set(L_SET + B_SET + W_SET))
        s.RW = {(j, w): roll(F[j], w) for j in range(len(s.K)) for w in wins}
        s.R = {h: ileri(D["A"], h) for h in O.HOLDS}; s.Rr = {h: ileri(D["Araw"], h) for h in O.HOLDS}
        FE = D["FE"]; fi = {a: i for i, a in enumerate(O.FEAT)}
        mlb5 = s.RW[(s.K.index("MLB"), 5)]
        g = lambda a: FE[:, fi[a]].astype(float)
        with np.errstate(invalid="ignore"):
            s.FILT = {"EMA21ust": (g("ema21") > 0, 0), "EMA21alt": (g("ema21") < 0, 0), "VWAPust": (g("vwap") > 0, 0), "VWAPalt": (g("vwap") < 0, 0),
                      "RSI5<50": (g("rsi5") < 50, 0), "RSI5>50": (g("rsi5") > 50, 0), "RSI15<50": (g("rsi15") < 50, 0), "RSI15>50": (g("rsi15") > 50, 0),
                      "XU5+": (g("xu5") > 0, 0), "XU5-": (g("xu5") < 0, 0), "BofA_yonde": (mlb5, 1), "BofA_ters": (mlb5, -1),
                      "Hacim1.5x": (g("hacim5") >= 1.5, 0), "EMA21_5ust": (g("ema21_5") > 0, 0), "EMA21_5alt": (g("ema21_5") < 0, 0)}
        s.thc = {}

    def filt(s, ad, d):
        m, tip = s.FILT[ad]
        if tip == 0: return m
        with np.errstate(invalid="ignore"): return (d * m > 0) if tip == 1 else (d * m < 0)

    def thr(s, j, w, q, tr_key, tr):
        k = (j, w, q, tr_key)
        if k not in s.thc: s.thc[k] = O.esik(s.RW[(j, w)], s.rbh, q, tr)[:, None]
        return s.thc[k]

    def maske(s, kural, tr_key, tr):
        aile = kural[0]
        if aile == "F1":
            _, j, L, Bw, q, yon, h, d = kural[:8]
            sB = s.RW[(j, Bw)]; sL = geri(s.RW[(j, L)], Bw)
            with np.errstate(invalid="ignore"):
                m = (yon * sL <= -s.thr(j, L, q, tr_key, tr)) & (yon * sB >= s.thr(j, Bw, q, tr_key, tr))
            m[:, :T0 + L + Bw] = False
        elif aile == "F2":
            _, j, W, q, yon, h, d = kural[:7]
            with np.errstate(invalid="ignore"): m = yon * s.RW[(j, W)] >= s.thr(j, W, q, tr_key, tr)
            m[:, :T0 + W] = False
        else:  # F0
            m = np.ones((s.S, N), bool); m[:, :T0 + 15] = False
        m = m.copy()
        for f in kural[-1]: m &= s.filt(f, kural_yon(kural))
        return m


def kural_yon(k):
    return k[7] if k[0] == "F1" else k[6] if k[0] == "F2" else k[2]


def kural_h(k):
    return k[6] if k[0] == "F1" else k[5] if k[0] == "F2" else k[1]


def ad(C, k):
    d = "LONG" if kural_yon(k) > 0 else "SHORT"; f = ("+" + "+".join(k[-1])) if k[-1] else ""
    if k[0] == "F1":
        _, j, L, Bw, q, yon, h, _d, _ = k; return f"{C.K[j]} dönüş {'sat→al' if yon > 0 else 'al→sat'} L{L}/B{Bw} q{q} {d} {h}dk{f}"
    if k[0] == "F2":
        _, j, W, q, yon, h, dd, _ = k; return f"{C.K[j]} {W}dk {'alış' if yon > 0 else 'satış'} patlama q{q} {'devam' if dd == yon else 'ters'} {d} {h}dk{f}"
    return f"teknik {d} {k[1]}dk{f}"


def temel_kurallar(C):
    out = []
    for j in range(len(C.K)):
        for L in L_SET:
            for Bw in B_SET:
                for q in QF:
                    for yon in (1, -1):
                        for h in O.HOLDS: out.append(("F1", j, L, Bw, q, yon, h, yon, ()))
        for W in W_SET:
            for q in QP:
                for yon in (1, -1):
                    for h in O.HOLDS:
                        for d in (yon, -yon): out.append(("F2", j, W, q, yon, h, d, ()))
    return out


def teknik_kurallar(C):
    return [("F0", h, d, (f,)) for f in C.FILT for d in (1, -1) for h in O.HOLDS]


def skor(C, kural, rows, tr_key, tr, mcache):
    mk = ("F1",) + kural[1:6] if kural[0] == "F1" else ("F2",) + kural[1:5] if kural[0] == "F2" else ("F0",)
    bk = (mk, tr_key)
    if bk not in mcache: mcache[bk] = C.maske(kural[:-1] + ((),), tr_key, tr)
    m = mcache[bk]
    d = kural_yon(kural); h = kural_h(kural)
    if kural[-1]:
        m = m.copy()
        for f in kural[-1]: m &= C.filt(f, d)
    mm = m[rows]; R = C.R[h][rows]; ok = mm & np.isfinite(R)
    n = int(ok.sum())
    if n == 0: return None
    starts = ok & ~np.concatenate([np.zeros((ok.shape[0], 1), bool), ok[:, :-1]], 1)
    ne = int(starts.sum())
    if ne < NMIN: return None
    v = d * R[ok]
    return dict(ort=float(v.mean()), t=float(v.mean() / (v.std() / np.sqrt(ne) + 1e-9)), n=n, ne=ne)


def olaylar(C, kural, rows_mask, tr_key, tr):
    m = C.maske(kural, tr_key, tr); m[~rows_mask] = False
    h = kural_h(kural); return [(i, t, h, kural_yon(kural)) for i, t in O.secim(m, C.R[h], h)]


def topla(C, ev, rng, nperm=2000):
    if not ev: return dict(n=0)
    r = np.array([d * C.R[h][i, t] for i, t, h, d in ev]); rr = np.array([d * C.Rr[h][i, t] for i, t, h, d in ev])
    sims = np.zeros(nperm); cache = {}
    for i, t, h, d in ev:
        k = (i, h)
        if k not in cache: c = np.flatnonzero(np.isfinite(C.R[h][i])); cache[k] = c[c >= T0 + 15]
        c = cache[k]; sims += d * C.R[h][i, c[rng.integers(0, len(c), nperm)]]
    sims /= len(ev)
    z = float((r.mean() - sims.mean()) / max(sims.std(), 1e-9))
    gunler = sorted({C.D["gun"][i] for i, *_ in ev})
    gun_ort = {g: float(np.mean([r[k] for k, e in enumerate(ev) if C.D["gun"][e[0]] == g])) for g in gunler}
    der = [k for k, e in enumerate(ev) if C.D["hs"][e[0]] in O.DERIN]
    return dict(n=len(r), ort=float(r.mean()), net=float(r.mean() - COST), isabet=float((r > 0).mean()), ham_ort=float(rr.mean()),
                ham_net=float(rr.mean() - COST), z=z, gun_poz=int(sum(v > 0 for v in gun_ort.values())), gun_n=len(gun_ort),
                n3=len(der), ort3=float(r[der].mean()) if der else None)


def sec(C, kurallar, rows, tr_key, tr, mcache, ust=1):
    sk = []
    for k in kurallar:
        s = skor(C, k, rows, tr_key, tr, mcache)
        if s: sk.append((k, s))
    by_ort = sorted(sk, key=lambda x: -x[1]["ort"])[:ust]
    by_t = sorted(sk, key=lambda x: -x[1]["t"])[:ust]
    return by_ort, by_t, sk


def main():
    t0 = time.time(); rng = np.random.default_rng(SEED)
    C = Ctx(); D = C.D; S = C.S
    gun = np.array(D["gun"]); hs = np.array(D["hs"])
    hisseler = sorted(set(D["hs"])); A_set = set(hisseler[0::2])
    grpA = np.array([h in A_set for h in D["hs"]])
    T = temel_kurallar(C); TK = teknik_kurallar(C)
    print(f"aday: F1+F2 {len(T)}, F0 {len(TK)}, F4 30x{len(C.FILT)} kat başına", flush=True)
    sayac = {"F1F2": len(T), "F0": len(TK), "F4_kat": 30 * len(C.FILT)}
    out = {"aday": sayac}
    # ---- G (gün-dışı) ve GH (gün-dışı x hisse-dışı) seçim prosedürü ----
    proc = {}
    for mod in ["G", "GH"]:
        ev = {"F1_ort": [], "F1_t": [], "F2_ort": [], "F2_t": [], "F0_ort": [], "F0_t": [], "F4_ort": [], "F4_t": [], "HEP_ort": [], "HEP_t": []}
        secilen = []
        katlar = [(g, None) for g in D["gunler"]] if mod == "G" else [(g, a) for g in D["gunler"] for a in (True, False)]
        for g, a in katlar:
            tr = gun != g
            rows_tr = tr if a is None else tr & (grpA == a)
            te = (gun == g) if a is None else (gun == g) & (grpA != a)
            tk = f"{g}"
            mc = {}
            res = {}
            for fam, kl in [("F1", [k for k in T if k[0] == "F1"]), ("F2", [k for k in T if k[0] == "F2"]), ("F0", TK)]:
                o, t_, sk = sec(C, kl, rows_tr, tk, tr, mc, 30 if fam != "F0" else 1)
                res[fam] = (o, t_, sk)
            base30 = sorted(res["F1"][2] + res["F2"][2], key=lambda x: -x[1]["ort"])[:30]
            f4 = [b[0][:-1] + ((f,),) for b in base30 for f in C.FILT]
            o4, t4, sk4 = sec(C, f4, rows_tr, tk, tr, mc, 1)
            fams = {"F1": res["F1"], "F2": res["F2"], "F0": res["F0"], "F4": (o4, t4, sk4)}
            hep = sorted([x for f in fams.values() for x in f[2]], key=lambda x: -x[1]["ort"])[:1], sorted([x for f in fams.values() for x in f[2]], key=lambda x: -x[1]["t"])[:1]
            fams["HEP"] = (hep[0], hep[1], None)
            for fam, (o, t_, _) in fams.items():
                for tip, lst in [("ort", o), ("t", t_)]:
                    if not lst: continue
                    k, s = lst[0]
                    e = olaylar(C, k, te, tk, tr); ev[f"{fam}_{tip}"] += e
                    secilen.append(dict(kat=f"{g}{'' if a is None else ('A' if a else 'B')}", aile=fam, tip=tip, kural=ad(C, k), egitim=s, test_n=len(e),
                                        test_ort=float(np.mean([d * C.R[h][i, t] for i, t, h, d in e])) if e else None))
            print(f"{mod} kat {g} {a} {time.time()-t0:.0f} sn", flush=True)
        proc[mod] = dict(sonuc={k: topla(C, v, rng) for k, v in ev.items()}, secilen=secilen)
    out["prosedur"] = proc
    # ---- tam veride en iyi sabit kurallar -> G (iyimser) + GH ----
    hep = np.ones(S, bool); mc = {}
    _, _, skT = sec(C, T, hep, "hep", hep, mc, 1)
    top = sorted(skT, key=lambda x: -x[1]["t"])[:15]
    top_ort = [x for x in sorted(skT, key=lambda x: -x[1]["ort"]) if x[1]["ne"] >= 40][:15]
    sabit = []
    for k, s in top + [x for x in top_ort if x not in top]:
        evg = []; evh = {True: [], False: []}
        for g in D["gunler"]:
            tr = gun != g; evg += olaylar(C, k, gun == g, g, tr)
        for a in (True, False):
            for g in D["gunler"]:
                tr = gun != g; evh[a] += olaylar(C, k, (gun == g) & (grpA == a), g, tr)
        sabit.append(dict(kural=ad(C, k), tam=s, G=topla(C, evg, rng), G_A=topla(C, evh[True], rng, 500), G_B=topla(C, evh[False], rng, 500)))
    out["sabit_en_iyi"] = sabit
    # ---- ön kayıtlı hipotezler ----
    K = C.K
    H = {"H1 YKR dönüş L25 B5 q.7 long 15dk": ("F1", K.index("YKR"), 25, 5, 0.7, 1, 15, 1, ()),
         "H2 BofA 5dk alış q.95 devam 30dk": ("F2", K.index("MLB"), 5, 0.95, 1, 30, 1, ()),
         "H2s BofA 5dk satış q.95 devam 30dk": ("F2", K.index("MLB"), 5, 0.95, -1, 30, -1, ()),
         "H3 Kuzey 5dk alış q.95 ters 30dk": ("F2", K.index("COL"), 5, 0.95, 1, 30, -1, ()),
         "H4 Tacirler 5dk alış q.95 ters 30dk": ("F2", K.index("TAC"), 5, 0.95, 1, 30, -1, ()),
         "H5 Midas 5dk alış q.95 ters 30dk": ("F2", K.index("MDS"), 5, 0.95, 1, 30, -1, ())}
    hy = {}
    for nm, k in H.items():
        evg = []
        for g in D["gunler"]:
            tr = gun != g; evg += olaylar(C, k, gun == g, g, tr)
        hy[nm] = topla(C, evg, rng)
    out["hipotez"] = hy
    Path(O.VERI / "oyun2_sinyal.json").write_text(json.dumps(out, ensure_ascii=False, default=float), encoding="utf-8")
    # ---- özet ----
    f = lambda r: f"n{r.get('n')} ort{r.get('ort', 0):+.3f} net{r.get('net', 0):+.3f} ham{r.get('ham_net', 0):+.3f} is%{100*r.get('isabet', 0):.0f} z{r.get('z', 0):+.1f} gün+{r.get('gun_poz')}/{r.get('gun_n')} | 3h n{r.get('n3')} {r.get('ort3') if r.get('ort3') is None else round(r.get('ort3'), 3)}" if r.get("n") else "n0"
    for mod in ["G", "GH"]:
        print(f"\nPROSEDÜR {mod} (seçim eğitimde, sonuç testte)")
        for k, r in proc[mod]["sonuc"].items(): print(f"  {k:7} {f(r)}")
    print("\nseçilen örnek (G, HEP_t):", [(s["kat"], s["kural"], round(s["egitim"]["ort"], 3), s["test_n"], None if s["test_ort"] is None else round(s["test_ort"], 3)) for s in proc["G"]["secilen"] if s["aile"] == "HEP" and s["tip"] == "t"])
    print("seçilen örnek (G, F4_ort):", [(s["kat"], s["kural"], round(s["egitim"]["ort"], 3), s["test_n"], None if s["test_ort"] is None else round(s["test_ort"], 3)) for s in proc["G"]["secilen"] if s["aile"] == "F4" and s["tip"] == "ort"])
    print("\nSABİT EN İYİ (tam veri seçimi → G iyimser; G_A/G_B hisse yarıları)")
    for s in sabit:
        print(f"  {s['kural']}: tam ort{s['tam']['ort']:+.3f} t{s['tam']['t']:.1f} ne{s['tam']['ne']} | G {f(s['G'])} | A ort{s['G_A'].get('ort', 0):+.3f} B ort{s['G_B'].get('ort', 0):+.3f}")
    print("\nHİPOTEZ (seçimsiz, gün-dışı eşik)")
    for k, r in hy.items(): print(f"  {k}: {f(r)}")
    print(f"bitti {time.time()-t0:.0f} sn")


if __name__ == "__main__":
    main()
