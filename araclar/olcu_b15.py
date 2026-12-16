"""B15 puanlayıcı (16.12.2026, O20): ön kayıt AKD30-B15-MALIYET-1612 (mühür 16.12.2026 05:22:23) tanımına BİREBİR.
Kart geçerli: betik ile kart çelişirse kart kazanır. SALT OKUR, hiçbir dosya yazmaz; canlı modüllere dokunmaz.

Hipotez: BIST30 hissesinde fiyat gün içinde YUKARIDAN gelip baskın alıcının (son 10 işlem günü ilk net alıcı kurum) net
maliyetinin ±%0,3 bandına ilk kez değince, sonraki 60 dk'da XU030'u kayma sonrası geçer. Metrik (olay, bp):
  r = [(P_cik/P_gir − 1) − (X_cik/X_gir − 1)] × 1e4 − kayma_bp(P_gir)
  P_gir = m+1 … m+5 ilk dolu dakikanın kapanışı (taşıma yok, yoksa olay atılır); P_cik = (P_gir dakikası, m+61] son dolu
  dakika (yoksa atılır); X = XU030 o GERÇEK dakikada, o dakikaya kadarki son dolu değer (fiyat_1dk ['f']).
Pencere: akd30_kitap.islem_gunleri() içinde T'den önceki son 10 gün; AKD yalnız bu günlerin gün sonu satırları
  (akd30_pano.yukle(), [kurum, net_lot, maliyet, islem_lot, islem_tl]); fiyat_k = akd30_fiyat.json, yoksa _kapanis.
M = akd30_pano.maliyet_hesap(...) 'alici' sıra 1 'maliyet' (null → karisik). B17 tabanı: Σ net_lot / Σ alış_lot ≥ 0,20,
  alış_lot = (islem_lot + net_lot)/2. Dokunuş: T _acilis > M·1,003; 10:00 ≤ m ≤ 16:58 ilk bant kapanışı, önceki dolu
  kapanış > M·1,003; bantsız M·0,997 altı kapanış → o gün olay yok (alttan giriş). Hisse başına günde ≤ 1 olay.
Hariç: 17.11 · 16.11 12:40-14:43 · hak şüphesi (pencere hak_suphe; T: |açılış / T−1 kapanış − 1| ≥ 0,12) · temettü/SA
  (pencere ilk günü, T] (veri/d18_hak.json) · P_gir/P_cik yok · pencerede < 10 AKD günü. Evren: mühür anındaki 30 hisse, sabit.
Kapı: KABUL ort > 0 VE tG ≥ etkin kapı (2,831) VE olaylı gün ≥ 20 VE olay ≥ 30. RED: asgari sağlanmışken ort ≤ 0 ya da
  (gün ≥ 80 ve tG < 1). sdG 0 / tG yok → BELİRSİZ; 80. günde KABUL/RED yoksa BELİRSİZ kapanır.
İkincil (hüküm vermez): 30 dk · brüt · PLASEBO (baskın SATICI maliyeti, |Σnet|/Σsatış_lot ≥ 0,20) · PLASEBO-2 (pencere piyasa
  VWAP'ı Σislem_tl/Σislem_lot, karisik/B17 yok) + fark + eşli fark + |M/V − 1| < %0,6 örtüşme · MLB alt kümesi · 60 dk içinde
  M·0,997 altı kapanış oranı · hacim kontrol regresyonu · dsr.

BAKIŞ KURALI: olaylı gün 20/40/60/80'e ulaşmadan getiri HESAPLANMAZ; yalnız sayım. --gecmis yalnız dokunuşa kadar sayar
(hakemin 31 günlük sayımıyla aynı derinlik: fiyat yalnız m'ye kadar).
Komut: python araclar/olcu_b15.py [--sayim] [--bakis B] [--json] [--gecmis BAS BIT]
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

KART = "AKD30-B15-MALIYET-1612"
BASLANGIC = "2026-12-16"
AKD = Path(__file__).resolve().parents[1]
RAW = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw"
ANLIK = RAW / "anlik"
FIYAT_K = AKD / "araclar/akd30_fiyat.json"
# Kart olay_tanimi.evren: mühür anındaki evren.BIST30 (16.12.2026 doğrulanmış). Hüküm sonuna kadar SABİT (bilerek donmuş kopya).
EVREN = ("AEFES", "AKBNK", "ASELS", "ASTOR", "BIMAS", "EKGYO", "ENKAI", "EREGL", "FROTO", "GARAN", "GUBRF", "ISCTR",
         "KCHOL", "KRDMD", "MGROS", "PETKM", "PGSUS", "SAHOL", "SASA", "SISE", "TAVHL", "TCELL", "THYAO", "TOASO",
         "TRALT", "TRMET", "TTKOM", "TUPRS", "VAKBN", "YKBNK")
PENCERE = 10
BANT = 0.003
TABAN = 0.20
M_ILK, M_SON = 10 * 60, 16 * 60 + 58      # dokunuş 10:00 ≤ m ≤ 16:58
GIR_DK = 5                                 # P_gir m+1 … m+5
UFUK, UFUK30 = 60, 30                      # P_cik (P_gir dk, m+61], ikincil (P_gir dk, m+31]
HAK_T = 0.12
ORTUSME = 0.006
ASG_GUN, ASG_OLAY, SON_BAKIS = 20, 30, 80
KOLLAR = ("ana", "plasebo", "plasebo2")
ELEME_SIRA = ("akd_10_alti", "karisik", "v_yok", "b17_alti", "evren_kesilme", "acilis_bant_ustu_degil", "dokunus_yok",
              "erken_bant", "alttan_giris", "hak", "temettu_sa", "haric_aralik", "xu_yok", "p_gir_yok", "p_cik_yok")


# ---------------------------------------------------------------- saf parçalar (sentetik testle sınanır)
def pencere(T: str, gunler: list[str], n: int = PENCERE) -> list[str]:
    return [g for g in gunler if g < T][-n:]


def baskin(gunluk: dict, pen: list[str], fk: dict, taraf: str) -> dict | None:
    """maliyet_hesap çıktısında taraf sıra 1 satırı (yoksa None). 'maliyet' None olabilir (karisik)."""
    import akd30_pano as P   # takas_radar yolu gerektirir: yalnız gerçek veride
    return next((r for r in P.maliyet_hesap(gunluk, pen, fk) if r["taraf"] == taraf and r["sira"] == 1), None)


def taban_orani(gunluk: dict, pen: list[str], kurum: str, taraf: str) -> float | None:
    """alici: Σnet_lot / Σ(islem_lot + net_lot)/2 · satici: |Σnet_lot| / Σ(islem_lot − net_lot)/2 (B17 dersi)."""
    net = br = 0.0
    for g in pen:
        for s in gunluk.get(g) or []:
            if s[0] != kurum:
                continue
            n, il = float(s[1]), float(s[3] or 0)
            net += n
            br += (il + n) / 2 if taraf == "alici" else (il - n) / 2
    if br <= 0:
        return None
    return net / br if taraf == "alici" else abs(net) / br


def vwap(gunluk: dict, pen: list[str]) -> float | None:
    """PLASEBO-2: pencerenin piyasa VWAP'ı = TÜM kurum satırlarının Σ islem_tl / Σ islem_lot."""
    tl = lot = 0.0
    for g in pen:
        for s in gunluk.get(g) or []:
            tl += float(s[4] or 0)
            lot += float(s[3] or 0)
    return tl / lot if lot > 0 and tl > 0 else None


def dokunus(raw: list[tuple[int, float]], M: float) -> tuple[int | None, str | None, float | None]:
    """(m, None, açılış) ya da (None, neden, açılış). Kart olay_tanimi.dokunus birebir:
    açılış (09:55-10:30 ilk dolu) > M·1,003 değilse 'acilis_bant_ustu_degil'. Açılıştan itibaren dolu kapanışlar sırayla:
    bant üstü → devam; bant ALTI (bantta kapanış vermeden ya da bant sonrası) → 'alttan_giris'; bant içi: m ≥ 10:00 ise
    önceki dolu kapanış > M·1,003 → dokunuş m, değilse 'erken_bant' (10:00 öncesi banda girip orada kalmış); m < 10:00 ise
    pencere dışı, devam. 16:58'e kadar dokunuş yok → 'dokunus_yok'."""
    e = 1e-9 * M                         # kayan nokta: 100 × 1,003 = 100,29999… < 100,3; sınır fiyatı bant içi sayılır
    U, L = M * (1 + BANT) + e, M * (1 - BANT) - e
    ac = next(((dk, p) for dk, p in raw if 595 <= dk <= 630), None)
    if ac is None or not ac[1] > U:
        return None, "acilis_bant_ustu_degil", (ac[1] if ac else None)
    onceki = None
    for dk, p in raw:
        if dk < ac[0]:
            continue
        if dk > M_SON:
            break
        if p > U:
            onceki = p
            continue
        if p < L:
            return None, "alttan_giris", ac[1]
        if dk >= M_ILK:
            return (dk, None, ac[1]) if (onceki is not None and onceki > U) else (None, "erken_bant", ac[1])
        onceki = p
    return None, "dokunus_yok", ac[1]


def giris_cikis(raw: list[tuple[int, float]], m: int) -> tuple[tuple | None, tuple | None, tuple | None]:
    """(gir, cik60, cik30): gir = m+1 … m+5 ilk dolu (dk, p); cik = (gir dk, m+61] son dolu; cik30 = (gir dk, m+31] son dolu."""
    gir = next(((dk, p) for dk, p in raw if m + 1 <= dk <= m + GIR_DK), None)
    if gir is None:
        return None, None, None
    c60 = [(dk, p) for dk, p in raw if gir[0] < dk <= m + 1 + UFUK]
    c30 = [(dk, p) for dk, p in raw if gir[0] < dk <= m + 1 + UFUK30]
    return gir, (c60[-1] if c60 else None), (c30[-1] if c30 else None)


def r_bp(P_gir: float, P_cik: float, X_gir: float, X_cik: float, S: dict | None) -> float:
    """XU030 fazlası bp; S verilirse kayma-net (− kayma_bp(P_gir)), None → brüt."""
    r = ((P_cik / P_gir - 1) - (X_cik / X_gir - 1)) * 1e4
    return r - KO.kayma_bp(P_gir, S) if S is not None else r


def hukum(z: dict, kapi: float) -> str:
    """Kart 'kapi.kural' birebir."""
    n_gun, n_olay, ort, tG, sd = z["gun"], z["olay"], z["ort"], z["tG"], z["sdG"]
    kap = " (kapandı)" if n_gun >= SON_BAKIS else ""
    if not sd or tG is None:
        return "BELİRSİZ" + kap
    asg = n_gun >= ASG_GUN and n_olay >= ASG_OLAY
    if asg and ort > 0 and tG >= kapi:
        return "KABUL"
    if asg and (ort <= 0 or (n_gun >= SON_BAKIS and tG < 1)):
        return "RED"
    return "BELİRSİZ" + kap


# ---------------------------------------------------------------- hisse-gün (sayım; getiri yok)
class Veri:
    """Gerçek veri erişimi (testte alt sınıfla sentetik verilir)."""

    def __init__(self):
        self.gunler = K.islem_gunleri()
        import akd30_pano as P
        self.akd = P.yukle()
        try:
            self.fk = json.loads(FIYAT_K.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.fk = {}
        self.cekildi, self.tak = OO.hak_takvim()

    def fiyat(self, g: str) -> dict:
        return KO.fiyat_gun(g)

    def fiyat_k(self, hs: str, pen: list[str]) -> dict:
        out = {}
        for g in pen:
            v = (self.fk.get(hs) or {}).get(g) or K._kapanis(self.fiyat(g).get(hs) or {})
            if v:
                out[g] = float(v)
        return out

    def maliyet(self, gunluk, pen, fk, taraf):
        return baskin(gunluk, pen, fk, taraf)

    def hacim(self, T: str, hs: str, m: int) -> float | None:
        """m'ye kadarki kümülatif işlem TL (anlik/<T>/seri_hacim, ≤ m son dosya)."""
        kl = ANLIK / T / "seri_hacim"
        fs = sorted(p for p in kl.glob("*.json") if K._dk(p.stem) <= m) if kl.exists() else []
        for p in fs[::-1]:
            try:
                v = json.loads(p.read_text(encoding="utf-8")).get(hs)
            except (OSError, ValueError, AttributeError):
                continue
            if v:
                return float(v)
        return None


def hisse_gun(T: str, hs: str, kol: str, V: Veri, sab: dict, dokunusa_kadar: bool = False) -> tuple[dict | None, str | None]:
    pen = pencere(T, V.gunler)
    gunluk = {g: V.akd.get(hs, {}).get(g) for g in pen if (V.akd.get(hs) or {}).get(g)}
    if len(pen) < PENCERE or len(gunluk) < PENCERE:
        return None, "akd_10_alti"
    fk = V.fiyat_k(hs, pen)
    o = {"gun": T, "hs": hs, "kol": kol}
    if kol in ("ana", "plasebo"):
        taraf = "alici" if kol == "ana" else "satici"
        r = V.maliyet(gunluk, pen, fk, taraf)
        if not r or r.get("maliyet") is None:
            return None, "karisik"
        oran = taban_orani(gunluk, pen, r["kurum"], taraf)
        if oran is None or oran < TABAN:
            return None, "b17_alti"
        o.update(M=float(r["maliyet"]), kurum=r["kurum"], oran=oran)
    else:
        v = vwap(gunluk, pen)
        if not v:
            return None, "v_yok"
        o.update(M=float(v), kurum=None, oran=None)
    fT = V.fiyat(T)
    raw = OO.ham(fT.get(hs))
    if not raw:
        return None, "evren_kesilme"
    m, neden, ac = dokunus(raw, o["M"])
    if m is None:
        return None, neden
    on = K._onceki(pen[0], V.gunler)
    c0 = K._kapanis(V.fiyat(on).get(hs) or {}) if on else None
    if K.hak_suphe([(g, V.fiyat(g).get(hs) or {}) for g in pen], c0):
        return None, "hak"
    k1 = K._kapanis(V.fiyat(pen[-1]).get(hs) or {})
    if ac and k1 and abs(ac / k1 - 1) >= HAK_T:
        return None, "hak"
    if OO.takvim_aralik(V.tak, hs, pen[0], T):
        return None, "temettu_sa"
    if KO.haric_mi(T, m, UFUK, sab):
        return None, "haric_aralik"
    o.update(m=m, acilis=ac, k1=k1)
    if dokunusa_kadar:
        return o, None
    gir, c60, _ = giris_cikis(raw, m)
    if gir is None:
        return None, "p_gir_yok"
    if c60 is None:
        return None, "p_cik_yok"
    Xv = KO.vek(fT.get("XU030"))
    if not (np.isfinite(Xv[gir[0]]) and np.isfinite(Xv[c60[0]])):
        return None, "xu_yok"
    o.update(gir_dk=gir[0], cik_dk=c60[0])
    return o, None


def sayim(V: Veri, sab: dict, bas: str, bit: str | None = None, dokunusa_kadar: bool = False) -> dict:
    """Her kol: {'olay': [...], 'eleme': Counter, 'hisse_gun': n}. 17.11 tamamen dışarıda."""
    out = {k: {"olay": [], "eleme": Counter(), "hisse_gun": 0} for k in KOLLAR}
    for T in V.gunler:
        if T < bas or (bit and T > bit) or T in sab["HARIC_GUN"]:
            continue
        for hs in EVREN:
            for k in KOLLAR:
                out[k]["hisse_gun"] += 1
                o, neden = hisse_gun(T, hs, k, V, sab, dokunusa_kadar)
                if o:
                    out[k]["olay"].append(o)
                else:
                    out[k]["eleme"][neden] += 1
    return out


# ---------------------------------------------------------------- getiri (YALNIZ bakışta)
def puanla_olay(o: dict, V: Veri, S: dict) -> dict:
    fT = V.fiyat(o["gun"])
    raw = OO.ham(fT.get(o["hs"]))
    px = dict(raw)
    Xv = KO.vek(fT.get("XU030"))
    m, M = o["m"], o["M"]
    P_gir, P_cik = px[o["gir_dk"]], px[o["cik_dk"]]
    X_gir, X_cik = float(Xv[o["gir_dk"]]), float(Xv[o["cik_dk"]])
    r = dict(o, r=r_bp(P_gir, P_cik, X_gir, X_cik, S), brut=r_bp(P_gir, P_cik, X_gir, X_cik, None))
    _, _, c30 = giris_cikis(raw, m)
    r["r30"] = r_bp(P_gir, c30[1], X_gir, float(Xv[c30[0]]), S) if c30 else None
    yol = [p for dk, p in raw if o["gir_dk"] < dk <= o["cik_dk"]]
    r["mae"] = (min(yol) / P_gir - 1) * 1e4 if yol else None
    r["mfe"] = (max(yol) / P_gir - 1) * 1e4 if yol else None
    r["kirilma"] = any(p < M * (1 - BANT) for dk, p in raw if m < dk <= m + UFUK)
    r["xu_yon"] = 1 if X_cik > X_gir else (-1 if X_cik < X_gir else 0)
    r["saat"] = "10-12" if m < 720 else ("12-15" if m < 900 else "15-17")
    r["dusus_pct"] = (px[m] / o["acilis"] - 1) * 100 if o.get("acilis") else None
    r["uzaklik_pct"] = (o["k1"] / M - 1) * 100 if o.get("k1") else None
    h = V.hacim(o["gun"], o["hs"], m)
    r["ln_hacim"] = math.log(h) if h and h > 0 else None
    r["abs_ac_m"] = abs(px[m] / o["acilis"] - 1) if o.get("acilis") else None
    return r


def bakis_raporu(kol_puan: dict, kart: dict, b: int, eleme: dict) -> dict:
    kapi = OK.etkin_kapi(kart)
    N = int(kart.get("aile_deneme") or 1)
    ana = kol_puan["ana"]
    z = OO.ozet(ana, "r", N)
    rap = {"bakis": b, "kapi_t": kapi, "birincil": z, "hukum": hukum(z, kapi), "eleme": eleme}
    pl, p2 = kol_puan["plasebo"], kol_puan["plasebo2"]
    zp, z2 = OO.ozet(pl, "r"), OO.ozet(p2, "r")
    ik = {"r30": OO.ozet(ana, "r30"), "brut": OO.ozet(ana, "brut"), "plasebo": zp, "plasebo2": z2,
          "mlb": OO.ozet([o for o in ana if o.get("kurum") == "MLB"], "r")}
    ik["plasebo_notu"] = ("ikisi de pozitif: etki 'maliyet savunması' değil genel geri çekilme dönüşü olabilir"
                          if (z["ort"] or 0) > 0 and (zp["ort"] or 0) > 0 else None)
    ik["fark_p2"] = (z["ort"] - z2["ort"]) if z["ort"] is not None and z2["ort"] is not None else None
    ik["fark_notu"] = "kim aldı bilgisi katkı vermiyor" if ik["fark_p2"] is not None and ik["fark_p2"] <= 0 else None
    p2i = {(o["gun"], o["hs"]): o for o in p2}
    es = [(o, p2i[(o["gun"], o["hs"])]) for o in ana if (o["gun"], o["hs"]) in p2i]
    ik["esli"] = {"n": len(es), "fark_ort": float(np.mean([a["r"] - p["r"] for a, p in es])) if es else None,
                  "ortusme_06": sum(1 for a, p in es if abs(a["M"] / p["M"] - 1) < ORTUSME)}
    ik["kirilma_oran"] = float(np.mean([o["kirilma"] for o in ana])) if ana else None
    rg = [o for o in ana if o.get("ln_hacim") is not None and o.get("abs_ac_m") is not None]
    ik["hacim_kontrol"] = OO.ols_kume([[o["ln_hacim"], o["abs_ac_m"]] for o in rg], [o["r"] for o in rg],
                                      [o["gun"] for o in rg]) if rg else None
    rap["ikincil"] = ik
    rap["otopsi"] = otopsi(ana)
    return rap


def otopsi(ana: list[dict]) -> dict:
    out = {}
    for ad, g in (("kazanan", [o for o in ana if o["r"] > 0]), ("kaybeden", [o for o in ana if o["r"] <= 0])):
        def ort(k):
            v = [float(o[k]) for o in g if o.get(k) is not None]
            return float(np.mean(v)) if v else None
        out[ad] = {"n": len(g), "r": ort("r"), "mae": ort("mae"), "mfe": ort("mfe"), "dusus_pct": ort("dusus_pct"),
                   "uzaklik_pct": ort("uzaklik_pct"), "oran": ort("oran"), "xu_yon": ort("xu_yon"),
                   "kirilma": ort("kirilma"), "saat": dict(Counter(o["saat"] for o in g)),
                   "mlb_pay": (sum(1 for o in g if o.get("kurum") == "MLB") / len(g)) if g else None}
    return out


def kos(V: Veri, sab: dict, S: dict, kart: dict, bas: str = BASLANGIC, bit: str | None = None, sayim_zorla: bool = False,
        bakis: int | None = None, dokunusa_kadar: bool = False) -> dict:
    sy = sayim(V, sab, bas, bit, dokunusa_kadar)
    gunl = {k: OO.olayli_gunler(sy[k]["olay"]) for k in KOLLAR}
    out = {"kart": KART, "aralik": [bas, bit], "derinlik": "dokunuşa kadar" if dokunusa_kadar else "tam",
           "kollar": {k: {"hisse_gun": sy[k]["hisse_gun"], "olay": len(sy[k]["olay"]), "olayli_gun": len(gunl[k]),
                          "eleme": {e: sy[k]["eleme"][e] for e in ELEME_SIRA if sy[k]["eleme"][e]}} for k in KOLLAR},
           "gunluk": dict(Counter(o["gun"] for o in sy["ana"]["olay"])), "bakislar": kart.get("bakislar")}
    n = len(gunl["ana"])
    b = OO.bakis_sec(n, kart.get("bakislar"))
    if bakis is not None:
        if bakis not in (kart.get("bakislar") or []) or bakis > n:
            raise SystemExit(f"bakış {bakis} geçersiz ya da ulaşılmadı (olaylı gün {n})")
        b = bakis
    if sayim_zorla or dokunusa_kadar or b is None:
        sonraki = min((x for x in kart.get("bakislar") or [] if x > n), default=None)
        out["bakis"] = None
        out["durum"] = f"SAYIM (getiri yok): olaylı gün {n}" + (f", sıradaki bakış {sonraki}" if sonraki else "")
        return out
    kesim = gunl["ana"][b - 1]          # b. olaylı gün: bütün kollar [bas, kesim] takviminde
    kol_puan = {k: [puanla_olay(o, V, S) for o in sy[k]["olay"] if o["gun"] <= kesim] for k in KOLLAR}
    out["bakis"] = b
    out["rapor"] = bakis_raporu(kol_puan, kart, b, out["kollar"])
    out["durum"] = f"BAKIŞ {b} (≤ {kesim}): {out['rapor']['hukum']}"
    return out


def metin(o: dict) -> str:
    sat = [f"== {o['kart']} · {o['aralik'][0]}..{o['aralik'][1] or 'son'} · derinlik {o['derinlik']} · {o['durum']}"]
    for k, v in o["kollar"].items():
        sat.append(f"{k:<9} hisse-gün {v['hisse_gun']:4d} · olay {v['olay']:3d} · olaylı gün {v['olayli_gun']:3d} | eleme: "
                   + " · ".join(f"{e} {n}" for e, n in v["eleme"].items()))
    sat.append("ana gün: " + (" · ".join(f"{g[5:]} {n}" for g, n in sorted(o["gunluk"].items())) or "-"))
    r = o.get("rapor")
    if r:
        sat += [f"-- BAKIŞ {r['bakis']} · kapı t {r['kapi_t']:.3f} · HÜKÜM {r['hukum']}",
                OO.ozet_satir("birincil r (60 dk kayma-net)", r["birincil"]) + f" · dsr {OO.f(r['birincil']['dsr'], 3, False)}"]
        for k, z in r["ikincil"].items():
            sat.append("   " + (OO.ozet_satir(k, z) if isinstance(z, dict) and "tG" in z else f"{k}: {z}"))
        sat.append(f"   otopsi: {json.dumps(r['otopsi'], ensure_ascii=False)}")
    return "\n".join(sat)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sayim", action="store_true", help="bakışa ulaşılsa bile yalnız sayım")
    ap.add_argument("--bakis", type=int, default=None)
    ap.add_argument("--gecmis", nargs=2, metavar=("BAS", "BIT"), help="mühür öncesi aralıkta YALNIZ dokunuşa kadar sayım")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    kart = OK.kart_oku(KART)
    V = Veri()
    sab, S = KO.kitap_sabitleri(), KO.sozlesme()
    if a.gecmis:
        o = kos(V, sab, S, kart, a.gecmis[0], a.gecmis[1], dokunusa_kadar=True)
    else:
        o = kos(V, sab, S, kart, kart["baslangic"], sayim_zorla=a.sayim, bakis=a.bakis)
    o["takvim_cekildi"] = V.cekildi
    print(json.dumps(o, ensure_ascii=False, default=str) if a.json else metin(o) + f"\ntakvim çekildi: {V.cekildi}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
