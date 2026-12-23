"""Sinyal laboratuvari (03.12.2026, Bilal: "akd30 alarmlarini direkt al/sat sinyaline cevir").
Ortak altyapi: tum sinyal aileleri (alarm+teknik teyit, algo binme, meta skor, gunluk AKD) ayni veriyi, ayni simulatoru,
ayni maliyeti ve ayni istatistigi kullanir -> aileler kiyaslanabilir, kimse kendi maliyet/stop mantigini uydurmaz. LLM yok.

Veri
- 1 dk panel (Fintables udf + barbar AKD, 02.11->): bt1511_dakika_veri.kur(); izgara dakika-of-day (10:00=600, 18:10=1090).
  hisse-gun: P fiyat, X XU030, H kumulatif hacim TL, L (K,N) kurum kumulatif net lot, kur kurum kodlari.
- 5 dk TradingView OHLCV (10.08->, BIST30+XU030): C:/dev/robot/data/raw/5dk/<KOD>.csv (v = lot).
- Alarm arsivi: takas-analiz/data/raw/akd30_karne/<GUN>.json 'sonuclar' (17.11 tamamen, 16.11 12:40-14:43 yok sayilir).

Kurallar (gelecegi gormez): karar dakikasi m'de yalniz <=m veri; giris m+1 dk fiyati (+ maliyet); stop/hedef 1 dk kapanis
yolunda (1 dk mumda yalniz kapanis var -> stop asimi kapanisla, kayma ayri maliyetle); 18:00 sonrasi giris yok.
Maliyet: gidis-donus TABAN 10 bp, STRES 20 bp. Istatistik: gun kumeli t (gun ortalamalari uzerinden), iki yari, isabet, PF.
16.12 W5 (D04 + D10) EK: hisse basi kayma veri/islem_maliyet.json'dan (komisyon + 1 fiyat adimi, giris fiyatina gore;
sozlesme yoksa eski 10 bp / stres 20 bp); ozet'e naif tN, gun portfoyu gp_bp/tG ve kayma-net kn_* alanlari. Eski alanlar aynen.
"""
from __future__ import annotations

import datetime as dt
import functools
import json
import math
import statistics as st
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

KOK = Path("C:/dev/takas-analiz/data/raw")
KARNE = KOK / "akd30_karne"
TV5 = Path("C:/dev/robot/data/raw/5dk")
MALIYET = 10.0      # bp gidis-donus (komisyon + kayma), ESKI taban
STRES = 20.0
# 16.12 W5 (D04): MALIYET/STRES KARAR YOLUNDA -> SABIT kalir: sinyal_f1..f5 kapilari (G4 "10 bp sonrasi > 0, 20 bp stres >= 0",
# G7, G8, hukum RED/BELIRSIZ), islem().R ve ozet() varsayilani; ON_KAYIT sinyal_0312:24,43-45 (F1T hakemi = 10 bp sonrasi t_gun
# + fazla). Degerleri = islem_maliyet.json eski_net_bp / max(stres_bp) (test_sinyal_w5 denetler). Sozlesmenin hisse basi kaymasi
# (komisyon + fiyat adimi, giris fiyatindan) yalniz YENI rapor alanlarina girer: kayma_bp, R_kn, ozet tN/gp_bp/tG/kn_*/stres_gp.
SOZLESME = Path(__file__).resolve().parents[1] / "veri" / "islem_maliyet.json"
try:   # salt okunur olcu modulu (kayma_bp); yoksa/bozuksa eski 10/20 bp, istisna atmaz (canli dongu durmaz)
    import karne_olcu as _KO  # noqa: E402
except Exception:  # noqa: BLE001
    _KO = None
ACILIS, KAPANIS, SON_GIRIS = 600, 1080, 1075   # 10:00, 18:00, 17:55
YABANCI = ("MLB", "DEU", "JPM", "CIT", "HSY", "MSA", "GSI", "BOF")   # yabanci/kurumsal agirlikli araci kodlar (var olan)
DISLA_GUN = {"2026-11-17"}


def dk(s: str) -> int:
    h, m = s.split(":")[:2]
    return int(h) * 60 + int(m)


# ---------------------------------------------------------------- veri
@functools.lru_cache(maxsize=1)
def panel(sadece_1dk: bool = True) -> dict:
    """{(hs, gun): sd} ; sd = kur() satiri + ffill P/X + 'ki' kurum indeks sozlugu."""
    from bt1511_dakika_veri import kur
    d = kur()
    out = {}
    for s in d["sd"]:
        if sadece_1dk and s["step"] != 1:
            continue
        if s["gun"] in DISLA_GUN:
            continue
        s = dict(s)
        s["P"] = _ffill(np.asarray(s["P"], dtype=float))
        s["X"] = _ffill(np.asarray(s["X"], dtype=float))
        s["H"] = _ffill(np.asarray(s["H"], dtype=float))
        s["ki"] = {k: i for i, k in enumerate(s["kur"])}
        out[(s["hs"], s["gun"])] = s
    return out


def gunler() -> list[str]:
    return sorted({g for _, g in panel()})


def _ffill(a: np.ndarray) -> np.ndarray:
    a = a.copy()
    ok = ~np.isnan(a)
    if not ok.any():
        return a
    idx = np.where(ok, np.arange(len(a)), 0)
    np.maximum.accumulate(idx, out=idx)
    a = a[idx]
    a[: np.argmax(ok)] = np.nan
    return a


def alarmlar() -> list[dict]:
    """Arsivdeki tum alarmlar (tekil id), yon +1/-1, m dakika."""
    out, gor = [], set()
    for p in sorted(KARNE.glob("20??-??-??.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        g = d.get("gun") or p.stem
        if g in DISLA_GUN:
            continue
        for r in d.get("sonuclar", []):
            if r.get("id") in gor or not r.get("an") or r.get("yon") not in ("yukari", "asagi"):
                continue
            m = dk(r["an"])
            if g == "2026-11-16" and dk("12:40") <= m <= dk("14:43"):
                continue
            gor.add(r.get("id"))
            out.append({"gun": g, "m": m, "hs": r.get("hisse"), "yon": 1 if r["yon"] == "yukari" else -1,
                        "tip": r.get("tip"), "kurum": r.get("kurum"), "onem": r.get("onem"), "trend": r.get("trend"),
                        "ilk": r.get("ilk"), "id": r.get("id")})
    return out


@functools.lru_cache(maxsize=64)
def tv5(kod: str):
    """TradingView 5 dk OHLCV -> dict of numpy: t (TSI datetime64), gun (str), m (dakika-of-day), o h l c v."""
    p = TV5 / f"{kod}.csv"
    if not p.exists():
        return None
    a = np.genfromtxt(p, delimiter=",", skip_header=1)
    if a.ndim == 1 or not len(a):
        return None
    a = a[np.argsort(a[:, 0])]
    ts = [dt.datetime.fromtimestamp(int(x), dt.timezone(dt.timedelta(hours=3))) for x in a[:, 0]]
    return {"gun": np.array([t.strftime("%Y-%m-%d") for t in ts]), "m": np.array([t.hour * 60 + t.minute for t in ts]),
            "o": a[:, 1], "h": a[:, 2], "l": a[:, 3], "c": a[:, 4], "v": a[:, 5]}


@functools.lru_cache(maxsize=64)
def gunluk(kod: str) -> dict:
    """5 dk TV'den gunluk OHLC: {gun: (o,h,l,c)} + sirali gun listesi."""
    d = tv5(kod)
    if d is None:
        return {"g": [], "b": {}}
    b = {}
    for g in np.unique(d["gun"]):
        k = d["gun"] == g
        b[str(g)] = (float(d["o"][k][0]), float(d["h"][k].max()), float(d["l"][k].min()), float(d["c"][k][-1]))
    return {"g": sorted(b), "b": b}


# ---------------------------------------------------------------- teknik ozellikler (1 dk paneli + onceki gunler 5 dk)
def _ema(x: np.ndarray, n: int) -> np.ndarray:
    a, o = 2 / (n + 1), np.empty_like(x)
    o[0] = x[0]
    for i in range(1, len(x)):
        o[i] = a * x[i] + (1 - a) * o[i - 1]
    return o


def _rsi(c: np.ndarray, n: int = 14) -> float:
    if len(c) < n + 1:
        return float("nan")
    d = np.diff(c[-(n + 1):])
    up, dn = d[d > 0].sum(), -d[d < 0].sum()
    return 100.0 if dn == 0 else 100 - 100 / (1 + up / dn)


def _bar(P: np.ndarray, m: int, adim: int) -> np.ndarray:
    """10:00'dan m'ye kadar (dahil) adim-dakikalik kapanislar (yalniz tamamlanmis barlar + son anlik)."""
    xs = P[ACILIS: m + 1]
    xs = xs[~np.isnan(xs)]
    if not len(xs):
        return xs
    return np.append(xs[adim - 1::adim], xs[-1]) if len(xs) % adim else xs[adim - 1::adim]


def onceki_gun(kod: str, gun: str):
    g = gunluk(kod)
    i = np.searchsorted(g["g"], gun)
    return g["b"][g["g"][i - 1]] if i >= 1 else None


def teknik(sd: dict, m: int) -> dict:
    """Karar ani m'deki teknik durum (yalniz <=m)."""
    P, X, H = sd["P"], sd["X"], sd["H"]
    p = P[m]
    if np.isnan(p):
        return {}
    p0 = P[ACILIS] if not np.isnan(P[ACILIS]) else np.nanmin(np.where(np.isnan(P[:m + 1]), np.inf, P[:m + 1]))
    x0, x = X[ACILIS], X[m]
    o = {"p": float(p)}
    o["r_acilis"] = 1e4 * (p / p0 - 1)
    o["rs_acilis"] = o["r_acilis"] - (1e4 * (x / x0 - 1) if x0 and not np.isnan(x0) else 0)
    for k in (5, 15, 30, 60):
        a = P[max(ACILIS, m - k)]
        xa = X[max(ACILIS, m - k)]
        o[f"r{k}"] = 1e4 * (p / a - 1) if a else float("nan")
        o[f"rs{k}"] = o[f"r{k}"] - (1e4 * (x / xa - 1) if xa else 0)
    # VWAP: hacim TL artislari / fiyat = lot vekili
    dH = np.diff(H[ACILIS - 5: m + 1], prepend=np.nan)
    pp = P[ACILIS - 5: m + 1]
    ok = (dH > 0) & ~np.isnan(pp)
    vw = (dH[ok].sum() / (dH[ok] / pp[ok]).sum()) if ok.sum() > 3 else float("nan")
    o["vwap_bp"] = 1e4 * (p / vw - 1) if vw == vw else float("nan")
    gun = P[ACILIS: m + 1]
    hi, lo = np.nanmax(gun), np.nanmin(gun)
    o["konum"] = (p - lo) / (hi - lo) if hi > lo else 0.5
    orb = P[ACILIS: ACILIS + 15]
    o["orb_ust"], o["orb_alt"] = float(np.nanmax(orb)), float(np.nanmin(orb))
    o["orb"] = 1 if p > o["orb_ust"] else (-1 if p < o["orb_alt"] else 0) if m >= ACILIS + 15 else 0
    for adim, ad in ((5, "5"), (15, "15")):
        c = _bar(P, m, adim)
        if len(c) >= 3:
            e9, e21 = _ema(c, 9)[-1], _ema(c, 21)[-1]
            o[f"ema{ad}"] = 1 if c[-1] > e9 > e21 else (-1 if c[-1] < e9 < e21 else 0)
            o[f"rsi{ad}"] = _rsi(c)
        else:
            o[f"ema{ad}"], o[f"rsi{ad}"] = 0, float("nan")
    # hacim hizi: son 15 dk TL / gun ici dakika ortalamasi x 15
    h15 = H[m] - H[max(ACILIS, m - 15)]
    ort = (H[m] - H[ACILIS]) / max(1, m - ACILIS) * 15
    o["rvol15"] = h15 / ort if ort > 0 else float("nan")
    # 1 dk oynaklik (ATR vekili): son 30 dk mutlak 1 dk getiri ortalamasi, bp
    seg = P[max(ACILIS, m - 30): m + 1]
    seg = seg[~np.isnan(seg)]
    o["oyn1"] = float(1e4 * np.mean(np.abs(np.diff(seg) / seg[:-1]))) if len(seg) > 5 else float("nan")
    og = onceki_gun(sd["hs"], sd["gun"])
    if og:
        o["bosluk"] = 1e4 * (p0 / og[3] - 1)
        o["og_ust_bp"] = 1e4 * (p / og[1] - 1)
        o["og_alt_bp"] = 1e4 * (p / og[2] - 1)
    return o


def akis(sd: dict, m: int, pencereler=(5, 15, 30)) -> dict:
    """Kurum akisi: pencere net TL / pencere hacmi (pay) - yabanci grup, MLB, alici/satici sayisi, baskin kurum."""
    L, P, H = sd["L"], sd["P"], sd["H"]
    o = {}
    p = P[m]
    for w in pencereler:
        a = max(ACILIS - 1, m - w)
        dl = np.nan_to_num(L[:, m] - L[:, a])
        hac = H[m] - H[a]
        if hac <= 0 or np.isnan(p):
            continue
        tl = dl * p
        o[f"yab{w}"] = float(sum(tl[sd["ki"][k]] for k in YABANCI if k in sd["ki"]) / hac)
        o[f"mlb{w}"] = float(tl[sd["ki"]["MLB"]] / hac) if "MLB" in sd["ki"] else 0.0
        b = np.abs(tl) / hac
        o[f"alici{w}"] = int(((tl > 0) & (b > 0.05)).sum())
        o[f"satici{w}"] = int(((tl < 0) & (b > 0.05)).sum())
        j = int(np.argmax(np.abs(tl)))
        o[f"bas{w}"] = sd["kur"][j]
        o[f"bas{w}_pay"] = float(tl[j] / hac)
    return o


# ---------------------------------------------------------------- maliyet sozlesmesi (16.12 W5, D04)
@functools.lru_cache(maxsize=1)
def sozlesme() -> dict | None:
    """veri/islem_maliyet.json. Okunamaz ya da gerekli alan eksikse None (-> eski 10/20 bp). Hata atmaz."""
    try:
        S = json.loads(SOZLESME.read_text(encoding="utf-8"))
        float(S["komisyon_bp"]), float(S["kayma"]["gidis_donus_adim"]), [float(s) for s in S["stres_bp"]]
        return S if S["fiyat_adim_tablosu"] else None
    except Exception:  # noqa: BLE001
        return None


def kayma(fiyat) -> float | None:
    """Gidis-donus islem maliyeti bp = komisyon + kayma_bp(giris fiyati) (karne_olcu). Sozlesme/olcu modulu yoksa MALIYET (10).
    Sozlesme var ama fiyat gecersizse None (ozet gunun medyanina degil, tum kayitlarin medyanina dusurur: karne_olcu.olcu gibi)."""
    S = sozlesme()
    if S is None or _KO is None:
        return MALIYET
    try:
        k = _KO.kayma_bp(float(fiyat), S) if fiyat is not None else None
        return None if k is None else float(S["komisyon_bp"]) + float(k)
    except Exception:  # noqa: BLE001
        return None


def stres_listesi() -> list[float]:
    """Sabit bp stres basamaklari: sozlesmeden (0/5/10/15/20); yoksa eski [MALIYET, STRES]."""
    S = sozlesme()
    return [float(s) for s in S["stres_bp"]] if S else [MALIYET, STRES]


# ---------------------------------------------------------------- simulasyon
def islem(sd: dict, m: int, yon: int, stop_bp: float | None = None, hedef_R: float | None = None,
          ufuk: int | str = 60, iz_bp: float | None = None) -> dict | None:
    """Giris m+1 dk fiyati. Cikis: stop (kapanisla), hedef, iz suren stop, zaman (dk) ya da 'kapanis' / 'T1' / 'T3'.
    Donus: brut_bp (yonlu), fazla_bp (yonlu, XU030'a gore), R (stop verilmisse), mae/mfe bp, sure, neden."""
    P, X = sd["P"], sd["X"]
    if m + 1 > SON_GIRIS:
        return None
    e, xe = P[m + 1], X[m + 1]
    if np.isnan(e) or e <= 0:
        return None
    son = KAPANIS if isinstance(ufuk, str) else min(KAPANIS, m + 1 + int(ufuk))
    tepe, dip, neden, cik_i = 0.0, 0.0, "zaman", son
    en_iyi = 0.0
    for i in range(m + 2, son + 1):
        q = P[i]
        if np.isnan(q):
            continue
        r = yon * 1e4 * (q / e - 1)
        tepe, dip = max(tepe, r), min(dip, r)
        en_iyi = max(en_iyi, r)
        if stop_bp and r <= -stop_bp:
            neden, cik_i = "stop", i
            break
        if stop_bp and hedef_R and r >= hedef_R * stop_bp:
            neden, cik_i = "hedef", i
            break
        if iz_bp and en_iyi >= iz_bp and r <= en_iyi - iz_bp:
            neden, cik_i = "iz", i
            break
    q = P[cik_i] if not np.isnan(P[cik_i]) else P[:cik_i + 1][~np.isnan(P[:cik_i + 1])][-1]
    xq = X[cik_i] if not np.isnan(X[cik_i]) else xe
    brut = yon * 1e4 * (q / e - 1)
    xr = yon * 1e4 * (xq / xe - 1) if xe else 0.0
    if isinstance(ufuk, str) and ufuk in ("T1", "T3") and neden not in ("stop", "hedef", "iz"):
        g = gunluk(sd["hs"])
        gx = gunluk("XU030")
        try:
            i0 = g["g"].index(sd["gun"])
            k = 1 if ufuk == "T1" else 3
            gs = g["g"][i0 + k]
            q = g["b"][gs][3]
            brut = yon * 1e4 * (q / e - 1)
            xq2 = gx["b"][gs][3]
            xr = yon * 1e4 * (xq2 / xe - 1)
            neden = ufuk
        except (ValueError, IndexError, KeyError):
            return None
    o = {"brut_bp": brut, "fazla_bp": brut - xr, "mae": dip, "mfe": tepe, "sure": cik_i - m - 1, "neden": neden,
         "giris": float(e)}
    k = kayma(float(e))
    o["kayma_bp"] = k                      # 16.12 W5 rapor alani (karar yolu degil)
    if stop_bp:
        o["R"] = (brut - MALIYET) / stop_bp                                 # aynen: sinyal_f* G4 'R ort'
        o["R_kn"] = (brut - (MALIYET if k is None else k)) / stop_bp        # kayma-net R (rapor)
    return o


# ---------------------------------------------------------------- istatistik
def gun_t(x: list[float], g: list[str]) -> tuple[float, int]:
    by: dict[str, list[float]] = {}
    for v, d in zip(x, g):
        by.setdefault(d, []).append(v)
    gm = [st.mean(v) for v in by.values()]
    if len(gm) < 3:
        return float("nan"), len(gm)
    s = st.stdev(gm)
    return (st.mean(gm) / (s / math.sqrt(len(gm))) if s > 0 else float("nan")), len(gm)


OZET_ESKI = ("n", "gun", "net_bp", "medyan", "t_gun", "isabet", "pf", "y1", "y2", "stres_bp", "gun_arti")   # 16.12 oncesi alanlar


def ozet(islemler: list[dict], alan: str = "brut_bp", maliyet: float = MALIYET) -> dict:
    """islemler: her biri {'gun', alan, ...}. Net = alan - maliyet. Gun kumeli t, iki yari, isabet, PF, stres."""
    x = [r[alan] - maliyet for r in islemler if r.get(alan) is not None]
    g = [r["gun"] for r in islemler if r.get(alan) is not None]
    if len(x) < 5:
        return {"n": len(x)}
    t, ng = gun_t(x, g)
    gs = sorted(set(g))
    yari = gs[len(gs) // 2] if gs else ""
    a = [v for v, d in zip(x, g) if d < yari]
    b = [v for v, d in zip(x, g) if d >= yari]
    kaz, kay = sum(v for v in x if v > 0), -sum(v for v in x if v < 0)
    stres = [v - (STRES - maliyet) for v in x]
    o = {"n": len(x), "gun": ng, "net_bp": round(st.mean(x), 1), "medyan": round(st.median(x), 1),
         "t_gun": round(t, 2) if t == t else None, "isabet": round(100 * sum(v > 0 for v in x) / len(x)),
         "pf": round(kaz / kay, 2) if kay else None, "y1": round(st.mean(a), 1) if a else None,
         "y2": round(st.mean(b), 1) if b else None, "stres_bp": round(st.mean(stres), 1),
         "gun_arti": sum(1 for d in gs if st.mean([v for v, e in zip(x, g) if e == d]) > 0)}
    # 16.12 W5 EK alanlar (D10 birim + D04 maliyet). Yukaridakiler AYNEN: sinyal_f* kapilari ve F1T hakemi onlari okur.
    gp = _gun_port(x, g)
    o.update(tN=_r2(_t(x)), gp_bp=round(st.mean(gp), 1), tG=_r2(_t(gp)))
    o.update(guc_alan(gp))                         # D11 (16.12): sdG, mde, gerek_gun (gun portfoyu)
    if alan.endswith("_bp"):
        R = [r for r in islemler if r.get(alan) is not None]
        ham = [float(r[alan]) for r in R]
        ks = [r["kayma_bp"] if r.get("kayma_bp") is not None else kayma(r.get("giris")) for r in R]
        var = [k for k in ks if k is not None]
        yedek = st.median(var) if var else MALIYET
        ks = [yedek if k is None else float(k) for k in ks]
        kn = [h - k for h, k in zip(ham, ks)]
        kgp, hgp = _gun_port(kn, g), _gun_port(ham, g)
        o.update(kayma_ort=round(st.mean(ks), 1), kn_bp=round(st.mean(kn), 1), kn_gp_bp=round(st.mean(kgp), 1),
                 kn_tG=_r2(_t(kgp)), kn_tN=_r2(_t(kn)), kn_isabet=round(100 * sum(v > 0 for v in kn) / len(kn)),
                 stres_gp=[{"bp": s, "net": round(st.mean(hgp) - s, 1), "tG": _r2(_t([v - s for v in hgp]))}
                           for s in stres_listesi()])
        o.update(guc_alan(kgp, "kn_"))
        if any("bosluk" in r for r in R):          # D13: >=3 dk veri boslugu olan islem ana sonuctan ayri (yan alan)
            tz = [(v, d) for v, d, r in zip(kn, g, R) if not r.get("bosluk")]
            o["bos_n"] = len(R) - len(tz)
            if tz:
                tg = _gun_port([v for v, _ in tz], [d for _, d in tz])
                o.update(n_temiz=len(tz), kn_gp_bp_temiz=round(st.mean(tg), 1), kn_tG_temiz=_r2(_t(tg)))
    return o


def guc_alan(gp: list[float], on: str = "", hedef: float = 5.0) -> dict:
    """D11 (karne_olcu.guc ile ayni): gun portfoyu sdG, MDE@gun = 2,80*sdG/sqrt(gun) (alfa 0,05 iki yonlu, guc 0,80),
    hedef etki (+5 bp) icin gereken gun = ceil((2,80*sdG/hedef)^2). < 2 gun ya da sd 0 -> MDE yok."""
    import math
    if len(gp) < 2:
        return {}
    sd = st.stdev(gp)
    if not sd > 0:
        return {on + "sdG": 0.0}
    return {on + "sdG": round(sd, 1), on + "mde": round(2.80 * sd / math.sqrt(len(gp)), 1),
            on + "gerek_gun": math.ceil((2.80 * sd / hedef) ** 2)}


def _gun_port(x: list[float], g: list[str]) -> list[float]:
    """Gun portfoyu (D10): her gunun olaylarinin esit agirlikli ortalamasi, gun sirasiyla (karne_olcu.gun_portfoyu ile ayni)."""
    by: dict[str, list[float]] = {}
    for v, d in zip(x, g):
        by.setdefault(d, []).append(v)
    return [st.mean(by[d]) for d in sorted(by)]


def _t(x: list[float]) -> float | None:
    """ort / (sd / sqrt n), sd ddof=1 (karne_olcu.t_ort ile ayni). Gun serisinde tG, olay serisinde tN."""
    if len(x) < 2:
        return None
    s = st.stdev(x)
    return st.mean(x) / (s / math.sqrt(len(x))) if s > 0 else None


def _r2(v: float | None) -> float | None:
    return None if v is None or v != v else round(v, 2)


def kapi_t(deneme: int) -> float:
    """Coklu deneme cezali kapi (alarm RSI ile ayni aile): 2,5 + 0,25 log10(deneme), en az 3 (G3)."""
    return max(3.0, 2.5 + 0.25 * math.log10(max(1, deneme)))


if __name__ == "__main__":
    P = panel()
    A = alarmlar()
    print(f"panel {len(P)} hisse-gun, {len(gunler())} gun ({gunler()[0]}..{gunler()[-1]}); alarm {len(A)}")
    sd = P[next(iter(P))]
    print(sd["hs"], sd["gun"], teknik(sd, 700), akis(sd, 700), islem(sd, 700, 1, 40, 2, 60), sep="\n")
