"""tur7 A2 (19.11.2026): gun ici kurum akisi -> fiyat itmesi; doz-yanit + kalicilik (15 dk pencere, gun kumeli).
ON KAYIT (testten once yazildi): C:/dev/_notlar/akd30/tur7_1911/A2_KAYIT.md ; tanimlar ORTAK.md + bt1511_dakika.tablo() ile ayni.
Kullanim (cwd C:/dev/akd30/araclar):  C:/dev/takas-analiz/.venv/Scripts/python.exe tur7_a2_gunici_etki.py
Cikti: C:/dev/_notlar/akd30/tur7_1911/A2_etki_gunici.json (<=15 KB; canli sayfa okur) + A2_GUNICI_ETKI.md (isaret satirinin
alti her kosuda yeniden yazilir, ustu korunur). LLM yok, multiprocessing yok, onbellek kurulmaz (eksik gun varsa disarida kalir).
"""
from __future__ import annotations
import json, math, pickle, sys
from datetime import datetime
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bt1511_dakika_veri as DV

try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

NOT = Path(r"C:\dev\_notlar\akd30\tur7_1911")
JS, MD = NOT / "A2_etki_gunici.json", NOT / "A2_GUNICI_ETKI.md"
MARK = "<!-- A2-OTOMATIK: bu satirin alti betikle yeniden yazilir -->"
W, HS, HMAX = 15, (15, 30, 60), 60
G = np.arange(615, 1051, 5); G = G[G + 1 + HMAX <= 1090]          # 10:15..17:05 (tablo() ile ayni orneklem)
ILK, SON, ESKI_SON = "2026-11-02", "2026-11-19", "2026-11-16"
DISLA = {"2026-11-17"}; DELIK = ("2026-11-16", 760, 883); YENI = {"2026-11-18", "2026-11-19"}
ZORUNLU = ["MLB", "IYM", "GRM", "AYX", "MDS", "YKR"]; TOPN = 15
KAD = ["<=-20", "(-20,-10]", "(-10,-5]", "(-5,5)", "[5,10)", "[10,20)", ">=20"]
SINIR, HEDEF = 15360, 14700
NAN = float("nan"); BP = 1e4
GY_AD = ("genis", "yogun", "karma", "fark")
BUDAMA = ["P0 siki yazim", "P1 bp tam sayi + t 1 ondalik", "P2 gun<5 hucre atildi", "P3 (-5,5) hucreleri atildi",
          "P4 kirmizi ve |ti|<2.5 hucreler atildi", "P5 hucre eski/yeni alanlari atildi", "P6 zorunlu olmayan kurum atildi"]

try:
    from scipy.stats import t as _T
    def pval(t, df): return float(2 * _T.sf(abs(t), df)) if np.isfinite(t) and df > 0 else 1.0
except Exception:  # yaklasik (bt1511_dakika.p_from_t ile ayni)
    def pval(t, df):
        if not np.isfinite(t) or df <= 0: return 1.0
        z = t * (1 - 1 / (4 * df)) / math.sqrt(1 + t * t / (2 * df))
        return float(2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2)))))


def kova(p):
    b = np.full(p.shape, 3, np.int8)
    b[p <= -0.20] = 0; b[(p > -0.20) & (p <= -0.10)] = 1; b[(p > -0.10) & (p <= -0.05)] = 2
    b[(p >= 0.05) & (p < 0.10)] = 4; b[(p >= 0.10) & (p < 0.20)] = 5; b[p >= 0.20] = 6
    return b


def bh(p, q=0.10):
    p = np.asarray(p, float); n = len(p); ok = np.zeros(n, bool)
    if n == 0: return ok
    o = np.argsort(p); pas = np.where(p[o] <= q * np.arange(1, n + 1) / n)[0]
    if len(pas): ok[o[:pas.max() + 1]] = True
    return ok


def gunort(d, x, nd):
    c = np.bincount(d, minlength=nd); s = np.bincount(d, weights=x, minlength=nd)
    m = np.full(nd, NAN); m[c > 0] = s[c > 0] / c[c > 0]; return m


def ozet(dm, esk, yen):
    """dm: gun ortalamalari (veri yoksa nan). Gun kumeli: her gun tek gozlem."""
    ok = np.isfinite(dm); v = dm[ok]; nd = int(ok.sum())
    M = float(v.mean()) if nd else NAN
    sd = float(v.std(ddof=1)) if nd >= 2 else NAN
    t = M / (sd / math.sqrt(nd)) if nd >= 3 and sd > 0 else NAN
    e = dm[esk & ok]; y = dm[yen & ok]
    return {"m": M, "t": t, "nd": nd, "arti": int((v > 0).sum()),
            "ayni": float((np.sign(v) == np.sign(M)).mean()) if nd and np.isfinite(M) else NAN,
            "me": float(e.mean()) if len(e) else NAN, "my": float(y.mean()) if len(y) else NAN, "p": pval(t, nd - 1)}


def etiket(o, bh_ok):
    if o["nd"] < 5 or not np.isfinite(o["t"]): return "🔴"
    s = np.sign(o["m"])
    if abs(o["t"]) >= 2.5 and o["ayni"] >= 0.70 and np.sign(o["me"]) == s and np.sign(o["my"]) == s and bh_ok: return "🟢"
    if abs(o["t"]) >= 1.5 and o["ayni"] >= 0.60: return "🟡"
    return "🔴"


def sinif(oi, o6):
    ti, t6 = oi["t"], o6["t"]
    if not np.isfinite(ti): return "veri az"
    if ti <= -2.5: return "karşı yönlü"
    if ti < 2.5: return "itmeyen"
    if np.isfinite(t6) and t6 <= -2.0: return "geçici itici"
    if np.isfinite(t6) and t6 >= 2.0: return "kalıcı itici (+devam)"
    return "kalıcı itici"


def yukle():
    gunler = [g for g in DV.H.gunler() if ILK <= g <= SON]
    eksik = [g for g in gunler if not (DV.ONB / f"{g}.pkl").exists()]
    if eksik:   # kur() eksik gunu Pool ile kurardi: yasak -> yalniz var olanlari oku
        print("UYARI onbellekte yok, disarida:", eksik)
        sd = []
        for g in gunler:
            if g not in eksik: sd += pickle.loads((DV.ONB / f"{g}.pkl").read_bytes())
        V = {"gunler": [g for g in gunler if g not in eksik], "sd": sd}
    else:
        V = DV.kur()
    gun = [g for g in V["gunler"] if ILK <= g <= SON and g not in DISLA]
    gix = {g: i for i, g in enumerate(gun)}
    return gun, gix, [s for s in V["sd"] if s["gun"] in gix]


def kurum_sec(sd):
    top = {}
    for s in sd:
        if not np.isfinite(s["P"]).any(): continue
        pm = float(np.nanmedian(s["P"]))
        for r, k in enumerate(s["kur"]):
            f = s["L"][r][np.isfinite(s["L"][r])]
            if len(f): top[k] = top.get(k, 0.0) + abs(float(f[-1])) * pm
    sira = [k for k, _ in sorted(top.items(), key=lambda x: -x[1])]
    return sira[:TOPN] + [k for k in ZORUNLU if k not in sira[:TOPN]], sira, top


def satirlar(sd, sec, gix):
    ki = {k: i for i, k in enumerate(sec)}
    R = {k: [] for k in ("d", "g", "itme", "f15", "f30", "f60", "n5a", "mxa", "n5s", "mns", "tam")}
    PAY = []
    for s in sd:
        P, X, H, L = s["P"], s["X"], s["H"], s["L"]
        with np.errstate(all="ignore"):
            e = np.log(P) - np.log(X)
            g = G
            ok = (np.isfinite(H[g]) & np.isfinite(H[g - W]) & ((H[g] - H[g - W]) > 0)
                  & np.isfinite(e[g]) & np.isfinite(e[g - W]) & np.isfinite(e[g + 1]))
        for h in HS: ok &= np.isfinite(e[g + 1 + h])
        if s["gun"] == DELIK[0]: ok &= ~((g - W <= DELIK[2]) & (g + 1 + HMAX >= DELIK[1]))
        g = g[ok]
        if len(g) == 0 or not len(s["kur"]): continue
        dL = np.nan_to_num(L[:, g].astype(float) - L[:, g - W].astype(float))
        pa = np.clip(dL * P[g] / (H[g] - H[g - W]), -1, 1)                 # (kurum, pencere): tum kurumlar
        R["tam"] += (np.abs(dL.sum(0)) / np.maximum(np.abs(dL).sum(0), 1e-9)).tolist()
        pay = np.zeros((len(g), len(sec)), np.float32)
        for r, k in enumerate(s["kur"]):
            if k in ki: pay[:, ki[k]] = pa[r]
        PAY.append(pay)
        R["n5a"] += (pa >= 0.05).sum(0).tolist(); R["mxa"] += pa.max(0).tolist()
        R["n5s"] += (pa <= -0.05).sum(0).tolist(); R["mns"] += pa.min(0).tolist()
        R["d"] += [gix[s["gun"]]] * len(g); R["g"] += g.tolist(); R["itme"] += (e[g] - e[g - W]).tolist()
        for h in HS: R[f"f{h}"] += (e[g + 1 + h] - e[g + 1]).tolist()
    T = {k: np.asarray(v, float) for k, v in R.items()}
    T["d"] = T["d"].astype(int); T["pay"] = np.vstack(PAY)
    return T


def evren(T, sec, nd, esk, yen):
    B = kova(T["pay"]); d = T["d"]; C = {}
    for j, k in enumerate(sec):
        for b in range(7):
            m = B[:, j] == b
            if not m.any(): continue
            o = {key: ozet(gunort(d[m], T[key][m], nd), esk, yen) for key in ("itme", "f15", "f30", "f60")}
            o["n"] = int(m.sum()); C[(k, b)] = o
    aile = [kb for kb, o in C.items() if o["f60"]["nd"] >= 5]
    for kb, b_ok in zip(aile, bh([C[kb]["f60"]["p"] for kb in aile])): C[kb]["bh"] = bool(b_ok)
    for o in C.values(): o["et"] = etiket(o["f60"], o.get("bh", False))
    # KESIF (on kayitsiz): ayni gun-dakikadaki evren ortalamasi cikarilmis itme/ileri60 (70'te ortak kayma var)
    _, inv = np.unique(d * 2000 + T["g"].astype(int), return_inverse=True); cnt = np.bincount(inv)
    DM = {x: T[x] - (np.bincount(inv, weights=T[x]) / cnt)[inv] for x in ("itme", "f60")}
    S = {}
    for j, k in enumerate(sec):
        p = T["pay"][:, j]; s = {}
        for taraf, m in (("al", p >= 0.05), ("sat", p <= -0.05), ("hep", np.abs(p) >= 0.05)):
            sg = np.sign(p[m]).astype(float)
            oi = ozet(gunort(d[m], sg * T["itme"][m], nd), esk, yen)
            o6 = ozet(gunort(d[m], sg * T["f60"][m], nd), esk, yen)
            kal = o6["m"] / oi["m"] if np.isfinite(oi["t"]) and abs(oi["t"]) >= 2.5 else None
            s[taraf] = {"n": int(m.sum()), "it": oi, "f60": o6, "kal": kal}
            if taraf == "hep":
                s["dm"] = {x: ozet(gunort(d[m], sg * DM[x][m], nd), esk, yen) for x in ("itme", "f60")}
                s["pay_ort"] = [float(np.abs(p[B[:, j] == b]).mean()) if (B[:, j] == b).any() else NAN for b in range(7)]

        def esik(seq):
            for b in seq:
                o = C.get((k, b))
                if o and o["itme"]["nd"] >= 5 and np.isfinite(o["itme"]["t"]) and abs(o["itme"]["t"]) >= 2.5: return KAD[b]
            return None
        s["esik"], s["esik_sat"] = esik((4, 5, 6)), esik((2, 1, 0))
        s["sinif"] = sinif(s["hep"]["it"], s["hep"]["f60"]); S[k] = s
    return C, S


def genis_yogun(T, nd, esk, yen):
    d = T["d"]; out = {}
    tan = {"al": {"genis": (T["n5a"] >= 3) & (T["mxa"] < 0.15), "yogun": (T["mxa"] >= 0.15) & (T["n5a"] == 1),
                  "karma": (T["n5a"] >= 3) & (T["mxa"] >= 0.15)},
           "sat": {"genis": (T["n5s"] >= 3) & (T["mns"] > -0.15), "yogun": (T["mns"] <= -0.15) & (T["n5s"] == 1),
                   "karma": (T["n5s"] >= 3) & (T["mns"] <= -0.15)}}
    for taraf, dd in tan.items():
        o, dm = {}, {}
        for ad, m in dd.items():
            dm[ad] = {key: gunort(d[m], T[key][m], nd) for key in ("itme", "f30", "f60")}
            o[ad] = {"n": int(m.sum()), **{key: ozet(dm[ad][key], esk, yen) for key in dm[ad]}}
        o["fark"] = {"n": None, **{key: ozet(dm["genis"][key] - dm["yogun"][key], esk, yen) for key in ("itme", "f30", "f60")}}
        out[taraf] = o
    out["taban"] = ozet(gunort(d, T["f60"], nd), esk, yen)
    return out


# ------------------------------------------------------------------ JSON
def rr(x, n):
    if x is None or not np.isfinite(x): return None
    return int(round(x)) if n == 0 else round(float(x), n)


def h_js(b, o, bp, tn, ey):
    f = o["f60"]
    r = {"k": KAD[b], "n": o["n"], "gun": f["nd"], "itme_bp": rr(o["itme"]["m"] * BP, bp), "ti": rr(o["itme"]["t"], tn),
         "f15_bp": rr(o["f15"]["m"] * BP, bp), "f30_bp": rr(o["f30"]["m"] * BP, bp), "f60_bp": rr(f["m"] * BP, bp),
         "t60": rr(f["t"], tn), "arti_gun": f'{f["arti"]}/{f["nd"]}', "etiket": o["et"]}
    if ey: r["e60"], r["y60"] = rr(f["me"] * BP, bp), rr(f["my"] * BP, bp)
    return r


def gy_js(o, bp, tn):
    f = o["f60"]
    return {"n": o["n"], "gun": f["nd"], "itme_bp": rr(o["itme"]["m"] * BP, bp), "f30_bp": rr(o["f30"]["m"] * BP, bp),
            "f60_bp": rr(f["m"] * BP, bp), "t30": rr(o["f30"]["t"], tn), "t60": rr(f["t"], tn), "arti_gun": f'{f["arti"]}/{f["nd"]}',
            "eski_f60": rr(f["me"] * BP, bp), "yeni_f60": rr(f["my"] * BP, bp), "etiket": o["et"]}


def paket(R, sec, gun, adim, dus):
    bp, tn = (1, 2) if adim == 0 else (0, 1)
    kur = {}
    for k in sec:
        if k in dus: continue
        kur[k] = {}
        for ev in ("30", "70"):
            kv = []
            for b in range(7):
                o = R[ev]["C"].get((k, b))
                if not o: continue
                if adim >= 2 and o["f60"]["nd"] < 5: continue
                if adim >= 3 and b == 3: continue
                if adim >= 4 and o["et"] == "🔴" and not abs(o["itme"]["t"]) >= 2.5: continue
                kv.append(h_js(b, o, bp, tn, adim < 5))
            s = R[ev]["S"][k]
            kur[k][ev] = {"kovalar": kv, "esik": s["esik"], "esik_sat": s["esik_sat"], "sinif": s["sinif"],
                          "kalicilik": rr(s["hep"]["kal"], 2)}
    gy = {"tanim": "genis: >=3 kurum pay>=5% ve en buyuk <15%; yogun: en buyuk >=15% ve baska >=5% kurum yok; karma: >=3 ve en "
                   "buyuk >=15%; satis simetrik; fark = genis - yogun (gun esli)"}
    for ev in ("30", "70"):
        gy[ev] = {tr: {ad: gy_js(R[ev]["GY"][tr][ad], bp, tn) for ad in GY_AD} for tr in ("al", "sat")}
        gy[ev]["taban_f60_bp"] = rr(R[ev]["GY"]["taban"]["m"] * BP, bp)
    return {"surum": 1, "olcu": "gunici15", "uretim": datetime.now().strftime("%Y-%m-%d %H:%M"), "gunler": gun, "yeni": sorted(YENI),
            "tanim": "pay=kurum net TL/hisse islem TL son 15 dk (+-1); itme=e[g]-e[g-15]; fH=e[g+1+H]-e[g+1]; e=lnP-lnXU030; bp; "
                     "gun kumeli ort.; ti/t60=gun kumeli t (itme/ileri60); kalan~itme_bp+f60_bp; kalicilik=f60/itme (|pay|>=5% yonlu "
                     "havuz); etiket ileri60 icin (ORTAK kurali + BH q=.10); e60/y60=eski/yeni ileri60; 30=BIST30 1dk, 70=diger 5dk; ara okuma",
            "kurumlar": kur, "genis_yogun": gy, "budama": {"adim": BUDAMA[:adim + 1], "dusen_kurum": list(dus)}}


def json_yaz(R, sec, sira, gun):
    boy = lambda o: len(json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    dus = []
    for adim in range(6):
        obj = paket(R, sec, gun, adim, dus)
        if boy(obj) <= HEDEF: break
    else:
        adim = 6
        for k in [k for k in reversed(sira) if k in sec and k not in ZORUNLU]:
            dus.append(k); obj = paket(R, sec, gun, adim, dus)
            if boy(obj) <= HEDEF: break
    metin = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    JS.write_text(metin, encoding="utf-8")
    return obj, len(metin.encode("utf-8"))


# ------------------------------------------------------------------ MD (isaretin alti)
def f0(x): return "·" if x is None or not np.isfinite(x) else f"{x:+.0f}"
def f1(x): return "·" if x is None or not np.isfinite(x) else f"{x:.1f}".replace(".", ",")
def f2(x): return "·" if x is None or not np.isfinite(x) else f"{x:.2f}".replace(".", ",")


def md_yaz(R, sec, top, gun, obj, bayt):
    ne = sum(g <= ESKI_SON for g in gun); ny = sum(g in YENI for g in gun)
    L = [MARK, "", f"## Tablolar (betik çıktısı {datetime.now():%d.%m.%Y %H:%M}; ara okuma)",
         f"Veri: {len(gun)} gün = eski {ne} (02-16.11) + yeni {ny} (18-19.11); 17.11 dışarıda; 16.11'de 760-883'e değen gözlem atıldı. "
         + " · ".join(f'Evren {ev}: {len(R[ev]["T"]["d"])} satır, {R[ev]["nh"]} hisse, pay tamlığı |Σnet|/Σ|net| medyan '
                      f'{f2(np.median(R[ev]["T"]["tam"]))}, taban ileri60 {f1(R[ev]["GY"]["taban"]["m"] * BP)} bp' for ev in ("30", "70")),
         "Kurum seçimi (13 gün Σ|gün sonu net|, mr TL): " + " · ".join(f"{k} {f1(top.get(k, 0) / 1e9)}" for k in sec),
         "Kova sırası (15 dk pay %): ≤−20 · −20/−10 · −10/−5 · ±5 · 5/10 · 10/20 · ≥20. Değer = gün ortalamalarının ortalaması (bp, XU030'a "
         "göre fazla). `·` = boş ya da gün<5. İleri60'ta 🟢/🟡 işaretli, 🔴 yazılmaz. Kalıcılık = ileri60/itme (0 = itme kalıyor, −1 = "
         "tamamen geri, + = devam). Yönlü ileri60: + = kurumun yönünde."]
    for ev, ad in (("30", "Evren 30 (BIST30, 1 dk)"), ("70", "Evren 70 (diğer 70 hisse, 5 dk)")):
        L += ["", f"### {ad}", "| Kurum | itme bp (7 kova) | ileri60 bp (7 kova) | eşik al / sat | sınıf (t itme / t60 · k = keşif t60) | kalıcılık al / sat "
              "| yönlü ileri60 eski / yeni | n ≥%5 |", "|---|---|---|---|---|---|---|---|"]
        for k in sec:
            C, s = R[ev]["C"], R[ev]["S"][k]; it, f6 = [], []
            for b in range(7):
                o = C.get((k, b))
                if not o or o["f60"]["nd"] < 5: it.append("·"); f6.append("·"); continue
                it.append(f0(o["itme"]["m"] * BP)); f6.append(f0(o["f60"]["m"] * BP) + ("" if o["et"] == "🔴" else o["et"]))
            hp = s["hep"]
            L.append(f'| {"**" + k + "**" if k in ZORUNLU else k} | {" ".join(it)} | {" ".join(f6)} | {s["esik"] or "—"} / '
                     f'{s["esik_sat"] or "—"} | {s["sinif"]} ({f1(hp["it"]["t"])} / {f1(hp["f60"]["t"])} · k {f1(s["dm"]["f60"]["t"])}) | {f2(s["al"]["kal"])} / '
                     f'{f2(s["sat"]["kal"])} | {f0(hp["f60"]["me"] * BP)} / {f0(hp["f60"]["my"] * BP)} | {hp["n"]} |')
    L += ["", "### Zorunlu 6 kurum: eski / yeni (yönlü havuz |pay| ≥ %5; satışta işaret çevrildi, + = kurumun yönünde)",
          "| Kurum | Evren | n | gün | itme eski / yeni | ileri60 eski / yeni | t itme | t60 | yön lehine gün | sınıf | keşif t itme / t60 |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k in ZORUNLU:
        for ev in ("30", "70"):
            s = R[ev]["S"][k]; hp = s["hep"]; it, f6 = hp["it"], hp["f60"]
            L.append(f'| {k} | {ev} | {hp["n"]} | {f6["nd"]} | {f0(it["me"] * BP)} / {f0(it["my"] * BP)} | {f0(f6["me"] * BP)} / '
                     f'{f0(f6["my"] * BP)} | {f1(it["t"])} | {f1(f6["t"])} | {f6["arti"]}/{f6["nd"]} | {s["sinif"]} | '
                     f'{f1(s["dm"]["itme"]["t"])} / {f1(s["dm"]["f60"]["t"])} |')
    L += ["", "### Ön kayıtlı ek: geniş vs yoğun (fark = geniş − yoğun, gün eşli; BH q=0,10 16 testte)",
          "| Evren | Taraf | Durum | n | gün | itme (t) | ileri30 | ileri60 | t60 | artı gün | eski / yeni 60 | etiket |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for ev in ("30", "70"):
        for tr in ("al", "sat"):
            for ad in ("genis", "yogun", "fark"):
                o = R[ev]["GY"][tr][ad]; f = o["f60"]
                L.append(f'| {ev} | {tr} | {ad} | {o["n"] if o["n"] is not None else "—"} | {f["nd"]} | {f0(o["itme"]["m"] * BP)} ({f1(o["itme"]["t"])}) | '
                         f'{f0(o["f30"]["m"] * BP)} | {f0(f["m"] * BP)} | {f1(f["t"])} | {f["arti"]}/{f["nd"]} | {f0(f["me"] * BP)} / '
                         f'{f0(f["my"] * BP)} | {o["et"]} |')
    L.append("Karma (≥3 kurum ve biri ≥%15; betimleyici): " + " · ".join(
        f'{ev} {tr} n {R[ev]["GY"][tr]["karma"]["n"]}, ileri60 {f0(R[ev]["GY"][tr]["karma"]["f60"]["m"] * BP)} '
        f'(t {f1(R[ev]["GY"][tr]["karma"]["f60"]["t"])})' for ev in ("30", "70") for tr in ("al", "sat")))
    for ev in ("30", "70"):
        s, C = R[ev]["S"]["MLB"], R[ev]["C"]
        L.append(f"MLB {ev} doz → itme (kova ort. |pay| % → bp; bp/%pay): " + " · ".join(
            f'{KAD[b]} {f1(s["pay_ort"][b] * 100)} → {f0(C[("MLB", b)]["itme"]["m"] * BP)} '
            f'({f2(abs(C[("MLB", b)]["itme"]["m"] * BP) / (s["pay_ort"][b] * 100))})'
            for b in (0, 1, 2, 4, 5, 6) if ("MLB", b) in C and C[("MLB", b)]["f60"]["nd"] >= 5))
    yes = sorted([(ev, k, b, o) for ev in ("30", "70") for (k, b), o in R[ev]["C"].items() if o["et"] == "🟢"],
                 key=lambda x: -abs(x[3]["f60"]["t"]))
    say = {ev: {e: sum(o["et"] == e for o in R[ev]["C"].values()) for e in ("🟢", "🟡", "🔴")} for ev in ("30", "70")}
    bhs = {ev: f'{sum(o.get("bh", False) for o in R[ev]["C"].values())}/{sum("bh" in o for o in R[ev]["C"].values())}' for ev in ("30", "70")}
    L += ["", "### Hücre karnesi (ileri60) — " + " · ".join(f'{ev}: 🟢{say[ev]["🟢"]} 🟡{say[ev]["🟡"]} 🔴{say[ev]["🔴"]} (BH geçen {bhs[ev]})'
                                                           for ev in ("30", "70"))]
    for ev, k, b, o in yes[:6]:
        f = o["f60"]
        L.append(f'- 🟢 {k} · {ev} · {KAD[b]}: n {o["n"]}, {f["nd"]} gün, itme {f0(o["itme"]["m"] * BP)}, ileri60 {f0(f["m"] * BP)} bp '
                 f'(t {f1(f["t"])}, artı {f["arti"]}/{f["nd"]}, eski {f0(f["me"] * BP)} / yeni {f0(f["my"] * BP)}); 6 bp maliyet sonrası '
                 f'{f0(abs(f["m"]) * BP - 6)} bp')
    if len(yes) > 6: L.append(f"- … +{len(yes) - 6} 🟢 hücre daha JSON'da")
    bas = [f"{k} {ev} {KAD[b]}" for ev, k, b, o in yes if k in ZORUNLU and b != 3]
    L.append("Ön kayıtlı başarı (zorunlu 6'dan biri, |pay| ≥ %5 kovada ileri60 🟢): " + (
        "EVET → " + ", ".join(bas) if bas else "HAYIR → canlı not yalnız itmeyi yazar, kalıcılık 'kanıt yok (ara okuma)'."))
    L.append(f"JSON: {bayt} bayt; budama: {', '.join(obj['budama']['adim'])}"
             + (f"; düşen kurum: {', '.join(obj['budama']['dusen_kurum'])}" if obj["budama"]["dusen_kurum"] else ""))
    L += ["", "Eğitim amaçlıdır, yatırım tavsiyesi değildir."]
    eski = MD.read_text(encoding="utf-8") if MD.exists() else ""
    ust = eski.split(MARK)[0] if MARK in eski else \
        "# A2 — Gün içi kurum akışı → fiyat itmesi (doz-yanıt + kalıcılık)\n\n_(yorum bölümü; betik bu kısmı korur)_\n\n"
    metin = ust + "\n".join(L) + "\n"
    MD.write_text(metin, encoding="utf-8")
    return len(metin.splitlines())


def main():
    gun, gix, sd = yukle(); nd = len(gun)
    esk = np.array([g <= ESKI_SON for g in gun]); yen = np.array([g in YENI for g in gun])
    sec, sira, top = kurum_sec(sd)
    print(f"gun {nd}: {gun[0]}..{gun[-1]} (eski {esk.sum()}, yeni {yen.sum()}) | hisse-gun {len(sd)} | kod {len(sira)}")
    print("kurumlar (mr TL):", " ".join(f"{k}:{top.get(k, 0) / 1e9:.1f}" for k in sec))
    R = {}
    for ev, st in (("30", 1), ("70", 5)):
        sde = [s for s in sd if s["step"] == st]
        T = satirlar(sde, sec, gix); C, S = evren(T, sec, nd, esk, yen)
        R[ev] = {"T": T, "C": C, "S": S, "GY": genis_yogun(T, nd, esk, yen), "nh": len({s["hs"] for s in sde})}
        print(f"evren {ev}: {len(T['d'])} satir, {R[ev]['nh']} hisse, tamlik med {np.median(T['tam']):.3f} p90 "
              f"{np.percentile(T['tam'], 90):.3f}, gun basina satir {np.bincount(T['d'], minlength=nd).tolist()}")
    aile = [(ev, tr, ad) for ev in R for tr in ("al", "sat") for ad in GY_AD]
    okb = bh([R[ev]["GY"][tr][ad]["f60"]["p"] for ev, tr, ad in aile])
    for (ev, tr, ad), b in zip(aile, okb): R[ev]["GY"][tr][ad]["et"] = etiket(R[ev]["GY"][tr][ad]["f60"], bool(b))
    obj, bayt = json_yaz(R, sec, sira, gun)
    nsat = md_yaz(R, sec, top, gun, obj, bayt)
    for ev in R:
        say = {e: sum(o["et"] == e for o in R[ev]["C"].values()) for e in ("🟢", "🟡", "🔴")}
        print(f"[{ev}] hucre {say} | " + " ".join(f'{k}:{R[ev]["S"][k]["sinif"]}({R[ev]["S"][k]["esik"]}|{R[ev]["S"][k]["esik_sat"]})'
                                                  for k in ZORUNLU))
        print("   kesif t itme/t60 (evren-ort. cikarilmis): " + " ".join(
            f'{k}:{R[ev]["S"][k]["dm"]["itme"]["t"]:.1f}/{R[ev]["S"][k]["dm"]["f60"]["t"]:.1f}' for k in R[ev]["S"]))
        for tr in ("al", "sat"):
            o = R[ev]["GY"][tr]
            print(f"   {tr}: " + " ".join(f'{ad} n{o[ad]["n"]} f60 {o[ad]["f60"]["m"] * BP:+.1f}(t{o[ad]["f60"]["t"]:.1f}){o[ad]["et"]}'
                                          for ad in GY_AD))
    print(f"JSON {bayt} bayt, budama {obj['budama']} | md {nsat} satir")


if __name__ == "__main__":
    main()
