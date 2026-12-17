"""AKD30 ön kayıt mühür hattı (D12 · GELISIM_4x20.md:98; ayrıntı GELISIM_4x20_ayrinti.md:894-916).

Keşif ile hüküm ayrılır: her kural kartı `C:/dev/akd30/onkayit/<kart>.json` olarak yazılır, SHA-256 ile
`C:/dev/_notlar/akd30/ON_KAYIT_MUHUR.txt`'ye mühürlenir; karne yalnız `baslangic` gününden (mühürden sonra) sayar.

Alt komutlar:
  python onkayit.py yeni <kart> [--aile akd30 --deneme N --sdG bp --min-gun 20]   şablon yaz (DOLDUR alanlarıyla)
  python onkayit.py muhurle <dosya>          sha256 + ON_KAYIT_MUHUR.txt satırı (kart ise önce denetler)
  python onkayit.py dogrula                  tüm mühür satırları + kartların kaynak hash'i; bozuk varsa çıkış 1
  python onkayit.py liste                    kartlar: aile, N, kapı t, min gün, başlangıç, mühür durumu
  python onkayit.py kapi [<dosya>] --plan 20,40,60,80 [--plan ...] [--deneme N] [--yontem obf]
                                             çoklu bakış kapısı tablosu; dosya verilirse mühürsüz taslağa yazar

Kurallar (istatistik):
  kapı t = max(2,5 ; √(2·ln N)), N = AİLE deneme sayısı (kural başına değil; defter `akd30` sınıfı).
  Orijinal ön kayıttaki kapı daha sıkıysa o geçerli (etkin = max); hiçbir kapı gevşetilmez.
  MDE = 2,8·sdG/√n (z 0,975 + z 0,80; karne_olcu.Z_GUC); gereken gün = (2,8·sdG/etki)².
  Deflated Sharpe: Bailey & López de Prado (2014), beklenen en büyük SR (False Strategy Theorem).

Çoklu bakış kapısı (Bilal 17.12; KAPI2_TARIH'ten sonra mühürlenen her hipotez kartı, `kapi_bakis` alanı):
  Kartın TÜM hüküm bakışlarında toplam yanlış-KABUL ≤ α_N = 1 − Φ(kapı t) (tek bakışın aile alfası).
  Örneklemler arası (ör. G geriye dönük + İ ileri) Šidák bölüşümü; örneklem içi birikimli bakışlarda Lan-DeMets
  O'Brien-Fleming alfa harcaması (sınırlar Armitage-McPherson-Rowe özyinelemeli integraliyle). Bakış n'de KABUL yalnız
  tek yönlü p ≤ alfa; gün portföyü t'sinde eşdeğeri t ≥ t eşiği (Student t, serbestlik n−1). Plan dışı bakış hüküm
  vermez; RED/BELİRSİZ kuralları bağlayıcı değildir (yanlış-KABUL'ü artırmaz). Önceki kartların kapısı değişmez.
  Gerekçe: 4 bakış × z kapısı + t(19) kuyruğu etkisiz kartta KABUL'ü %0,22'den ~%1,1'e çıkarıyordu (B15 hakemi, sim).
Salt standart kütüphane. Canlı modüllere dokunmaz.
"""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from statistics import NormalDist

AKD = Path(__file__).resolve().parents[1]
KART_DIR = Path(os.environ.get("ONKAYIT_DIR", AKD / "onkayit"))
MUHUR = Path(os.environ.get("ONKAYIT_MUHUR", "C:/dev/_notlar/akd30/ON_KAYIT_MUHUR.txt"))
Z_GUC = 2.80
KAPI_TABAN = 2.5
EULER = 0.5772156649015329
HARIC = ["2026-11-17", "2026-11-16 12:40-14:43"]   # proje kararı (karne_olcu/akd30_kitap HARIC_*)
HACIM_SATIRI = "hacim ve |r_{t−1}| kontrollü regresyonda katsayı"
DOLDUR = "DOLDUR"
_N = NormalDist()
KAPI2_TARIH = "2026-12-17 08:00:00 +0300"   # bu andan sonra mühürlenen hipotez kartı kapi_bakis taşır (Bilal 17.12)
KAPI2_YONTEM = ("obf", "pocock")
KAPI2_MIN_BAKIS = 20                         # KARAR: hüküm ≥ 20 gün
KAPI2_KURAL = ("çoklu bakış kapısı (Bilal 17.12): kartın tüm hüküm bakışlarında toplam yanlış-KABUL ≤ α_N = "
               "1 − Φ(kapi_t(N)); örneklemler (ör. G ve İ) arası Šidák, örneklem içinde Lan-DeMets O'Brien-Fleming alfa "
               "harcaması; bakış n'de KABUL yalnız tek yönlü p ≤ alfa (gün portföyü t'sinde t ≥ t, serbestlik n−1); "
               "plan dışı bakış hüküm vermez; RED/BELİRSİZ kuralları bağlayıcı değildir.")

ZORUNLU = {
    "hipotez": ["kart", "tur", "hipotez", "h0", "metrik", "birim", "ufuk", "stop", "kapi", "min_gun", "guc", "aile",
                "aile_deneme", "kapi_t", "deflated_sharpe", "hacim_kontrol", "baslangic", "muhur_tarihi", "haric", "kaynak"],
    "izleme_esigi": ["kart", "tur", "amac", "seri", "olcu", "degerlendirme", "bayrak", "yanlis_alarm", "gerekce",
                     "eylem", "baslangic", "muhur_tarihi"],
}


# ---------------------------------------------------------------- istatistik
def kapi_t(n_deneme: int) -> float:
    """max(2,5 ; √(2 ln N)): N bağımsız boş denemede beklenen en büyük |t|'nin üst yaklaşımı."""
    n = max(int(n_deneme), 1)
    return max(KAPI_TABAN, math.sqrt(2 * math.log(n))) if n > 1 else KAPI_TABAN


def beklenen_max_z(n_deneme: int) -> float:
    """E[max Z_1..N] ≈ (1−γ)Φ⁻¹(1−1/N) + γΦ⁻¹(1−1/(N·e)) (Bailey & López de Prado 2014, FST)."""
    n = max(int(n_deneme), 2)
    return (1 - EULER) * _N.inv_cdf(1 - 1 / n) + EULER * _N.inv_cdf(1 - 1 / (n * math.e))


def dsr(sr: float, T: int, n_deneme: int, carpiklik: float = 0.0, basiklik: float = 3.0,
        var_sr: float | None = None) -> dict:
    """Deflated Sharpe (periyot başına SR, T gözlem). var_sr verilmezse boş hipotez varyansı 1/(T−1).
    SR0 = √V·E[max Z]; DSR = Φ((SR−SR0)·√(T−1) / √(1 − γ3·SR + (γ4−1)/4·SR²))."""
    if T < 3:
        return {"sr0": None, "dsr": None}
    V = var_sr if var_sr is not None else 1.0 / (T - 1)
    sr0 = math.sqrt(V) * beklenen_max_z(n_deneme)
    pay = 1 - carpiklik * sr + (basiklik - 1) / 4 * sr * sr
    if pay <= 0:
        return {"sr0": sr0, "dsr": None}
    return {"sr0": sr0, "dsr": _N.cdf((sr - sr0) * math.sqrt(T - 1) / math.sqrt(pay))}


def mde(sdG: float, n: int) -> float:
    return Z_GUC * sdG / math.sqrt(n)


def gereken_gun(sdG: float, etki: float) -> int:
    return math.ceil((Z_GUC * sdG / etki) ** 2)


def etkin_kapi(kart: dict) -> float:
    """Orijinal kapı ile aile kapısının sıkı olanı (gevşetme yok). Çoklu bakış kapılı kartta son örneklemin son bakış
    eşiği (yalnız özet/liste içindir; hüküm bakis_esigi() ile verilir)."""
    k = kart.get("kapi") or {}
    t0 = k.get("t_min") if isinstance(k, dict) else None
    tf = kapi_t(int(kart.get("aile_deneme") or 1))
    kb = kart.get("kapi_bakis")
    if isinstance(kb, dict) and isinstance(kb.get("esik"), list) and kb["esik"]:
        tf = max(tf, float(kb["esik"][-1][-1]["t"]))
    return max(tf, float(t0)) if t0 is not None else tf


# ---------------------------------------------------------------- çoklu bakış kapısı (Bilal 17.12)
def _q(x: float) -> float:
    """Standart normal üst kuyruk Q(x) = 1 − Φ(x), küçük kuyrukta kesin."""
    return _N.cdf(-x)


def alfa_kart(n_deneme: int) -> float:
    """Kartın tek yönlü toplam alfası: tek bakışlı aile kapısının (kapi_t) kuyruğu."""
    return _q(kapi_t(n_deneme))


def t_ust(t: float, df: int) -> float:
    """P(T_df > t), df tamsayı ≥ 1 (Abramowitz & Stegun 26.7.3-26.7.4 kapalı seri; scipy gerekmez)."""
    df = int(df)
    if df < 1:
        raise ValueError("serbestlik ≥ 1")
    if t < 0:
        return 1.0 - t_ust(-t, df)
    th = math.atan(t / math.sqrt(df))
    s, c2 = math.sin(th), math.cos(th) ** 2
    if df % 2:
        if df == 1:
            a = 2 * th / math.pi
        else:
            terim = top = math.cos(th)
            for j in range(1, (df - 1) // 2):
                terim *= c2 * (2 * j) / (2 * j + 1)
                top += terim
            a = 2 / math.pi * (th + s * top)
    else:
        terim = top = 1.0
        for j in range(1, df // 2):
            terim *= c2 * (2 * j - 1) / (2 * j)
            top += terim
        a = s * top
    return max(0.0, (1.0 - a) / 2)


def t_ters(p: float, df: int) -> float:
    """t_ust(x, df) = p olan x (tek yönlü üst kuyruk, 0 < p < 0,5); ikiye bölme."""
    if not 0 < p < 0.5:
        raise ValueError("0 < p < 0,5 olmalı")
    lo, hi = 0.0, 1.0
    while t_ust(hi, df) > p:
        lo, hi = hi, hi * 2
        if hi > 1e9:
            raise ValueError("t eşiği bulunamadı")
    for _ in range(200):
        orta = (lo + hi) / 2
        if t_ust(orta, df) > p:
            lo = orta
        else:
            hi = orta
        if hi - lo < 1e-12 * max(1.0, hi):
            break
    return (lo + hi) / 2


def harcama(t: float, alfa: float, yontem: str = "obf") -> float:
    """Lan-DeMets alfa harcama işlevi, bilgi oranı t ∈ [0, 1]; harcama(1) = alfa."""
    if t <= 0:
        return 0.0
    t = min(t, 1.0)
    if yontem == "obf":
        return 2 * _q(_N.inv_cdf(1 - alfa / 2) / math.sqrt(t))
    if yontem == "pocock":
        return alfa * math.log(1 + (math.e - 1) * t)
    raise ValueError(f"yöntem bilinmiyor: {yontem}")


def _izgara(a: float, b: float, adim: float) -> tuple[list[float], list[float]]:
    m = max(401, int(math.ceil((b - a) / adim)) + 1)
    if m > 8001:
        raise ValueError("bakışlar çok sık (ızgara > 8001 nokta)")
    m += 1 - m % 2                                 # Simpson: tek sayı
    h = (b - a) / (m - 1)
    return [a + i * h for i in range(m)], [h / 3 * (1 if i in (0, m - 1) else (4 if i % 2 else 2)) for i in range(m)]


def z_sinirlari(bilgi, alfa: float, yontem: str = "obf") -> list[float]:
    """Tek yönlü grup-ardışık üst sınırlar (z ölçeği). bilgi = artan birikimli bilgi (ör. olaylı gün sayısı).
    H0'da skor S_k = Z_k·√t_k bağımsız artımlı (t_k = bilgi_k / bilgi_son); her bakışta harcanan alfa artımı
    özyinelemeli sayısal integralle (Armitage-McPherson-Rowe 1969; Jennison & Turnbull 2000 §19) tam karşılanır."""
    I = [float(x) for x in bilgi]
    if not I or I[0] <= 0 or any(b <= a for a, b in zip(I, I[1:])):
        raise ValueError("bilgi pozitif ve kesin artan olmalı")
    t = [x / I[-1] for x in I]
    adim = min([math.sqrt(t[0])] + [math.sqrt(b - a) for a, b in zip(t, t[1:])]) / 10
    kok2pi = math.sqrt(2 * math.pi)
    sinir: list[float] = []
    x = w = f = None
    for k, tk in enumerate(t):
        hedef = harcama(tk, alfa, yontem) - (harcama(t[k - 1], alfa, yontem) if k else 0.0)
        if k == 0:
            b = -_N.inv_cdf(hedef) if hedef > 1e-300 else 40.0
        else:
            d = math.sqrt(tk - t[k - 1])
            gw = [wi * fi for wi, fi in zip(w, f)]

            def gecis(bz: float) -> float:
                c = bz * math.sqrt(tk)
                return sum(g * _q((c - u) / d) for g, u in zip(gw, x))

            if hedef <= 1e-300:
                b = 40.0
            else:
                lo, hi = -10.0, 40.0
                if gecis(lo) < hedef:
                    raise ValueError("harcama hedefi karşılanamıyor")
                for _ in range(100):
                    orta = (lo + hi) / 2
                    if gecis(orta) > hedef:
                        lo = orta
                    else:
                        hi = orta
                b = (lo + hi) / 2
        sinir.append(b)
        if k == len(t) - 1:
            break
        sd = math.sqrt(tk)
        xn, wn = _izgara(-10 * sd, b * sd, adim)
        if k == 0:
            fn = [math.exp(-0.5 * (s / sd) ** 2) / (sd * kok2pi) for s in xn]
        else:
            fn = [sum(g * math.exp(-0.5 * ((s - u) / d) ** 2) for g, u in zip(gw, x)) / (d * kok2pi) for s in xn]
        x, w, f = xn, wn, fn
    return sinir


def cok_bakis_kapi(n_deneme: int, plan, yontem: str = "obf") -> dict:
    """Kartın kapi_bakis tablosu (her çağrı yeni kopya; hesap önbellekte). plan = örneklem başına artan hüküm bakışları (birim: olaylı gün), ör. [[20, 40, 60, 80]]
    ya da G + İ için [[150], [20, 60]]. Yalnız bilgi bakışları (hüküm vermeyen) plana yazılmaz."""
    if yontem not in KAPI2_YONTEM:
        raise ValueError(f"yöntem: {KAPI2_YONTEM}")
    if not isinstance(plan, (list, tuple)) or not plan:
        raise ValueError("plan boş")
    temiz = []
    for o in plan:
        if not isinstance(o, (list, tuple)) or not o or any(isinstance(n, bool) or not isinstance(n, int) for n in o):
            raise ValueError(f"örneklem tamsayı listesi olmalı: {o}")
        if o[0] < KAPI2_MIN_BAKIS or any(b <= a for a, b in zip(o, o[1:])):
            raise ValueError(f"bakışlar ≥ {KAPI2_MIN_BAKIS} ve kesin artan olmalı: {o}")
        temiz.append([int(n) for n in o])
    return json.loads(_kapi_tablo(int(n_deneme), tuple(tuple(o) for o in temiz), yontem))


@functools.lru_cache(maxsize=64)
def _kapi_tablo(n_deneme: int, plan: tuple, yontem: str) -> str:
    temiz = [list(o) for o in plan]
    a = alfa_kart(n_deneme)
    a_o = -math.expm1(math.log1p(-a) / len(temiz))        # Šidák: 1 − (1 − a)^(1/S)
    esik = []
    for o in temiz:
        z = z_sinirlari(o, a_o, yontem)
        esik.append([{"n": n, "alfa": float(f"{_q(zk):.6g}"), "z": round(zk, 4), "t": round(t_ters(_q(zk), n - 1), 4)}
                     for n, zk in zip(o, z)])
    return json.dumps({"surum": 2, "kural": KAPI2_KURAL, "yontem": yontem, "N": int(n_deneme),
                       "alfa_toplam": float(f"{a:.6g}"), "alfa_orneklem": float(f"{a_o:.6g}"), "plan": temiz, "esik": esik},
                      ensure_ascii=False)


def eski_kart(kart: dict) -> bool:
    """KAPI2_TARIH'ten önce mühürlenmiş kart: çoklu bakış kapısı aranmaz (mühür bozulmaz, kapısı değişmez)."""
    mt = str(kart.get("muhur_tarihi") or "")
    if not mt:
        return False
    try:
        return dt.datetime.strptime(mt, "%Y-%m-%d %H:%M:%S %z") < dt.datetime.strptime(KAPI2_TARIH, "%Y-%m-%d %H:%M:%S %z")
    except ValueError:
        return mt[:19] < KAPI2_TARIH[:19]


def bakis_esigi(kart: dict, n: int, orneklem: int = 0) -> dict:
    """Puanlayıcının tek kapısı: bakış n'nin satırı {n, alfa, z, t}; kapi.t_min daha sıkıysa t onu alır.
    Plan dışı bakışta ValueError (hüküm verilmez)."""
    kb = kart.get("kapi_bakis")
    if not isinstance(kb, dict) or not isinstance(kb.get("esik"), list):
        raise ValueError("kart çoklu bakış kapısı taşımıyor (eski kart: etkin_kapi)")
    for r in kb["esik"][orneklem]:
        if r["n"] == n:
            k = kart.get("kapi") or {}
            t0 = k.get("t_min") if isinstance(k, dict) else None
            return {**r, "t": max(float(r["t"]), float(t0)) if t0 is not None else float(r["t"])}
    raise ValueError(f"plan dışı bakış: n={n} (plan {kb['plan'][orneklem]}); hüküm verilmez")


def kabul_mu(kart: dict, n: int, t: float | None = None, p: float | None = None, orneklem: int = 0) -> bool:
    """Bakış n'de birincil istatistik kapıyı geçti mi: gün portföyü t'si (t ≥ eşik) ya da tek yönlü p (p ≤ alfa).
    Kartın ek KABUL şartları (ort > 0, yarılar, asgari) puanlayıcıda ayrıca aranır."""
    r = bakis_esigi(kart, n, orneklem)
    if t is not None:
        return t >= r["t"]
    if p is not None:
        return p <= r["alfa"]
    raise ValueError("t ya da p ver")


def _kapi2_denetle(kart: dict) -> list[str]:
    kb = kart.get("kapi_bakis")
    if isinstance(kb, dict) and _doldur_var(kb):
        return []                                   # "DOLDUR kalmış" zaten yazıldı
    if not isinstance(kb, dict):
        return ["eksik: kapi_bakis (çoklu bakış kapısı, Bilal 17.12: onkayit.py kapi <dosya> --plan 20,40,60,80)"]
    try:
        ref = cok_bakis_kapi(int(kart.get("aile_deneme")), kb.get("plan"), kb.get("yontem", "obf"))
    except (TypeError, ValueError) as e:
        return [f"kapi_bakis geçersiz: {e}"]
    hata = []
    if kb.get("N") != kart.get("aile_deneme"):
        hata.append("kapi_bakis N ≠ aile_deneme (aile değiştiyse: onkayit.py kapi yeniden)")
    es = kb.get("esik")
    if not isinstance(es, list) or [[r.get("n") for r in o] for o in es] != ref["plan"]:
        hata.append("kapi_bakis eşik satırları plana uymuyor")
    else:
        for o, ro in zip(es, ref["esik"]):
            for r, rr in zip(o, ro):
                if (abs(float(r["t"]) - rr["t"]) > 5e-4 or abs(float(r["z"]) - rr["z"]) > 5e-4
                        or abs(float(r["alfa"]) - rr["alfa"]) > 1e-4 * rr["alfa"]):
                    hata.append(f"kapi_bakis eşiği yeniden hesapla uyuşmuyor (n={r.get('n')}): elle değiştirilmiş")
    k = kart.get("kapi") or {}
    if "kapi_bakis" not in str(k.get("kural", "") if isinstance(k, dict) else ""):
        hata.append("kapi.kural KABUL eşiğini kapi_bakis tablosuna bağlamıyor")
    return hata


# ---------------------------------------------------------------- kart
def sablon(kart: str, aile: str = "akd30", deneme: int | None = None, sdG: float | None = None, min_gun: int = 20) -> dict:
    n = deneme
    return {
        "kart": kart, "tur": "hipotez", "surum": 1,
        "hipotez": DOLDUR + ": tek yönlü H1 (mekanizma cümlesiyle)", "h0": DOLDUR + ": ort ≤ 0",
        "metrik": DOLDUR + ": TEK birincil metrik (ör. kayma-net XU030 fazlası, bp)",
        "birim": "gün portföyü tG (gün başı eşit ağırlık; karne_olcu.gun_portfoyu)",
        "ufuk": DOLDUR + ": tek birincil ufuk", "stop": DOLDUR + ": stop tanımı (yoksa 'yok')",
        "kapi": {"t_min": None, "kural": DOLDUR + ": KABUL = bakış n'de birincil t ≥ kapi_bakis eşiği (+ ek şartlar); "
                                             "RED/BELİRSİZ cümlesi", "asgari": "olaylı gün ≥ 15 ve olay ≥ 30"},
        "kapi_bakis": {"plan": DOLDUR + ": örneklem başına hüküm bakışları, ör. [[20,40,60,80]] ya da G+İ [[G_n],[20,60]]; "
                                        "sonra: onkayit.py kapi <dosya> --plan 20,40,60,80", "yontem": "obf"},
        "min_gun": min_gun,
        "guc": {"sdG_bp": sdG, "n": min_gun, "mde_bp": round(mde(sdG, min_gun), 1) if sdG else None,
                "formul": "MDE = 2,8·sdG/√n"},
        "aile": aile, "aile_deneme": n if n is not None else DOLDUR,
        "kapi_t": round(kapi_t(n), 3) if n else DOLDUR,
        "deflated_sharpe": {"N": n, "beklenen_max_t": round(beklenen_max_z(n), 3) if n else None, "sr_gozlenen": None,
                            "T": None, "dsr": None, "not": "hüküm anında dsr() ile doldurulur"},
        "hacim_kontrol": HACIM_SATIRI + ": " + DOLDUR,
        "baslangic": DOLDUR + ": YYYY-AA-GG (mühürden SONRAKİ ilk işlem günü)",
        "muhur_tarihi": "", "haric": HARIC, "kaynak": DOLDUR,
    }


def _doldur_var(x) -> bool:
    if isinstance(x, dict):
        return any(_doldur_var(v) for v in x.values())
    if isinstance(x, list):
        return any(_doldur_var(v) for v in x)
    return isinstance(x, str) and DOLDUR in x


def denetle(kart: dict) -> list[str]:
    """Boş liste = mühürlenebilir."""
    tur = kart.get("tur", "hipotez")
    if tur not in ZORUNLU:
        return [f"tur bilinmiyor: {tur}"]
    hata = [f"eksik: {a}" for a in ZORUNLU[tur] if a not in kart or kart[a] in (None, "", [], {}) and a != "muhur_tarihi"]
    if _doldur_var(kart):
        hata.append("DOLDUR kalmış")
    if tur == "hipotez":
        if HACIM_SATIRI not in str(kart.get("hacim_kontrol", "")):
            hata.append("hacim kontrol satırı yok")
        try:
            if float(kart.get("min_gun", 0)) < 20:
                hata.append("min_gun < 20 (hüküm ≥ 20 işlem günü)")
        except (TypeError, ValueError):
            hata.append("min_gun sayı değil")
        if not eski_kart(kart):
            hata += _kapi2_denetle(kart)
    b = str(kart.get("baslangic", ""))
    try:
        dt.date.fromisoformat(b[:10])
    except ValueError:
        hata.append("baslangic tarih değil")
    return hata


def kart_yolu(ad: str, kok: Path | None = None) -> Path:
    return (kok or KART_DIR) / f"{ad}.json"


def kart_oku(ad: str, kok: Path | None = None) -> dict:
    return json.loads(kart_yolu(ad, kok).read_text(encoding="utf-8"))


def sayilan_gunler(kart: dict, gunler) -> list[str]:
    """Karne yalnız baslangic ve sonrasını sayar; HARIC tam günleri çıkar (aralık dışlaması olay düzeyinde karne_olcu'da)."""
    b = str(kart["baslangic"])[:10]
    tam = {h for h in kart.get("haric", HARIC) if len(h) == 10}
    return [g for g in sorted(gunler) if g >= b and g not in tam]


# ---------------------------------------------------------------- mühür
def sha256(yol: Path) -> str:
    return hashlib.sha256(Path(yol).read_bytes()).hexdigest()


def _norm(yol) -> str:
    return str(Path(yol).resolve()).replace("\\", "/")


def muhur_satirlari(muhur: Path | None = None) -> list[dict]:
    muhur = muhur or MUHUR
    out = []
    if not muhur.exists():
        return out
    for ln in muhur.read_text(encoding="utf-8").splitlines():
        if not ln.strip() or ln.lstrip().startswith("#"):
            continue
        p = [x.strip() for x in ln.split("|")]
        if len(p) >= 3:
            out.append({"tarih": p[0], "dosya": p[1], "sha256": p[2]})
    return out


def _simdi() -> str:
    return dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")


def muhurle(dosya, muhur: Path | None = None, simdi: str | None = None) -> dict:
    muhur = muhur or MUHUR
    yol = Path(dosya)
    if not yol.exists():
        raise FileNotFoundError(yol)
    if yol.suffix == ".json":
        kart = json.loads(yol.read_text(encoding="utf-8"))
        hata = denetle(kart)
        if hata:
            raise ValueError("mühürlenemez: " + "; ".join(hata))
        if not kart.get("muhur_tarihi"):
            kart["muhur_tarihi"] = simdi or _simdi()
            yol.write_text(json.dumps(kart, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    h = sha256(yol)
    for s in muhur_satirlari(muhur):
        if _norm(s["dosya"]) == _norm(yol):
            if s["sha256"] == h:
                return {"durum": "zaten", "dosya": _norm(yol), "sha256": h, "tarih": s["tarih"]}
            raise ValueError(f"{yol.name} {s['tarih']} tarihinde başka hash'le mühürlü: düzeltme = YENİ dosya + yeni mühür")
    t = simdi or _simdi()
    yeni = not muhur.exists()
    muhur.parent.mkdir(parents=True, exist_ok=True)
    with muhur.open("a", encoding="utf-8") as f:
        if yeni:
            f.write("# AKD30 on kayit muhurleri: tarih-saat | dosya | sha256\n")
        f.write(f"{t} | {_norm(yol)} | {h}\n")
    return {"durum": "muhurlendi", "dosya": _norm(yol), "sha256": h, "tarih": t}


def _git_var(repo: str, commit: str) -> bool | None:
    try:
        r = subprocess.run(["git", "-C", repo, "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True, timeout=20)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return None


def dogrula(muhur: Path | None = None, kok: Path | None = None) -> dict:
    kok = kok or KART_DIR
    sat = []
    for s in muhur_satirlari(muhur):
        p = Path(s["dosya"])
        d = "YOK" if not p.exists() else ("TAMAM" if sha256(p) == s["sha256"] else "BOZUK")
        sat.append({**s, "durum": d})
    muhurlu = {_norm(s["dosya"]) for s in sat}
    kart = []
    for p in sorted(kok.glob("*.json")) if kok.exists() else []:
        try:
            k = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            kart.append({"kart": p.stem, "durum": "JSON BOZUK"})
            continue
        r = {"kart": k.get("kart", p.stem), "muhur": "VAR" if _norm(p) in muhurlu else "MÜHÜRSÜZ"}
        ks = k.get("kaynak_sha256")
        kyol = k.get("kaynak")
        if ks and kyol and Path(kyol).exists():
            r["kaynak"] = "TAMAM" if sha256(Path(kyol)) == ks else "BOZUK"
        km = k.get("kaynak_muhur") or {}
        if km.get("tur") == "git" and km.get("repo") and km.get("commit"):
            v = _git_var(km["repo"], km["commit"])
            r["git"] = {True: "TAMAM", False: "YOK", None: "denetlenemedi"}[v]
        kart.append(r)
    sorun = [s for s in sat if s["durum"] != "TAMAM"] + [k for k in kart if "BOZUK" in json.dumps(k, ensure_ascii=False)]
    return {"satir": sat, "kart": kart, "sorun": len(sorun)}


def liste(kok: Path | None = None, muhur: Path | None = None) -> list[dict]:
    kok = kok or KART_DIR
    muhurlu = {_norm(s["dosya"]): s for s in muhur_satirlari(muhur)}
    out = []
    for p in sorted(kok.glob("*.json")) if kok.exists() else []:
        k = json.loads(p.read_text(encoding="utf-8"))
        s = muhurlu.get(_norm(p))
        out.append({"kart": k.get("kart", p.stem), "tur": k.get("tur"), "aile": k.get("aile"), "N": k.get("aile_deneme"),
                    "kapi_t": round(etkin_kapi(k), 2) if k.get("tur") == "hipotez" and isinstance(k.get("aile_deneme"), int) else None,
                    "min_gun": k.get("min_gun"), "baslangic": k.get("baslangic"),
                    "muhur": ("TAMAM" if sha256(p) == s["sha256"] else "BOZUK") if s else "MÜHÜRSÜZ"})
    return out


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AKD30 ön kayıt mühür hattı (D12)")
    alt = ap.add_subparsers(dest="komut", required=True)
    y = alt.add_parser("yeni")
    y.add_argument("kart")
    y.add_argument("--aile", default="akd30")
    y.add_argument("--deneme", type=int)
    y.add_argument("--sdG", type=float)
    y.add_argument("--min-gun", type=int, default=20)
    m = alt.add_parser("muhurle")
    m.add_argument("dosya")
    alt.add_parser("dogrula")
    alt.add_parser("liste")
    kp = alt.add_parser("kapi")
    kp.add_argument("dosya", nargs="?")
    kp.add_argument("--plan", action="append", required=True, help="örneklem başına hüküm bakışları: --plan 20,40,60,80")
    kp.add_argument("--deneme", type=int)
    kp.add_argument("--yontem", default="obf", choices=KAPI2_YONTEM)
    a = ap.parse_args(argv)
    if a.komut == "kapi":
        try:
            plan = [[int(x) for x in p.split(",") if x.strip()] for p in a.plan]
            kart = json.loads(Path(a.dosya).read_text(encoding="utf-8")) if a.dosya else None
            if kart is not None and kart.get("muhur_tarihi"):
                print("RED: mühürlü kart değişmez (düzeltme = yeni dosya + yeni mühür)")
                return 1
            n = a.deneme if a.deneme is not None else (kart or {}).get("aile_deneme")
            kb = cok_bakis_kapi(int(n), plan, a.yontem)
        except (TypeError, ValueError, OSError) as e:
            print(f"RED: {e}")
            return 1
        print(f"N {kb['N']} · toplam alfa {kb['alfa_toplam']:.3g} · örneklem alfa {kb['alfa_orneklem']:.3g} · {kb['yontem']}")
        for i, o in enumerate(kb["esik"]):
            for r in o:
                print(f"  örneklem {i} | n {r['n']:4} | alfa {r['alfa']:.3g} | z {r['z']:.3f} | t {r['t']:.3f}")
        if kart is not None:
            kart["kapi_bakis"] = kb
            Path(a.dosya).write_text(json.dumps(kart, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"YAZILDI: {a.dosya} kapi_bakis")
        return 0
    if a.komut == "yeni":
        p = kart_yolu(a.kart)
        if p.exists():
            print(f"VAR: {p} (üzerine yazılmaz)")
            return 1
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(sablon(a.kart, a.aile, a.deneme, a.sdG, a.min_gun), ensure_ascii=False, indent=2) + "\n",
                     encoding="utf-8")
        print(f"YAZILDI: {p} (DOLDUR alanlarını doldur, sonra: onkayit.py muhurle {p})")
        return 0
    if a.komut == "muhurle":
        try:
            r = muhurle(a.dosya)
        except (ValueError, FileNotFoundError) as e:
            print(f"RED: {e}")
            return 1
        print(f"{r['durum'].upper()}: {r['tarih']} | {r['dosya']} | {r['sha256']}")
        return 0
    if a.komut == "dogrula":
        r = dogrula()
        for s in r["satir"]:
            print(f"{s['durum']:6} {s['tarih']} {s['dosya']}")
        for k in r["kart"]:
            print("kart  ", json.dumps(k, ensure_ascii=False))
        print(f"sorun: {r['sorun']}")
        return 1 if r["sorun"] else 0
    for k in liste():
        print(" | ".join(f"{v}" for v in k.values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
