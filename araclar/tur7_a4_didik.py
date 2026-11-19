"""Tur 7 A4 (19.11.2026): akd30 canlı sinyal tiplerinin didik karnesi + hüküm (KORU / SESSİZ / TERS / FİLTRE).

Ön kayıt (testten ÖNCE yazıldı, tanımlar oradan): C:/dev/_notlar/akd30/tur7_1911/A4_KAYIT.md
Kaynak: karne arşivi (= akd30_karne.puanla çıktısı); 19.11 için akd30_karne.alarmlari_oku + puanla tazeleme; ozet() kontrolü.
Yalnız OKUR: karne arşivine / pano dosyalarına yazmaz. multiprocessing yok.
Çıktı: A4_tip_hukum.json + A4_SINYAL_DIDIK.md (işaretçi satırının ALTI her koşuda yeniden yazılır; ÜSTÜ elle anlatı, korunur).
Koş:  C:/dev/takas-analiz/.venv/Scripts/python.exe tur7_a4_didik.py   (cwd C:/dev/akd30/araclar)
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_karne as K  # noqa: E402
import bt1511_dakika_veri as DV  # noqa: E402
import bt1511_gunluk as BG  # noqa: E402

NOT = Path("C:/dev/_notlar/akd30/tur7_1911")
MD, JS = NOT / "A4_SINYAL_DIDIK.md", NOT / "A4_tip_hukum.json"
ISARET = "<!-- A4 OTOMATIK: tur7_a4_didik.py bu satirin altini her kosuda yeniden yazar -->"
DISARI = {"2026-11-17"}
DELIK_GUN, DELIK_A, DELIK_B = "2026-11-16", 760, 883
W = 15
YENI = {"2026-11-18", "2026-11-19"}
SEC_SON = "2026-11-13"
DOG = {"2026-11-16", "2026-11-18", "2026-11-19"}
TAZE = "2026-11-19"
MAL = 6.0
UF = (15, 30, 60)
FILTRE = ("a", "b1", "b2", "b3", "c", "d", "d2")
F_AD = {"a": "endeks yönü", "b1": "saat 10-11", "b2": "saat 11-14", "b3": "saat 14-18", "c": "hacim hızı≥2",
        "d": "MLB dün≥%2", "d2": "MLB dün yön uyumlu"}
KRE = re.compile(r"-ta-(K\d+)-")


def _ak(r: dict) -> tuple:
    return (r.get("an"), r.get("tip"), r.get("hisse"), r.get("kurum") or "")


def s(x, f="+.1f") -> str:
    return "–" if x is None else format(x, f).replace(".", ",")


def pc(x) -> str:
    return "–" if x is None else f"%{x:.0f}"


# ---------------------------------------------------------------- satırlar (karne puanla çıktısından)
def satir(r: dict, src: dict, gun: str, pop: str, kmap: dict) -> dict:
    d0 = K.dk(r["an"])
    yon = {"yukari": 1, "asagi": -1}.get(src.get("yon"))
    kk = None
    if r.get("tip") in K.TA_TIP:
        m = KRE.search(r.get("id") or "") or KRE.search(src.get("id") or "")
        kk = m.group(1) if m else kmap.get(_ak(r))
    o = {"gun": gun, "an": r["an"], "d": d0, "tip": r.get("tip"), "hisse": r.get("hisse") or "",
         "kurum": r.get("kurum") or "", "kyn": r.get("kyn") or "durum", "rp": int(r.get("rp") or 0), "yon": yon,
         "trend": src.get("trend"), "K": kk, "pop": pop, "u": {}}
    if yon is None:
        return o
    for u in UF:
        x = (src.get("u") or {}).get(str(u)) or {}
        if x.get("durum") not in ("tamam", "son_fiyat") or x.get("getiri") is None:
            continue
        if gun == DELIK_GUN and d0 - W <= DELIK_B and d0 + u >= DELIK_A:
            continue
        fz = x.get("fazla")
        if fz is None and r.get("tip") == "piyasa_donusu":
            fz = x["getiri"]          # ölçü XU030'un kendisi
        isa = None if x["getiri"] == 0 else bool(x["isabet"])
        isf = None if fz is None or fz == 0 else (fz * yon > 0)
        o["u"][u] = (isa, isf, None if fz is None else fz * yon * 100)
    return o


def yukle():
    rows, kontrol, fd19 = [], {}, {}
    for p in sorted(K.ARSIV.glob("*.json")):
        gun = p.stem
        if gun in DISARI:
            continue
        son = (K._oku(p) or {}).get("sonuclar") or []
        kmap = {}
        for a in K._olay_alarmlari(gun):
            if (a.get("ta") or {}).get("kural"):
                kmap[_ak(a)] = a["ta"]["kural"]
        if gun == TAZE:
            fd19 = K._oku(K.ANLIK / gun / "fiyat_1dk.json") or {}
            al, kay = K.alarmlari_oku(gun)
            for a in al:
                if (a.get("ta") or {}).get("kural"):
                    kmap.setdefault(_ak(a), a["ta"]["kural"])
            taze, _ = K.puanla(gun, al, fd19.get("f", {}), fd19.get("onceki"))
            oa, ot = K.ozet(son)["30"]["genel"], K.ozet(taze)["30"]["genel"]
            kontrol = {"arsiv_n": len(son), "arsiv_isabet": [oa.get("isabet"), oa.get("n_puan")],
                       "taze_n": len(taze), "taze_isabet": [ot.get("isabet"), ot.get("n_puan")], "kaynak": kay,
                       "fark": [" ".join(map(str, k)) for k in sorted(set(map(_ak, taze)) - set(map(_ak, son)))][:6]}
            grp: dict = {}   # alarm_durum'da aynı _anahtar'a düşen farklı alarmlar (karne tekillemesi birini atar)
            for a in (K._oku(K.PANO / "alarm_durum.json") or {}).get("alarmlar") or []:
                m = KRE.search(a.get("id") or "")
                grp.setdefault(_ak(a), []).append(m.group(1) if m else str(a.get("id"))[-14:])
            kontrol["cift"] = [f"{k[0]} {k[1]} {k[2]} {k[3]}: {'+'.join(v)}" for k, v in grp.items() if len(v) > 1]
            kept = {_ak(r): r.get("id") for r in taze}
            dus = [a for a in (K._oku(K.PANO / "alarm_durum.json") or {}).get("alarmlar") or []
                   if _ak(a) in kept and a.get("id") != kept[_ak(a)]]
            if dus:   # duyarlılık: tekillemenin attığı görünen alarmlar, aynı puanla ile (ana nüfusa KATILMAZ)
                ek, _ = K.puanla(gun, [dict(a, kyn="durum", rp=0) for a in dus], fd19.get("f", {}), fd19.get("onceki"))
                for r in ek:
                    rows.append(dict(satir(r, r, gun, "gor_ek", kmap), ikiz=False))
            son = taze
        olay = {_ak(r): r for r in son if r.get("kyn") == K.KYN_OLAY}
        gk = {_ak(r) for r in son if r.get("kyn") != K.KYN_OLAY}
        for r in son:                      # GÖRÜNEN: yönsüz log satırı, aynı alarmın olay ikiziyle puanlanır
            if r.get("kyn") == K.KYN_OLAY:
                continue
            ikiz = bool(not r.get("yon") and (olay.get(_ak(r)) or {}).get("yon"))
            o = satir(r, olay[_ak(r)] if ikiz else r, gun, "gor", kmap)
            o["ikiz"] = ikiz
            rows.append(o)
        for r in son:                      # ÜRETİLEN: karne ozet() 'uretilen' tanımı
            if r.get("kyn") == K.KYN_OLAY or _ak(r) not in olay:
                o = satir(r, r, gun, "uret", kmap)
                o["yalniz"] = r.get("kyn") == K.KYN_OLAY and _ak(r) not in gk   # ekrana hiç girmemiş
                rows.append(o)
    return rows, kontrol, fd19


# ---------------------------------------------------------------- filtre öznitelikleri (yalnız alarm anına kadar)
def _son_sonlu(a, g: int, tol: int):
    for i in range(g, max(g - tol, 0) - 1, -1):
        if i < len(a) and np.isfinite(a[i]):
            return float(a[i])
    return None


def ozellik(rows: list[dict]) -> dict:
    V = DV.kur()
    idx = {(e["hs"], e["gun"]): e for e in V["sd"]}
    X: dict = {}
    for e in V["sd"]:
        X.setdefault(e["gun"], e["X"])
    akd, _ = BG.yukle()
    akd = akd[pd.to_datetime(akd.tarih) >= pd.Timestamp("2026-10-20")].copy()
    akd["g"] = pd.to_datetime(akd.tarih).dt.strftime("%Y-%m-%d")
    fiy = akd.maliyet.where(akd.maliyet > 0)
    yed = akd.islem_tl / akd.islem_lot.replace(0, np.nan)
    akd["net_tl"] = akd.net_lot * fiy.fillna(yed).fillna(0)                      # BG.panel ile aynı
    akd["pay"] = akd.net_tl / (akd.groupby(["g", "hisse"]).islem_tl.transform("sum") / 2)
    var = set(zip(akd.g, akd.hisse))
    akd_g = sorted(set(akd.g))
    mlb = {(g, h): float(p) for g, h, p in akd.loc[akd.kurum == "MLB", ["g", "hisse", "pay"]].itertuples(index=False)}
    dvg = list(V["gunler"])

    def onceki(g):
        if g in dvg and dvg.index(g) > 0:
            b = dvg[dvg.index(g) - 1]
        else:
            k = [x for x in akd_g if x < g]
            b = k[-1] if k else None
        return b if b in akd_g else None

    harita = {g: onceki(g) for g in sorted({r["gun"] for r in rows})}
    for r in rows:
        f = {k: False for k in FILTRE}
        r["xd"] = r["vel"] = r["mlb"] = None
        d0, g, yon = r["d"], r["gun"], r["yon"]
        f["b1"], f["b2"], f["b3"] = 600 <= d0 < 660, 660 <= d0 < 840, 840 <= d0 < 1080
        if yon is not None:
            x = X.get(g)
            if x is not None:
                x0 = next((float(x[i]) for i in range(600, 631) if np.isfinite(x[i])), None)
                xa = _son_sonlu(x, d0, 5)
                if x0 and xa and xa != x0:
                    r["xd"] = 1 if xa > x0 else -1
                    f["a"] = r["xd"] == yon
            e = idx.get((r["hisse"], g))
            if e is not None and d0 >= 615:
                tol = 5 if e["step"] == 1 else 10
                h1, h0 = _son_sonlu(e["H"], d0, tol), _son_sonlu(e["H"], d0 - 15, tol)
                if h1 and h0 is not None and h1 > 0:
                    r["vel"] = (h1 - h0) / (h1 * 15 / (d0 - 600))
                    f["c"] = r["vel"] >= 2
            og = harita.get(g)
            if og and (og, r["hisse"]) in var:
                pay = mlb.get((og, r["hisse"]), 0.0)
                r["mlb"] = pay
                f["d"] = pay >= 0.02
                f["d2"] = pay >= 0.02 if yon > 0 else pay <= -0.02
        r["f"] = f
    return {"onceki": harita, "X": X}


# ---------------------------------------------------------------- istatistik (gün kümeli)
def _p(t: float, df: int) -> float:
    try:
        from scipy import stats
        return float(2 * stats.t.sf(abs(t), df))
    except Exception:  # noqa: BLE001
        return float(math.erfc(abs(t) / math.sqrt(2)))


def ist(rows: list[dict], u: int = 30) -> dict:
    v = [(r["gun"],) + r["u"][u] for r in rows if u in r["u"]]
    o = {"n": len(v), "gun": len({x[0] for x in v}), "isabet": None, "isabet_k": 0, "isabet_n": 0, "isabet_fz": None,
         "fz": None, "havuz": None, "t": None, "p": None, "arti": 0, "kg": 0}
    if not v:
        return o
    isa = [x[1] for x in v if x[1] is not None]
    isf = [x[2] for x in v if x[2] is not None]
    fzl = [x[3] for x in v if x[3] is not None]
    gm: dict = {}
    for g, _, _, f in v:
        if f is not None:
            gm.setdefault(g, []).append(f)
    m = [sum(a) / len(a) for a in gm.values()]
    o.update(isabet=round(100 * sum(isa) / len(isa), 1) if isa else None, isabet_k=sum(isa), isabet_n=len(isa),
             isabet_fz=round(100 * sum(isf) / len(isf), 1) if isf else None,
             fz=round(sum(m) / len(m), 1) if m else None, havuz=round(sum(fzl) / len(fzl), 1) if fzl else None,
             arti=sum(1 for x in m if x > 0), kg=len(m))
    if len(m) >= 3:
        sd = float(np.std(m, ddof=1))
        if sd > 0:
            t = (sum(m) / len(m)) / (sd / math.sqrt(len(m)))
            o["t"], o["p"] = round(t, 2), _p(t, len(m) - 1)
    return o


def filtre_sec(rs: list[dict]) -> dict:
    sec = [r for r in rs if r["gun"] <= SEC_SON]
    dog = [r for r in rs if r["gun"] in DOG]
    a_sec = ist(sec)
    izgara, aday = {}, []
    for f in FILTRE:
        x = ist([r for r in sec if r["f"][f]])
        izgara[f] = [x["fz"], x["n"]]
        if (x["n"] >= 8 and x["gun"] >= 3 and x["fz"] is not None and a_sec["fz"] is not None
                and x["fz"] - a_sec["fz"] >= 5 and x["fz"] > MAL):
            aday.append((x["fz"], f, x))
    o = {"sec_tum": [a_sec["fz"], a_sec["n"]], "izgara": izgara, "secilen": None, "gecti": False}
    if not aday:
        return o
    fz, f, x = max(aday)
    a, b = ist(dog), ist([r for r in dog if r["f"][f]])
    o.update(secilen=f, sec_suz=[x["fz"], x["n"]], dog_tum=[a["fz"], a["n"]], dog_suz=[b["fz"], b["n"]],
             dog_arti=f"{b['arti']}/{b['kg']}",
             gecti=bool(b["n"] >= 5 and b["fz"] is not None and a["fz"] is not None and b["fz"] > a["fz"]
                        and b["fz"] - MAL > 0))
    return o


def kosullar(T: dict, E: dict, Y: dict) -> tuple[dict, dict]:
    t, fz, n = T["t"], T["fz"], T["n"]
    koru = {"n≥20": n >= 20, "t≥2,5": t is not None and t >= 2.5,
            "artı gün≥%70": T["kg"] > 0 and T["arti"] / T["kg"] >= 0.7,
            "eski>0": E["fz"] is not None and E["fz"] > 0,
            "yeni>0 (n≥3)": Y["n"] >= 3 and Y["fz"] is not None and Y["fz"] > 0,
            "fz−6>0": fz is not None and fz - MAL > 0}
    ters = {"n≥20": n >= 20, "isa30≤%40": T["isabet"] is not None and T["isabet"] <= 40,
            "t≤−2": t is not None and t <= -2, "−fz−6>0": fz is not None and -fz - MAL > 0,
            "yeni<0 (n≥3)": Y["n"] >= 3 and Y["fz"] is not None and Y["fz"] < 0}
    return koru, ters


def birim_hesap(rs: list[dict]) -> dict:
    T, E, Y = ist(rs), ist([r for r in rs if r["gun"] not in YENI]), ist([r for r in rs if r["gun"] in YENI])
    fs = filtre_sec(rs)
    koru, ters = kosullar(T, E, Y)
    if all(ters.values()):
        h = "TERS"
    elif all(koru.values()):
        h = "KORU"
    elif fs["gecti"]:
        h = "FİLTRE"
    else:
        h = "SESSİZ"
    ksz = [k for k, v in koru.items() if not v]
    tsz = [k for k, v in ters.items() if not v]
    if fs["secilen"]:
        ft = (f"filtre {fs['secilen']} ({F_AD[fs['secilen']]}): SEÇ {s(fs['sec_tum'][0])}→{s(fs['sec_suz'][0])} bp "
              f"(n {fs['sec_suz'][1]}) · DOĞ {s(fs['dog_tum'][0])}→{s(fs['dog_suz'][0])} bp (n {fs['dog_suz'][1]}, "
              f"artı {fs['dog_arti']}) → {'geçti' if fs['gecti'] else 'geçmedi'}")
    else:
        ft = "filtre: SEÇ'te ön kayıtlı eşiği geçen aday yok"
    neden = (f"n {T['n']}/{T['gun']} gün · isa30 {pc(T['isabet'])} · fz30 {s(T['fz'])} bp (t {s(T['t'], '+.2f')}, "
             f"artı {T['arti']}/{T['kg']}) · eski {s(E['fz'])} (n {E['n']}) / yeni {s(Y['fz'])} (n {Y['n']}) · "
             f"KORU ✗ {', '.join(ksz) if ksz else '-'} · TERS ✗ {', '.join(tsz) if tsz else '-'} · {ft}")
    if h == "FİLTRE":
        once, sonra, donem = fs["dog_tum"][0], fs["dog_suz"][0], "DOĞ 16.11 deliksiz+18-19.11"
    else:
        once = T["fz"]
        sonra = T["fz"] if h == "KORU" else (None if T["fz"] is None else -T["fz"]) if h == "TERS" else None
        donem = "02-19.11 (17.11 ve 16.11 deliği hariç)"
    return {"T": T, "E": E, "Y": Y, "u15": ist(rs, 15), "u60": ist(rs, 60), "C": ist([r for r in rs if not r["rp"]]),
            "fs": fs, "hukum": h, "neden": neden, "once": once, "sonra": sonra, "donem": donem,
            "bagirir": h == "KORU" and (T["isabet"] or 0) >= 70, "yonsuz": sum(1 for r in rs if r["yon"] is None)}


# ---------------------------------------------------------------- 19.11 teşhis
def kirilim(ad: str, rs: list[dict]) -> str:
    x = ist(rs)
    sc = [r for r in rs if 30 in r["u"]]
    up, dn = sum(1 for r in sc if r["yon"] == 1), sum(1 for r in sc if r["yon"] == -1)
    isf = [r["u"][30][1] for r in sc if r["u"][30][1] is not None]
    top = sum(r["u"][30][2] for r in sc if r["u"][30][2] is not None)
    return (f"| {ad} | {x['n']} | {up}/{dn} | {x['isabet_k']}/{x['isabet_n']} {pc(x['isabet'])} | "
            f"{sum(isf)}/{len(isf)} {pc(x['isabet_fz'])} | {s(x['havuz'])} | {s(top, '+.0f')} |")


def main() -> None:
    rows, kontrol, fd19 = yukle()
    oz = ozellik(rows)
    gor = [r for r in rows if r["pop"] == "gor"]
    uret = [r for r in rows if r["pop"] == "uret"]
    birim: dict = {}
    for r in gor:
        birim.setdefault(r["tip"], []).append(r)
        if r["tip"] == "ta_akd":
            birim.setdefault(f"ta_akd|{r['K'] or 'K?'}", []).append(r)
    B = {k: birim_hesap(v) for k, v in sorted(birim.items())}
    ad = [k for k in B if B[k]["T"]["p"] is not None]
    for k, q in zip(ad, K.bh([B[k]["T"]["p"] for k in ad])):
        B[k]["q"] = round(q, 3)
    ek = [r for r in rows if r["pop"] == "gor_ek" and r["tip"] == "ta_akd"]
    duy = [" · ".join(f"{r['an']} {r['hisse']} {r['K']} {'↑' if r['yon'] == 1 else '↓' if r['yon'] == -1 else '?'} "
                      f"fz30 {s((r['u'].get(30) or (None, None, None))[2])}" for r in ek)] if ek else []
    for k in (["ta_akd"] + sorted({f"ta_akd|{r['K'] or 'K?'}" for r in ek})) if ek else []:
        rs2 = birim.get(k, []) + [r for r in ek if k == "ta_akd" or k == f"ta_akd|{r['K'] or 'K?'}"]
        b2, b1 = birim_hesap(rs2), B[k]
        fs2 = b2["fs"]
        duy.append(f"{k}: {b1['hukum']}→{b2['hukum']} · n {b1['T']['n']}→{b2['T']['n']} · fz30 {s(b1['T']['fz'])}→"
                   f"{s(b2['T']['fz'])} bp · " + (f"filtre {fs2['secilen']}: DOĞ {s(fs2['dog_tum'][0])}→{s(fs2['dog_suz'][0])} "
                   f"(n {fs2['dog_suz'][1]}) {'geçti' if fs2['gecti'] else 'geçmedi'}" if fs2["secilen"] else "filtre yok"))
    U: dict = {}
    for r in uret:
        if r["tip"] in K.TA_TIP:
            U.setdefault(r["tip"], []).append(r)
            if r["tip"] == "ta_akd":
                U.setdefault(f"ta_akd|{r['K'] or 'K?'}", []).append(r)
    UO = {k: ist(v) for k, v in U.items()}
    YO = ist([r for r in uret if r.get("yalniz") and r["tip"] == "ta_akd"])
    n_ikiz = sum(1 for r in gor if r.get("ikiz") and 30 in r["u"])
    n_delik = sum(1 for r in gor if r["gun"] == DELIK_GUN and r["yon"] and 30 not in r["u"]
                  and r["d"] - W <= DELIK_B and r["d"] + 30 >= DELIK_A)

    # ---------------- JSON
    J = {}
    for k, b in B.items():
        T = b["T"]
        J[k] = {"n": T["n"], "gun": T["gun"], "isabet30": T["isabet"], "fz30_bp": T["fz"], "t": T["t"],
                "q": b.get("q"), "hukum": b["hukum"], "bagirir": b["bagirir"],
                "filtre": (f"{b['fs']['secilen']} ({F_AD[b['fs']['secilen']]}) "
                           f"{'geçti' if b['fs']['gecti'] else 'geçmedi'}") if b["fs"]["secilen"] else None,
                "once_bp": b["once"], "sonra_bp": b["sonra"], "olcu_donemi": b["donem"],
                "isabet15": b["u15"]["isabet"], "isabet60": b["u60"]["isabet"], "fz15_bp": b["u15"]["fz"],
                "fz60_bp": b["u60"]["fz"], "isabet30_fazla": T["isabet_fz"], "arti_gun": f"{T['arti']}/{T['kg']}",
                "eski": [b["E"]["fz"], b["E"]["n"]], "yeni": [b["Y"]["fz"], b["Y"]["n"]],
                "canli_rp0": [b["C"]["fz"], b["C"]["n"]], "yonsuz_gorunen": b["yonsuz"],
                "uretilen": [UO[k]["fz"], UO[k]["n"], UO[k]["isabet"]] if k in UO else None,
                "filtre_detay": b["fs"], "gerekce": b["neden"]}
    JS.write_text(json.dumps(J, ensure_ascii=False, indent=1), encoding="utf-8")

    # ---------------- MD (otomatik bölüm)
    cov = [r for r in gor if 30 in r["u"]]
    L = [f"## Otomatik bölüm — koşu {dt.datetime.now():%d.%m.%Y %H:%M}", "",
         f"- Kontrol (`ozet`): 19.11 arşiv {kontrol.get('arsiv_n')} alarm, +30 isabet "
         f"{kontrol.get('arsiv_isabet', [None, None])[0]}/{kontrol.get('arsiv_isabet', [None, None])[1]} · taze "
         f"(`alarmlari_oku`+`puanla`) {kontrol.get('taze_n')} alarm, {kontrol.get('taze_isabet', [None, None])[0]}/"
         f"{kontrol.get('taze_isabet', [None, None])[1]}; arşivde olmayan: {', '.join(kontrol.get('fark') or []) or '-'}",
         f"- alarm_durum'da aynı (an, tip, hisse, kurum) anahtarına düşen farklı alarm: "
         f"{'; '.join(kontrol.get('cift') or []) or '-'} (karne tekillemesi her çiftten birini atar)",
         f"- Görünen puanlı (+30): {len(cov)} alarm / {len({r['gun'] for r in cov})} gün (olay ikiziyle yönü tamamlanan "
         f"{n_ikiz}; 16.11 deliği yüzünden atılan {n_delik}). Yalnız üretilen (ekrana hiç girmemiş) ta_akd: n {YO['n']}, "
         f"isa30 {pc(YO['isabet'])}, fz30 {s(YO['fz'])} bp. Filtre girdisi: endeks yönü {sum(1 for r in cov if r['xd'])}/{len(cov)}, "
         f"hacim hızı {sum(1 for r in cov if r['vel'] is not None)}/{len(cov)}, MLB dün "
         f"{sum(1 for r in cov if r['mlb'] is not None)}/{len(cov)}. Önceki AKD günü: "
         + ", ".join(f"{g[8:]}←{(o or '-')[8:]}" for g, o in oz["onceki"].items()), "",
         "### 1. Tip karnesi — görünen nüfus (fz = XU030'a göre fazla, alarm yönünde, brüt bp; t, artı gün: +30 gün kümeli)",
         "| birim | n | gün | isa15 | isa30 | isa60 | fz15 | fz30 | fz60 | t30 (q) | artı gün | eski fz30 (n) | yeni fz30 (n) | hüküm |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, b in B.items():
        if "|" in k:
            continue
        T = b["T"]
        L.append(f"| {k} | {T['n']} | {T['gun']} | {pc(b['u15']['isabet'])} | {pc(T['isabet'])} | {pc(b['u60']['isabet'])} | "
                 f"{s(b['u15']['fz'])} | {s(T['fz'])} | {s(b['u60']['fz'])} | {s(T['t'], '+.2f')} ({s(b.get('q'), '.2f')}) | "
                 f"{T['arti']}/{T['kg']} | {s(b['E']['fz'])} ({b['E']['n']}) | {s(b['Y']['fz'])} ({b['Y']['n']}) | {b['hukum']} |")
    L += ["", "### 2. ta_akd K kuralları — görünen (hüküm) · üretilen (ikincil, toplanmaz)",
          "| K | n | gün | isa30 | fz30 | t30 | artı gün | eski (n) | yeni (n) | üretilen n · isa30 · fz30 | hüküm |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, b in B.items():
        if not k.startswith("ta_akd|"):
            continue
        T, uo = b["T"], UO.get(k) or ist([])
        L.append(f"| {k[7:]} | {T['n']} | {T['gun']} | {pc(T['isabet'])} | {s(T['fz'])} | {s(T['t'], '+.2f')} | "
                 f"{T['arti']}/{T['kg']} | {s(b['E']['fz'])} ({b['E']['n']}) | {s(b['Y']['fz'])} ({b['Y']['n']}) | "
                 f"{uo['n']} · {pc(uo['isabet'])} · {s(uo['fz'])} | {b['hukum']} |")
    uo = UO.get("ta_akd") or ist([])
    L.append(f"| ta_akd tümü üretilen | {uo['n']} | {uo['gun']} | {pc(uo['isabet'])} | {s(uo['fz'])} | {s(uo['t'], '+.2f')} | "
             f"{uo['arti']}/{uo['kg']} | | | | |")
    if duy:
        L.append(f"- Duyarlılık — 19.11'de karne tekillemesinin attığı {len(ek)} görünen alarm (ana nüfusa katılmadı): "
                 + duy[0])
        L += [f"  - eklenirse {x}" for x in duy[1:]]
    L += ["", "### 3. Filtre: seçim (SEÇ 02-13.11) → doğrulama (DOĞ 16.11 deliksiz + 18-19.11), +30, gün kümeli bp",
          "| birim | seçilen | SEÇ tüm → süz (n) | DOĞ tüm → süz (n) | DOĞ artı gün | sonuç |", "|---|---|---|---|---|---|"]
    yok = []
    for k, b in B.items():
        fs = b["fs"]
        if not fs["secilen"]:
            yok.append(k)
            continue
        L.append(f"| {k} | {fs['secilen']} {F_AD[fs['secilen']]} | {s(fs['sec_tum'][0])} → {s(fs['sec_suz'][0])} "
                 f"({fs['sec_suz'][1]}) | {s(fs['dog_tum'][0])} → {s(fs['dog_suz'][0])} ({fs['dog_suz'][1]}) | "
                 f"{fs['dog_arti']} | {'🟡 geçti' if fs['gecti'] else '🔴 geçmedi'} |")
    L += [f"- Seçimde aday çıkmayan: {', '.join(yok) or '-'}", "",
          "### 4. SEÇ ızgarası: 120 satır sınırı için JSON'da (`filtre_detay.izgara`: birim × a/b1/b2/b3/c/d/d2 → [fz30 bp, n])",
          "", "### 5. Hüküm gerekçeleri (otomatik, sayıyla)"]
    L += [f"- **{k}** → {b['hukum']}: {b['neden']}" for k, b in B.items()]
    g19 = [r for r in gor if r["gun"] == TAZE]
    X19 = oz["X"].get(TAZE)
    xo_f = (fd19.get("onceki") or {}).get("XU030")
    X18 = oz["X"].get("2026-11-18")
    xo = _son_sonlu(X18, 1099, 1099) if X18 is not None else xo_f
    gl = sorted(oz["X"])
    esit = sum(1 for a, b in zip(gl, gl[1:]) if np.isfinite(oz["X"][b][600])
               and abs(float(oz["X"][b][600]) - (_son_sonlu(oz["X"][a], 1099, 1099) or 0)) < 0.01)
    yol = []
    if X19 is not None:
        for an, d in (("aç", 600), ("11:00", 660), ("12:00", 720), ("14:00", 840), ("16:00", 960), ("kap", 1089)):
            v = _son_sonlu(X19, d, 15) if an != "aç" else next((float(X19[i]) for i in range(600, 631) if np.isfinite(X19[i])), None)
            yol.append(f"{an} {s(v, '.0f')}" + (f" ({s(100 * (v / xo - 1), '+.2f')}%)" if v and xo else ""))
    fx = (fd19.get("f") or {}).get("XU030") or {}
    li = max((i for i in range(len(X19)) if np.isfinite(X19[i])), default=None) if X19 is not None else None
    son_x = (f"DV son {K.an_str(li)} {X19[li]:.0f}" if li else "DV son –") + (
        f"; fiyat_1dk son {max(fx)} {float(fx[max(fx)]):.0f}" if fx else "; fiyat_1dk XU030 yok")
    yol.append(son_x)
    L += ["", "### 6. 19.11 teşhis tabloları (görünen, +30; fz ort = havuz, tek gün)",
          f"- XU030 (18.11 son değer DV {s(xo, '.0f')}; fiyat_1dk `onceki` {s(xo_f, '.0f')}; X[600] = önceki günün son "
          f"değeri {esit}/{len(gl) - 1} gün): " + " · ".join(yol),
          "| kırılım | n | ↑/↓ | isa30 ham | isa30 fazla | fz30 ort | fz30 toplam |", "|---|---|---|---|---|---|---|"]
    L.append(kirilim("TÜMÜ", g19))
    for t in sorted({r["tip"] for r in g19}):
        L.append(kirilim(t, [r for r in g19 if r["tip"] == t]))
    for kk in sorted({r["K"] for r in g19 if r["tip"] == "ta_akd"}, key=str):
        L.append(kirilim(f"ta_akd {kk}", [r for r in g19 if r["tip"] == "ta_akd" and r["K"] == kk]))
    for f in ("b1", "b2", "b3"):
        L.append(kirilim(F_AD[f], [r for r in g19 if r["f"][f]]))
    for y, a in ((1, "yön ↑"), (-1, "yön ↓")):
        L.append(kirilim(a, [r for r in g19 if r["yon"] == y]))
    for tr in ("yonunde", "ters"):
        L.append(kirilim(f"trend {tr}", [r for r in g19 if r["trend"] == tr]))
    L.append(kirilim("endeks yönü uyumlu (a)", [r for r in g19 if r["f"]["a"]]))
    L.append(kirilim("endeks yönüne ters", [r for r in g19 if r["xd"] and not r["f"]["a"]]))
    govde = "\n".join(L)
    bas = ("# A4 — akd30 mevcut sinyal tiplerinin didik karnesi ve hükmü (19.11.2026, ara okuma)\n\n"
           "(Anlatı elle yazılır; işaretçinin altı otomatik.)\n\n")
    if MD.exists():
        eski = MD.read_text(encoding="utf-8")
        if ISARET in eski:
            bas = eski.split(ISARET)[0]
    MD.write_text(bas + ISARET + "\n" + govde + "\n\nEğitim amaçlıdır, yatırım tavsiyesi değildir.\n", encoding="utf-8")

    # ---------------- kısa ekran
    print("KONTROL", json.dumps(kontrol, ensure_ascii=False)[:400])
    print("ONCEKI", oz["onceki"])
    for k, b in B.items():
        T = b["T"]
        print(f"{k:16s} {b['hukum']:7s} n{T['n']:4d} g{T['gun']:2d} isa30 {pc(T['isabet']):>4s} fz30 {s(T['fz']):>6s} "
              f"t {s(T['t'], '+.2f'):>6s} q {s(b.get('q'), '.2f'):>5s} artı {T['arti']}/{T['kg']} "
              f"eski {s(b['E']['fz'])}({b['E']['n']}) yeni {s(b['Y']['fz'])}({b['Y']['n']}) "
              f"F {b['fs']['secilen'] or '-'}{'+' if b['fs']['gecti'] else ''}")
    print("URET ta_akd", {k: (v["n"], v["isabet"], v["fz"]) for k, v in UO.items()})
    print("CIFT", kontrol.get("cift"), "| ikiz", n_ikiz, "delik", n_delik, "| yalniz ta_akd", YO["n"], YO["isabet"], YO["fz"])
    print("ESIT", esit, "/", len(gl) - 1, "xo_dv", xo, "xo_fiyat1dk", xo_f)
    for x in duy:
        print("DUY", x)
    print("XU030 19.11:", " · ".join(yol))


if __name__ == "__main__":
    main()
