"""B04 puanlayıcı (16.12.2026, O20): ön kayıt AKD30-B04-KONTROL-1612 (mühür 16.12.2026 05:09:46) tanımına BİREBİR.
Kart geçerli: betik ile kart çelişirse kart kazanır. SALT OKUR, hiçbir dosya yazmaz; canlı modüllere dokunmaz.

Hipotez: kitap L1/L3 + sinyal LONG girişlerinde 'kontrol kaybı çıkışı' (A: ilk-5 neti < 0 VE B: fiyat < giriş − 1 adım)
kapanışa tutmaktan yüksek XU030 fazlası verir. Metrik (olay başına, bp):
  d = [(P_cik − P_kap)/P_giris − (X_cik − X_kap)/X_giris] × 1e4 − adim_bp(P_cik)    (tetiklenmeyende d = 0)
  P_kap/X_kap = akd30_kitap._kapanis (≤ 18:10 son dolu dakika); P_cik = tetik m'den sonraki ilk dolu dakika (m+1 … 18:00),
  yoksa olay TUT (d = 0) + 'yürütülemedi'; X_* = XU030 fiyat_1dk aynı dakikada, o dakikaya kadarki son dolu değer.
  Tetik penceresi: giriş dakikasından sonraki ilk dakika … 17:58.
Havuz: kitap L1/L3 (liste.an ≥ 18:10; giriş = ertesi işlem günü _acilis, 09:55-10:30 ilk dolu dakika) + sinyal_kayit yon = 1
  (giriş = 'giris', dakika m+1). Aynı gün + hisse yalnız ilk giriş; aynı dakikada L1 > L3 > sinyal. G3 ve short kapsam dışı.
A(m): hissenin günün açılışından m'ye kümülatif ilk-5 neti (en büyük 5 net alıcı + en büyük 5 net satıcı net TL) < 0.
  Kaynak: anlik/<T>/seri/<HHMM>.json (hisse orada varsa, 1 dk), yoksa seri100 (5 dk); yalnız ≤ m dosyaları (son dosya taşınır).
B(m): m'nin 1 dk kapanışı (≤ m son dolu, geçmişten taşınır) < P_giris − 1 fiyat adımı (veri/islem_maliyet.json tablosu).
Hariç: 17.11; 16.11 12:40-14:43; giriş günü temettü/SA (veri/d18_hak.json); giriş fiyatı/kapanış yok; hak şüphesi
  (akd30_kitap.hak_suphe ya da |P_giris / önceki kapanış − 1| > %10,5). AKD giriş sonrası > 15 dk boş → 'veri_boşluğu' etiketi.
Kapı: KABUL ort > 0 VE tG ≥ etkin kapı (2,825) VE olaylı gün ≥ 20, olay ≥ 30, tetiklenen ≥ 15. RED: asgari sağlanmışken
  ort ≤ 0 ya da (gün ≥ 80 ve tG < 1). sdG 0 / tG yok → BELİRSİZ. 80. günde tetik < 15 → UYGULANAMAZ (seyrek).

BAKIŞ KURALI: olaylı gün 20/40/60/80'e ulaşmadan getiri ve fiyat yolu HESAPLANMAZ; yalnız sayım (olay, eleme, olaylı gün).
Komut: python araclar/olcu_b04.py [--sayim] [--bakis B] [--json] [--baslangic G (yalnız sayım provası)]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_kitap as K  # noqa: E402
import karne_olcu as KO  # noqa: E402
import olcu_ortak as OO  # noqa: E402
import onkayit as OK  # noqa: E402

KART = "AKD30-B04-KONTROL-1612"
MUHUR = "2026-12-16 05:09:46"
BASLANGIC = "2026-12-16"
AKD = Path(__file__).resolve().parents[1]
RAW = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw"
ANLIK, ARSIV = RAW / "anlik", RAW / "akd30_kitap"
SINYAL = AKD / "veri/sinyal_kayit.jsonl"
TETIK_SON = 17 * 60 + 58      # 1078: tetik m ≤ 17:58
CIKIS_SON = 18 * 60           # 1080: çıkış ≤ 18:00
BOSLUK_DK = 15                # AKD dosyaları arası > 15 dk → veri_boşluğu
HAK_ORAN = 0.105              # |P_giris / önceki kapanış − 1| > %10,5
ONCELIK = {"L1": 0, "L3": 1}  # aynı dakika: L1 > L3 > sinyal (2)
ASG_GUN, ASG_OLAY, ASG_TETIK = 20, 30, 15
SON_BAKIS = 80


def _dk(s: str) -> int:
    s = s.replace(":", "")
    return int(s[:2]) * 60 + int(s[2:4])


def _oku(p: Path):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- AKD (ilk-5 neti)
def ilk5(rows) -> float:
    """Satırlar [kurum, net_lot, net_TL]: en büyük 5 net alıcı + en büyük 5 net satıcı net TL toplamı (5'ten az varsa olanlar)."""
    net: dict = {}
    for r in rows or []:
        if len(r) > 2 and r[2] is not None:
            net[r[0]] = net.get(r[0], 0.0) + float(r[2])
    al = sorted((v for v in net.values() if v > 0), reverse=True)[:5]
    sa = sorted(v for v in net.values() if v < 0)[:5]
    return float(sum(al) + sum(sa))


def en_buyuk_satici(rows) -> str | None:
    s = [(float(r[2]), r[0]) for r in rows or [] if len(r) > 2 and r[2] is not None and float(r[2]) < 0]
    return min(s)[1] if s else None


_AKC: dict = {}


def gun_akd(gun: str, kok: Path | None = None) -> dict:
    """{hs: {'coz': '1dk'|'5dk', 'dk': [..], 'ilk5': [..], 'yol': [..], 'hac': [(dk, TL)]}}. Hisse seri/'de (BIST30, 1 dk)
    varsa oradan, yoksa seri100 (5 dk). Bellek: en çok 2 gün."""
    key = (str(kok or ANLIK), gun)
    if key in _AKC:
        return _AKC[key]
    for k in list(_AKC)[:-1]:
        _AKC.pop(k, None)
    g = Path(kok or ANLIK) / gun
    s1: dict = {}
    s5: dict = {}
    h1: dict = {}
    h5: dict = {}
    for p in sorted((g / "seri").glob("*.json")) if (g / "seri").exists() else []:
        j = _oku(p)
        if not isinstance(j, dict):
            continue
        m = _dk(p.stem)
        for hs, rows in j.items():
            if rows:
                s1.setdefault(hs, []).append((m, ilk5(rows), str(p)))
    for p in sorted((g / "seri_hacim").glob("*.json")) if (g / "seri_hacim").exists() else []:
        j = _oku(p)
        for hs, v in (j or {}).items() if isinstance(j, dict) else []:
            if v:
                h1.setdefault(hs, []).append((_dk(p.stem), float(v)))
    for p in sorted((g / "seri100").glob("*.json")) if (g / "seri100").exists() else []:
        j = _oku(p)
        if not isinstance(j, dict):
            continue
        m = _dk(p.stem)
        for hs, rows in (j.get("seri") or {}).items():
            if rows:
                s5.setdefault(hs, []).append((m, ilk5(rows), str(p)))
        for hs, v in (j.get("hacim") or {}).items():
            if v:
                h5.setdefault(hs, []).append((m, float(v)))
    out = {}
    for hs in set(s1) | set(s5):
        src, coz, hac = (s1[hs], "1dk", h1.get(hs, [])) if hs in s1 else (s5[hs], "5dk", h5.get(hs, []))
        src = sorted(src)
        out[hs] = {"coz": coz, "dk": [x[0] for x in src], "ilk5": [x[1] for x in src], "yol": [x[2] for x in src],
                   "hac": sorted(hac)}
    _AKC[key] = out
    return out


def _son_idx(dks: list, m: int) -> int:
    """≤ m son dosyanın sırası (yoksa −1)."""
    return int(np.searchsorted(np.asarray(dks, dtype=float), m, side="right")) - 1 if dks else -1


def A_dizi(akd_hs: dict | None, n: int = KO.N) -> np.ndarray:
    """A(m) her dakika için: ≤ m son AKD dosyasının ilk-5 neti < 0 (dosya yoksa False; tam 0 → False)."""
    A = np.zeros(n, dtype=bool)
    if not akd_hs or not akd_hs["dk"]:
        return A
    dks = np.asarray(akd_hs["dk"], dtype=float)
    v = np.asarray(akd_hs["ilk5"], dtype=float)
    j = np.searchsorted(dks, np.arange(n), side="right") - 1
    ok = j >= 0
    A[ok] = v[j[ok]] < 0
    return A


def bosluk(akd_hs: dict | None, giris_dk: int, son: int = TETIK_SON) -> int:
    """Giriş anından sonra (giriş … 17:58) iki AKD dosyası arasındaki en uzun süre (dk). Dosya hiç yoksa pencere boyu."""
    dks = [d for d in (akd_hs or {}).get("dk") or [] if giris_dk < d <= son]
    noktalar = [giris_dk] + dks + [son]
    return max((b - a for a, b in zip(noktalar, noktalar[1:])), default=0)


# ---------------------------------------------------------------- havuz + eleme (sayım: fiyat yolu okunmaz)
def havuz(gunler: list[str], arsivler: dict, sinyaller: list, fiyat, baslangic: str = BASLANGIC,
          muhur: str = MUHUR) -> tuple[list[dict], Counter]:
    """Giriş havuzu. arsivler {liste günü D: akd30_kitap arşiv json}; sinyaller sinyal_kayit satırları; fiyat(gün) → fiyat_1dk['f']."""
    say: Counter = Counter()
    ev: list[dict] = []
    for D in sorted(arsivler):
        L = (arsivler[D] or {}).get("liste") or {}
        if not L or str(L.get("an") or "") < K.LISTE_AN:
            continue
        T = K._sonraki(D, gunler, 1)
        if not T or T < baslangic:
            continue
        fT = fiyat(T)
        for kod in ("L1", "L3"):
            for x in L.get(kod) or []:
                ac = [(m, p) for m, p in OO.ham(fT.get(x["hs"])) if 595 <= m <= 630]
                if not ac:
                    say["giris_yok"] += 1
                    continue
                ev.append({"gun": T, "hs": x["hs"], "kaynak": kod, "tur": "kitap", "giris_dk": ac[0][0],
                           "P_giris": ac[0][1], "oncelik": ONCELIK[kod], "liste_gun": D})
    for r in sinyaller:
        if r.get("yon") != 1 or not r.get("gun") or r["gun"] < baslangic:
            continue
        if r.get("m") is None or not r.get("giris"):
            say["giris_yok"] += 1
            continue
        ev.append({"gun": r["gun"], "hs": r["hs"], "kaynak": r.get("aile") or "sinyal", "tur": "sinyal",
                   "giris_dk": int(r["m"]) + 1, "P_giris": float(r["giris"]), "oncelik": 2, "id": r.get("id")})
    ok = []
    for o in ev:
        if f"{o['gun']} {OO.an(o['giris_dk'])}:00" <= muhur:
            say["muhur_oncesi"] += 1
        else:
            ok.append(o)
    ok.sort(key=lambda o: (o["gun"], o["hs"], o["giris_dk"], o["oncelik"]))
    out, gor = [], set()
    for o in ok:
        k = (o["gun"], o["hs"])
        if k in gor:
            say["tekrar"] += 1
            continue
        gor.add(k)
        out.append(o)
    return out, say


def eleme(olay: list[dict], gunler: list[str], fiyat, tak: dict, sab: dict, akd=None) -> tuple[list[dict], Counter]:
    """Kart 'haric' sırasıyla: 17.11 · 16.11 12:40-14:43 · temettü/SA · giriş/kapanış yok · hak şüphesi. Kalan olaya
    'coz' (1dk/5dk/yok) ve 'veri_boslugu' etiketi. akd(gün) → gun_akd sözlüğü."""
    akd = akd or gun_akd
    say: Counter = Counter()
    out = []
    for o in olay:
        T, hs, g0 = o["gun"], o["hs"], o["giris_dk"]
        if T in sab["HARIC_GUN"]:
            say["haric_gun"] += 1
            continue
        if KO.haric_mi(T, g0, KO.KAP - g0 - 1, sab):
            say["haric_aralik"] += 1
            continue
        if T in (tak.get(hs) or []):
            say["temettu_sa"] += 1
            continue
        fT = fiyat(T)
        P_kap = K._kapanis(fT.get(hs) or {})
        X_kap = K._kapanis(fT.get("XU030") or {})
        X_gir = KO.vek(fT.get("XU030"))[g0] if g0 < KO.N else float("nan")
        if not (o["P_giris"] and P_kap and X_kap and np.isfinite(X_gir) and X_gir > 0):
            say["giris_kapanis_yok"] += 1
            continue
        on = K._onceki(T, gunler)
        c0 = K._kapanis(fiyat(on).get(hs) or {}) if on else None
        if K.hak_suphe([(T, fT.get(hs) or {})], c0) or (c0 and abs(o["P_giris"] / c0 - 1) > HAK_ORAN):
            say["hak"] += 1
            continue
        a = akd(T).get(hs)
        o2 = dict(o, P_kap=P_kap, X_kap=X_kap, X_giris=float(X_gir), c0=c0,
                  coz=a["coz"] if a else "yok", veri_boslugu=bosluk(a, g0) > BOSLUK_DK)
        out.append(o2)
    return out, say


# ---------------------------------------------------------------- puan (YALNIZ bakışta)
def cikis(raw: list[tuple[int, float]], m: int) -> tuple[int, float] | None:
    """m+1 dakikasının kapanışı; boşsa sonraki ilk dolu dakika (≤ 18:00); yoksa None (yürütülemedi)."""
    for dk, p in raw:
        if m + 1 <= dk <= CIKIS_SON:
            return dk, p
    return None


def d_bp(o: dict, P_cik: float, X_cik: float, S: dict, stres: bool = True) -> float:
    d = ((P_cik - o["P_kap"]) / o["P_giris"] - (X_cik - o["X_kap"]) / o["X_giris"]) * 1e4
    return d - KO.adim_bp(P_cik, S) if stres else d


def _kol(m: int | None, raw, Xv, o, S) -> dict:
    """Bir çıkış kolu: tetik m → {m, cik_dk, d, d_ss (stressiz), yurutulemedi}; tetik yok → d = 0."""
    if m is None:
        return {"m": None, "cik_dk": None, "d": 0.0, "d_ss": 0.0, "yurutulemedi": False}
    c = cikis(raw, m)
    if c is None:
        return {"m": m, "cik_dk": None, "d": 0.0, "d_ss": 0.0, "yurutulemedi": True}
    X_cik = float(Xv[c[0]])
    return {"m": m, "cik_dk": c[0], "P_cik": c[1], "X_cik": X_cik, "d": d_bp(o, c[1], X_cik, S),
            "d_ss": d_bp(o, c[1], X_cik, S, stres=False), "yurutulemedi": False}


def puanla_olay(o: dict, fT: dict, akd_hs: dict | None, S: dict) -> dict:
    """Bir olayın ÇIK/TUT farkı + ikincil kollar (yalnız-A, yalnız-B) + otopsi alanları."""
    hs, g0, Pg = o["hs"], o["giris_dk"], o["P_giris"]
    raw = OO.ham(fT.get(hs))
    Pv, Xv = KO.vek(fT.get(hs)), KO.vek(fT.get("XU030"))
    esik = Pg - KO.adim(Pg, S["fiyat_adim_tablosu"]) - 1e-9 * Pg   # kayan nokta: 20,07 − 0,02 > 20,05 olmasın (sınır bölge içi)
    A = A_dizi(akd_hs)
    with np.errstate(invalid="ignore"):
        B = np.isfinite(Pv) & (Pv < esik)
    win = np.arange(g0 + 1, TETIK_SON + 1)
    win = win[(win >= 0) & (win < KO.N)]

    def ilk(mask):
        i = np.flatnonzero(mask[win]) if len(win) else []
        return int(win[i[0]]) if len(i) else None
    ab, a_, b_ = _kol(ilk(A & B), raw, Xv, o, S), _kol(ilk(A), raw, Xv, o, S), _kol(ilk(B), raw, Xv, o, S)
    r = dict(o, d=ab["d"], d_ss=ab["d_ss"], tetik=ab["m"] is not None and not ab["yurutulemedi"],
             yurutulemedi=ab["yurutulemedi"], m=ab["m"], cik_dk=ab["cik_dk"], d_A=a_["d"], d_B=b_["d"],
             A_giris=bool(A[g0]) if 0 <= g0 < KO.N else False)
    if r["tetik"]:   # otopsi alanları (hüküm vermez)
        m, c = ab["m"], ab["cik_dk"]
        yol = Pv[c:KO.KAP + 1]
        yol = yol[np.isfinite(yol)]
        r["mae_sonra"] = float((yol.min() / ab["P_cik"] - 1) * 1e4) if len(yol) else None
        r["mfe_sonra"] = float((yol.max() / ab["P_cik"] - 1) * 1e4) if len(yol) else None
        r["saat"] = "10-12" if m < 720 else ("12-15" if m < 900 else "15-18")
        r["sure_dk"] = m - g0
        i = _son_idx(akd_hs["dk"], m) if akd_hs else -1
        rows = (_oku(Path(akd_hs["yol"][i])) or {}) if i >= 0 else {}
        rows = rows.get("seri", rows).get(hs) if isinstance(rows, dict) else None
        r["satici"] = en_buyuk_satici(rows)
        hi = _son_idx([h[0] for h in akd_hs["hac"]], m) if akd_hs and akd_hs["hac"] else -1
        r["ilk5_hacim"] = (akd_hs["ilk5"][i] / akd_hs["hac"][hi][1]) if i >= 0 and hi >= 0 and akd_hs["hac"][hi][1] else None
        xa = K._acilis(fT.get("XU030") or {}, KO.KAP)
        r["xu_gun_yon"] = (1 if o["X_kap"] > xa else -1) if xa else None
        w = Pv[max(m - 60, 0):m + 1]
        w = w[np.isfinite(w)]
        r["oyn60_bp"] = float(np.std(np.diff(np.log(w)), ddof=1) * 1e4) if len(w) > 2 else None
    hi = _son_idx([h[0] for h in akd_hs["hac"]], g0) if akd_hs and akd_hs["hac"] else -1
    r["ln_hacim"] = math.log(akd_hs["hac"][hi][1]) if hi >= 0 and akd_hs["hac"][hi][1] > 0 else None
    r["abs_gun_r"] = abs(Pg / o["c0"] - 1) if o.get("c0") else None
    return r


def hukum(z: dict, n_tetik: int, kapi: float) -> str:
    """Kart 'kapi.kural' birebir."""
    n_gun, n_olay, ort, tG, sd = z["gun"], z["olay"], z["ort"], z["tG"], z["sdG"]
    if n_gun >= SON_BAKIS and n_tetik < ASG_TETIK:
        return "UYGULANAMAZ (seyrek)"
    if not sd or tG is None:
        return "BELİRSİZ" + (" (kapandı)" if n_gun >= SON_BAKIS else "")
    asg = n_gun >= ASG_GUN and n_olay >= ASG_OLAY and n_tetik >= ASG_TETIK
    if asg and ort > 0 and tG >= kapi:
        return "KABUL"
    if asg and (ort <= 0 or (n_gun >= SON_BAKIS and tG < 1)):
        return "RED"
    return "BELİRSİZ" + (" (kapandı)" if n_gun >= SON_BAKIS else "")


def bakis_raporu(puan: list[dict], kart: dict, b: int) -> dict:
    kapi = OK.etkin_kapi(kart)
    N = int(kart.get("aile_deneme") or 1)
    z = OO.ozet(puan, "d", N)
    tet = [o for o in puan if o["tetik"]]
    rap = {"bakis": b, "kapi_t": kapi, "birincil": z, "tetik": len(tet),
           "tetik_oran": len(tet) / len(puan) if puan else None,
           "yurutulemedi": sum(o["yurutulemedi"] for o in puan), "hukum": hukum(z, len(tet), kapi)}
    ik = {"stres_yok": OO.ozet(puan, "d_ss"), "yalniz_A": OO.ozet(puan, "d_A"), "yalniz_B": OO.ozet(puan, "d_B"),
          "veri_bosluksuz": OO.ozet([o for o in puan if not o["veri_boslugu"]], "d"),
          "girişte_A": OO.ozet([o for o in puan if o["A_giris"]], "d")}
    for k in sorted({o["kaynak"] for o in puan}):
        ik[f"kaynak_{k}"] = OO.ozet([o for o in puan if o["kaynak"] == k], "d")
    for k in sorted({o["coz"] for o in puan}):
        ik[f"coz_{k}"] = OO.ozet([o for o in puan if o["coz"] == k], "d")
    rg = [o for o in tet if o.get("ln_hacim") is not None and o.get("abs_gun_r") is not None]
    ik["hacim_kontrol"] = OO.ols_kume([[o["ln_hacim"], o["abs_gun_r"]] for o in rg], [o["d"] for o in rg],
                                      [o["gun"] for o in rg]) if rg else None
    rap["ikincil"] = ik
    rap["otopsi"] = otopsi(tet)
    return rap


def otopsi(tet: list[dict]) -> dict:
    """Kazanan (d > 0) / kaybeden (d < 0) ortak özellik tablosu (kart otopsi_plani)."""
    out = {}
    for ad, g in (("kazanan", [o for o in tet if o["d"] > 0]), ("kaybeden", [o for o in tet if o["d"] < 0])):
        if not g:
            out[ad] = {"n": 0}
            continue

        def ort(k):
            v = [o[k] for o in g if o.get(k) is not None]
            return float(np.mean(v)) if v else None
        sat = Counter(o.get("satici") for o in g if o.get("satici"))
        out[ad] = {"n": len(g), "d_ort": ort("d"), "mae_sonra": ort("mae_sonra"), "mfe_sonra": ort("mfe_sonra"),
                   "sure_dk": ort("sure_dk"), "ilk5_hacim": ort("ilk5_hacim"), "oyn60_bp": ort("oyn60_bp"),
                   "xu_gun_yon": ort("xu_gun_yon"), "saat": dict(Counter(o["saat"] for o in g)),
                   "satici_ilk3": sat.most_common(3), "mlb_pay": sum(1 for o in g if o.get("satici") == "MLB") / len(g)}
    return out


# ---------------------------------------------------------------- akış
def yukle_gercek(baslangic: str) -> tuple[list[str], dict, list]:
    gunler = K.islem_gunleri()
    on = K._onceki(baslangic, gunler) or baslangic
    arsiv = {}
    for g in gunler:
        if g >= on:
            a = _oku(ARSIV / f"{g}.json")
            if a:
                arsiv[g] = a
    sinyal = []
    if SINYAL.exists():
        for s in SINYAL.read_text(encoding="utf-8").splitlines():
            if s.strip():
                try:
                    sinyal.append(json.loads(s))
                except ValueError:
                    pass
    return gunler, arsiv, sinyal


def kos(gunler, arsiv, sinyal, fiyat, tak, sab, S, kart, akd=None, baslangic: str = BASLANGIC,
        sayim: bool = False, bakis: int | None = None) -> dict:
    """Uçtan uca. Bakışa ulaşılmadıysa (ya da sayim) yalnız sayım döner; 'puan' alanı yok."""
    akd = akd or gun_akd
    ev, s1 = havuz(gunler, arsiv, sinyal, fiyat, baslangic)
    ol, s2 = eleme(ev, gunler, fiyat, tak, sab, akd)
    gunl = OO.olayli_gunler(ol)
    out = {"kart": KART, "baslangic": baslangic, "havuz": len(ev), "olay": len(ol), "olayli_gun": len(gunl),
           "eleme": dict(s1 + s2), "gunluk": dict(Counter(o["gun"] for o in ol)),
           "kaynak": dict(Counter(o["kaynak"] for o in ol)), "coz": dict(Counter(o["coz"] for o in ol)),
           "veri_boslugu": sum(o["veri_boslugu"] for o in ol), "bakislar": kart.get("bakislar")}
    b = OO.bakis_sec(len(gunl), kart.get("bakislar"))
    if bakis is not None:
        if bakis not in (kart.get("bakislar") or []) or bakis > len(gunl):
            raise SystemExit(f"bakış {bakis} geçersiz ya da ulaşılmadı (olaylı gün {len(gunl)})")
        b = bakis
    out["bakis"] = None if sayim else b
    if sayim or b is None:
        sonraki = min((x for x in kart.get("bakislar") or [] if x > len(gunl)), default=None)
        out["durum"] = f"SAYIM (getiri yok): olaylı gün {len(gunl)}" + (f", sıradaki bakış {sonraki}" if sonraki else "")
        return out
    sec = OO.ilk_gunler(ol, b)
    puan = [puanla_olay(o, fiyat(o["gun"]), akd(o["gun"]).get(o["hs"]), S) for o in sec]
    out["rapor"] = bakis_raporu(puan, kart, b)
    out["durum"] = f"BAKIŞ {b}: {out['rapor']['hukum']}"
    return out


def metin(o: dict) -> str:
    sat = [f"== {o['kart']} · başlangıç {o['baslangic']} · {o['durum']}",
           f"havuz {o['havuz']} · olay {o['olay']} · olaylı gün {o['olayli_gun']} · veri boşluğu {o['veri_boslugu']}",
           "eleme: " + (" · ".join(f"{k} {v}" for k, v in sorted(o["eleme"].items())) or "yok"),
           "kaynak: " + (" · ".join(f"{k} {v}" for k, v in sorted(o["kaynak"].items())) or "-")
           + " | çözünürlük: " + (" · ".join(f"{k} {v}" for k, v in sorted(o["coz"].items())) or "-"),
           "gün: " + (" · ".join(f"{g[5:]} {n}" for g, n in sorted(o["gunluk"].items())) or "-")]
    r = o.get("rapor")
    if r:
        sat += [f"-- BAKIŞ {r['bakis']} · kapı t {r['kapi_t']:.3f} · HÜKÜM {r['hukum']}",
                OO.ozet_satir("birincil d (ÇIK−TUT)", r["birincil"])
                + f" · tetik {r['tetik']} ({OO.yuzde(r['tetik_oran'])}) · yürütülemedi {r['yurutulemedi']}"
                + f" · dsr {OO.f(r['birincil']['dsr'], 3, False)}"]
        for k, z in r["ikincil"].items():
            if k == "hacim_kontrol":
                sat.append(f"   hacim kontrol (tetiklenen): {z}")
            else:
                sat.append("   " + OO.ozet_satir(k, z))
        sat.append(f"   otopsi: {json.dumps(r['otopsi'], ensure_ascii=False)}")
    return "\n".join(sat)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sayim", action="store_true", help="bakışa ulaşılsa bile yalnız sayım")
    ap.add_argument("--bakis", type=int, default=None, help="ulaşılmış bir bakış günü (20/40/60/80)")
    ap.add_argument("--baslangic", default=BASLANGIC, help="yalnız sayım provası için (karttan farklıysa sayım zorunlu)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    kart = OK.kart_oku(KART)
    sayim = a.sayim or a.baslangic != kart["baslangic"]
    gunler, arsiv, sinyal = yukle_gercek(a.baslangic)
    cek, tak = OO.hak_takvim()
    o = kos(gunler, arsiv, sinyal, KO.fiyat_gun, tak, KO.kitap_sabitleri(), KO.sozlesme(), kart,
            baslangic=a.baslangic, sayim=sayim, bakis=a.bakis)
    o["takvim_cekildi"] = cek
    print(json.dumps(o, ensure_ascii=False, default=str) if a.json else metin(o) + f"\ntakvim çekildi: {cek}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
