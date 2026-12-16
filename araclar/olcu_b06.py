"""B06 puanlayıcı: yeni oyuncu (kart onkayit/AKD30-B06-YENIOYUNCU-1712.json, mühür 17.12.2026 02:07). Kart BİREBİR.

Olay: uygun (h, T)'de ilk 5 net alıcıdan olup CAL'da T'den önceki 60 günün hiçbirinde h'de ilk 5 olmamış kod = yeni oyuncu.
BAYRAKLI ⇔ en az bir yeni oyuncunun sırası ≤ 3; sıra 4-5'te yenisi olan (≤ 3'te olmayan) hisse ne bayraklı ne kontrol;
kontrol = aynı T'de uygun ve ilk 5'inde hiç yeni oyuncu olmayan hisse.
r = [(K_h(T+5)/A_h(T+1) − 1) − (K_X(T+5)/A_X(T+1) − 1)]·1e4 (bp, brüt; T+k XU030 günlük mum takvimi).
Birincil: olaylı günlerde D_T = ort(bayraklı r) − ort(kontrol r), hisse eşit; NW (Bartlett 4) t; kapı 2,884; iki yarı ⌈n/2⌉.

Takvimler: CAL (AKD; birleşik veride en az bir hissenin AKD'si olan gün) uygunluk + yeni oyuncu geriye bakışı (+ otopsi AKD
sürekliliği); XU030 günlük mum takvimi T+1..T+5 (fiyat) ve T−1/T−5 (hacim_kontrol). G için CAL esas (kart takvim_akd).
Eleme sırası: GÜN (haric_1117 → arife → endeks → T5_sinir) → HİSSE-GÜN (hak → fiyat_yok → hak_suphe; bayraklı da kontrol
da) → gun_esik (≥ 1 bayraklı + ≥ 5 kontrol) en sonda. Hisse-gün elemelerinin sırası yalnız sayımı etkiler (küme birleşimdir).

Komutlar (Python C:/dev/takas-analiz/.venv/Scripts/python.exe, cwd C:/dev/akd30):
  olcu_b06.py cek          fiyat (Fintables doğrudan uç; mumlar_gunluk_gh + endeks_mumlar_gunluk_gh) → veri/b06_mum.json
  olcu_b06.py muhur        veri_muhru (CSV sha + AKD JSON manifest) yeniden hesaplanır, kartla kıyas (salt okur)
  olcu_b06.py sayim        GETİRİSİZ: olaylar, eleme sayıları, CAL ↔ XU030 farkı, hak kapsamı, olay_referansi farkı
  olcu_b06.py G            TEK KOŞU: mühür → birincil + hüküm + ikinciller 1-13 + otopsi → veri/b06_G.json (varsa reddeder)
  olcu_b06.py G --duzeltme "<kod hatası>"   yalnız kod hatası düzeltmesi: eski sonuç arşivlenir, fark yazılır (kart bakis_G)
  olcu_b06.py ileri [--bugun YYYY-MM-DD]   İ sayımı (T ≥ 2026-12-17, GETİRİSİZ, fiyat dosyası açılmaz): nokta-zaman AKD,
                           akd_gec / akd_bekliyor, arife + endeks, İ olaylı gün → bakış n/20 · n/60, G'ye karşı olay hızı
                           → veri/b06_ileri.json (atomik)
İ-20 getirisiz sayım bu sürümde VAR (ileri); İ-60 hüküm koşusu (fiyat elemeleri + gun_esik + birleşik seri) henüz yok:
İ-60 kesiminden önce eklenecek.

Kartta açık bırakılıp burada yorumlanan noktalar (getiri okunmadan, 17.12):
  * NW tanımsız ve D ort ≤ 0 birlikteyse BELİRSİZ (B16 kalıbı; NW S = 0 yalnız sabit D'de olur).
  * hak türleri: d18_hak.json'daki tüm satırlar (temettu + sermaye); hak tarihi T+1'e eşitse atılmaz ((T+1, T+5] açık sol).
  * hak şüphesi zinciri T, T+1..T+5 (XU030 takvimi); T+1 için hem A(T+1)/K(T) hem K(T+1)/K(T).
  * ikincil 5 kümelenme sayımı: gün elemesinden sonra sıra ≤ 3 yeni olaylar (referans n_kurum_gun ile aynı).
  * ikincil 8 (T+10): hak (T+1, T+10], hak şüphesi ve fiyat yok T..T+10'a uzatılır; kontrol aynı kural; NW 9.
  * ikincil 9 gün sabit etkisi gün içi merkezlemeyle (kümeler gün → sabitler küme içinde, ek serbestlik düzeltmesi yok);
    ikincil 12 kurum sabiti kukla değişkenle (kurum kümelere iç içe değil); örneklem bayraklı ∪ kontrol (ara hisse yok).
  * otopsi 'T+1..T+5 ilk 5'te kalma' AKD sürekliliği → CAL'ın sonraki 5 günü.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import datetime as dt
import hashlib
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from statistics import NormalDist

import numpy as np

ARAC = Path(__file__).resolve().parent
AKD = ARAC.parent
VERI = AKD / "veri"
sys.path.insert(0, str(ARAC))

import karne_olcu as ko  # noqa: E402
import olcu_b16 as b16  # noqa: E402  yardımcılar (sha, akd_json_dosyalari, akd_yukle, mum_yukle, hak_yukle, _sorgu, _mum_sql); DEĞİŞTİRİLMEZ
import olcu_ortak as oo  # noqa: E402
import onkayit as ok  # noqa: E402

KART = AKD / "onkayit" / "AKD30-B06-YENIOYUNCU-1712.json"
RAW = b16.RAW
AKD_CSV = VERI / "akd_geri_2511.csv"
MUM = VERI / "b06_mum.json"
SONUC = VERI / "b06_G.json"
REF = Path("C:/dev/_notlar/akd30/uygulama_O21/b06/b06_g2_olaylar.csv")
HAK = VERI / "d18_hak.json"

EVREN = b16.EVREN                         # = olcu_b15.EVREN (kart olay_tanimi.evren)
DONDUR = "20261216"                       # G: AKD JSON dosya tarihi ≤ bu
GERI = 60                                 # CAL'da T'den önceki 60 gün
ILK = 5
BAYRAK_SIRA = 3
G_BAS, G_BIT = "2024-12-31", "2026-12-09"
FIYAT_SON = "2026-12-16"                  # G: T+5 ≤ bu (XU030 takvimi)
HARIC_T = frozenset({"2026-11-17"})
ARIFE_G = frozenset({"2025-06-05", "2025-10-28", "2026-03-19", "2026-05-26", "2026-10-28"})
ENDEKS_G = frozenset({"2024-12-31", "2025-03-28", "2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30",
                      "2026-09-30"})
HAK_ESIK = 0.105
UFUK, UFUK_UZUN = 5, 10
NW_GECIKME, NW_UZUN = 4, 9
KAPI = 2.884
AILE_N = 64
ASGARI_GUN, ASGARI_BAYRAK = 20, 30
GUN_MIN_B, GUN_MIN_K = 1, 5
PAY_BUYUK, PAY_BLOK = 0.10, 0.50
MSCI_AY, MSCI_SON_N = (2, 5, 8, 11), 3
PERM_N, PERM_TOHUM = 10_000, 1712
SUNUCU_TAVAN = 300
MUM_BAS = "2024-12-20"
MUM_PARCA = (("2024-12-20", "2025-06-01"), ("2025-06-01", "2025-12-01"), ("2025-12-01", "2026-06-01"),
             ("2026-06-01", "2026-12-17"))
KOL_B = lambda o: o["kol"] == "B"          # noqa: E731
KOL_K = lambda o: o["kol"] == "K"          # noqa: E731


# ---------------------------------------------------------------- veri mührü
def veri_muhru(dondur: str = DONDUR, raw: Path = RAW, csv_yol: Path = AKD_CSV) -> dict:
    """Kart veri_muhru: CSV sha256 + 'ad:sha256\\n' birleşiminin sha256'sı (dosya tarihi ≤ dondur, ad sırası; B16 ile aynı)."""
    fs = b16.akd_json_dosyalari(dondur, raw)
    am = "".join(f"{os.path.basename(f)}:{b16.sha(f)}\n" for f in fs)
    return {"akd_geri_2511.csv": b16.sha(csv_yol), "akd_json_manifest": hashlib.sha256(am.encode()).hexdigest(),
            "akd_json_dosya": len(fs)}


def muhur_dogrula(kart: dict, simdi: dict) -> list[str]:
    km = kart["veri_muhru"]
    return [f"{a}: kart {km[a][:12]}… ≠ şimdi {simdi[a][:12]}…" for a in ("akd_geri_2511.csv", "akd_json_manifest")
            if km[a] != simdi[a]]


# ---------------------------------------------------------------- AKD yapısı
def kaynak_haritasi(json_dosyalar: list[str], akd: dict) -> dict:
    """(gün, hisse) → 'json' | 'csv' (b16.akd_yukle kuralı: JSON'da olan (gün, hisse) JSON'dan)."""
    js = set()
    for f in json_dosyalar:
        h = os.path.basename(f).split("_akd_")[0]
        js.update((g, h) for g in json.load(open(f, encoding="utf-8"))["gunler"])
    return {k: ("json" if k in js else "csv") for k in akd}


def akd_yapisi(akd: dict, evren=EVREN) -> dict:
    """CAL (en az bir hissenin AKD'si olan gün), var[h], sıra (net_lot > 0; −net_lot, kod), ilk 5, Σ|net|/2, Σişlem_lot/2."""
    ev = set(evren)
    var, sira, ilk5, yarim, islem = defaultdict(set), {}, {}, {}, {}
    for (g, h), rows in akd.items():
        if h not in ev or not rows:
            continue
        var[h].add(g)
        al = sorted(((k, n) for k, n, _ in rows if n > 0), key=lambda x: (-x[1], x[0]))
        sira[(g, h)] = al
        ilk5[(g, h)] = frozenset(k for k, _ in al[:ILK])
        yarim[(g, h)] = sum(abs(n) for _, n, _ in rows) / 2
        il = [x for _, _, x in rows]
        islem[(g, h)] = sum(il) / 2 if all(x is not None for x in il) else None
    cal = sorted(set().union(*var.values())) if var else []
    return {"cal": cal, "ci": {d: i for i, d in enumerate(cal)}, "var": dict(var), "sira": sira, "ilk5": ilk5,
            "yarim": yarim, "islem": islem}


def hisse_gun(Y: dict, h: str, T: str) -> dict:
    """Kart uygunluk + yeni_oyuncu + bayrak + kontrol. durum: akd_yok | isinma | bosluk | B (bayraklı) | A (yeni yalnız
    sıra 4-5: ne bayraklı ne kontrol) | K (kontrol). yeni: [{kurum, sira, net_lot, pay, hacim_payi_akd}]."""
    v = Y["var"].get(h, set())
    if T not in v:
        return {"durum": "akd_yok"}
    i = Y["ci"][T]
    if i < GERI:
        return {"durum": "isinma"}
    pen = Y["cal"][i - GERI:i]
    if any(d not in v for d in pen):
        return {"durum": "isinma" if min(v) > pen[0] else "bosluk"}
    once = set().union(*(Y["ilk5"][(d, h)] for d in pen))
    al = Y["sira"][(T, h)]
    yar, il = Y["yarim"][(T, h)], Y["islem"][(T, h)]
    yeni = [{"kurum": k, "sira": j + 1, "net_lot": n, "pay": n / yar if yar else None,
             "hacim_payi_akd": n / il if il else None} for j, (k, n) in enumerate(al[:ILK]) if k not in once]
    d = "B" if any(y["sira"] <= BAYRAK_SIRA for y in yeni) else ("A" if yeni else "K")
    return {"durum": d, "yeni": yeni, "ilk3": [k for k, _ in al[:BAYRAK_SIRA]]}


# ---------------------------------------------------------------- takvim
def ileri(takvim: list[str], T: str, k: int) -> str | None:
    """T+k = XU030 takviminde T'den sonraki k. işlem günü."""
    j = bisect.bisect_right(takvim, T) + k - 1
    return takvim[j] if 0 <= j < len(takvim) else None


def geri(takvim: list[str], T: str, k: int) -> str | None:
    j = bisect.bisect_left(takvim, T) - k
    return takvim[j] if 0 <= j < len(takvim) else None


def gun_elemesi(T: str, takvim: list[str], arife=ARIFE_G, endeks=ENDEKS_G, son: str = FIYAT_SON) -> str | None:
    if T in HARIC_T:
        return "haric_1117"
    if T in arife:
        return "arife"
    if T in endeks:
        return "endeks"
    t5 = ileri(takvim, T, UFUK)
    if t5 is None or t5 > son:
        return "T5_sinir"
    return None


def msci_gunleri(takvim: list[str]) -> set[str]:
    """İkincil 6: Şubat/Mayıs/Ağustos/Kasım son 3 işlem günü (XU030 takvimi)."""
    by = defaultdict(list)
    for d in takvim:
        by[d[:7]].append(d)
    return {d for m, L in by.items() if int(m[5:]) in MSCI_AY for d in sorted(L)[-MSCI_SON_N:]}


def takvim_denetim(Y: dict, takvim: list[str], bas: str = G_BAS, bit: str = G_BIT) -> dict:
    """Kart takvim_akd: CAL ↔ XU030 farkı (G için CAL esas) + endeks/arife günlerinin takvimle tutarlılığı."""
    cal, xs = Y["cal"], set(takvim)
    lo, hi = max(cal[0], takvim[0]), min(cal[-1], takvim[-1])
    son = {}
    for d in takvim:
        son[d[:7]] = d
    endeks_xu = sorted(d for m, d in son.items() if int(m[5:]) in (3, 6, 9, 12) and bas <= d <= bit)
    cs = {}
    for d in cal:
        cs[d[:7]] = d
    endeks_cal = sorted(d for m, d in cs.items() if int(m[5:]) in (3, 6, 9, 12) and bas <= d <= bit)
    return {"CAL": [cal[0], cal[-1], len(cal)], "XU030": [takvim[0], takvim[-1], len(takvim)], "ortak_aralik": [lo, hi],
            "yalniz_CAL": [d for d in cal if lo <= d <= hi and d not in xs],
            "yalniz_XU030": [d for d in takvim if lo <= d <= hi and d not in Y["ci"]],
            "endeks_kart": sorted(ENDEKS_G), "endeks_xu030": endeks_xu, "endeks_cal": endeks_cal,
            "endeks_uyumlu": endeks_xu == sorted(ENDEKS_G) == endeks_cal,
            "arife_takvimde": all(d in xs and d in Y["ci"] for d in ARIFE_G)}


# ---------------------------------------------------------------- fiyat elemeleri ve r
def hisse_gun_fiyat(h: str, T: str, hs: dict, xu: dict, takvim: list[str], hak: dict, ufuk: int = UFUK,
                    getiri: bool = True) -> tuple[str | None, float | None]:
    """Kart haric (hisse-gün): hak (T+1, T+ufuk] → 'hak'; T..T+ufuk hisse mumu ya da XU030 A(T+1)/K(T+ufuk) yok → 'fiyat_yok';
    |A(T+1)/K(T) − 1| ya da T+1..T+ufuk günlük |K(t)/K(t−1) − 1| > %10,5 → 'hak_suphe'. getiri=False: r hesaplanmaz."""
    gunler = [T] + [ileri(takvim, T, k) for k in range(1, ufuk + 1)]
    if None in gunler:
        return "fiyat_yok", None
    T1, Tu = gunler[1], gunler[-1]
    if any(T1 < t <= Tu for t, _ in hak.get(h, ())):
        return "hak", None
    H = hs.get(h, {})
    m = [H.get(d) for d in gunler]
    xa, xk = (xu.get(T1) or (None,) * 5)[0], (xu.get(Tu) or (None,) * 5)[3]
    if any(x is None or x[3] is None or x[3] <= 0 for x in m) or m[1][0] is None or m[1][0] <= 0 \
            or xa is None or xk is None or xa <= 0 or xk <= 0:
        return "fiyat_yok", None
    A1, K = m[1][0], [x[3] for x in m]
    if abs(A1 / K[0] - 1) > HAK_ESIK or any(abs(K[j] / K[j - 1] - 1) > HAK_ESIK for j in range(1, len(K))):
        return "hak_suphe", None
    if not getiri:
        return None, None
    return None, ((K[-1] / A1 - 1) - (xk / xa - 1)) * 1e4


def _ek(o: dict, hs: dict, xu: dict, takvim: list[str]) -> None:
    """Otopsi + hacim_kontrol alanları (hüküm vermez). MAE/MFE: T+1..T+5 günlük düşük/yüksek, A_h(T+1)'e göre − XU030 kapanış
    getirisi (A_X(T+1)'e göre), bp."""
    H = hs.get(o["h"], {})
    g = lambda d, j: (H.get(d) or (None,) * 5)[j] if d else None          # noqa: E731
    gx = lambda d, j: (xu.get(d) or (None,) * 5)[j] if d else None        # noqa: E731
    T = o["T"]
    T1, T5 = ileri(takvim, T, 1), ileri(takvim, T, UFUK)
    A1, XA1 = g(T1, 0), gx(T1, 0)
    o["A1"] = A1
    mae = mfe = None
    for k in range(1, UFUK + 1):
        d = ileri(takvim, T, k)
        if g(d, 1) and g(d, 2) and gx(d, 3):
            xr = gx(d, 3) / XA1 - 1
            lo, hi = (g(d, 2) / A1 - 1 - xr) * 1e4, (g(d, 1) / A1 - 1 - xr) * 1e4
            mae = lo if mae is None else min(mae, lo)
            mfe = hi if mfe is None else max(mfe, hi)
    o["mae"], o["mfe"] = mae, mfe
    KT, K1, K5_ = g(T, 3), g(geri(takvim, T, 1), 3), g(geri(takvim, T, 5), 3)
    XT, X5_ = gx(T, 3), gx(geri(takvim, T, 5), 3)
    o["hacim_T"] = g(T, 4)
    o["r_T"] = KT / K1 - 1 if KT and K1 else None
    o["r_T5"] = KT / K5_ - 1 if KT and K5_ else None
    o["kovala"] = ((KT / K5_ - 1) - (XT / X5_ - 1)) * 1e4 if KT and K5_ and XT and X5_ else None
    o["xu_pencere"] = (gx(T5, 3) / XA1 - 1) * 1e4
    o["bosluk"] = (A1 / KT - 1) * 1e4 if KT else None


# ---------------------------------------------------------------- olay/kayıt üretimi
def kayitlar(Y: dict, kaynak: dict, hs: dict, xu: dict, takvim: list[str], hak: dict, bas: str = G_BAS, bit: str = G_BIT,
             arife=ARIFE_G, endeks=ENDEKS_G, son: str = FIYAT_SON, fiyat: bool = True, getiri: bool = False,
             evren=EVREN) -> tuple[list[dict], list[dict], Counter, set]:
    """CAL'da [bas, bit] her T × evren. Dönüş: (gün elemesinden sonraki B/A/K hisse-gün kayıtları (fiyat=True ise 'neden' =
    hisse-gün elemesi | None, getiri=True ise 'r'), aday olaylar (sıra ≤ 3 yeni oyuncu, gün elemesinden ÖNCE, 'durum' =
    gün elemesi | None), eleme sayacı, gün elemesinden sonra en az 1 bayraklısı olan günler (gun_esik payda))."""
    el, aday, kay, once_B = Counter(), [], [], set()
    for T in Y["cal"]:
        if not (bas <= T <= bit):
            continue
        hg = {h: hisse_gun(Y, h, T) for h in evren}
        gd = gun_elemesi(T, takvim, arife, endeks, son)
        for h, x in hg.items():
            el[f"uygunluk:{x['durum']}"] += 1
            for y in x.get("yeni", ()):
                if y["sira"] <= BAYRAK_SIRA:
                    aday.append({"h": h, "T": T, **y, "kaynak": kaynak.get((T, h)), "durum": gd})
        nb = sum(x["durum"] == "B" for x in hg.values())
        if gd:
            el[f"gun:{gd}"] += 1
            if nb:
                el[f"gun_olayli:{gd}"] += 1
                el[f"gun_bayrakli_hg:{gd}"] += nb
            continue
        if nb:
            once_B.add(T)
        for h, x in hg.items():
            if x["durum"] not in ("B", "A", "K"):
                continue
            o = {"h": h, "T": T, "kol": x["durum"], "yeni": x["yeni"], "ilk3": x["ilk3"], "kaynak": kaynak.get((T, h))}
            if fiyat:
                o["neden"], r = hisse_gun_fiyat(h, T, hs, xu, takvim, hak, UFUK, getiri)
                if o["neden"]:
                    el[f"hg:{o['neden']}:{x['durum']}"] += 1
                elif getiri:
                    o["r"] = r
                    _ek(o, hs, xu, takvim)
            kay.append(o)
    return kay, aday, el, once_B


def gun_esli(kay: list[dict], bayrak, kontrol, alan: str | None = "r", gunler: set | None = None) -> list[dict]:
    """Olaylı günler (T sırası): ≥ GUN_MIN_B bayraklı ve ≥ GUN_MIN_K kontrol (kart gun_esik). {T, D, C, na, nb}; hisse eşit.
    alan=None: yalnız sayım (D hesaplanmaz)."""
    by = defaultdict(lambda: ([], []))
    for o in kay:
        if (alan and o.get(alan) is None) or (gunler is not None and o["T"] not in gunler):
            continue
        v = o[alan] if alan else 0.0
        if bayrak(o):
            by[o["T"]][0].append(v)
        elif kontrol(o):
            by[o["T"]][1].append(v)
    out = []
    for T, (a, b) in sorted(by.items()):
        if len(a) >= GUN_MIN_B and len(b) >= GUN_MIN_K:
            x = {"T": T, "na": len(a), "nb": len(b)}
            if alan:
                x["C"] = float(np.mean(b))
                x["D"] = float(np.mean(a)) - x["C"]
            out.append(x)
    return out


# ---------------------------------------------------------------- istatistik + hüküm
def seri_ozet(s: list[dict], gecikme: int = NW_GECIKME) -> dict:
    """Kart birim: NW t = karne_olcu.nw_t(D, gecikme); iki yarı = ilk ⌈n/2⌉ / kalan (T sırası); basit t, poz oran, iki yönlü p."""
    D = np.array([x["D"] for x in s], dtype=float)
    n = len(D)
    if n == 0:
        return {"n": 0, "na": 0, "nb": 0, "ort": None, "nw_t": None}
    h1 = math.ceil(n / 2)
    t = ko.nw_t(D, gecikme)
    return {"n": n, "ort": float(D.mean()), "sd": float(D.std(ddof=1)) if n > 1 else None, "nw_t": t, "nw_gecikme": gecikme,
            "t_basit": ko.t_ort(D), "poz_oran": float((D > 0).mean()),
            "iki_yonlu_p": 2 * (1 - NormalDist().cdf(abs(t))) if t is not None else None,
            "yari1": float(D[:h1].mean()), "yari2": float(D[h1:].mean()) if n > h1 else None,
            "yari1_aralik": [s[0]["T"], s[h1 - 1]["T"], h1], "yari2_aralik": [s[h1]["T"], s[-1]["T"], n - h1] if n > h1 else None,
            "na": int(sum(x["na"] for x in s)), "nb": int(sum(x["nb"] for x in s))}


def hukum(z: dict, kapi: float = KAPI) -> tuple[str, str]:
    """Kart kapi.kural (G): KABUL = ort > 0, NW t ≥ kapı, iki yarı ayrı > 0, olaylı gün ≥ 20, bayraklı hisse-gün ≥ 30.
    RED = ort ≤ 0 (asgari sağlanmışken). NW varyansı ≤ 0 / t tanımsız → BELİRSİZ. Arası BELİRSİZ."""
    if z.get("n", 0) < ASGARI_GUN or z.get("na", 0) < ASGARI_BAYRAK:
        return "BELİRSİZ", f"asgari sağlanmadı (olaylı gün {z.get('n', 0)} / bayraklı hisse-gün {z.get('na', 0)})"
    if z.get("nw_t") is None:
        return "BELİRSİZ", "NW varyansı ≤ 0 / t tanımsız"
    if z["ort"] <= 0:
        return "RED", "D ort ≤ 0"
    y2 = z.get("yari2")
    if z["nw_t"] >= kapi and z["yari1"] > 0 and y2 is not None and y2 > 0:
        return "KABUL", "ort > 0, NW t ≥ kapı, iki yarı > 0"
    neden = []
    if z["nw_t"] < kapi:
        neden.append(f"NW t {z['nw_t']:.2f} < {kapi}")
    if z["yari1"] <= 0 or y2 is None or y2 <= 0:
        neden.append("bir yarı ≤ 0")
    return "BELİRSİZ", ", ".join(neden)


# ---------------------------------------------------------------- ikinciller
def kurum_agirlikli(kay: list[dict], s: list[dict]) -> list[dict]:
    """(1) B_T = kurum içi bayraklı hisse ortalaması → kurumlar arası eşit; aynı kontrol (C_T)."""
    gun = {x["T"]: x for x in s}
    by = defaultdict(lambda: defaultdict(list))
    for o in kay:
        if KOL_B(o) and o["T"] in gun and o.get("r") is not None:
            for y in o["yeni"]:
                if y["sira"] <= BAYRAK_SIRA:
                    by[o["T"]][y["kurum"]].append(o["r"])
    return [{"T": T, "D": float(np.mean([np.mean(v) for v in by[T].values()])) - gun[T]["C"], "na": len(by[T]),
             "nb": gun[T]["nb"]} for T in sorted(by)]


def permutasyon(kay: list[dict], s: list[dict], gozlenen: float, n: int = PERM_N, tohum: int = PERM_TOHUM) -> dict:
    """(11) Bayrak etiketleri aynı T'deki (bayraklı ∪ kontrol) hisseler arasında karıştırılır (gün başı bayraklı sayısı korunur);
    istatistik ort(D); tek yönlü p = (k+1)/(n+1)."""
    gun = {x["T"] for x in s}
    e = sorted([o for o in kay if o["T"] in gun and o["kol"] in ("B", "K") and o.get("r") is not None], key=lambda o: o["T"])
    if not e:
        return {"p": None}
    Ts = sorted(gun)
    gi = {T: i for i, T in enumerate(Ts)}
    dix = np.array([gi[o["T"]] for o in e])
    r = np.array([o["r"] for o in e], dtype=float)
    lab = np.array([o["kol"] == "B" for o in e])
    G = len(Ts)
    cnt = np.bincount(dix, minlength=G)
    nbay = np.bincount(dix, weights=lab.astype(float), minlength=G).astype(int)
    nkon = cnt - nbay
    bas = np.concatenate([[0], np.cumsum(cnt)[:-1]])
    pos = np.arange(len(e)) - bas[dix]
    esik = nbay[dix]
    rng = np.random.default_rng(tohum)
    k = 0
    for _ in range(n):
        perm = np.lexsort((rng.random(len(e)), dix))          # gün blokları korunur, blok içi rastgele
        yeni = np.empty(len(e), dtype=bool)
        yeni[perm] = pos < esik
        sa = np.bincount(dix, weights=r * yeni, minlength=G)
        sb = np.bincount(dix, weights=r * ~yeni, minlength=G)
        if (sa / nbay - sb / nkon).mean() >= gozlenen - 1e-12:
            k += 1
    return {"p": (k + 1) / (n + 1), "n": n, "tohum": tohum, "gun": G, "hisse_gun": len(e)}


def hacim_regresyon(kay: list[dict], gun: set) -> dict | None:
    """(9) kart hacim_kontrol: r ~ BAYRAK + ln(T hacim TL) + r_T + |r_T| + r_T−5..T + gün sabiti; gün kümeli sd.
    Gün sabiti gün içi merkezlemeyle (sabitler kümelere iç içe → ek serbestlik düzeltmesi yok)."""
    R = [o for o in kay if o["T"] in gun and o["kol"] in ("B", "K") and o.get("r") is not None and o.get("hacim_T")
         and o["hacim_T"] > 0 and o.get("r_T") is not None and o.get("r_T5") is not None]
    if not R:
        return None
    X = np.array([[float(KOL_B(o)), math.log(o["hacim_T"]), o["r_T"], abs(o["r_T"]), o["r_T5"]] for o in R])
    y = np.array([o["r"] for o in R], dtype=float)
    Ts = [o["T"] for o in R]
    by = defaultdict(list)
    for i, T in enumerate(Ts):
        by[T].append(i)
    Xd, yd = X.copy(), y.copy()
    for ix in by.values():
        Xd[ix] -= X[ix].mean(axis=0)
        yd[ix] -= y[ix].mean()
    res = oo.ols_kume(Xd, yd, Ts)
    if res is None:
        return None
    return {"bayrak_b": res["b"][1], "bayrak_t": res["t"][1], "n": res["n"], "kume": res["kume"],
            "degiskenler": ["sabit(≈0)", "BAYRAK", "ln(hacim TL T)", "r_T", "|r_T|", "r_T−5..T"], "b": res["b"], "t": res["t"]}


def kurum_fe(kay: list[dict], gun: dict) -> dict | None:
    """(12) Olay düzeyi (sıra ≤ 3 alımları; bayraklı ∪ kontrol hisse-gün): (r_h − C_T) ~ YENİ + kurum sabiti (kukla);
    yalnız G'de en az bir yeni olayı olan kurumlar; gün kümeli sd."""
    K12 = {y["kurum"] for o in kay if KOL_B(o) and o["T"] in gun and o.get("r") is not None
           for y in o["yeni"] if y["sira"] <= BAYRAK_SIRA}
    rows = []
    for o in kay:
        if o["T"] not in gun or o["kol"] not in ("B", "K") or o.get("r") is None:
            continue
        yk = {y["kurum"] for y in o["yeni"] if y["sira"] <= BAYRAK_SIRA}
        for kd in o["ilk3"]:
            if kd in K12:
                rows.append((kd, o["T"], o["r"] - gun[o["T"]]["C"], float(kd in yk)))
    if not rows:
        return None
    ks = sorted({r[0] for r in rows})
    ki = {k: i for i, k in enumerate(ks)}
    X = np.zeros((len(rows), len(ks)))
    for i, (kd, _, _, yeni) in enumerate(rows):
        X[i, 0] = yeni
        if ki[kd] > 0:
            X[i, ki[kd]] = 1.0                 # ilk kurum taban (sabit terim)
    res = oo.ols_kume(X, [r[2] for r in rows], [r[1] for r in rows])
    if res is None:
        return None
    return {"yeni_b": res["b"][1], "yeni_t": res["t"][1], "n": res["n"], "kume": res["kume"], "kurum": len(ks),
            "yeni_satir": int(sum(r[3] for r in rows))}


def ikinciller(kay: list[dict], s: list[dict], aday: list[dict], V: dict) -> dict:
    """Kart kapi.ikincil 1-13 (hüküm vermez). kay = hisse-gün elemelerinden sonra kalan kayıtlar (r'li)."""
    hs, xu, takvim, hak = V["hs"], V["xu"], V["takvim"], V["hak"]
    gun = {x["T"]: x for x in s}
    ik = {}
    ik["1_kurum_agirlikli"] = seri_ozet(kurum_agirlikli(kay, s))
    ik["2_genis_bayrak_ilk5"] = seri_ozet(gun_esli(kay, lambda o: o["kol"] in ("B", "A"), KOL_K))
    S = ko.sozlesme()
    kom = float(S.get("komisyon_bp", 0.0))
    gp = defaultdict(list)
    for o in kay:
        if KOL_B(o) and o["T"] in gun:
            kb = ko.kayma_bp(o.get("A1"), S)
            if kb is not None:
                gp[o["T"]].append(o["r"] - kom - kb)
    v = [float(np.mean(gp[T])) for T in sorted(gp)]
    ik["3_bayrakli_mutlak_net"] = {"gun": len(v), "ort": float(np.mean(v)) if v else None, "tG": ko.t_ort(v),
                                   "nw_t": ko.nw_t(v, NW_GECIKME), "olay": sum(len(x) for x in gp.values()),
                                   "komisyon_bp": kom, "kayma": "karne_olcu.kayma_bp(A_h(T+1)), gidiş-dönüş"}
    ik["4_pay_ge_10"] = seri_ozet(gun_esli(kay, lambda o: KOL_B(o) and any(
        y["sira"] <= BAYRAK_SIRA and (y["pay"] or 0) >= PAY_BUYUK for y in o["yeni"]), KOL_K))
    nkg = Counter((a["T"], a["kurum"]) for a in aday if a["durum"] is None)
    ik["5_kumelenme_haric"] = seri_ozet(gun_esli(kay, lambda o: KOL_B(o) and any(
        y["sira"] <= BAYRAK_SIRA and nkg[(o["T"], y["kurum"])] == 1 for y in o["yeni"]), KOL_K))
    ms = msci_gunleri(takvim)
    ik["6_msci_haric"] = {**seri_ozet([x for x in s if x["T"] not in ms]), "haric_gun": sum(x["T"] in ms for x in s)}
    ik["7_blok_haric"] = seri_ozet(gun_esli(kay, lambda o: KOL_B(o) and any(
        y["sira"] <= BAYRAK_SIRA and y["pay"] is not None and y["pay"] < PAY_BLOK for y in o["yeni"]), KOL_K))
    el10 = Counter()
    for o in kay:
        n10, o["r10"] = hisse_gun_fiyat(o["h"], o["T"], hs, xu, takvim, hak, UFUK_UZUN, True)
        if n10:
            el10[f"{n10}:{o['kol']}"] += 1
    ik["8_uzun_T10"] = {**seri_ozet(gun_esli(kay, KOL_B, KOL_K, "r10"), NW_UZUN), "ek_eleme": dict(el10)}
    ik["9_hacim_kontrol"] = hacim_regresyon(kay, set(gun))
    ik["10_kaynak_csv"] = seri_ozet(gun_esli(kay, lambda o: KOL_B(o) and o["kaynak"] == "csv", KOL_K))
    ik["10_kaynak_json"] = seri_ozet(gun_esli(kay, lambda o: KOL_B(o) and o["kaynak"] == "json", KOL_K))
    ik["11_permutasyon"] = permutasyon(kay, s, seri_ozet(s)["ort"]) if s else {"p": None}
    ik["12_kurum_sabit"] = kurum_fe(kay, gun)
    Bk = [o for o in kay if KOL_B(o) and o["T"] in gun]
    Kk = [o for o in kay if KOL_K(o) and o["T"] in gun]
    ik["13_bilesim"] = {"bayrakli_hisse": Counter(o["h"] for o in Bk).most_common(),
                        "kontrol_hisse": Counter(o["h"] for o in Kk).most_common(),
                        "kurum_ilk10": Counter(y["kurum"] for o in Bk for y in o["yeni"] if y["sira"] <= BAYRAK_SIRA).most_common(10)}
    return ik


# ---------------------------------------------------------------- otopsi
def _ozet_kol(L: list[dict], alanlar: list[str]) -> dict:
    out = {"n": len(L)}
    for a in alanlar:
        v = [o[a] for o in L if o.get(a) is not None]
        out[a] = float(np.median(v)) if v else None
    return out


def otopsi(kay: list[dict], s: list[dict], aday: list[dict], Y: dict) -> dict:
    """Kart otopsi_plani: bayraklı olay e = r − C_T > 0 (kazanan) / ≤ 0 (kaybeden); D_T > 0 / ≤ 0 günler."""
    gun = {x["T"]: x for x in s}
    nkg = Counter((a["T"], a["kurum"]) for a in aday if a["durum"] is None)
    cal, ci = Y["cal"], Y["ci"]
    B = [o for o in kay if KOL_B(o) and o["T"] in gun]
    for o in B:
        o["e"] = o["r"] - gun[o["T"]]["C"]
        yy = [y for y in o["yeni"] if y["sira"] <= BAYRAK_SIRA]
        o["sira_min"] = min(y["sira"] for y in yy)
        o["pay_max"] = max((y["pay"] or 0) for y in yy)
        o["net_lot_max"] = max(y["net_lot"] for y in yy)
        o["kurumlar"] = [y["kurum"] for y in yy]
        o["cok_hisse"] = any(nkg[(o["T"], y["kurum"])] > 1 for y in yy)
        o["r_T_bp"] = o["r_T"] * 1e4 if o.get("r_T") is not None else None
        n, i = 0, ci[o["T"]] - 1                           # aynı hissede ardışık (CAL) bayraklı gün sayısı
        while i >= 0 and hisse_gun(Y, o["h"], cal[i])["durum"] == "B":
            n += 1
            i -= 1
        o["ardisik"] = n
        sonra = cal[ci[o["T"]] + 1: ci[o["T"]] + 1 + UFUK]  # yeni oyuncu CAL'ın sonraki 5 gününde ilk 5'te mi (AKD; getiri değil)
        o["kalici"] = (float(np.mean([sum(y["kurum"] in Y["ilk5"].get((d, o["h"]), ()) for d in sonra) / len(sonra)
                                      for y in yy])) if sonra else None)
    alan = ["e", "r", "mae", "mfe", "sira_min", "pay_max", "net_lot_max", "r_T_bp", "kovala", "xu_pencere", "bosluk",
            "ardisik", "kalici"]
    kaz, kyb = [o for o in B if o["e"] > 0], [o for o in B if o["e"] <= 0]

    def oran(L, f):
        return float(np.mean([bool(f(o)) for o in L])) if L else None
    res = {"tanim": "e = r − C_T (gün kontrol ort); MAE/MFE = T+1..T+5 düşük/yüksek A_h(T+1)'e göre − XU030 kapanış getirisi (bp); "
                    "kovala = T−5..T birikimli XU030 fazlası; bosluk = A(T+1)/K(T) − 1; ardisik = önceki ardışık bayraklı CAL günü; "
                    "kalici = yeni oyuncunun sonraki 5 CAL gününde ilk 5'te olduğu gün oranı; medyanlar. KAP geri alım kesişimi: veri "
                    "bu puanlayıcıya bağlı değil (K7)."}
    for ad, L in (("kazanan", kaz), ("kaybeden", kyb)):
        res[ad] = {**_ozet_kol(L, alan), "json_payi": oran(L, lambda o: o["kaynak"] == "json"),
                   "cok_hisse_payi": oran(L, lambda o: o["cok_hisse"]), "xu_yukari": oran(L, lambda o: o["xu_pencere"] > 0),
                   "pay_ge_25": oran(L, lambda o: o["pay_max"] >= 0.25), "sira": dict(Counter(o["sira_min"] for o in L)),
                   "hisse_ilk5": Counter(o["h"] for o in L).most_common(5),
                   "kurum_ilk5": Counter(k for o in L for k in o["kurumlar"]).most_common(5)}

    def gun_ozet(G):
        Ts = {x["T"] for x in G}
        xs = [o["xu_pencere"] for o in B if o["T"] in Ts]
        return {"n": len(G), "D_medyan": float(np.median([x["D"] for x in G])) if G else None,
                "na_ort": float(np.mean([x["na"] for x in G])) if G else None,
                "nb_ort": float(np.mean([x["nb"] for x in G])) if G else None,
                "xu_pencere_medyan": float(np.median(xs)) if xs else None, "ay": Counter(x["T"][:7] for x in G).most_common(4)}
    res["gun_poz"] = gun_ozet([x for x in s if x["D"] > 0])
    res["gun_neg"] = gun_ozet([x for x in s if x["D"] <= 0])
    return res


# ---------------------------------------------------------------- referans + kapsam raporları
def neden_ben(Y: dict, h: str, T: str, kurum: str) -> str:
    if T not in Y["ci"]:
        return "T CAL'da yok"
    x = hisse_gun(Y, h, T)
    if x["durum"] not in ("B", "A", "K"):
        return x["durum"]
    y = [y for y in x["yeni"] if y["kurum"] == kurum]
    if not y:
        return "kurum yeni oyuncu değil"
    return f"sira {y[0]['sira']} > 3" if y[0]["sira"] > BAYRAK_SIRA else "?"


def referans_fark(aday: list[dict], Y: dict, ref_yol: Path = REF, bas: str = G_BAS, bit: str = G_BIT) -> dict:
    """Kart olay_referansi: (h, T, kurum) düzeyinde eşleşen / yalnız birinde / nedeni; ortak olaylarda sıra, net lot, pay,
    hacim payı, kaynak, durum (dahil|arife|endeks|1711), n_kurum_gun kıyası."""
    ref = {}
    with open(ref_yol, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ref[(r["h"], r["T"][:10], r["kurum"])] = r
    ben = {(a["h"], a["T"], a["kurum"]): a for a in aday}
    nkg = Counter((a["T"], a["kurum"]) for a in aday)
    dmap = {None: "dahil", "haric_1117": "1711"}
    c, ornek = Counter(), defaultdict(list)
    for k in sorted(ref.keys() | ben.keys(), key=lambda k: (k[1], k[0], k[2])):
        a, b = ref.get(k), ben.get(k)
        if b is None:
            nd = "G penceresi dışı" if not (bas <= k[1] <= bit) else neden_ben(Y, *k)
            c[f"yalniz_ref:{nd}"] += 1
            ornek[f"yalniz_ref:{nd}"].append(k)
            continue
        if a is None:
            c[f"yalniz_puanlayici:{dmap.get(b['durum'], b['durum'])}"] += 1
            ornek["yalniz_puanlayici"].append(k)
            continue
        f = []
        if int(a["sira"]) != b["sira"]:
            f.append("sira")
        if abs(float(a["net_lot"]) - b["net_lot"]) > 1e-6:
            f.append("net_lot")
        if abs(float(a["pay"]) - b["pay"]) > 1e-9:
            f.append("pay")
        ha, hb = a["hacim_payi_akd"], b["hacim_payi_akd"]
        if (ha in ("", "nan")) != (hb is None) or (hb is not None and abs(float(ha) - hb) > 1e-9):
            f.append("hacim_payi")
        if a["kaynak"] != b["kaynak"]:
            f.append("kaynak")
        if a["durum"] != dmap.get(b["durum"], b["durum"]):
            f.append("durum")
        if int(a["n_kurum_gun"]) != nkg[(k[1], k[2])]:
            f.append("n_kurum_gun")
        c["eslesen" if not f else "alan_farkli:" + ",".join(f)] += 1
        if f:
            ornek["alan_farkli"].append(k)
    return {"ref_olay": len(ref), "ref_dahil": sum(r["durum"] == "dahil" for r in ref.values()), "puanlayici_aday": len(ben),
            "sayac": dict(sorted(c.items())), "ornek": {a: [list(v) for v in L[:6]] for a, L in ornek.items()},
            "ref_sha256": b16.sha(ref_yol)}


def hak_kapsam(hak: dict, bas: str = "2025-01-01", son: str = FIYAT_SON) -> dict:
    """Kart haric 'hak': d18_hak.json G penceresi kapsamı yıl × hisse kayıt sayısı (evren)."""
    t = Counter()
    for h in EVREN:
        for d, _ in hak.get(h, ()):
            if bas <= d <= son:
                t[(d[:4], h)] += 1
    yil = sorted({y for y, _ in t} | {bas[:4], son[:4]})
    tum = [d for h in EVREN for d, _ in hak.get(h, ())]
    dosya = [d for L in hak.values() for d, _ in L]
    return {"ilk_kayit": min(tum) if tum else None, "ilk_kayit_dosya": min(dosya) if dosya else None, "yil": {y: {h: t[(y, h)] for h in EVREN if t[(y, h)]} for y in yil},
            "kayitsiz_hisse_yil": {y: [h for h in EVREN if not t[(y, h)]] for y in yil}}


def mum_kapsam(hs: dict, xu: dict, takvim: list[str]) -> dict:
    out, eks = {"XU030": [takvim[0], takvim[-1], len(takvim)]}, {}
    for h in EVREN:
        H = hs.get(h) or {}
        if not H:
            eks[h] = "mum yok"
            continue
        ds = sorted(H)
        ara = [d for d in takvim if ds[0] <= d <= ds[-1] and d not in H]
        disi = [d for d in ds if d not in xu]
        bos = [d for d in ds if H[d][0] is None or H[d][3] is None]
        out[h] = len(ds)
        if ara or disi or bos or ds[0] > takvim[0] or ds[-1] < takvim[-1]:
            eks[h] = {"ilk": ds[0], "son": ds[-1], "ara_eksik_n": len(ara), "ara_eksik": ara[:8], "xu030_disi": disi[:5],
                      "acilis_kapanis_bos": bos[:5]}
    out["eksik"] = eks
    return out


# ---------------------------------------------------------------- fiyat çekimi (Fintables doğrudan uç)
def _mum_parca(tablo: str, kod: str, a: str, b: str) -> list[dict]:
    r = b16._sorgu(b16._mum_sql(tablo, kod, a, b), f"AKD30 B06 ön kayıtlı test, {kod} günlük mum")
    if len(r) >= SUNUCU_TAVAN:
        da, db = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
        orta = (da + (db - da) // 2).isoformat()
        return _mum_parca(tablo, kod, a, orta) + _mum_parca(tablo, kod, orta, b)
    time.sleep(1.0)
    return r


def cek(yol: Path = MUM, son: str = FIYAT_SON) -> None:
    """30 hisse + XU030 günlük mum, MUM_BAS → son. Yarıda kalırsa .parca.json'dan sürer. Getiri hesaplamaz."""
    if yol.exists():
        print(f"mum: diskte, yeniden çekilmez ({yol.name})")
        return
    ara = yol.with_suffix(".parca.json")
    m = json.load(open(ara, encoding="utf-8")) if ara.exists() else {
        "cekildi": dt.datetime.now().isoformat(timespec="seconds"), "kaynak": "Fintables doğrudan uç (fintables_dogrudan.sorgu)",
        "sutun": ["d", "acilis", "yuksek", "dusuk", "kapanis", "hacim_tl"], "aralik": [MUM_BAS, son], "hisse": {}, "xu030": None}

    def satir(rows):
        out = {}
        for r in rows:
            d = str(r["d"])[:10]
            if MUM_BAS <= d <= son:
                out[d] = [d] + [float(r[c]) if r[c] not in ("", "None", "null") else None for c in ("a", "y", "l", "k", "v")]
        return [out[d] for d in sorted(out)]

    def hepsi(tablo, kod):
        rows = []
        for a, b in MUM_PARCA:
            rows += _mum_parca(tablo, kod, a, b)
        return satir(rows)

    def kaydet(p):
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    if m["xu030"] is None:
        m["xu030"] = hepsi("endeks_mumlar_gunluk_gh", "XU030")
        kaydet(ara)
    for h in EVREN:
        if h in m["hisse"]:
            continue
        m["hisse"][h] = hepsi("mumlar_gunluk_gh", h)
        kaydet(ara)
        print(f"  {h}: {len(m['hisse'][h])} gün", flush=True)
    kaydet(yol)
    ara.unlink(missing_ok=True)
    print(f"mum yazıldı → {yol} (XU030 {len(m['xu030'])} gün)")


# ---------------------------------------------------------------- yükleme, sayım, G
def yukle_hepsi() -> dict:
    hs, xu, takvim = b16.mum_yukle(MUM)
    fs = b16.akd_json_dosyalari(DONDUR)
    akd, bilgi = b16.akd_yukle(fs, AKD_CSV)
    return {"Y": akd_yapisi(akd), "kaynak": kaynak_haritasi(fs, akd), "akd_bilgi": bilgi, "hs": hs, "xu": xu,
            "takvim": takvim, "hak": b16.hak_yukle(HAK), "hak_cekildi": json.load(open(HAK, encoding="utf-8")).get("cekildi"),
            "fiyat_kaynagi": json.load(open(MUM, encoding="utf-8"))["kaynak"], "ref": REF}


def _kos_ayar(V: dict) -> dict:
    return {"bas": V.get("bas", G_BAS), "bit": V.get("bit", G_BIT), "arife": V.get("arife", ARIFE_G),
            "endeks": V.get("endeks", ENDEKS_G), "son": V.get("son", FIYAT_SON), "evren": V.get("evren", EVREN)}


def sayim(V: dict) -> dict:
    """GETİRİSİZ: r hesaplanmaz (fiyat elemeleri yalnız eleme kuralı olarak uygulanır)."""
    a = _kos_ayar(V)
    kay, aday, el, once_B = kayitlar(V["Y"], V["kaynak"], V["hs"], V["xu"], V["takvim"], V["hak"], fiyat=True, getiri=False, **a)
    dahil = [x for x in aday if x["durum"] is None]
    g0 = {x["T"] for x in dahil}
    kon0 = Counter(o["T"] for o in kay if KOL_K(o) and o["T"] in g0)
    s = gun_esli([o for o in kay if o["neden"] is None], KOL_B, KOL_K, alan=None)
    el["gun_esik"] = len(once_B - {x["T"] for x in s})
    n = len(s)
    h1 = math.ceil(n / 2)
    uy = Counter(o["h"] for o in kay if o["T"] in g0)
    return {"akd_bilgi": V["akd_bilgi"], "takvim": takvim_denetim(V["Y"], V["takvim"], a["bas"], a["bit"]),
            "akd_oncesi": {"aday": len(aday), "durum": dict(Counter((x["durum"] or "dahil") for x in aday)),
                           "olay": len(dahil), "bayrakli_hisse_gun": len({(x["h"], x["T"]) for x in dahil}), "olayli_gun": len(g0),
                           "sira": dict(sorted(Counter(x["sira"] for x in dahil).items())),
                           "kontrol_ort": round(float(np.mean([kon0[T] for T in g0])), 1) if g0 else None,
                           "kontrol_min": min(kon0[T] for T in g0) if g0 else None,
                           "uygun_hisse_gun": sum(1 for o in kay if o["T"] in g0), "hisse_sayisi": len({x["h"] for x in dahil}),
                           "json_olay": sum(x["kaynak"] == "json" for x in dahil), "uygun_hisse_olayli_gunde": len(uy),
                           "uygun_hisse_G": len({o["h"] for o in kay})},
            "eleme": dict(sorted(el.items())),
            "son": {"olayli_gun": n, "bayrakli_hisse_gun": sum(x["na"] for x in s), "kontrol_hisse_gun": sum(x["nb"] for x in s),
                    "kontrol_min": min((x["nb"] for x in s), default=None),
                    "yari1": [s[0]["T"], s[h1 - 1]["T"], h1] if n else None,
                    "yari2": [s[h1]["T"], s[-1]["T"], n - h1] if n > h1 else None,
                    "asgari_saglandi": n >= ASGARI_GUN and sum(x["na"] for x in s) >= ASGARI_BAYRAK},
            "referans": referans_fark(aday, V["Y"], V.get("ref", REF), a["bas"], a["bit"]) if V.get("ref", REF) else None,
            "hak": hak_kapsam(V["hak"]), "hak_cekildi": V.get("hak_cekildi"),
            "mum": mum_kapsam(V["hs"], V["xu"], V["takvim"])}


def G_kos(V: dict, kart: dict) -> dict:
    a = _kos_ayar(V)
    Y, hs, xu, takvim = V["Y"], V["hs"], V["xu"], V["takvim"]
    kay_hepsi, aday, el, once_B = kayitlar(Y, V["kaynak"], hs, xu, takvim, V["hak"], fiyat=True, getiri=True, **a)
    kay = [o for o in kay_hepsi if o["neden"] is None]
    s = gun_esli(kay, KOL_B, KOL_K)
    el["gun_esik"] = len(once_B - {x["T"] for x in s})
    z = seri_ozet(s)
    hk, neden = hukum(z, kart["kapi_t"])
    sr = z["ort"] / z["sd"] if z.get("sd") else None
    ds = ok.dsr(sr, z["n"], kart["aile_deneme"]) if sr is not None else {}
    ik = ikinciller(kay, s, aday, V)
    notlar = []
    if hk == "KABUL":
        k12, k9 = ik.get("12_kurum_sabit") or {}, ik.get("9_hacim_kontrol") or {}
        if k12.get("yeni_b") is not None and k12["yeni_b"] < 0:
            notlar.append("K4: kurum kimliği etkisi şüphesi (ikincil 12 YENİ katsayısı < 0)")
        if k9.get("bayrak_b") is not None and k9["bayrak_b"] <= 0:
            notlar.append("K11: T günü hareket şüphesi (hacim_kontrol BAYRAK ≤ 0)")
    gun = {x["T"] for x in s}
    res = {"kart": kart["kart"], "kos": dt.datetime.now().isoformat(timespec="seconds"), "hukum": hk, "neden": neden,
           "notlar": notlar, "kapi_t": kart["kapi_t"], "aile_deneme": kart["aile_deneme"], "birincil": z,
           "dsr": {"sr_gozlenen": sr, "T": z["n"], **ds, "beklenen_max_t": ok.beklenen_max_z(kart["aile_deneme"])},
           "sdG_gercek": z.get("sd"), "sdG_kart": kart["guc"]["sdG_bp"],
           "olay": sum(len([y for y in o["yeni"] if y["sira"] <= BAYRAK_SIRA]) for o in kay if KOL_B(o) and o["T"] in gun),
           "olayli_gun": z["n"], "bayrakli_hisse_gun": z["na"], "kontrol_hisse_gun": z["nb"], "eleme": dict(sorted(el.items())),
           "akd_bilgi": V.get("akd_bilgi"), "takvim": takvim_denetim(Y, takvim, a["bas"], a["bit"]),
           "fiyat_kaynagi": V.get("fiyat_kaynagi"), "hak_cekildi": V.get("hak_cekildi"), "hak_kapsam": hak_kapsam(V["hak"]),
           "referans": referans_fark(aday, Y, V["ref"], a["bas"], a["bit"]) if V.get("ref") else None,
           "seri": s, "ikincil": ik, "otopsi": otopsi(kay, s, aday, Y)}
    res["olaylar"] = [{k: v for k, v in o.items() if k not in ("neden",)} for o in kay if KOL_B(o) and o["T"] in gun]
    return res


# ---------------------------------------------------------------- İ (ileri izleme) sayımı: GETİRİSİZ
# Kart kapi.kural İLERİ İZLEME + İ BAKIŞ SAYIMI: T ≥ 2026-12-17; 'İ olaylı gün' = uygunluk, akd_gec, arife ve endeks
# elemelerinden sonra ≥ 1 bayraklı + ≥ 5 kontrol kalan T; kesim = b. olaylı günün T'si (dahil); b. bakış o günün T+5
# kapanışından sonra koşar. İ-20 getiri HESAPLAMAZ: fiyat dosyası (b06_mum.json) AÇILMAZ, XU030'dan yalnız TARİH takvimi
# okunur. Fiyat elemeleri (hak, hak_suphe, fiyat_yok) ve gun_esik yalnız İ-60 hüküm koşusunda (henüz yok).
# AKD nokta-zaman (kart olay_tanimi.akd): T günü YALNIZ dosya tarihi = T JSON'dan (yoksa akd_gec; T ≥ bugün ve o hissenin
# T dosyası henüz yoksa akd_bekliyor: elenmez, sayılır); geriye bakış günleri dosya tarihi ≤ T JSON'lar (dosya adı sırasında
# SON) + CSV. CAL (kart takvim_akd): G CAL (birleşik AKD, ≤ 2026-12-16) + 16.12'den sonraki XU030 işlem günleri (AKD'siz
# işlem günü CAL'da, her hisse için boşluk).
I_BAS = "2026-12-17"                       # kart olay_tanimi.pencere 'İ: T ≥ 2026-12-17' (baslangic_notu)
CAL_G_SON = "2026-12-16"                   # kart takvim_akd: İ CAL = 16.12'den sonraki BIST işlem günleri
ARIFE_I = frozenset({"2027-03-08",         # Ramazan Bayramı arifesi (Pzt; bayram 9-11 Mart)
                     "2027-10-28"})        # Cumhuriyet Bayramı arifesi (Prş). Kurban arifesi 2027-05-15 Cumartesi → seans yok
ENDEKS_I = frozenset({"2026-12-31", "2027-03-31", "2027-06-30", "2027-09-30", "2027-12-31"})   # kart haric 'endeks' İ
I_TANIM_SON = "2027-12-31"                 # ARIFE_I / ENDEKS_I bu tarihe kadar tanımlı; sonrası koşuda uyarı
SEANS_SONU = "18:15"                       # T dosyası bundan önce yazılmışsa 'erken_dosya' uyarısı (eleme değil)
ILERI = VERI / "b06_ileri.json"
G_KART_SAYIM = {"aday": 248, "olay": 241, "bayrakli_hisse_gun": 239, "olayli_gun": 188, "uygun_hisse_gun": 3376,
                "kontrol_ort": 15.4}       # kart guc.siklik (bilgi; G_ref aynı İ tanımıyla burada yeniden sayılır)


def xu030_tarihleri(a: str = I_BAS, b: str | None = None) -> list[str]:
    """XU030 günlük mum TAKVİMİ (Fintables doğrudan uç, endeks_mumlar_gunluk_gh): YALNIZ tarih sütunu (fiyat okunmaz).
    b16.xu030_tarihleri ile aynı sorgu (a − 3 günden başlar, İstanbul tarihi, d ≥ a süzülür); sorgu amacı B06."""
    b = b or (dt.date.today() + dt.timedelta(days=2)).isoformat()
    a0 = (dt.date.fromisoformat(a) - dt.timedelta(days=3)).isoformat()
    sql = (f"SELECT CAST(zaman_utc AT TIME ZONE 'Europe/Istanbul' AS date) AS d FROM endeks_mumlar_gunluk_gh WHERE kod = 'XU030' "
           f"AND zaman_utc >= TIMESTAMP '{a0} 00:00:00' AND zaman_utc < TIMESTAMP '{b} 00:00:00' ORDER BY zaman_utc LIMIT {SUNUCU_TAVAN}")
    r = b16._sorgu(sql, "AKD30 B06 İ sayımı, XU030 işlem takvimi (yalnız tarih, getirisiz)")
    if len(r) >= SUNUCU_TAVAN:
        raise RuntimeError("XU030 takvimi sunucu tavanında: sorgu parçalanmalı")
    return sorted({str(x["d"])[:10] for x in r if str(x["d"])[:10] >= a})


def surum_yukle(raw: Path | None = None, evren=None) -> tuple[dict, dict]:
    """Tüm AKD JSON'ları (dondurma yok): {(gün, hisse): [(dosya tarihi 'YYYY-MM-DD', rows), …] dosya adı sırasında} ve
    {hisse: {dosya tarihi: (yol, mtime)}}. Satır biçimi b16.akd_yukle ile aynı (kod, net_lot, işlem_lot|None)."""
    raw = RAW if raw is None else raw
    ev = set(EVREN if evren is None else evren)
    sur, dosya = defaultdict(list), defaultdict(dict)
    for f in b16.akd_json_dosyalari("99999999", raw):
        h = os.path.basename(f).split("_akd_")[0]
        if h not in ev:
            continue
        t = b16._tarih(f)
        fd = f"{t[:4]}-{t[4:6]}-{t[6:]}"
        d = json.load(open(f, encoding="utf-8"))
        if d.get("kod") not in (None, h):
            raise RuntimeError(f"{f}: kod {d.get('kod')} ≠ dosya adı {h}")
        dosya[h][fd] = (f, os.path.getmtime(f))
        for gun, lst in d["gunler"].items():
            sur[(gun, h)].append((fd, [(r[0], float(r[1]), (float(r[3]) if len(r) > 3 and r[3] not in (None, "") else None))
                                       for r in lst]))
    return dict(sur), {h: dict(v) for h, v in dosya.items()}


def surum_sec(sur: dict, csv_akd: dict, d: str, h: str, T: str):
    """Geriye bakış günü d'nin T anındaki AKD'si: dosya tarihi ≤ T olan SON JSON sürümü; JSON'da yoksa CSV; yoksa None."""
    for fd, rows in reversed(sur.get((d, h), ())):
        if fd <= T:
            return rows
    return csv_akd.get((d, h))


def T_surumu(sur: dict, T: str, h: str):
    """T günü AKD'si YALNIZ dosya tarihi = T JSON'dan (kart İ nokta-zaman); yoksa None."""
    for fd, rows in sur.get((T, h), ()):
        if fd == T:
            return rows
    return None


def ilk_gun_haritasi(sur: dict, csv_akd: dict, evren) -> dict:
    """{hisse: [(gün, o güne ait en erken dosya tarihi | '' (CSV)), …] gün sırasında}: T anında bilinen ilk AKD günü için."""
    m = defaultdict(dict)
    for (d, h), rows in csv_akd.items():
        if h in evren and rows:
            m[h][d] = ""
    for (d, h), v in sur.items():
        if h in evren:
            fds = [fd for fd, rows in v if rows]
            if fds and d not in m[h]:
                m[h][d] = min(fds)
    return {h: sorted(x.items()) for h, x in m.items()}


def _ilk_gun(ilk: dict, h: str, T: str) -> str | None:
    for d, fd in ilk.get(h, ()):
        if fd <= T:
            return d
    return None


def yapi_T(sur: dict, csv_akd: dict, cal: list[str], ci: dict, T: str, ilk: dict, evren) -> dict:
    """T için nokta-zaman AKD yapısı (akd_yapisi biçimi): CAL = cal (İ CAL); pencere [T−60, T) günleri surum_sec, T günü
    T_surumu. var[h]'ye T anında bilinen ilk AKD günü eklenir (hisse_gun'un isinma/bosluk ayrımı G ile aynı kalsın)."""
    i = ci[T]
    pen = cal[max(0, i - GERI):i]
    akd = {}
    for h in evren:
        for d in pen:
            r = surum_sec(sur, csv_akd, d, h, T)
            if r:
                akd[(d, h)] = r
        r = T_surumu(sur, T, h)
        if r:
            akd[(T, h)] = r
    Y = akd_yapisi(akd, evren)
    Y["cal"], Y["ci"] = cal, ci
    for h in list(Y["var"]):
        f = _ilk_gun(ilk, h, T)
        if f is not None:
            Y["var"][h] = Y["var"][h] | {f}
    return Y


def hisse_gun_I(Y: dict, h: str, T: str, sur: dict, dosya: dict, bugun: str) -> dict:
    """hisse_gun (G ile birebir) + İ: T AKD'si yoksa 'akd_bekliyor' (T ≥ bugün ve hissenin T dosyası henüz yok) ya da 'akd_gec'
    (alt neden: dosya_var_gun_yok | sonra_geldi (T verisi yalnız sonraki dosyada) | json_yok (hiçbir JSON'da yok;
    CSV'de olsa da nokta-zaman değil))."""
    x = hisse_gun(Y, h, T)
    if x["durum"] != "akd_yok":
        return x
    fd = dosya.get(h, {})
    if T not in fd and T >= bugun:
        return {"durum": "akd_bekliyor"}
    if T in fd:
        neden = "dosya_var_gun_yok"
    else:
        neden = "sonra_geldi" if any(f > T and rows for f, rows in sur.get((T, h), ())) else "json_yok"
    return {"durum": "akd_gec", "akd_gec": neden}


def ileri_sayim(sur: dict, csv_akd: dict, dosya: dict, cal: list[str], bugun: str, bas: str = I_BAS, evren=None,
                arife=ARIFE_G | ARIFE_I, endeks=ENDEKS_G | ENDEKS_I, seans_sonu: str = SEANS_SONU) -> dict:
    """İ sayımı (GETİRİSİZ): cal'da bas ≤ T ≤ bugün her T × evren. Dönüş: seri (T başı sayımlar + 'olayli'), aday (sıra ≤ 3
    yeni oyuncu; 'durum' = gün elemesi | 'az_kontrol' | None), eleme sayacı, akd_gec alt nedenleri, bekleyenler, hisse dökümü,
    erken dosyalar."""
    evren = tuple(EVREN if evren is None else evren)
    ci = {d: i for i, d in enumerate(cal)}
    ilk = ilk_gun_haritasi(sur, csv_akd, set(evren))
    el, gec, hd = Counter(), Counter(), defaultdict(Counter)
    seri, aday, bek, erken = [], [], [], []
    for T in cal:
        if not (bas <= T <= bugun):
            continue
        Y = yapi_T(sur, csv_akd, cal, ci, T, ilk, evren)
        hg = {h: hisse_gun_I(Y, h, T, sur, dosya, bugun) for h in evren}
        gd = "haric_1117" if T in HARIC_T else ("arife" if T in arife else ("endeks" if T in endeks else None))
        n = Counter(x["durum"] for x in hg.values())
        olayli = gd is None and n["B"] >= GUN_MIN_B and n["K"] >= GUN_MIN_K
        for h, x in hg.items():
            el[f"uygunluk:{x['durum']}"] += 1
            hd[h][x["durum"]] += 1
            if x["durum"] == "akd_gec":
                gec[x["akd_gec"]] += 1
            elif x["durum"] == "akd_bekliyor":
                bek.append({"h": h, "T": T})
            f = dosya.get(h, {}).get(T)
            if f and dt.datetime.fromtimestamp(f[1]) < dt.datetime.fromisoformat(f"{T} {seans_sonu}"):
                erken.append({"h": h, "T": T, "mtime": dt.datetime.fromtimestamp(f[1]).isoformat(timespec="seconds")})
            for y in x.get("yeni", ()):
                if y["sira"] <= BAYRAK_SIRA:
                    aday.append({"h": h, "T": T, **y, "durum": gd or (None if olayli else "az_kontrol")})
        if gd:
            el[f"gun:{gd}"] += 1
            if n["B"]:
                el[f"gun_olayli:{gd}"] += 1
                el[f"gun_bayrakli_hg:{gd}"] += n["B"]
        seri.append({"T": T, "bayrakli": n["B"], "kontrol": n["K"], "ara": n["A"], "uygun": n["B"] + n["K"] + n["A"],
                     "akd_gec": n["akd_gec"], "bekliyor": n["akd_bekliyor"], "eleme": gd, "olayli": olayli})
    return {"seri": seri, "aday": aday, "eleme": el, "akd_gec": gec, "bekliyor": bek, "hisse": {h: dict(c) for h, c in hd.items()},
            "erken_dosya": erken}


def bakis_I(s: list[dict], bek: list[dict], takvim: list[str], bakislar=(20, 60)) -> dict:
    """n/b ilerleme; kesim = b. İ olaylı günün T'si (dahil); kosu_tarihi = kesimin T+5'i (XU030 + öngörü takvimi; o gün
    kapanıştan sonra). Kesimden önce/aynı T'de bekleyen hisse-gün varsa kesim kesin değil."""
    out = {}
    for b in bakislar:
        k = s[b - 1]["T"] if len(s) >= b else None
        out[str(b)] = {"n": len(s), "hedef": b, "kesim": k,
                       "kesim_kesin": None if k is None else not any(o["T"] <= k for o in bek),
                       "kosu_tarihi": ileri(takvim, k, UFUK) if k else None}
    return out


def bakis_tahmin(n: int, oran: float | None, son_T: str, takvim: list[str], elenen: frozenset, bakislar=(20, 60)) -> dict:
    """TAHMİN (G İ-tanımlı olaylı gün oranıyla): ulaşılmamış bakışın kesimi ≈ son_T'den sonra ⌈(b − n)/oran⌉. elenmeyen
    işlem günü; koşu = onun T+5'i. Hüküm/plan değil, takvim bilgisi."""
    out = {}
    gel = [d for d in takvim if d > son_T and d not in elenen]
    for b in bakislar:
        if n >= b or not oran:
            out[str(b)] = None
            continue
        k = math.ceil((b - n) / oran)
        T = gel[k - 1] if k <= len(gel) else None
        out[str(b)] = {"gun": k, "kesim": T, "kosu_tarihi": ileri(takvim, T, UFUK) if T else None}
    return out


def G_ref(Y: dict, bas: str = G_BAS, bit: str = G_BIT, evren=None) -> dict:
    """G penceresinde AYNI İ tanımıyla (fiyat öncesi; haric/arife/endeks elemesi; ≥ 1 bayraklı + ≥ 5 kontrol) olay hızı."""
    evren = tuple(EVREN if evren is None else evren)
    tar = oly = olay = 0
    uy = []
    for T in Y["cal"]:
        if not (bas <= T <= bit) or T in HARIC_T or T in ARIFE_G or T in ENDEKS_G:
            continue
        hg = {h: hisse_gun(Y, h, T) for h in evren}
        n = Counter(x["durum"] for x in hg.values())
        tar += 1
        uy.append(n["B"] + n["K"] + n["A"])
        if n["B"] >= GUN_MIN_B and n["K"] >= GUN_MIN_K:
            oly += 1
            olay += sum(1 for x in hg.values() if x["durum"] == "B" for y in x["yeni"] if y["sira"] <= BAYRAK_SIRA)
    return {"pencere": [bas, bit], "taranan_gun": tar, "olayli_gun": oly, "olay": olay,
            "olayli_oran": oly / tar if tar else None, "olay_per_olayli_gun": olay / oly if oly else None,
            "uygun_ort": float(np.mean(uy)) if uy else None}


def endeks_takvim(takvim: list[str], a: str, b: str) -> list[str]:
    """Takvimde [a, b] aralığındaki Mart/Haziran/Eylül/Aralık son işlem günleri (ENDEKS_I ile kıyas)."""
    son = {}
    for d in takvim:
        if a[:7] <= d[:7] <= b[:7]:
            son[d[:7]] = d
    return sorted(d for m, d in son.items() if int(m[5:]) in (3, 6, 9, 12) and a <= d <= b)


def ileri_kos(kart: dict, bugun: str | None = None, raw: Path | None = None, csv_yol: Path | None = None, evren=None) -> dict:
    bugun = bugun or dt.date.today().isoformat()
    raw = RAW if raw is None else raw
    csv_yol = AKD_CSV if csv_yol is None else csv_yol
    evren = tuple(EVREN if evren is None else evren)
    try:
        gercek, tk_kaynak = xu030_tarihleri(I_BAS), "XU030 endeks_mumlar_gunluk_gh (Fintables doğrudan uç, yalnız tarih)"
    except Exception as e:                                         # uç erişilemezse öngörü; rapora yazılır
        gercek, tk_kaynak = b16.ongoru_takvim(I_BAS, bugun), f"ÖNGÖRÜ (uç erişilemedi: {type(e).__name__}: {str(e)[:120]})"
    gercek = [d for d in gercek if CAL_G_SON < d <= bugun]
    akd_G, bilgi_G = b16.akd_yukle(b16.akd_json_dosyalari(DONDUR, raw), csv_yol)    # G CAL + G_ref (G dondurması)
    Y_G = akd_yapisi(akd_G, evren)
    cal = [d for d in Y_G["cal"] if d <= CAL_G_SON] + gercek
    son = cal[-1] if cal else CAL_G_SON
    bit = (dt.date.fromisoformat(max(bugun, I_TANIM_SON)) + dt.timedelta(days=120)).isoformat()
    takvim = cal + b16.ongoru_takvim((dt.date.fromisoformat(son) + dt.timedelta(days=1)).isoformat(), bit)
    sur, dosya = surum_yukle(raw, evren)
    csv_akd = b16.akd_yukle([], csv_yol)[0]
    R = ileri_sayim(sur, csv_akd, dosya, cal, bugun, evren=evren)
    seri = R["seri"]
    s = [x for x in seri if x["olayli"]]
    tam = [x for x in seri if x["eleme"] is None and x["bekliyor"] == 0]
    dahil = [a for a in R["aday"] if a["durum"] is None]
    hg_tar = sum(x["uygun"] + x["akd_gec"] + x["bekliyor"] for x in seri)                        # bilgi
    akd_beklenen = len(evren) * len(seri) - len(R["bekliyor"])
    gref = G_ref(Y_G, evren=evren)
    i_ft = sorted({fd for h in dosya for fd in dosya[h] if fd > CAL_G_SON and fd <= bugun})
    end_tk = endeks_takvim(takvim, I_BAS, I_TANIM_SON)
    uyari = []
    if bugun > I_TANIM_SON:
        uyari.append(f"ARIFE_I / ENDEKS_I {I_TANIM_SON} sonrası tanımsız: koşudan önce eklenmeli")
    if end_tk != sorted(d for d in ENDEKS_I if d <= I_TANIM_SON):
        uyari.append(f"ENDEKS_I takvimle uyuşmuyor: takvim {end_tk}")
    if any(d not in set(takvim) for d in ARIFE_I):
        uyari.append(f"ARIFE_I takvimde değil: {[d for d in sorted(ARIFE_I) if d not in set(takvim)]}")
    if not tk_kaynak.startswith("XU030"):
        uyari.append("takvim öngörü: XU030 ucuna ulaşılamadı")
    return {"kart": kart["kart"], "kos": dt.datetime.now().isoformat(timespec="seconds"), "bugun": bugun, "getirisiz": True,
            "fiyat_dosyasi": "açılmadı (İ-20 getiri hesaplamaz; fiyat elemeleri + gun_esik yalnız İ-60 hüküm koşusunda)",
            "pencere": {"bas": I_BAS, "son_taranan_T": seri[-1]["T"] if seri else None, "taranan_gun": len(seri),
                        "tam_gun": len(tam)},
            "takvim": {"kaynak": tk_kaynak, "G_CAL": [Y_G["cal"][0], Y_G["cal"][-1], len(Y_G["cal"])] if Y_G["cal"] else None,
                       "I_gercek": [gercek[0], gercek[-1], len(gercek)] if gercek else None,
                       "ongoru": "hafta içi − akd30_viop.TATIL (yalnız gelecek: bakış koşu tarihi)",
                       "arife_I": sorted(ARIFE_I), "endeks_I": sorted(ENDEKS_I), "endeks_takvimden": end_tk,
                       "akd_dosya_takvim_disi": [d for d in i_ft if d not in set(cal)],
                       "akd_dosyasiz_islem_gunu": [x["T"] for x in seri if x["T"] < bugun and x["uygun"] == 0 and x["bekliyor"] == 0
                                                   and not any(x["T"] in dosya.get(h, {}) for h in evren)]},
            "eleme": dict(sorted(R["eleme"].items())),
            "akd_gec": {"hisse_gun": sum(R["akd_gec"].values()), "oran": (sum(R["akd_gec"].values()) / akd_beklenen) if akd_beklenen else None,
                        "neden": dict(R["akd_gec"]), "erken_dosya": len(R["erken_dosya"])},
            "bekliyor": len(R["bekliyor"]),
            "olay": len(dahil), "aday": len(R["aday"]), "aday_durum": dict(Counter(a["durum"] or "dahil" for a in R["aday"])),
            "olayli_gun": len(s), "bayrakli_hisse_gun": sum(x["bayrakli"] for x in s), "kontrol_hisse_gun": sum(x["kontrol"] for x in s),
            "kontrol_min": min((x["kontrol"] for x in s), default=None),
            "sira": dict(sorted(Counter(a["sira"] for a in dahil).items())),
            "uygun_hisse": {"ort": float(np.mean([x["uygun"] for x in tam])) if tam else None,
                            "min": min((x["uygun"] for x in tam), default=None), "max": max((x["uygun"] for x in tam), default=None),
                            "en_az_bir_gun": sorted(h for h, c in R["hisse"].items() if c.get("B", 0) + c.get("K", 0) + c.get("A", 0))},
            "olay_hizi": {"olayli_oran": (sum(x["olayli"] for x in tam) / len(tam)) if tam else None,
                          "olay_per_olayli_gun": (len(dahil) / len(s)) if s else None, "G_ref": gref, "G_kart_sayim": G_KART_SAYIM},
            "bakis": bakis_I(s, R["bekliyor"], takvim, tuple(kart["bakislar"])),
            "tahmin": bakis_tahmin(len(s), gref["olayli_oran"], son, takvim, ARIFE_I | ENDEKS_I, tuple(kart["bakislar"])),
            "uyari": uyari, "hisse_gun_taranan": hg_tar, "akd_bilgi_G": bilgi_G,
            "hisse_durum": R["hisse"], "seri": seri, "olaylar": dahil, "aday_elenen": [a for a in R["aday"] if a["durum"]],
            "bekleyen": R["bekliyor"], "erken_dosya": R["erken_dosya"]}


def ileri_yaz(r: dict, yol: Path | None = None) -> Path:
    yol = ILERI if yol is None else yol
    tmp = yol.with_suffix(".tmp")
    tmp.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, yol)
    return yol


def _yuzde(x):
    return "—" if x is None else f"%{100 * x:.1f}".replace(".", ",")


def ileri_metin(r: dict) -> str:
    b, t, g, oh, tk = r["bakis"], r["takvim"], r["akd_gec"], r["olay_hizi"], r["tahmin"]
    gr = oh["G_ref"]

    def tah(k):
        x = tk[k]
        return "" if not x else f", tahmin kesim ~{x['kesim']} → koşu ~{x['kosu_tarihi']}"
    return "\n".join([
        f"B06 İ sayımı (GETİRİSİZ, fiyat dosyası açılmadı) · {r['kart']} · koşu {r['kos']} · bugün {r['bugun']}",
        f"pencere T ≥ {r['pencere']['bas']} → son taranan T {r['pencere']['son_taranan_T'] or '—'} ({r['pencere']['taranan_gun']} gün, "
        f"tam {r['pencere']['tam_gun']}) · takvim {t['kaynak']} · İ gerçek {t['I_gercek']} · G CAL {t['G_CAL']}",
        f"olay {r['olay']} (aday {r['aday']} {r['aday_durum']}) · İ olaylı gün {r['olayli_gun']} · bayraklı hisse-gün "
        f"{r['bayrakli_hisse_gun']} · kontrol hisse-gün {r['kontrol_hisse_gun']} (gün min {r['kontrol_min']}) · sıra {r['sira']}",
        f"akd_gec {g['hisse_gun']} ({_yuzde(g['oran'])}; {g['neden']}) · bekliyor {r['bekliyor']} (T akşam AKD henüz yok; elenmez) · "
        f"erken dosya {g['erken_dosya']}",
        f"eleme: {json.dumps(r['eleme'], ensure_ascii=False)}",
        f"uygun hisse/gün ort {r['uygun_hisse']['ort'] if r['uygun_hisse']['ort'] is None else round(r['uygun_hisse']['ort'], 1)} "
        f"(min {r['uygun_hisse']['min']}, max {r['uygun_hisse']['max']}) · en az bir gün uygun {len(r['uygun_hisse']['en_az_bir_gun'])} "
        f"hisse | G ref ort {round(gr['uygun_ort'], 1) if gr['uygun_ort'] else '—'}",
        f"olay hızı: olaylı gün oranı İ {_yuzde(oh['olayli_oran'])} | G (aynı İ tanımı) {_yuzde(gr['olayli_oran'])} "
        f"({gr['olayli_gun']}/{gr['taranan_gun']}) · olay/olaylı gün İ {oh['olay_per_olayli_gun'] and round(oh['olay_per_olayli_gun'], 2)}"
        f" | G {gr['olay_per_olayli_gun'] and round(gr['olay_per_olayli_gun'], 2)}",
        f"bakış İ-20 {min(b['20']['n'], 20)}/20 (kesim {b['20']['kesim'] or '—'}, koşu {b['20']['kosu_tarihi'] or '—'}{tah('20')}) · "
        f"İ-60 {min(b['60']['n'], 60)}/60 (kesim {b['60']['kesim'] or '—'}{tah('60')})",
        f"takvim denetimi: AKD dosyası olup takvim dışı {t['akd_dosya_takvim_disi']} · AKD dosyasız işlem günü {t['akd_dosyasiz_islem_gunu']}"
        f" · endeks takvimden {t['endeks_takvimden']}",
        f"uyarı: {r['uyari'] or 'yok'} · getiri hesaplanmadı"])


# ---------------------------------------------------------------- yazdırma
def _f(x, n=1):
    return "—" if x is None else f"{x:+.{n}f}"


def sayim_metni(r: dict) -> str:
    t, a, s, rf = r["takvim"], r["akd_oncesi"], r["son"], r["referans"]
    L = [f"CAL {t['CAL']} · XU030 {t['XU030']} · yalnız CAL {t['yalniz_CAL']} · yalnız XU030 {t['yalniz_XU030']} (G için CAL esas)",
         f"endeks kart=XU030=CAL: {t['endeks_uyumlu']} · arife takvimde: {t['arife_takvimde']} · AKD {r['akd_bilgi']}",
         f"AKD sayımı (fiyat öncesi): aday {a['aday']} {a['durum']} → olay {a['olay']} / bayraklı hisse-gün {a['bayrakli_hisse_gun']} / "
         f"olaylı gün {a['olayli_gun']} · sıra {a['sira']} · kontrol ort {a['kontrol_ort']} min {a['kontrol_min']} · uygun hisse-gün "
         f"{a['uygun_hisse_gun']} · hisse {a['hisse_sayisi']} (uygun günü olan {a['uygun_hisse_G']}) · JSON olay {a['json_olay']}",
         f"eleme: {json.dumps(r['eleme'], ensure_ascii=False)}",
         f"tüm elemeler sonrası (gun_esik dahil): olaylı gün {s['olayli_gun']} · bayraklı hisse-gün {s['bayrakli_hisse_gun']} · kontrol "
         f"hisse-gün {s['kontrol_hisse_gun']} (gün min {s['kontrol_min']}) · yarı1 {s['yari1']} · yarı2 {s['yari2']} · asgari {s['asgari_saglandi']}"]
    if rf:
        L.append(f"referans: ref {rf['ref_olay']} (dahil {rf['ref_dahil']}) · puanlayıcı aday {rf['puanlayici_aday']} · {rf['sayac']}")
        if rf["ornek"]:
            L.append(f"  örnek: {json.dumps(rf['ornek'], ensure_ascii=False)[:600]}")
    L.append(f"hak ({r['hak_cekildi']}): ilk evren {r['hak']['ilk_kayit']} / dosya {r['hak']['ilk_kayit_dosya']} · kayıtsız hisse-yıl {r['hak']['kayitsiz_hisse_yil']}")
    L.append(f"hak yıl×hisse: {json.dumps(r['hak']['yil'], ensure_ascii=False)}")
    L.append(f"mum: XU030 {r['mum']['XU030']} · eksik/kısmi {json.dumps(r['mum']['eksik'], ensure_ascii=False)[:700]}")
    return "\n".join(L)


def metin(r: dict) -> str:
    z = r["birincil"]
    L = [f"B06 G · {r['kart']} · koşu {r['kos']}",
         f"HÜKÜM: {r['hukum']} ({r['neden']}) · kapı t {r['kapi_t']} · aile {r['aile_deneme']} · notlar {r['notlar']}",
         f"olaylı gün {z['n']} · bayraklı hisse-gün {z['na']} · kontrol hisse-gün {z['nb']} · olay {r['olay']}",
         f"D ort {_f(z['ort'])} bp · sd {z['sd'] or 0:.1f} · NW4 t {_f(z['nw_t'], 2)} · basit t {_f(z['t_basit'], 2)} · "
         f"poz %{100 * (z['poz_oran'] or 0):.1f} · iki yönlü p {z['iki_yonlu_p']}",
         f"yarı1 {z['yari1_aralik']} {_f(z['yari1'])} · yarı2 {z['yari2_aralik']} {_f(z['yari2'])}",
         f"DSR {r['dsr'].get('dsr')} (SR {r['dsr'].get('sr_gozlenen')}) · sdG gerçek {r['sdG_gercek']} / kart {r['sdG_kart']}",
         f"eleme: {r['eleme']}", f"referans: {(r['referans'] or {}).get('sayac')}"]
    for k, v in r["ikincil"].items():
        if isinstance(v, dict) and "ort" in v and "n" in v:
            L.append(f"  ik {k}: n {v['n']} na {v.get('na')} ort {_f(v.get('ort'))} NW t {_f(v.get('nw_t'), 2)} "
                     f"y1 {_f(v.get('yari1'))} y2 {_f(v.get('yari2'))}")
        else:
            L.append(f"  ik {k}: {json.dumps(v, ensure_ascii=False, default=str)[:300]}")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="B06 puanlayıcı (AKD30-B06-YENIOYUNCU-1712)")
    sp = ap.add_subparsers(dest="kom", required=True)
    sp.add_parser("cek")
    sp.add_parser("muhur")
    sp.add_parser("sayim")
    g = sp.add_parser("G")
    g.add_argument("--duzeltme")
    il = sp.add_parser("ileri")
    il.add_argument("--bugun")
    a = ap.parse_args(argv)
    kart = json.load(open(KART, encoding="utf-8"))
    if a.kom == "ileri":                 # İ: G veri mührüne bağlı değil (İ dosyaları mühürden sonra gelir); getirisiz sayım
        r = ileri_kos(kart, a.bugun)
        print(ileri_metin(r))
        print(f"yazıldı → {ileri_yaz(r)}")
        return 0
    if a.kom == "cek":
        cek()
        hs, xu, takvim = b16.mum_yukle(MUM)
        print(json.dumps(mum_kapsam(hs, xu, takvim), ensure_ascii=False)[:1500])
        return 0
    m = veri_muhru()
    fark = muhur_dogrula(kart, m)
    print(f"veri_muhru: {'TAMAM' if not fark else 'FARKLI'} (CSV {m['akd_geri_2511.csv'][:12]}…, AKD JSON {m['akd_json_dosya']} "
          f"dosya, manifest {m['akd_json_manifest'][:12]}…)")
    for x in fark:
        print("  ", x)
    if a.kom == "muhur":
        return 1 if fark else 0
    if fark:
        print("G KOŞMAZ: veri değişmiş (kart veri_muhru.kural) → Bilal'e sorulur.")
        return 2
    if a.kom == "G" and SONUC.exists() and not a.duzeltme:
        print(f"G zaten koştu ({SONUC.name}); kart bakis_G: yeniden koşu yalnız kod hatası düzeltmesinde (--duzeltme).")
        return 3
    V = yukle_hepsi()
    if a.kom == "sayim":
        print(sayim_metni(sayim(V)))
        return 0
    res = G_kos(V, kart)
    if SONUC.exists():
        eski = json.load(open(SONUC, encoding="utf-8"))
        arsiv = SONUC.with_name(f"b06_G_{eski['kos'][:19].replace(':', '').replace('-', '')}.json")
        os.replace(SONUC, arsiv)
        res["duzeltme"] = {"neden": a.duzeltme, "eski": arsiv.name, "eski_hukum": eski["hukum"],
                           "eski_ort": eski["birincil"]["ort"], "eski_nw_t": eski["birincil"]["nw_t"],
                           "fark_ort": (res["birincil"]["ort"] or 0) - (eski["birincil"]["ort"] or 0)}
    tmp = SONUC.with_suffix(".tmp")
    tmp.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, SONUC)
    print(metin(res))
    print(f"yazıldı → {SONUC}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
