"""F1 - AKD30 alarm + teknik TEYIT -> AL/SAT (on kayit: _notlar/akd30/sinyal_0312/ON_KAYIT.md, aile F1). 03.12.2026.
Mekanizma: alarm yon soyler ama erken/gec; fiyat 1-15 dk yapiyla alarm yonunu teyit ederse katilim gercektir.
Akis: alarm m -> [m, m+W] icinde ilk teyit dakikasi mm (yalniz <=mm veri) -> giris mm+1 (sinyal_lab.islem).
Kontrol (G2): ALARMSIZ ikiz = ayni hisse, ayni yon, ayni faz (kesif/kasa) icinde BASKA gun, saat alarm dakikasi +-15,
  o hissede +-45 dk icinde alarm yok; ayni teyit + ayni cikis. Kasa 26.11-02.12 muhurlu: yalniz kesif kapisini gecen 1 aday,
  tek bakis. Yan cikti: veri/alarm_teknik.jsonl (her alarm: teknik + akis + 30/60/kapanis yonlu fazla getiri).
Kosu: python sinyal_f1.py   (sinyal_lab.py degistirilmez; LLM yok)
"""
from __future__ import annotations

import collections as C
import json
import math
import random
import statistics as st
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sinyal_lab as L  # noqa: E402

KASA0 = "2026-11-26"
VERI = Path("C:/dev/akd30/veri")
CIKTI_JSON = VERI / "sinyal_f1.json"
CIKTI_JSONL = VERI / "alarm_teknik.jsonl"
RAPOR = Path("C:/dev/_notlar/akd30/sinyal_0312/F1_RAPOR.md")

AILELER = ["T0", "T1", "T2", "T3", "T4", "T5", "T6"]   # T0 = teyitsiz (alarm aninda giris) referans
AILE_AD = {"T0": "teyitsiz (alarm m+1)", "T1": "VWAP dogru taraf 2 dk", "T2": "acilis araligi (15 dk) kirilimi",
           "T3": "5m+15m EMA hizasi", "T4": "XU30'a gore guc rs15 + rvol15>1,3", "T5": "onceki gun tepe/dip kirilimi",
           "T6": "bilesik >=3 (T1-T5)"}
WS = [15, 30, 45]
HEDEFLER = [1.5, 2.0]
UFUKLAR = [60, "kapanis", "T1", "T3"]
TARAF = {"AL": 1, "SAT": -1}
STOP_K, STOP_MIN, RVOL = 2.5, 25.0, 1.3
TWIN_N, TWIN_BOS, TWIN_KAY = 2, 45, 15
TARAMA_MAX = 60
NAN = float("nan")


# ---------------------------------------------------------------- onbellekler
_TK: dict = {}
_IS: dict = {}
_TEY: dict = {}


def tk(sd, m):
    k = (sd["hs"], sd["gun"], m)
    v = _TK.get(k)
    if v is None:
        v = L.teknik(sd, m) if m >= L.ACILIS else {}
        _TK[k] = v
    return v


def _g(o, k):
    v = o.get(k, NAN)
    return NAN if v is None else v


def kosul(sd, m, y, aile, rvol=RVOL) -> bool:
    if aile == "T0":
        return True
    o = tk(sd, m)
    if not o:
        return False

    def t1():
        a = tk(sd, m - 1)
        return _g(o, "vwap_bp") * y > 0 and bool(a) and _g(a, "vwap_bp") * y > 0

    def t2():
        return o.get("orb", 0) == y

    def t3():
        return o.get("ema5") == y and o.get("ema15") == y

    def t4():
        return _g(o, "rs15") * y > 0 and _g(o, "rvol15") > rvol

    def t5():
        return _g(o, "og_ust_bp") > 0 if y > 0 else _g(o, "og_alt_bp") < 0

    f = {"T1": t1, "T2": t2, "T3": t3, "T4": t4, "T5": t5}
    if aile in f:
        return bool(f[aile]())
    return sum(bool(g()) for g in f.values()) >= 3   # T6


def ilk_teyit(sd, a, aile, rvol=RVOL):
    """Alarm (ya da ikiz) m'den itibaren TARAMA_MAX dk icinde ilk teyit dakikasi (None: yok). Karar mm, giris mm+1."""
    k = (a["key"], aile, rvol)
    if k in _TEY:
        return _TEY[k]
    r = None
    son = min(a["m"] + TARAMA_MAX, L.SON_GIRIS - 1)
    for mm in range(a["m"], son + 1):
        if kosul(sd, mm, a["yon"], aile, rvol):
            r = mm
            break
    _TEY[k] = r
    return r


def stop_bp(sd, mm, k=STOP_K):
    oy = _g(tk(sd, mm), "oyn1")
    return max(STOP_MIN, k * oy) if oy == oy else STOP_MIN


def cikis_gun(hs, gun, ufuk):
    if ufuk not in ("T1", "T3"):
        return gun
    g = L.gunluk(hs)["g"]
    try:
        i = g.index(gun) + (1 if ufuk == "T1" else 3)
        return g[i] if i < len(g) else None
    except ValueError:
        return None


def islem_c(sd, mm, y, sb, hedef, ufuk):
    k = (sd["hs"], sd["gun"], mm, y, round(sb, 3), hedef, ufuk)
    if k not in _IS:
        _IS[k] = L.islem(sd, mm, y, sb, hedef, ufuk)
    return _IS[k]


# ---------------------------------------------------------------- olay kumeleri
def olaylar(P):
    """Islem yapilabilir alarmlar (panelde hisse) + alarmsiz ikizler; faz = kesif/kasa."""
    A = [a for a in L.alarmlar() if (a["hs"], a["gun"]) in P and a["m"] + 1 <= L.SON_GIRIS]
    for a in A:
        a["faz"] = "kasa" if a["gun"] >= KASA0 else "kesif"
        a["key"] = a["id"]
    am = C.defaultdict(list)
    for a in L.alarmlar():
        am[(a["hs"], a["gun"])].append(a["m"])
    gunler = L.gunler()
    I = []
    for a in A:
        rnd = random.Random("ikiz|" + a["id"])
        aday = [g for g in gunler if g != a["gun"] and (g >= KASA0) == (a["faz"] == "kasa") and (a["hs"], g) in P]
        rnd.shuffle(aday)
        k = 0
        for g in aday:
            m = min(L.SON_GIRIS - 2, max(L.ACILIS + 1, a["m"] + rnd.randint(-TWIN_KAY, TWIN_KAY)))
            if any(abs(m - x) <= TWIN_BOS for x in am.get((a["hs"], g), [])):
                continue
            if np.isnan(P[(a["hs"], g)]["P"][m]):
                continue
            b = dict(a, gun=g, m=m, ikiz=True, key=f"ikiz{k}|{a['id']}", kaynak=a["id"])
            I.append(b)
            k += 1
            if k >= TWIN_N:
                break
    return A, I


def islemler(P, olay, aile, W, hedef, ufuk, faz, stop_k=STOP_K, rvol=RVOL):
    """Teyitli islem listesi (ayni hisse-gun-yon'de acik pozisyon varken yeni giris yok)."""
    out = []
    for a in olay:
        if a["faz"] != faz:
            continue
        sd = P[(a["hs"], a["gun"])]
        mm = ilk_teyit(sd, a, aile, rvol)
        if mm is None or mm > a["m"] + W or mm + 1 > L.SON_GIRIS:
            continue
        cg = cikis_gun(a["hs"], a["gun"], ufuk)
        if cg is None or (faz == "kesif" and cg >= KASA0):
            continue   # kesif islemi kasa gunune tasmaz
        sb = stop_bp(sd, mm, stop_k)
        r = islem_c(sd, mm, a["yon"], sb, hedef, ufuk)
        if r is None:
            continue
        cik = mm + 1 + r["sure"] if r["neden"] in ("stop", "hedef", "iz", "zaman") else 10 ** 6
        out.append(dict(r, gun=a["gun"], hs=a["hs"], yon=a["yon"], tip=a["tip"], kurum=a["kurum"], m=a["m"],
                        karar=mm, giris_m=mm + 1, cik_m=cik, stop=sb, id=a["key"]))
    out.sort(key=lambda r: (r["gun"], r["hs"], r["giris_m"]))
    acik, sec = {}, []
    for r in out:
        k = (r["hs"], r["gun"], r["yon"])
        if r["giris_m"] <= acik.get(k, -1):
            continue
        acik[k] = r["cik_m"]
        sec.append(r)
    return sec


# ---------------------------------------------------------------- istatistik ekleri
def gun_ort(tr, alan="brut_bp"):
    by = C.defaultdict(list)
    for r in tr:
        by[r["gun"]].append(r[alan] - L.MALIYET)
    return [st.mean(v) for v in by.values()]


def fark_t(a, b, alan="brut_bp"):
    ga, gb = gun_ort(a, alan), gun_ort(b, alan)
    if len(ga) < 3 or len(gb) < 3:
        return None
    se = math.sqrt(st.variance(ga) / len(ga) + st.variance(gb) / len(gb))
    return round((st.mean(ga) - st.mean(gb)) / se, 2) if se > 0 else None


def top3_pay(tr):
    by = C.defaultdict(float)
    for r in tr:
        by[r["hs"]] += r["brut_bp"] - L.MALIYET
    tot = sum(by.values())
    if tot <= 0:
        return None
    return round(100 * sum(sorted(by.values(), reverse=True)[:3]) / tot)


def degerle(tr, ik):
    o = {"brut": L.ozet(tr, "brut_bp"), "fazla": L.ozet(tr, "fazla_bp"), "ikiz": L.ozet(ik, "brut_bp"),
         "ikiz_fazla": L.ozet(ik, "fazla_bp"), "top3": top3_pay(tr), "fark_t": fark_t(tr, ik)}
    b, i = o["brut"], o["ikiz"]
    o["ikiz_fark"] = round(b["net_bp"] - i["net_bp"], 1) if "net_bp" in b and "net_bp" in i else None
    if tr:
        o["R_ort"] = round(st.mean(r["R"] for r in tr), 3)
        o["neden"] = dict(C.Counter(r["neden"] for r in tr))
    return o


def kriterler(o, kt):
    b, f = o["brut"], o["fazla"]
    if "net_bp" not in b:
        return {"G3": False, "G4": False, "G6": False, "G2": False}
    return {"G2": (o["ikiz_fark"] or -1) > 0,
            "G3": (b["t_gun"] or 0) >= kt and b["n"] >= 30 and b["gun"] >= 10,
            "G4": b["net_bp"] > 0 and b["stres_bp"] >= 0,
            "G6": (b["y1"] or 0) > 0 and (b["y2"] or 0) > 0 and o["top3"] is not None and o["top3"] < 50
            and f.get("net_bp", -1) > 0}


# ---------------------------------------------------------------- otopsi
def rejim(sd):
    X = sd["X"][L.ACILIS: L.KAPANIS + 1]
    X = X[~np.isnan(X)]
    return int(np.sign(X[-1] - X[0])) if len(X) > 1 else 0


def otopsi(P, tr):
    sinif = C.defaultdict(list)
    for r in tr:
        sd = P[(r["hs"], r["gun"])]
        net = r["brut_bp"] - L.MALIYET
        if net > 0:
            s = "kazanan"
        elif r["mfe"] >= r["stop"]:
            s = "verdi_geri_aldi"
        elif r["neden"] == "stop":
            e = sd["P"][r["giris_m"]]
            sonra = sd["P"][r["cik_m"] + 1: L.KAPANIS + 1]
            sonra = sonra[~np.isnan(sonra)]
            iyi = (r["yon"] * 1e4 * (sonra / e - 1)).max() if len(sonra) else -1e9
            s = "stop_dar" if iyi >= r["stop"] else "hic_calismadi"
        elif r["mfe"] < 0.5 * r["stop"]:
            s = "hic_calismadi"
        else:
            s = "diger_kayip"
        r2 = dict(r, sinif=s, rejim_lehte=rejim(sd) * r["yon"] > 0, saat=r["giris_m"] // 60)
        sinif[s].append(r2)
    out = {}
    for s, v in sinif.items():
        out[s] = {"n": len(v), "net": round(st.mean(x["brut_bp"] - L.MALIYET for x in v), 1),
                  "mae": round(st.median(x["mae"] for x in v), 1), "mfe": round(st.median(x["mfe"] for x in v), 1),
                  "stop": round(st.median(x["stop"] for x in v), 1),
                  "gecikme": round(st.median(x["karar"] - x["m"] for x in v), 1),
                  "rejim_lehte_%": round(100 * sum(x["rejim_lehte"] for x in v) / len(v)),
                  "saat": dict(sorted(C.Counter(x["saat"] for x in v).items())),
                  "tip": dict(C.Counter(x["tip"] for x in v).most_common(4)),
                  "neden": dict(C.Counter(x["neden"] for x in v))}
    # rejim kirilimi (tum islemler)
    rj = {}
    for k, ad in ((True, "lehte"), (False, "aleyhte")):
        v = [r for s in sinif.values() for r in s if r["rejim_lehte"] == k]
        if v:
            rj[ad] = {"n": len(v), "net": round(st.mean(x["brut_bp"] - L.MALIYET for x in v), 1)}
    return {"sinif": out, "rejim": rj}


# ---------------------------------------------------------------- yan cikti
def _j(v):
    if isinstance(v, (np.floating, float)):
        return None if v != v else round(float(v), 4)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def _jd(v):
    """json default: numpy -> python."""
    if isinstance(v, np.bool_):
        return bool(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.floating):
        return None if v != v else float(v)
    return str(v)


def alarm_teknik(P):
    n = 0
    with CIKTI_JSONL.open("w", encoding="utf-8") as f:
        for a in L.alarmlar():
            r = {k: a[k] for k in ("id", "gun", "m", "hs", "yon", "tip", "kurum", "onem", "trend", "ilk")}
            r["an"] = f"{a['m'] // 60:02d}:{a['m'] % 60:02d}"
            r["kasa"] = a["gun"] >= KASA0
            sd = P.get((a["hs"], a["gun"]))
            r["panel"] = sd is not None
            if sd is not None:
                r["teknik"] = {k: _j(v) for k, v in tk(sd, a["m"]).items()}
                r["akis"] = {k: _j(v) for k, v in L.akis(sd, a["m"]).items()}
                for u, ad in ((30, "30"), (60, "60"), ("kapanis", "kap")):
                    x = L.islem(sd, a["m"], a["yon"], None, None, u)
                    r[f"fazla_{ad}"] = _j(x["fazla_bp"]) if x else None
                    r[f"brut_{ad}"] = _j(x["brut_bp"]) if x else None
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    return n


# ---------------------------------------------------------------- ana akis
def vad(v):
    return f"{v['aile']}|W{v['W']}|{v['taraf']}|{v['hedef']}R|{v['ufuk']}"


def main():
    t0 = time.time()
    P = L.panel()
    A, I = olaylar(P)
    print(f"alarm islenebilir {len(A)} (kesif {sum(a['faz'] == 'kesif' for a in A)}), ikiz {len(I)}")
    taraf_olay = {t: ([a for a in A if a["yon"] == y], [a for a in I if a["yon"] == y]) for t, y in TARAF.items()}

    # 1) kesif izgarasi
    V = []
    for aile in AILELER:
        for W in (WS if aile != "T0" else [0]):
            for taraf in TARAF:
                for hedef in HEDEFLER:
                    for ufuk in UFUKLAR:
                        aa, ii = taraf_olay[taraf]
                        tr = islemler(P, aa, aile, W, hedef, ufuk, "kesif")
                        ik = islemler(P, ii, aile, W, hedef, ufuk, "kesif")
                        v = {"aile": aile, "W": W, "taraf": taraf, "hedef": hedef, "ufuk": ufuk}
                        v.update(degerle(tr, ik))
                        v["_tr"] = tr
                        V.append(v)
        print(f"  {aile} bitti ({time.time() - t0:.0f} sn)")
    deneme_izgara = len(V)

    # 2) aday secimi: kesif kriterleri (G2,G3,G4,G6) -> en iyi t_gun; G8 plato sonra
    kt0 = L.kapi_t(deneme_izgara)
    for v in V:
        v["kr"] = kriterler(v, kt0)
        v["gecen"] = sum(v["kr"].values())

    def skor(v):
        return (v["gecen"], v["brut"].get("t_gun") or -99)

    aday_havuz = [v for v in V if v["aile"] != "T0"]
    aday = max(aday_havuz, key=skor)

    # 3) plato (G8): +-%25 komsular
    pl = []
    aa, ii = taraf_olay[aday["taraf"]]
    kom = [("W", round(aday["W"] * 0.75)), ("W", round(aday["W"] * 1.25)),
           ("stop_k", STOP_K * 0.75), ("stop_k", STOP_K * 1.25),
           ("hedef", aday["hedef"] * 0.75), ("hedef", aday["hedef"] * 1.25)]
    if aday["ufuk"] == 60:
        kom += [("ufuk", 45), ("ufuk", 75)]
    if aday["aile"] in ("T4", "T6"):
        kom += [("rvol", RVOL * 0.75), ("rvol", RVOL * 1.25)]
    for ad, deg in kom:
        p = {"W": aday["W"], "stop_k": STOP_K, "hedef": aday["hedef"], "ufuk": aday["ufuk"], "rvol": RVOL}
        p[ad] = deg
        tr = islemler(P, aa, aday["aile"], p["W"], p["hedef"], p["ufuk"], "kesif", p["stop_k"], p["rvol"])
        o = L.ozet(tr, "brut_bp")
        pl.append({"degisen": ad, "deger": deg, "n": o.get("n"), "net_bp": o.get("net_bp"), "t_gun": o.get("t_gun")})
    deneme = deneme_izgara + len(pl)
    kt = L.kapi_t(deneme)
    aday["kr"] = kriterler(aday, kt)
    isaret = (aday["brut"].get("net_bp") or 0) > 0
    g8 = all(((x["net_bp"] or 0) > 0) == isaret for x in pl) and isaret

    kapi = {"G1": (True, "karar mm'de <=mm veri (teknik/akis), giris mm+1; T1/T3 kesif islemi kasa gunune tasmaz"),
            "G2": (aday["kr"]["G2"], f"ikiz farki {aday['ikiz_fark']} bp (fark t {aday['fark_t']})"),
            "G3": (aday["kr"]["G3"], f"t_gun {aday['brut'].get('t_gun')} vs kapi {kt:.2f}; n {aday['brut'].get('n')}, gun {aday['brut'].get('gun')}"),
            "G4": (aday["kr"]["G4"], f"net {aday['brut'].get('net_bp')} bp, stres {aday['brut'].get('stres_bp')} bp, R ort {aday.get('R_ort')}"),
            "G5": (True, f"deneme {deneme} (izgara {deneme_izgara} + plato {len(pl)})"),
            "G6": (aday["kr"]["G6"], f"y1/y2 {aday['brut'].get('y1')}/{aday['brut'].get('y2')}, ilk3 hisse %{aday['top3']}, fazla net {aday['fazla'].get('net_bp')}"),
            "G8": (g8, "komsu net isaretleri: " + ", ".join(f"{x['degisen']}={x['deger']:g}:{x['net_bp']}" for x in pl))}
    kesif_gecti = all(kapi[g][0] for g in ("G1", "G2", "G3", "G4", "G5", "G6", "G8"))

    # 4) kasa: yalniz kesif kapisi gecerse, tek bakis
    kasa = None
    if kesif_gecti:
        tr = islemler(P, aa, aday["aile"], aday["W"], aday["hedef"], aday["ufuk"], "kasa")
        ik = islemler(P, ii, aday["aile"], aday["W"], aday["hedef"], aday["ufuk"], "kasa")
        kasa = degerle(tr, ik)
        g7 = (kasa["brut"].get("net_bp") or -1) > 0 and (kasa["fazla"].get("net_bp") or -1) > 0
        kapi["G7"] = (g7, f"kasa n {kasa['brut'].get('n')}, net {kasa['brut'].get('net_bp')}, fazla {kasa['fazla'].get('net_bp')}, t {kasa['brut'].get('t_gun')}")
    else:
        kapi["G7"] = (None, "kasa ACILMADI: kesif kapisi dustu, kasa muhurlu kaldi (baska aday icin saklandi)")

    if kesif_gecti and kapi["G7"][0]:
        hukum = "ILERI_TEST"
    elif kesif_gecti:
        hukum = "RED"   # kasada coktu
    else:
        b = aday["brut"]
        hukum = "BELIRSIZ" if (b.get("net_bp") or 0) > 0 and (b.get("t_gun") or 0) >= 2 and aday["kr"]["G2"] else "RED"

    # 5) kirilimlar + otopsi (aday, kesif)
    tr = aday["_tr"]
    tip_k = {}
    for tp in sorted({r["tip"] for r in tr}):
        x = [r for r in tr if r["tip"] == tp]
        o = L.ozet(x, "brut_bp")
        tip_k[tp] = {"n": len(x), "net_bp": o.get("net_bp", round(st.mean(r["brut_bp"] - 10 for r in x), 1)),
                     "t_gun": o.get("t_gun"), "fazla": L.ozet(x, "fazla_bp").get("net_bp")}
    ot = otopsi(P, tr)
    # aile ozeti: her aile x taraf en iyi t
    aile_en = {}
    for v in V:
        k = f"{v['aile']}|{v['taraf']}"
        if k not in aile_en or (v["brut"].get("t_gun") or -99) > (aile_en[k]["brut"].get("t_gun") or -99):
            aile_en[k] = v
    # teyit orani (kesif, W=45)
    tey = {}
    for aile in AILELER:
        for taraf, (aa_, _) in taraf_olay.items():
            ks = [a for a in aa_ if a["faz"] == "kesif"]
            ok = [ilk_teyit(P[(a["hs"], a["gun"])], a, aile) for a in ks]
            ok2 = [x - a["m"] for x, a in zip(ok, ks) if x is not None and x <= a["m"] + 45]
            tey[f"{aile}|{taraf}"] = {"alarm": len(ks), "teyit_%": round(100 * len(ok2) / max(1, len(ks))),
                                      "gecikme_medyan": st.median(ok2) if ok2 else None}

    # 6) yan cikti
    n_jsonl = alarm_teknik(P)

    sonuc = {"tarih": "2026-12-03", "kesif": f"{L.gunler()[0]}..2026-11-25", "kasa": f"{KASA0}..{L.gunler()[-1]}",
             "deneme": deneme, "kapi_t": round(kt, 3), "alarm": len(A), "ikiz": len(I),
             "aday": {k: aday.get(k) for k in ("aile", "W", "taraf", "hedef", "ufuk", "brut", "fazla", "ikiz", "ikiz_fazla",
                                           "ikiz_fark", "fark_t", "top3", "R_ort", "neden")},
             "kapi": {k: {"ok": v[0], "not": v[1]} for k, v in kapi.items()}, "kasa_sonuc": kasa, "hukum": hukum,
             "plato": pl, "tip": tip_k, "otopsi": ot, "teyit_orani": tey, "alarm_teknik_satir": n_jsonl,
             "varyantlar": [{k: v[k] for k in ("aile", "W", "taraf", "hedef", "ufuk", "brut", "fazla", "ikiz",
                                                "ikiz_fark", "fark_t", "top3", "gecen")} for v in V]}
    CIKTI_JSON.write_text(json.dumps(sonuc, ensure_ascii=False, indent=1, default=_jd), encoding="utf-8")
    rapor(sonuc, V, aile_en)
    print(f"aday {vad(aday)} | brut {aday['brut']} | ikiz fark {aday['ikiz_fark']} | hukum {hukum} | deneme {deneme} "
          f"| jsonl {n_jsonl} | {time.time() - t0:.0f} sn")


def satir(v):
    b, f = v["brut"], v["fazla"]
    if "net_bp" not in b:
        return f"| {vad(v)} | {b.get('n')} | - | - | - | - | - | - | - | - | - | - |"
    return (f"| {vad(v)} | {b['n']} | {b['gun']} | {b['net_bp']} | {b['t_gun']} | {b['isabet']} | {b['pf']} | "
            f"{b['y1']}/{b['y2']} | {b['stres_bp']} | {f.get('net_bp')} | {v['ikiz'].get('net_bp')} | {v['ikiz_fark']} |")


BASLIK = ("| varyant (aile/W/taraf/hedef/ufuk) | n | gun | net bp | t_gun | isabet % | PF | y1/y2 | stres | fazla net | ikiz net | ikiz farki |\n"
          "|---|---|---|---|---|---|---|---|---|---|---|---|")


def _d(x):
    return json.dumps(x, ensure_ascii=False, default=_jd)


NOT_0312 = """## Okuma (03.12 kosusu; elle yazildi, sayilar yukaridaki tablolardan)
- Teyit "beklemek" pratikte filtre: medyan teyit gecikmesi cogu ailede 0 dk -> alarm aninda fiyat zaten alarm yonunde
  (akis eszamanli, ON_KAYIT'taki bilgiyle tutarli). Bekleyen giris yeni bilgi uretmiyor.
- Gun ici ufuklar (60 dk, kapanis): taraf x ufuk hucrelerinin en iyisi bile net en cok +2,3 bp, t en cok 0,72; AL tarafinda
  teyitli giris net -10..-14 bp, t -4,3 (T3 60 dk, T5 kapanis): bu kalan tamamen maliyet - brut ~0 (ters cevirmek de maliyeti yemez).
- Pozitif gorunen tek kume T1/T3 gece ufku: y1 + / y2 -, XU030 gun yonu lehte +30,9 bp / aleyhte -21,4 bp, ilk 3 hisse
  karin %116'si -> piyasa rejimi + yogunlasma, alarm kenari degil (fazla net +3,5, t 0,32).
- Ikiz farki cogu varyantta + (aday +19,6 bp, fark t 1,64): alarmli tetik alarmsiz ikizinden biraz iyi ama ikizin kendisi
  negatif; fark kapiya yakin degil. ani_alis alt kumesi (n 24, +137 bp, t 1,72) kucuk ve yogun: yalniz "izleme".
- Stop medyani 25 bp = taban (2,5 x oyn1 nadiren asar): kaybedenlerin %42'si 'stop dar' (sonra 1R gitti). Gece ufkunda gun ici
  25 bp stop yapisal olarak dar; ders olarak yazildi, burada ayar aranmadi (deneme sisirmemek icin).
- Kasa acilmadi -> 26.11-02.12 muhurlu kaldi; F2/F3 adaylari icin temiz.

**Tek satir hukum: RED** - alarm + teknik teyit maliyeti asmiyor (en iyi t 0,72, kapi 3,12, deneme 310); canli motorda alarm
"izleme" olarak kalir, AL/SAT bagirmaz.
"""


def rapor(s, V, aile_en):
    a = s["aday"]
    L_ = ["# F1 RAPOR - AKD30 alarm + teknik teyit -> AL/SAT (03.12.2026)",
          "",
          f"Uretim: `python C:\\dev\\akd30\\araclar\\sinyal_f1.py` (kendiliginden yazar; elle not en altta). Ham: `veri/sinyal_f1.json`, yan cikti `veri/alarm_teknik.jsonl` ({s['alarm_teknik_satir']} satir).",
          "",
          f"## Hukum: **{s['hukum']}**",
          "",
          f"- Kesif {s['kesif']} (17 gun; 17.11 disli; T3 ufkunda son 3 gunun cikisi kasaya tastigi icin 14 gun), kasa {s['kasa']} muhurlu. Islenebilir alarm {s['alarm']} (PIYASA alarmlari panelde yok, disli), alarmsiz ikiz {s['ikiz']}.",
          f"- Deneme {s['deneme']} -> kapi t {s['kapi_t']}. Teyit: alarm m'den sonra [m, m+W] icinde ilk teyit dakikasi mm, giris mm+1. Stop max(25 bp, 2,5 x oyn1(mm)), hedef 1,5R/2R, ufuk 60 dk / kapanis / T1 / T3 (gun ici stop-hedef gecerli).",
          f"- Ayni hisse-gun-yonde acik pozisyon varken yeni giris yok. Kesifte T1/T3 cikisi kasa gunune tasan islem atildi.",
          "",
          "## Teyit aileleri",
          "", "| kod | tanim | AL teyit % (W45) / gecikme dk | SAT teyit % / gecikme |", "|---|---|---|---|"]
    for k in AILELER:
        ta, ts = s["teyit_orani"][f"{k}|AL"], s["teyit_orani"][f"{k}|SAT"]
        L_.append(f"| {k} | {AILE_AD[k]} | {ta['teyit_%']} / {ta['gecikme_medyan']} | {ts['teyit_%']} / {ts['gecikme_medyan']} |")
    L_ += ["", "## Aile x taraf en iyi varyant (kesif, t_gun'a gore)", "", BASLIK]
    for k in sorted(aile_en):
        L_.append(satir(aile_en[k]))
    L_ += ["", "## En yuksek t_gun 15 varyant (kesif)", "", BASLIK]
    for v in sorted(V, key=lambda v: -(v["brut"].get("t_gun") or -99))[:15]:
        L_.append(satir(v))
    L_ += ["", "## En dusuk t_gun 5 varyant (ters yon isareti)", "", BASLIK]
    for v in sorted(V, key=lambda v: (v["brut"].get("t_gun") or 99))[:5]:
        L_.append(satir(v))
    L_ += ["", f"## Aday: {a['aile']} {AILE_AD[a['aile']]} | W {a['W']} | {a['taraf']} | hedef {a['hedef']}R | ufuk {a['ufuk']}", "",
           f"- brut: {_d(a['brut'])}", f"- fazla (XU030'a gore): {_d(a['fazla'])}", f"- ikiz brut: {_d(a['ikiz'])}",
           f"- ikiz fazla: {_d(a['ikiz_fazla'])}", f"- ikiz farki {a['ikiz_fark']} bp (gun kumeli fark t {a['fark_t']}); ilk 3 hisse kar payi %{a['top3']}; R ort {a['R_ort']}; cikis nedenleri {a['neden']}",
           "", "### Kapi G1-G8", "", "| kapi | sonuc | ayrinti |", "|---|---|---|"]
    for g in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8"):
        k = s["kapi"][g]
        L_.append(f"| {g} | {'OK' if k['ok'] else ('-' if k['ok'] is None else 'X')} | {k['not']} |")
    L_ += ["", "### Kasa", "", f"- {s['kapi']['G7']['not']}"]
    if s["kasa_sonuc"]:
        L_ += [f"- kasa brut {_d(s['kasa_sonuc']['brut'])}", f"- kasa ikiz {_d(s['kasa_sonuc']['ikiz'])}"]
    L_ += ["", "### Alarm tipi kirilimi (aday, kesif)", "", "| tip | n | net bp | t_gun | fazla net |", "|---|---|---|---|---|"]
    for tp, x in s["tip"].items():
        L_.append(f"| {tp} | {x['n']} | {x['net_bp']} | {x['t_gun']} | {x['fazla']} |")
    L_ += ["", "### Otopsi (aday, kesif islemleri)", "",
           "| sinif | n | net bp | MAE med | MFE med | stop med | teyit gecikme dk | XU30 rejim lehte % | saat | tip | neden |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for sn, x in sorted(s["otopsi"]["sinif"].items(), key=lambda kv: -kv[1]["n"]):
        L_.append(f"| {sn} | {x['n']} | {x['net']} | {x['mae']} | {x['mfe']} | {x['stop']} | {x['gecikme']} | {x['rejim_lehte_%']} | {x['saat']} | {x['tip']} | {x['neden']} |")
    L_ += ["", f"- XU030 gun yonu rejimi: {_d(s['otopsi']['rejim'])}", "", "### Plato (G8, +-%25)", "",
           "| degisen | deger | n | net bp | t_gun |", "|---|---|---|---|---|"]
    for x in s["plato"]:
        L_.append(f"| {x['degisen']} | {x['deger']:g} | {x['n']} | {x['net_bp']} | {x['t_gun']} |")
    L_ += ["", NOT_0312]
    RAPOR.write_text("\n".join(L_) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
