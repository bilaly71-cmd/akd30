"""AKD30 birleşik karne ölçüsü (15.12.2026, GELISIM_4x20 W5: D03 + D04 + D06 + D10). EK modül: canlı üreticilere
dokunmaz, onları import etmez (kitap sabitleri kaynaktan ast ile okunur), hiçbir dosya yazmaz; yalnız okur ve basar.

Ne ölçer (her kart aynı birim ve aynı maliyetle):
- Birim (D10): gün portföyü = her günün olaylarının eşit ağırlıklı ortalaması; manşet ortalama ve tG bu seriden.
  tN (olayları bağımsız sayan naif t) ikinci sütunda, tasarım etkisiyle (deff = (sdG / (sd_olay/√olay_gün))²).
  Gün başı olay tavanı parametre (--tavan K: günün ilk K olayı, zaman/sıra sırasıyla, ileriye bakmaz).
  Çok günlük ufukta (L3 T+5, örtüşen) Newey-West HAC t (gecikme = ufuk_gün − 1, Bartlett).
- Maliyet (D04): veri/islem_maliyet.json tek kaynak. Üç net yan yana: brüt · kayma-net (komisyon 0 + fiyat adımı kayması)
  · eski net (10 bp). Başabaş kayma = net'i sıfırlayan gidiş-dönüş kayma (bp ve adım). Stres 0/5/10/15/20 bp.
- Manşet (D03): XU030 fazlası; ham (kıyassız) net ikinci sütun.
- Müzayede ayağı (17.12, yan tablo; üst satırlar AYNEN): L1/L2/L4 açılış müzayedesinde alır, kapanış müzayedesinde satar
  (L3 yok: liste 18:10'da çıkar, D kapanış müzayedesi bitmiştir). anlik/<gün>/acilis_hacim.json (araclar/acilis_hacim.py, 01.12'den) ile her ayağın müzayede TL
  hacmi, ölçü fiyatı = müzayede fiyatı mı ve emir merdiveninde (50K/250K/1M TL) sığma (emir ≤ %10 müzayede TL, VARSAYIM).
  Müzayede-net: iki ayağı müzayedede dolan olayda yarım spread 0 (sözleşme: her ayak yarım spread); fiyat etkisi modellenmez.
- Bilal ölçüsü (D06): fiyat stoptan önce ±%0,6 hedefe değdi mi (yönlü, ham fiyat, kartın kendi ufku içinde, 1 dk kapanış
  yolu). Bekçi: ±%0,6 çerçevesi kartın ham çıkışına göre isabeti artırıp beklenen değeri düşürüyorsa "ŞİŞİRME".

Kaynaklar (salt okunur): takas-analiz/data/raw/akd30_kitap/*.json (kitap G1-G3, L1-L4; fz_bp arşivdeki tamsayı),
anlik/<gün>/fiyat_1dk.json (yol, ham getiri, fiyat adımı), akd30_karne/<gün>.json (alarm 60 dk),
akd30/veri/sinyal_replay_0312_1412.jsonl + sinyal_kayit.jsonl (F1/F1T/F5). Yok sayılan: 17.11 tamamı, 16.11 12:40-14:43
(kitap HARIC_GUN / HARIC_ARALIK, örtüşme kuralı _haric_mi ile aynı).

Komut: python araclar/karne_olcu.py [--tavan K] [--json] [--adim-denetim]
"""
from __future__ import annotations

import argparse
import ast
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

AKD = Path(__file__).resolve().parents[1]
RAW = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw"
ARSIV, ANLIK, ALARM = RAW / "akd30_kitap", RAW / "anlik", RAW / "akd30_karne"
SOZLESME = AKD / "veri/islem_maliyet.json"
REPLAY = AKD / "veri/sinyal_replay_0312_1412.jsonl"
KAYIT = AKD / "veri/sinyal_kayit.jsonl"
KITAP_PY = AKD / "araclar/akd30_kitap.py"
N, KAP = 1100, 1090
Z_GUC = 2.80                      # z(0,975) + z(0,80): MDE@n = 2,80·sdG/√n (4_basari.md:56)
Z_80 = 0.84                       # z(0,80): kapı t'siyle gereken gün = ((KAPI_T + 0,84)·sdG/hedef)² (24.12'ye dek 3,84; 4_basari.md:56)
KAPI_T = 3.5                      # akd30_kitap.KAPI_T (yalnız gün hesabı; hüküm burada verilmez)
HEDEF_BP = 5.0                    # D11 hedef etki (4_basari.md:58 güç tablosu "+5 bp için gün")
BOSLUK_DK = 3                     # D13: pencerede ≥3 ardışık dakika ham 1 dk verisi yok → bayrak
SEANS_BOSLUK = (600, 1079)        # 10:00-17:59; 18:00-18:10 kapanış seansı her gün tüm hisselerde yapısal boşluk, sayılmaz
TUR = {"G1": "fren", "G2": "fren", "G3": "zamanlama", "L1": "liste", "L2": "liste", "L3": "liste T+5", "L4": "liste"}
# Kesin sağlama (4_basari.md:4,17; brief W5). Yeniden ölçülmez, karşılaştırılır.
KESIN_G1 = {"tum": (10.3, 2.35), "gt_1311": (5.8, 1.01), "gt_1811": (3.7, 0.36)}


# ---------------------------------------------------------------- sözleşme + sabitler
def sozlesme(yol: Path = SOZLESME) -> dict:
    return json.loads(Path(yol).read_text(encoding="utf-8"))


def kitap_sabitleri(yol: Path = KITAP_PY) -> dict:
    """akd30_kitap.py'den HARIC_GUN, HARIC_ARALIK, UFUK, YON, KESIF_BITIS: import etmeden (yan etki yok), ast ile."""
    ad = {"HARIC_GUN", "HARIC_ARALIK", "UFUK", "YON", "KESIF_BITIS"}
    out = {}
    for n in ast.parse(Path(yol).read_text(encoding="utf-8")).body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ad:
            out[n.targets[0].id] = eval(compile(ast.Expression(n.value), str(yol), "eval"), {"__builtins__": {}})  # noqa: S307
    eksik = ad - set(out)
    if eksik:
        raise ValueError(f"kitap sabiti bulunamadı: {sorted(eksik)}")
    return out


def adim(fiyat: float, tablo: list) -> float:
    a = tablo[0][1]
    for alt, x in tablo:
        if fiyat >= alt - 1e-9:
            a = x
    return float(a)


def adim_bp(fiyat: float | None, S: dict) -> float | None:
    """1 fiyat adımının bp karşılığı."""
    if not fiyat or not np.isfinite(fiyat) or fiyat <= 0:
        return None
    return adim(fiyat, S["fiyat_adim_tablosu"]) / fiyat * 1e4


def kayma_bp(fiyat: float | None, S: dict) -> float | None:
    """Gidiş-dönüş kayma bp = gidis_donus_adim × adım/fiyat."""
    a = adim_bp(fiyat, S)
    return None if a is None else S["kayma"]["gidis_donus_adim"] * a


def haric_mi(gun: str, m: int, h: int, sab: dict) -> bool:
    """akd30_kitap._haric_mi ile aynı: gün tamamen ya da [m, m+1+h] yok sayılan aralığa değiyorsa."""
    if gun in sab["HARIC_GUN"]:
        return True
    a = sab["HARIC_ARALIK"].get(gun)
    return bool(a) and m <= a[1] and m + 1 + h >= a[0]


# ---------------------------------------------------------------- istatistik (D10)
def gun_portfoyu(olay: list[dict], alan: str, tavan: int | None = None) -> dict[str, float]:
    """{gün: o günün olaylarının eşit ağırlıklı ortalaması}. tavan: günün ilk K olayı ('sira' artan; ileriye bakmaz)."""
    by: dict[str, list] = {}
    for o in olay:
        if o.get(alan) is not None:
            by.setdefault(o["gun"], []).append(o)
    out = {}
    for g in sorted(by):
        s = sorted(by[g], key=lambda o: o.get("sira", 0))
        if tavan:
            s = s[:tavan]
        out[g] = float(np.mean([o[alan] for o in s]))
    return out


def t_ort(x) -> float | None:
    """ort / (sd / √n), sd ddof=1. Gün serisinde tG, olay serisinde tN."""
    x = np.asarray(list(x), dtype=float)
    if len(x) < 2:
        return None
    sd = float(x.std(ddof=1))
    return float(x.mean() / (sd / math.sqrt(len(x)))) if sd > 0 else None


def nw_t(x, gecikme: int) -> float | None:
    """Newey-West (Bartlett) HAC t: ort / √(S/T), S = γ0 + 2 Σ (1 − l/(L+1)) γl, γ 1/T ile."""
    x = np.asarray(list(x), dtype=float)
    T = len(x)
    if T < 3:
        return None
    d = x - x.mean()
    S = float(d @ d) / T
    for lag in range(1, min(gecikme, T - 1) + 1):
        S += 2 * (1 - lag / (gecikme + 1)) * float(d[lag:] @ d[:-lag]) / T
    return float(x.mean() / math.sqrt(S / T)) if S > 0 else None


def guc(sdG: float | None, n: int | None, hedef: float | None = HEDEF_BP, z: float = Z_GUC) -> dict:
    """D11 (4_basari.md:56): MDE@n = z·sdG/√n (iki yönlü α 0,05 + güç 0,80 → z 2,80); hedef etki için gereken gün
    = ⌈(z·sdG/hedef)²⌉. Birim gün portföyü: sdG gün kümeli (olay sd'siyle hesaplanmaz). sdG yok/≤0 ya da n < 2 → None."""
    if sdG is None or not sdG > 0 or not n or n < 2:
        return {"mde": None, "gerek_gun": None}
    return {"mde": z * sdG / math.sqrt(n), "gerek_gun": math.ceil((z * sdG / hedef) ** 2) if hedef and hedef > 0 else None}


def bosluk_dk(d, i0: int, i1: int, xu=None, seans: tuple = SEANS_BOSLUK) -> int | None:
    """D13: [i0, i1] ∩ seans içinde ham 1 dk verisi (ileri doldurma ÖNCESİ) olmayan en uzun ardışık dakika sayısı.
    d / xu: {"HH:MM": fiyat} ya da dakika kümesi. xu verilirse hisse YA DA XU030 dakikası yoksa boşluk (fazla iki seriden).
    d boş → None (ölçülemedi). Fintables 1 dk: hissede eksik dakika = işlemsiz dakika, XU030'da eksik = kaynak boşluğu."""
    if not d:
        return None
    a, b = max(int(i0), seans[0]), min(int(i1), seans[1])
    if a > b:
        return 0
    var = d if isinstance(d, (set, frozenset)) else {_dk(k) for k, x in d.items() if x}
    if xu:
        var = var & (xu if isinstance(xu, (set, frozenset)) else {_dk(k) for k, x in xu.items() if x})
    en = cur = 0
    for m in range(a, b + 1):
        cur = 0 if m in var else cur + 1
        en = max(en, cur)
    return en


def sisirme(isabet_once: float | None, ev_once: float | None, isabet_sonra: float | None, ev_sonra: float | None) -> bool:
    """D06 bekçisi: isabet ↑ ve beklenen değer ↓ ise şişirme (stop genişlet / hedef daralt kalıbı)."""
    if None in (isabet_once, ev_once, isabet_sonra, ev_sonra):
        return False
    return isabet_sonra > isabet_once and ev_sonra < ev_once


def stres(gm: list[float], adimlar: list) -> list[dict]:
    """Gün portföyü brüt serisinden sabit bp maliyet stresi: her s için net ve tG."""
    return [{"bp": s, "net": float(np.mean(gm)) - s if gm else None,
             "tG": t_ort([v - s for v in gm])} for s in adimlar]


# ---------------------------------------------------------------- fiyat yolu (D06)
_FC: dict = {}
_DKC: dict = {}                   # (gün, hs) -> ham dakika kümesi (D13)
_EVC: dict = {}                   # gün -> evren fiyat matrisi (D16)


def _dk(s: str) -> int:
    h, m = s.split(":")[:2]
    return int(h) * 60 + int(m)


def fiyat_gun(gun: str) -> dict:
    if gun not in _FC:
        try:
            _FC[gun] = json.loads((ANLIK / gun / "fiyat_1dk.json").read_text(encoding="utf-8")).get("f") or {}
        except (OSError, ValueError):
            _FC[gun] = {}
    return _FC[gun]


def vek(d: dict | None) -> np.ndarray:
    """Dakika vektörü (dakika-of-day), ileri doldurulmuş, 18:10 sonrası NaN (akd30_kitap._vek ile aynı)."""
    v = np.full(N, np.nan)
    for k, x in (d or {}).items():
        m = _dk(k)
        if m <= KAP and x:
            v[m] = x
    ix = np.maximum.accumulate(np.where(np.isfinite(v), np.arange(N), -1))
    out = np.where(ix >= 0, v[np.clip(ix, 0, None)], np.nan)
    out[KAP + 1:] = np.nan
    return out


def dokunus(P: np.ndarray, i0: int, i1: int, yon: int, esik: float = 60.0) -> tuple[int | None, float | None]:
    """Giriş P[i0]; i0+1..i1 yolunda yönlü getiri önce +esik → (1, +esik), önce −esik → (0, −esik),
    hiçbiri → (None, ufuk sonu getirisi). Giriş yoksa (None, None)."""
    if i0 < 0 or i0 >= len(P) or not np.isfinite(P[i0]) or P[i0] <= 0:
        return None, None
    e, son = P[i0], None
    for i in range(i0 + 1, min(i1, len(P) - 1) + 1):
        q = P[i]
        if not np.isfinite(q):
            continue
        son = yon * 1e4 * (q / e - 1)
        if son >= esik:
            return 1, esik
        if son <= -esik:
            return 0, -esik
    return None, (son if son is not None else 0.0)


def _ac_kap(d: dict | None) -> tuple[int | None, float | None, float | None]:
    """akd30_kitap._acilis/_kapanis: açılış = 09:55-10:30 ilk fiyat, kapanış = 18:10'a kadar son fiyat."""
    ks = sorted((_dk(k), x) for k, x in (d or {}).items() if x and _dk(k) <= KAP)
    ac = [(m, x) for m, x in ks if 595 <= m <= 630]
    return (ac[0][0] if ac else None), (float(ac[0][1]) if ac else None), (float(ks[-1][1]) if ks else None)


HAK_ESIK = 0.12   # akd30_kitap.HAK_ESIK ile aynı (BIST ±%10 marj + 2 puan; test_hak_bekcisi eşitliği sınar)


def hak_suphe(gun_fiyat: list, c0: float | None) -> tuple[str, float] | None:
    """akd30_kitap.hak_suphe ile aynı (O8 bedelsiz bekçisi): (D, s] günlerinde gün içi medyan / önceki kapanış ±%12 dışı →
    (gün, oran). L3 çok günlü ham getirisi bedelsiz/bölünmeyle sahte −%50 gibi yazılmasın diye olay ölçüden çıkar."""
    onceki = c0
    for g, d in gun_fiyat:
        xs = [float(x) for k, x in (d or {}).items() if x and 595 <= _dk(k) <= KAP]
        if not xs:
            continue
        if onceki:
            q = float(np.median(xs)) / onceki
            if abs(q - 1) >= HAK_ESIK:
                return g, round(q, 4)
        onceki = _ac_kap(d)[2] or onceki
    return None


def _islem_gunleri() -> list[str]:
    # 23.12: "2026-*" kalıbı 2027'nin bütün günlerini sessizce düşürürdü
    return sorted(p.name for p in ANLIK.glob("20??-??-??") if (p / "fiyat_1dk.json").exists()) if ANLIK.exists() else []


def _yol_gunici(o: dict, gun: str, i_son: int, esik: float, S: dict) -> None:
    """Gün içi olay: giriş m+1, çıkış i_son. ham_bp, h06/r06, kayma doldurur."""
    P = vek(fiyat_gun(gun).get(o["hs"]))
    i0 = o["m"] + 1
    if i0 < N and np.isfinite(P[i0]) and np.isfinite(P[min(i_son, KAP)]):
        o["ham"] = o["yon"] * 1e4 * (P[min(i_son, KAP)] / P[i0] - 1) if o.get("ham") is None else o["ham"]
        o["h06"], o["r06"] = dokunus(P, i0, i_son, o["yon"], esik)
        o["fiyat"] = float(P[i0])
    elif o.get("fiyat") is None:
        o["fiyat"] = None
    _ek_gunici(o, gun, i0, min(i_son, KAP))


def _dset(gun: str, hs: str) -> set:
    k = (gun, hs)
    if k not in _DKC:
        _DKC[k] = {_dk(t) for t, x in (fiyat_gun(gun).get(hs) or {}).items() if x}
    return _DKC[k]


def _evren(gun: str) -> np.ndarray | None:
    """Gün evreni: XU* dışı tüm hisselerin ileri doldurulmuş dakika vektörleri (satır = hisse)."""
    if gun not in _EVC:
        v = [vek(d) for h, d in fiyat_gun(gun).items() if not h.startswith("XU") and d]
        _EVC[gun] = np.vstack(v) if v else None
    return _EVC[gun]


def _ek_gunici(o: dict, gun: str, i0: int, i1: int) -> None:
    """Yan ölçüler (manşet fz'ye dokunmaz): D13 boşluk (bos: hisse ya da XU030, bos_xu: yalnız XU030 = kaynak boşluğu);
    D16 evren fazlası fz_ev (aynı pencere, XU* dışı hisselerin eşit ağırlıklı getirisine göre, yönlü) ve karar öncesi kontrol
    değişkeni on = m−61 → m−1 XU030 fazlası (yönlü; karar anı m dahil değil → sızıntı yok)."""
    xs = _dset(gun, "XU030")
    o["bos"] = bosluk_dk(_dset(gun, o["hs"]), i0, i1, xs or None)
    o["bos_xu"] = bosluk_dk(xs, i0, i1)
    if not (0 <= i0 < N and 0 <= i1 < N):
        return
    P = vek(fiyat_gun(gun).get(o["hs"]))
    M = _evren(gun)
    if M is not None and np.isfinite(P[i0]) and np.isfinite(P[i1]):
        with np.errstate(invalid="ignore", divide="ignore"):
            r = M[:, i1] / M[:, i0] - 1
        r = r[np.isfinite(r)]
        if r.size:
            o["fz_ev"] = o["yon"] * 1e4 * (P[i1] / P[i0] - 1 - float(r.mean()))
    a, b = max(SEANS_BOSLUK[0], o["m"] - 61), o["m"] - 1
    if b > a:
        X = vek(fiyat_gun(gun).get("XU030"))
        if all(np.isfinite(q) and q > 0 for q in (P[a], P[b], X[a], X[b])):
            o["on"] = o["yon"] * 1e4 * ((P[b] / P[a] - 1) - (X[b] / X[a] - 1))


# ---------------------------------------------------------------- olay yükleyiciler
def _mz_ayak(gun: str | None, hs: str, tur: str, fiyat: float | None) -> dict | None:
    """Müzayede ayağı (acilis_hacim.ayak, 17.12). Modül ya da kayıt yoksa None: yan tablo o olayı 'kayıt yok' sayar."""
    if not gun:
        return None
    try:
        import acilis_hacim as AH
        return AH.ayak(gun, hs, tur, fiyat, ANLIK, (fiyat_gun(gun).get(hs) or {}).get("10:01"))
    except Exception:  # noqa: BLE001
        return None


def kitap_olaylari(sab: dict, S: dict) -> dict[str, list]:
    gunler = _islem_gunleri()
    esik = S["bilal_esik_bp"]
    v: dict[str, list] = {k: [] for k in ("G1", "G2", "G3", "L1", "L2", "L3", "L4")}
    for p in sorted(ARSIV.glob("*.json")) if ARSIV.exists() else []:
        try:
            a = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        D = a.get("gun")
        if not D or D in sab["HARIC_GUN"]:
            continue
        for i, x in enumerate(a.get("gunici") or []):
            k = x.get("k")
            if k not in v or x.get("fz_bp") is None or x.get("haric"):
                continue
            m = _dk(x["an"])
            o = {"kart": k, "gun": D, "hs": x["hs"], "m": m, "sira": (m, i), "yon": sab["YON"][k], "fz": float(x["fz_bp"])}
            _yol_gunici(o, D, min(m + 1 + sab["UFUK"][k], KAP), esik, S)
            v[k].append(o)
        L = a.get("liste") or {}
        for k in ("L1", "L2", "L3", "L4"):
            xs = L.get(k)
            for i, x in enumerate(xs if isinstance(xs, list) else []):
                if x.get("fz_bp") is None or x.get("haric"):
                    continue
                s = x.get("sonuc_gun")
                o = {"kart": k, "gun": D, "hs": x["hs"], "sira": (0, i), "yon": sab["YON"][k], "fz": float(x["fz_bp"]),
                     "fiyat": None}
                if k == "L3":
                    _, _, c0 = _ac_kap(fiyat_gun(D).get(x["hs"]))
                    ara = [g for g in gunler if D < g <= (s or "")]
                    if c0 and hak_suphe([(g, fiyat_gun(g).get(x["hs"])) for g in ara], c0):
                        continue   # O8: bekçi öncesi dolmuş arşiv olayı da ölçüye girmesin (kitap yeni olayda haric yazar)
                    yol = [c0] if c0 else []
                    for g in ara:
                        Pg = vek(fiyat_gun(g).get(x["hs"]))
                        yol += [float(q) for q in Pg[595:KAP + 1] if np.isfinite(q)]
                    if ara and all(_dset(g, x["hs"]) for g in ara):
                        o["bos"] = max(bosluk_dk(_dset(g, x["hs"]), 595, KAP, _dset(g, "XU030") or None) or 0 for g in ara)
                        o["bos_xu"] = max(bosluk_dk(_dset(g, "XU030"), 595, KAP) or 0 for g in ara)
                    _, _, c1 = _ac_kap(fiyat_gun(s).get(x["hs"])) if s else (None, None, None)
                    if c0 and c1:
                        o["fiyat"], o["ham"] = c0, o["yon"] * 1e4 * (c1 / c0 - 1)
                        o["h06"], o["r06"] = dokunus(np.asarray(yol, dtype=float), 0, len(yol) - 1, o["yon"], esik)
                else:
                    d = fiyat_gun(s).get(x["hs"]) if s else None
                    ma, ac, kp = _ac_kap(d)
                    if ac and kp:
                        o["fiyat"], o["ham"] = ac, o["yon"] * 1e4 * (kp / ac - 1)
                        o["mz"] = (_mz_ayak(s, x["hs"], "acilis", ac), _mz_ayak(s, x["hs"], "kapanis", kp))
                        o["h06"], o["r06"] = dokunus(vek(d), ma, KAP, o["yon"], esik)
                        o["bos"] = bosluk_dk(_dset(s, x["hs"]), ma, KAP, _dset(s, "XU030") or None)
                        o["bos_xu"] = bosluk_dk(_dset(s, "XU030"), ma, KAP)
                    if k == "L1" and x.get("fz_evren_bp") is not None:   # kitap tanımı (mlb evreni); YON L1 = +1
                        o["fz_ev"] = o["yon"] * float(x["fz_evren_bp"])
                v[k].append(o)
    for k, r in v.items():
        for o in r:
            o["kayma"] = kayma_bp(o.get("fiyat"), S)
            o["adim_bp"] = adim_bp(o.get("fiyat"), S)
    return v


def alarm_olaylari(sab: dict, S: dict, ufuk: str = "60") -> list[dict]:
    """akd30_karne arşivi: yön yukari/asagi alarmların 60 dk XU030 fazlası (% → bp, yönlü). Tekil id."""
    out, gor = [], set()
    for p in sorted(ALARM.glob("20??-??-??.json")) if ALARM.exists() else []:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        g = d.get("gun") or p.stem
        for i, r in enumerate(d.get("sonuclar") or []):
            if r.get("id") in gor or not r.get("an") or r.get("yon") not in ("yukari", "asagi"):
                continue
            u = (r.get("u") or {}).get(ufuk) or {}
            m = _dk(r["an"])
            if u.get("durum") != "tamam" or u.get("fazla") is None or haric_mi(g, m, int(ufuk), sab):
                continue
            gor.add(r.get("id"))
            yon = 1 if r["yon"] == "yukari" else -1
            o = {"kart": "Alarm", "gun": g, "hs": r.get("hisse"), "m": m, "sira": (m, i), "yon": yon,
                 "fz": yon * float(u["fazla"]) * 100, "ham": yon * float(u["getiri"]) * 100 if u.get("getiri") is not None else None}
            _yol_gunici(o, g, min(m + 1 + int(ufuk), KAP), S["bilal_esik_bp"], S)
            o["kayma"], o["adim_bp"] = kayma_bp(o.get("fiyat"), S), adim_bp(o.get("fiyat"), S)
            out.append(o)
    return out


def sinyal_olaylari(yol: Path, kaynak: str, sab: dict, S: dict) -> dict[str, list]:
    """sinyal_lab/akd30_sinyal kayıtları: fazla_bp (manşet) + brut_bp (ham); kayma giriş fiyatından; ±%0,6 kapanışa dek."""
    v: dict[str, list] = {}
    if not Path(yol).exists():
        return v
    for i, ln in enumerate(Path(yol).read_text(encoding="utf-8").splitlines()):
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if r.get("durum") != "kapandi" or r.get("fazla_bp") is None or r.get("brut_bp") is None:
            continue
        g, m = r["gun"], int(r["m"])
        if g in sab["HARIC_GUN"]:
            continue
        son = 1080 if r.get("ufuk") == "kapanis" else min(m + 1 + int(r.get("ufuk") or 60), 1080)
        o = {"kart": f"{r['aile']} {kaynak}", "gun": g, "hs": r["hs"], "m": m, "sira": (m, i), "yon": int(r["yon"]),
             "fz": float(r["fazla_bp"]), "ham": float(r["brut_bp"]), "fiyat": r.get("giris"), "id": r.get("id")}
        P = vek(fiyat_gun(g).get(r["hs"]))
        o["h06"], o["r06"] = dokunus(P, m + 1, son, o["yon"], S["bilal_esik_bp"])
        cm = int(r.get("cikis_m") or son)                              # D13 penceresi: giriş → gerçek çıkış dakikası
        o["bos"] = bosluk_dk(_dset(g, r["hs"]), m + 1, cm, _dset(g, "XU030") or None)
        o["bos_xu"] = bosluk_dk(_dset(g, "XU030"), m + 1, cm)
        o["kayma"], o["adim_bp"] = kayma_bp(o["fiyat"], S), adim_bp(o["fiyat"], S)
        v.setdefault(o["kart"], []).append(o)
    return v


# ---------------------------------------------------------------- karne satırı
def olcu(olay: list[dict], S: dict, tavan: int | None = None, nw_gecikme: int = 0) -> dict:
    """Tek kartın birleşik karne satırı (gün portföyü birimi)."""
    kom = float(S["komisyon_bp"])
    ks = [o["kayma"] for o in olay if o.get("kayma") is not None]
    yedek = float(np.median(ks)) if ks else 0.0
    eksik_kayma = sum(o.get("kayma") is None for o in olay)
    for o in olay:
        k = o["kayma"] if o.get("kayma") is not None else yedek
        o["kn"] = o["fz"] - kom - k
        o["ham_kn"] = None if o.get("ham") is None else o["ham"] - kom - k
        o["hit"] = None if o.get("h06") is None and o.get("r06") is None else (1.0 if o.get("h06") == 1 else 0.0)
    gp = gun_portfoyu(olay, "fz", tavan)
    gm = list(gp.values())
    secili = _secili(olay, tavan)
    fz = np.array([o["fz"] for o in secili], dtype=float)
    d: dict = {"n": len(secili), "gun": len(gm)}
    if not gm:
        return d
    brut = float(np.mean(gm))
    kn = list(gun_portfoyu(olay, "kn", tavan).values())
    hk = list(gun_portfoyu(olay, "ham_kn", tavan).values())
    sdG = float(np.std(gm, ddof=1)) if len(gm) > 1 else None
    sdO = float(fz.std(ddof=1)) if len(fz) > 1 else None
    adimlar = [o["adim_bp"] for o in secili if o.get("adim_bp")]
    ort_adim = float(np.mean(adimlar)) if adimlar else None
    yari = sorted(gp)[len(gp) // 2]
    d.update({
        "brut": brut, "brut_olay": float(fz.mean()), "kayma_net": float(np.mean(kn)), "eski_net": brut - float(S["eski_net_bp"]),
        "ham_kayma_net": float(np.mean(hk)) if hk else None,
        "kayma_ort": float(np.mean([o["kayma"] if o.get("kayma") is not None else yedek for o in secili])),
        "kayma_eksik": eksik_kayma,
        "basabas_bp": brut - kom, "basabas_adim": (brut - kom) / ort_adim if ort_adim else None,
        "tG": t_ort(gm), "tG_kn": t_ort(kn), "tN": t_ort(fz),
        "sdG": sdG, "sd_olay": sdO, "olay_gun": len(fz) / len(gm),
        "mde20": Z_GUC * sdG / math.sqrt(20) if sdG else None,
        "y1": float(np.mean([v for g, v in gp.items() if g < yari])) if len(gp) > 1 else None,
        "y2": float(np.mean([v for g, v in gp.items() if g >= yari])),
        "isabet": float(np.mean(fz > 0)),
        "stres": stres(gm, S["stres_bp"]),
    })
    g_, gk = guc(sdG, len(gm)), guc(sdG, len(gm), z=KAPI_T + Z_80)
    d.update({"mde_n": g_["mde"], "gerek_gun": g_["gerek_gun"], "gerek_gun_kapi": gk["gerek_gun"], "hedef_bp": HEDEF_BP})
    d.update(varyans_azalt(secili))
    olc = [o for o in secili if o.get("bos") is not None]
    d.update({"bos_olcu_n": len(olc), "bos_n": sum(o["bos"] >= BOSLUK_DK for o in olc),
              "bos_akis_n": sum((o.get("bos_xu") or 0) >= BOSLUK_DK for o in olc)})
    if sdG and sdO and d["olay_gun"] > 0:
        d["deff"] = (sdG / (sdO / math.sqrt(d["olay_gun"]))) ** 2
    if nw_gecikme > 0:
        d["tNW"] = nw_t(gm, nw_gecikme)
        d["nw_gecikme"] = nw_gecikme
    # D06: ±%0,6 (ham, yönlü) vs kartın ham çıkışı; uyum = (±0,6 hedef) ile (fazla > 0) aynı mı
    yolu = [o for o in secili if o.get("r06") is not None and o.get("ham") is not None]
    if yolu:
        hit = np.array([o["h06"] == 1 for o in yolu])
        stop = np.array([o["h06"] == 0 for o in yolu])
        ev06 = float(np.mean(list(gun_portfoyu(yolu, "r06").values())))
        evh = float(np.mean(list(gun_portfoyu(yolu, "ham").values())))
        ish = float(np.mean([o["ham"] > 0 for o in yolu]))
        dokunan = [o for o in yolu if o["h06"] in (0, 1)]
        d.update({"n06": len(yolu), "isabet06": float(hit.mean()), "stop06": float(stop.mean()),
                  "degmedi06": float(1 - hit.mean() - stop.mean()), "ev06": ev06, "ev_ham": evh, "isabet_ham": ish,
                  "uyum06": float(np.mean([(o["h06"] == 1) == (o["fz"] > 0) for o in dokunan])) if dokunan else None,
                  "sisirme": sisirme(ish, evh, float(hit.mean()), ev06)})
    return d


def varyans_azalt(olay: list[dict]) -> dict:
    """D16 yan ölçüm (manşet ve hüküm değişmez). ev: aynı olaylarda XU030 fazlası (fz) ile evren fazlası (fz_ev) gün portföyü
    sdG / tG / +5 bp için gün. cv: kontrol değişkeni (CUPED) on = karar anından ÖNCEKİ 60 dk XU030 fazlası; gün serisinde
    y − θ(x − x̄), θ = cov(y, x)/var(x) (θ örneklem içi: tG_cv hafif iyimser, yalnız ölçüm)."""
    out: dict = {}
    ve = [o for o in olay if o.get("fz_ev") is not None and o.get("fz") is not None]
    gx, ge = gun_portfoyu(ve, "fz"), gun_portfoyu(ve, "fz_ev")
    if len(gx) > 1:
        sx, se = float(np.std(list(gx.values()), ddof=1)), float(np.std(list(ge.values()), ddof=1))
        out["ev"] = {"n": len(ve), "gun": len(gx), "ort_xu": float(np.mean(list(gx.values()))),
                     "ort_ev": float(np.mean(list(ge.values()))), "sdG_xu": sx, "sdG_ev": se,
                     "tG_xu": t_ort(list(gx.values())), "tG_ev": t_ort(list(ge.values())),
                     "gerek_gun_xu": guc(sx, len(gx))["gerek_gun"], "gerek_gun_ev": guc(se, len(ge))["gerek_gun"]}
    vc = [o for o in olay if o.get("on") is not None and o.get("fz") is not None]
    gy, gc = gun_portfoyu(vc, "fz"), gun_portfoyu(vc, "on")
    if len(gy) > 2:
        y, x = np.array(list(gy.values())), np.array([gc[k] for k in gy])
        vx = float(np.var(x, ddof=1))
        if vx > 0:
            th = float(np.cov(y, x, ddof=1)[0, 1] / vx)
            ya = y - th * (x - x.mean())
            sy, sa = float(np.std(y, ddof=1)), float(np.std(ya, ddof=1))
            out["cv"] = {"n": len(vc), "gun": len(gy), "theta": th, "r": float(np.corrcoef(y, x)[0, 1]),
                         "sdG_ham": sy, "sdG_cv": sa, "tG_ham": t_ort(list(y)), "tG_cv": t_ort(list(ya)),
                         "gerek_gun_ham": guc(sy, len(gy))["gerek_gun"], "gerek_gun_cv": guc(sa, len(gy))["gerek_gun"]}
    return out


def _oz(d: dict) -> dict:
    return {k: d.get(k) for k in ("n", "gun", "brut", "kayma_net", "tG", "tG_kn")}


def _secili(olay: list[dict], tavan: int | None) -> list[dict]:
    if not tavan:
        return [o for o in olay if o.get("fz") is not None]
    by: dict[str, list] = {}
    for o in olay:
        by.setdefault(o["gun"], []).append(o)
    return [o for g in sorted(by) for o in sorted(by[g], key=lambda o: o.get("sira", 0))[:tavan]]


# ---------------------------------------------------------------- birleşik tablo
MZ_KART = ("L1", "L2", "L4")   # L3 girişi D kapanışı ama liste 18:10'da (LISTE_AN) çıkar: müzayede geçmiş, ayak dolamaz


def muzayede_tablosu(K: dict, S: dict, merdiven: tuple | None = None, pay: float | None = None) -> list[dict]:
    """Müzayede ayağı yan tablosu (17.12; hüküm birimi değil). Kart başına: kayıtlı n (iki ayağın müzayede kaydı var), iki ayak
    müzayede (eşleşme + ölçü fiyatı = müzayede fiyatı) sayısı, giriş/çıkış müzayede TL p10/p50, emir merdiveninde sığan (iki
    ayak tamam + emir ≤ pay × müzayede TL) olaylarda sözleşme k-net ile müzayede-net, sığmayanlarda sözleşme k-net.
    Gün portföyü birimi, tavansız (D13 yan satırıyla aynı). Modül yoksa boş liste."""
    try:
        import acilis_hacim as AH
    except Exception:  # noqa: BLE001
        return []
    merdiven = merdiven or AH.EMIR_MERDIVEN
    pay = AH.PAY_ESIK if pay is None else pay
    kom = float(S["komisyon_bp"])

    def gp(olay: list[dict], alan: str) -> tuple[float | None, float | None, int]:
        g = list(gun_portfoyu(olay, alan, None).values())
        return (float(np.mean(g)) if g else None), t_ort(g), len(g)

    def q(x: list, p_: float):
        return float(np.percentile(x, p_)) if x else None

    out = []
    for k in MZ_KART:
        r = [o for o in K.get(k, []) if o.get("kayma") is not None]
        kay = [o for o in r if o.get("mz") and all(a is not None for a in o["mz"])]
        tam = [o for o in kay if all(a["esles"] and a["fiyat_esit"] for a in o["mz"])]
        satir = {"kart": k, "olculen_n": len(r), "kayitli_n": len(kay), "iki_ayak_muzayede_n": len(tam),
                 "duzeltmeli_n": sum(any(a.get("duzeltme") for a in o["mz"]) for o in kay),
                 "giris_tl": [q([o["mz"][0]["tl"] for o in kay], 10), q([o["mz"][0]["tl"] for o in kay], 50)],
                 "cikis_tl": [q([o["mz"][1]["tl"] for o in kay], 10), q([o["mz"][1]["tl"] for o in kay], 50)],
                 "pay_esik": pay, "emir": []}
        for o in kay:
            o["_kn_soz"] = o["fz"] - kom - o["kayma"]
        for e in merdiven:
            sig = [o for o in kay if all(AH.muzayede_ayak_tamam(a, e) for a in o["mz"])]
            sid = {id(o) for o in sig}
            sgm = [o for o in kay if id(o) not in sid]
            for o in kay:
                o["_kn_mz"] = o["fz"] - kom - AH.muzayede_kayma(o["kayma"], o["mz"][0], o["mz"][1], e)
            soz, _, gun = gp(sig, "_kn_soz")
            mz, t_mz, _ = gp(sig, "_kn_mz")
            ss, _, _ = gp(sgm, "_kn_soz")
            satir["emir"].append({"emir_tl": e, "sigan_n": len(sig), "sigan_gun": gun, "sigan_kn": soz, "sigan_mz_net": mz,
                                  "sigan_mz_tG": t_mz, "sigmayan_n": len(sgm), "sigmayan_kn": ss})
        for o in kay:
            o.pop("_kn_soz", None)
            o.pop("_kn_mz", None)
        out.append(satir)
    return out


def birlesik(tavan: int | None = None) -> dict:
    S, sab = sozlesme(), kitap_sabitleri()
    K = kitap_olaylari(sab, S)

    def ek(olay: list[dict], nw: int = 0) -> dict:
        """olcu + D13 yan satırı: boşluksuz (ana sonuç adayı) ve boşluklu alt kümeler ayrı (üst alanlar AYNEN)."""
        d = olcu(olay, S, tavan, nw)
        if "brut" in d:
            sec = _secili(olay, tavan)
            b = [o for o in sec if (o.get("bos") or 0) >= BOSLUK_DK]
            t = [o for o in sec if not (o.get("bos") or 0) >= BOSLUK_DK]
            d["d13"] = {"temiz": _oz(olcu(t, S, None, nw)), "bosluk": _oz(olcu(b, S, None, nw))}
        return d
    satir = []
    for k, r in K.items():
        nw = 4 if k == "L3" else 0
        satir.append({"kart": k, "dilim": "tüm", "tur": TUR[k], **ek(r, nw)})
        kb = sab["KESIF_BITIS"][k]
        satir.append({"kart": k, "dilim": f">{kb[8:10]}.{kb[5:7]}", "tur": TUR[k],
                      **ek([o for o in r if o["gun"] > kb], nw)})
        if k == "G1":
            satir.append({"kart": k, "dilim": ">18.11", "tur": TUR[k], **ek([o for o in r if o["gun"] > "2026-11-18"])})
    satir.append({"kart": "Alarm 60dk", "dilim": "tüm", "tur": "alarm", **ek(alarm_olaylari(sab, S))})
    for yol, ad in ((REPLAY, "replay"), (KAYIT, "canlı")):
        for k, r in sorted(sinyal_olaylari(yol, ad, sab, S).items()):
            satir.append({"kart": k, "dilim": "tüm", "tur": "sinyal", **ek(r)})
    return {"sozlesme": {k: S[k] for k in ("komisyon_bp", "eski_net_bp", "stres_bp", "bilal_esik_bp")} | {"kayma": S["kayma"]["model"]},
            "tavan": tavan, "satir": satir, "saglama": saglama(satir), "muzayede": muzayede_tablosu(K, S)}


def saglama(satir: list[dict]) -> list[dict]:
    """G1 kesin sayılarla: olay ortalaması ±1 bp, tG ±0,05."""
    out = []
    for dilim, ad in (("tüm", "tum"), (">13.11", "gt_1311"), (">18.11", "gt_1811")):
        s = next((x for x in satir if x["kart"] == "G1" and x["dilim"] == dilim), None)
        if not s or "brut_olay" not in s:
            continue
        ort, t = KESIN_G1[ad]
        out.append({"dilim": dilim, "kesin": [ort, t], "olcum": [round(s["brut_olay"], 2), round(s["tG"], 2) if s["tG"] else None],
                    "tutuyor": abs(s["brut_olay"] - ort) <= 1.0 and s["tG"] is not None and abs(s["tG"] - t) <= 0.05})
    return out


def adim_denetim() -> dict:
    """Fiyat adımı tablosunu veriyle denetle: hisse-gün başına en küçük sıfırdan farklı |ΔP|, tablo adımına eşit/katı mı."""
    S = sozlesme()
    tamam = toplam = 0
    ayri = []
    for g in _islem_gunleri()[-10:]:
        for hs, d in fiyat_gun(g).items():
            if hs.startswith("XU"):
                continue
            p = np.array([x for _, x in sorted(d.items()) if x], dtype=float)
            if len(p) < 30:
                continue
            fark = np.abs(np.diff(p))
            fark = fark[fark > 1e-9]
            if not len(fark):
                continue
            a = adim(float(np.median(p)), S["fiyat_adim_tablosu"])
            mn = float(fark.min())
            toplam += 1
            if abs(mn / a - round(mn / a)) < 1e-6 and round(mn / a) >= 1:
                tamam += 1
            elif len(ayri) < 8:
                ayri.append((g, hs, round(float(np.median(p)), 2), a, round(mn, 4)))
    return {"hisse_gun": toplam, "tablo_ile_tutarli": tamam, "ornek_ayri": ayri}


# ---------------------------------------------------------------- yazım
def _f(v, n=1, isaret=True) -> str:
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return "—"
    return (f"{v:+.{n}f}" if isaret else f"{v:.{n}f}").replace(".", ",")


def _p(v) -> str:
    return "—" if v is None else f"%{round(100 * v)}"


def markdown(B: dict) -> str:
    L = [f"Sözleşme: komisyon {B['sozlesme']['komisyon_bp']:g} bp · kayma = 1 fiyat adımı gidiş-dönüş · eski net "
         f"{B['sozlesme']['eski_net_bp']:g} bp · tavan {B['tavan'] or 'yok'} · birim gün portföyü · manşet XU030 fazlası", "",
         "| Kart | dilim | gün | n | brüt | kayma-net | eski net | ham k-net | başabaş bp (adım) | tG brüt / k-net | tN | isabet | ±%0,6 isabet (stop · değmedi) | EV ±0,6 / ham | bayrak |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in B["satir"]:
        if "brut" not in s:
            L.append(f"| {s['kart']} | {s['dilim']} | {s.get('gun', 0)} | {s.get('n', 0)} | veri yok |||||||||||")
            continue
        b06 = (f"{_p(s.get('isabet06'))} ({_p(s.get('stop06'))} · {_p(s.get('degmedi06'))})" if "isabet06" in s else "—")
        ev = f"{_f(s.get('ev06'))} / {_f(s.get('ev_ham'))}" if "ev06" in s else "—"
        bay = "ŞİŞİRME" if s.get("sisirme") else ""
        if s["n"] < 30 or s["gun"] < 5:
            bay = (bay + " küçük n").strip()
        L.append(f"| {s['kart']} | {s['dilim']} | {s['gun']} | {s['n']} | {_f(s['brut'])} | {_f(s['kayma_net'])} | {_f(s['eski_net'])} | "
                 f"{_f(s.get('ham_kayma_net'))} | {_f(s['basabas_bp'])} ({_f(s.get('basabas_adim'), 1, False)}) | "
                 f"{_f(s['tG'], 2)} / {_f(s['tG_kn'], 2)} | {_f(s['tN'], 2)} | {_p(s['isabet'])} | {b06} | {ev} | {bay} |")
    L += ["", "| Kart | dilim | olay ort | olay/gün | sdG | sd olay | deff | MDE@20 | y1 / y2 | tNW | kayma ort bp | ±0,6 uyum |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in B["satir"]:
        if "brut" not in s:
            continue
        L.append(f"| {s['kart']} | {s['dilim']} | {_f(s['brut_olay'])} | {_f(s['olay_gun'], 1, False)} | {_f(s['sdG'], 1, False)} | "
                 f"{_f(s['sd_olay'], 1, False)} | {_f(s.get('deff'), 2, False)} | {_f(s['mde20'], 1, False)} | "
                 f"{_f(s['y1'])} / {_f(s['y2'])} | {_f(s.get('tNW'), 2)} | {_f(s['kayma_ort'], 1, False)} | {_p(s.get('uyum06'))} |")
    st = B["sozlesme"]["stres_bp"]
    L += ["", "Stres (gün portföyü brüt − s bp): net (tG)", "", "| Kart | dilim | " + " | ".join(f"{x} bp" for x in st) + " |",
          "|---|---|" + "---|" * len(st)]
    for s in B["satir"]:
        if "stres" in s:
            L.append(f"| {s['kart']} | {s['dilim']} | " + " | ".join(f"{_f(x['net'])} ({_f(x['tG'], 2)})" for x in s["stres"]) + " |")
    L += ["", "G1 sağlama (kesin: olay ort, tG):"]
    for x in B["saglama"]:
        L.append(f"- {x['dilim']}: kesin {x['kesin']} · ölçüm {x['olcum']} · {'TUTUYOR' if x['tutuyor'] else 'FARK'}")
    L += _md_d11_d13(B)
    L += _md_muzayede(B.get("muzayede") or [])
    return "\n".join(L)


def _md_d11_d13(B: dict) -> list[str]:
    """D11 güç/MDE + D16 varyans azaltma + D13 boşluk yan tabloları (hüküm/manşet satırları değişmez)."""
    L = ["", f"Güç (D11): MDE@n = 2,80·sdG/√n (α 0,05 iki yönlü, güç 0,80; sdG gün kümeli) · hedef +{HEDEF_BP:g} bp için gün "
         f"(α 0,05 / t≥{KAPI_T:g} kapısı z {KAPI_T + Z_80:.2f}) · varyans azaltma aynı olaylarda (D16)", "",
         "| Kart | dilim | gün | sdG | MDE@n | MDE@20 | gün α0,05 | gün kapı | evren gün | sdG XU030 → evren | tG XU030 → evren | gün XU030 → evren | CUPED θ (r) | sdG → CUPED | tG → CUPED |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s in B["satir"]:
        if "brut" not in s:
            continue
        e, c = s.get("ev") or {}, s.get("cv") or {}
        ev = (f"{e['gun']} | {_f(e['sdG_xu'], 1, False)} → {_f(e['sdG_ev'], 1, False)} | {_f(e['tG_xu'], 2)} → {_f(e['tG_ev'], 2)} | "
              f"{e['gerek_gun_xu']} → {e['gerek_gun_ev']}") if e else "— | — | — | —"
        cv = (f"{_f(c['theta'], 2)} ({_f(c['r'], 2)}) | {_f(c['sdG_ham'], 1, False)} → {_f(c['sdG_cv'], 1, False)} | "
              f"{_f(c['tG_ham'], 2)} → {_f(c['tG_cv'], 2)}") if c else "— | — | —"
        L.append(f"| {s['kart']} | {s['dilim']} | {s['gun']} | {_f(s['sdG'], 1, False)} | {_f(s.get('mde_n'), 1, False)} | "
                 f"{_f(s['mde20'], 1, False)} | {s.get('gerek_gun') or '—'} | {s.get('gerek_gun_kapi') or '—'} | {ev} | {cv} |")
    L += ["", f"Veri boşluğu (D13): pencerede ≥{BOSLUK_DK} dk ham 1 dk verisi yok (hisse ya da XU030; 18:00-18:10 kapanış seansı hariç). "
          "Üst satırlar AYNEN; boşluksuz = ana sonuç adayı (geçiş şef/Bilal kararı)", "",
          "| Kart | dilim | ölçülen n | bayraklı (XU030 kaynak) | önce n · k-net · tG k-net | boşluksuz n · k-net · tG k-net | boşluklu n · k-net |",
          "|---|---|---|---|---|---|---|"]
    for s in B["satir"]:
        if "d13" not in s:
            continue
        t, b = s["d13"]["temiz"], s["d13"]["bosluk"]
        L.append(f"| {s['kart']} | {s['dilim']} | {s.get('bos_olcu_n', 0)} | {s.get('bos_n', 0)} ({s.get('bos_akis_n', 0)}) | "
                 f"{s['n']} · {_f(s['kayma_net'])} · {_f(s['tG_kn'], 2)} | {t.get('n', 0)} · {_f(t.get('kayma_net'))} · {_f(t.get('tG_kn'), 2)} | "
                 f"{b.get('n', 0)} · {_f(b.get('kayma_net'))} |")
    return L


def _tl(v) -> str:
    if v is None:
        return "—"
    return f"{v / 1e6:.1f} M".replace(".", ",") if v >= 1e6 else f"{v / 1e3:.0f} bin"


def _md_muzayede(M: list[dict]) -> list[str]:
    """Müzayede ayağı yan tabloları (17.12). Üst satırlar AYNEN."""
    if not M:
        return []
    pay = M[0]["pay_esik"]
    L = ["", "Müzayede ayağı (17.12; anlik/<gün>/acilis_hacim.json, 01.12'den). L1/L2/L4 açılış müzayedesinde alır, kapanış "
         "müzayedesinde satar. L3 yok: liste 18:10'da çıkar, giriş fiyatı olan D kapanış müzayedesi o an bitmiştir (giriş "
         "ayağı uygulanamaz; tanım değişikliği ön kayıt işi). Üst satırlar AYNEN (sözleşme: her ayak yarım spread = 0,5 adım). "
         f"Müzayede-net: iki ayağı müzayedede dolan olayda yarım spread 0. Sığar = emir ≤ %{pay * 100:g} müzayede TL (VARSAYIM; "
         "emirin fiyatı itmesi modellenmez). Hüküm birimi değil.", "",
         "| Kart | ölçülen n | müzayede kayıtlı n | iki ayak müzayede | düzeltmeli | giriş müz. TL p10 · p50 | çıkış müz. TL p10 · p50 |",
         "|---|---|---|---|---|---|---|"]
    for m in M:
        L.append(f"| {m['kart']} | {m['olculen_n']} | {m['kayitli_n']} | {m['iki_ayak_muzayede_n']} | {m['duzeltmeli_n']} | "
                 f"{_tl(m['giris_tl'][0])} · {_tl(m['giris_tl'][1])} | {_tl(m['cikis_tl'][0])} · {_tl(m['cikis_tl'][1])} |")
    L += ["", "| Kart | emir | sığan n (gün) | sığan k-net → müzayede-net (tG) | sığmayan n · k-net |", "|---|---|---|---|---|"]
    for m in M:
        for e in m["emir"]:
            L.append(f"| {m['kart']} | {_tl(e['emir_tl'])} | {e['sigan_n']} ({e['sigan_gun']}) | {_f(e['sigan_kn'])} → "
                     f"{_f(e['sigan_mz_net'])} ({_f(e['sigan_mz_tG'], 2)}) | {e['sigmayan_n']} · {_f(e['sigmayan_kn'])} |")
    return L


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AKD30 birleşik karne ölçüsü (salt okur, dosya yazmaz)")
    ap.add_argument("--tavan", type=int, default=None, help="gün başı olay tavanı (günün ilk K olayı)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--adim-denetim", action="store_true", help="fiyat adımı tablosunu dakika verisiyle denetle")
    a = ap.parse_args(argv)
    if a.adim_denetim:
        print(json.dumps(adim_denetim(), ensure_ascii=False))
        return 0
    B = birlesik(a.tavan)
    if a.json:
        print(json.dumps(B, ensure_ascii=False, default=float))
    else:
        print(markdown(B))
    return 0


if __name__ == "__main__":
    sys.exit(main())
