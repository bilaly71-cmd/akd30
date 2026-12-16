"""D18T puanlayıcı (17.12.2026): ön kayıt AKD30-D18T-SATICI-1612 (mühür 16.12.2026 04:17:43) tanımına BİREBİR.
Kart geçerli: betik ile kart çelişirse kart kazanır. SALT OKUR, hiçbir dosya yazmaz; canlı modüllere dokunmaz.

Olay (T günü, kart olay_tanimi): akd30_izleme.aciga_liste ile aynı: veri/aciga_gunluk.csv oranı (yalnız ≤T), z>1 (önceki 10
  veri günü, en az 5), ilk 5 alıcı + ilk 5 satıcı net TL toplamı 'satici'. Yön kaynağı akd.json'un KALICI kaynağı: akd30_pano.yukle()
  gün sonu satırları (akşam Fintables AKD > AKD_TUM > canlı 18:10 kaydı), net TL = pano.net_tl, ilk 5 + ilk 5, yuvarlanmış toplam
  (akd.json/ilk5_yon ile aynı; akd.json kayan 10 gün olduğundan bakışta okunamaz). O gün pano satırı yoksa günlük arşiv
  (ilk5_yon_arsiv). Ölçü 17.12: 02-15.12 arşiv-öncelikli kurulum izleme listesinden 1 hissede (ENKAI 10.12, başa baş) ayrıldı. Evren: o gün CSV'si ve
  ilk-5 yönü olan AKD30 hisseleri. Parametreler (z 1, 10/5, ilk 5) sabit, taranmaz. Olay günü T ≥ kart 'baslangic' (17.12):
  ilk sonuç günü 18.12 (onkayit.sayilan_gunler ile aynı okuma: başlangıç = sayılan ilk gün).
Ölçü (T+1, olay başına bp): r = −1 × [(K_kap/K_ac − 1) − (X_kap/X_ac − 1)] × 1e4, brüt (fren, işlem açılmıyor).
  K_ac = akd30_kitap._acilis (09:55-10:30 ilk dolu dakika), K_kap = _kapanis (≤18:10 son dolu dakika), kaynak
  anlik/<T+1>/fiyat_1dk.json; X = XU030 aynı yolla. T+1 = takvimde T'den sonraki ilk işlem günü; takvim = açığa CSV günleri ∪
  seans günleri (fiyat_1dk'da XU030 ≥ SEANS_MIN_DK dolu dakika). T+1'in fiyatı yoksa olay atılır (sonraki güne KAYDIRILMAZ).
Hariç (kart 'haric'): 17.11 · 16.11 12:40-14:43 (T+1 penceresi örtüşürse) · hak şüphesi: |K_kap(T+1)/K_kap(T) − 1| > %10,5 ya da
  akd30_kitap.hak_suphe bayrağı (T+1) · T+1 nakit temettü / sermaye artırımı ((T, T+1], veri/d18_hak.json) · K_ac yok (sayılır).
  Ek veri kalitesi elemeleri (kartta yok, sayılır): K_kap / XU030 / K_T yok. Gün düzeyi: T'de açığa verisi ya da ilk-5 yönü yok ·
  z penceresinde (T'den önceki 10 takvim işlem günü) açığa verisiz gün (kart veri_riski: SPK yasağı sonrası ilk 10 işlem günü).
Kapı (kapi.kural birebir): KABUL ort > 0 VE tG ≥ 2,818 VE olaylı gün ≥ 20 VE olay ≥ 30. RED: olaylı gün ≥ 20 iken ort ≤ 0, ya da
  olaylı gün ≥ 100 iken tG < 1. Arası BELİRSİZ. Ara bakış 20 / 60 / 100 olaylı günde, kapı gevşetilmez. Kart 100'de biter:
  orada BELİRSİZ kalırsa uzatma yeni sürüm (yeni mühür) ister.
İkincil (hüküm vermez): T kapanış → T+1 kapanış aynı işaretli fazla · alıcı bacağı (z>1 × ilk 5 ALICI) T+1 açılış→kapanış
  işaretsiz XU030 fazlası (artı = hisse XU030'u geçti) · hacim kontrol (r ~ ln(T toplam işlem TL, seri_hacim ≤18:10) + |r_T|,
  gün kümeli) · NW5 · pozitif gün · dsr (N = aile_deneme 53) · otopsi (kazanan/kaybeden: z, oran, ln hacim, |r_T|, MFE/MAE).

BAKIŞ KURALI: olaylı gün 20/60/100'e ulaşmadan getiri HESAPLANMAZ; yalnız sayım + eleme. Elemede okunan fiyat bilgisi yalnız
  ikili: K_ac/K_kap var mı, hak eşiği aşıldı mı. Bakışta yalnız ilk b olaylı gün (sonraki günler bakışa sızmaz).
T+1 bugünse 18:15'ten önce gün kapanmamış sayılır (bekliyor).
Komut: python araclar/olcu_d18t.py [--sayim] [--bakis B] [--json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_izleme as IZ  # noqa: E402
import akd30_kitap as K  # noqa: E402
import karne_olcu as KO  # noqa: E402
import olcu_ortak as OO  # noqa: E402
import onkayit as OK  # noqa: E402

KART = "AKD30-D18T-SATICI-1612"
RAW = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw"
ANLIK = RAW / "anlik"
KIYAS = "XU030"
HAK_T = 0.105                       # kart: |K_kap(T+1)/K_kap(T) − 1| > %10,5
ASG_GUN, ASG_OLAY, SON_BAKIS = 20, 30, 100
BAKISLAR = (20, 60, 100)            # kart kapi.kural: "ara bakış ≥20, 60, 100 olaylı günde"
AC_SON_DK, KAP_DK = 630, 1090       # _acilis 09:55-10:30, _kapanis ≤ 18:10
SEANS_SONU = 18 * 60 + 15
SEANS_MIN_DK = 100                  # XU030'da 10:00-18:10 arası dolu dakika (yarım gün 150 dk geçer, tatil klasörü geçmez)
TAKVIM_GERI = 45                    # başlangıçtan önce takvim derinliği (takvim günü; z penceresi 10 işlem günü)
HARIC_GUN = ("2026-11-17",)
HARIC_ARALIK_GUN = "2026-11-16"     # 12:40-14:43; T+1 açılış→kapanış penceresi bu aralığı her zaman örter
KOLLAR = ("ana", "alici")
GUN_ELEME = ("aciga_yok", "akd_yok", "pencere_bosluk")
ELEME_SIRA = ("t1_fiyat_yok", "haric", "ac_yok", "kap_yok", "xu_yok", "kt_yok", "hak", "temettu_sa")


# ---------------------------------------------------------------- saf parçalar (sentetik testle sınanır)
def ilk5_yon_pano(gunluk: dict, T: str, net_tl) -> dict:
    """akd30_pano.yukle() satırları → {hisse: 'satici'|'alici'}; akd30_pano akd.json üretimi + izleme.ilk5_yon birebir
    (ilk 5 alıcı + ilk 5 satıcı, round(net TL) toplamı, sıfır toplam yönsüz)."""
    out = {}
    for h, gunler in gunluk.items():
        satir = gunler.get(T)
        if not satir:
            continue
        tl = [net_tl(s) for s in satir]
        al = sorted((v for v in tl if v > 0), reverse=True)[:5]
        sa = sorted(v for v in tl if v < 0)[:5]
        v = sum(round(x) for x in al + sa)
        if v:
            out[h] = "satici" if v < 0 else "alici"
    return out


def isaretli(k_ac: float, k_kap: float, x_ac: float, x_kap: float) -> float:
    """−1 × XU030 fazlası, bp. Artı = hisse XU030'un GERİSİNDE kaldı (fren hipotezi tuttu)."""
    return -((k_kap / k_ac - 1) - (x_kap / x_ac - 1)) * 1e4


def hukum(z: dict, kapi: float) -> str:
    """Kart 'kapi.kural' birebir."""
    n_gun, n_olay, ort, tG = z["gun"], z["olay"], z["ort"], z["tG"]
    if n_gun >= ASG_GUN and ort is not None and ort <= 0:
        return "RED"
    if n_gun >= SON_BAKIS and tG is not None and tG < 1:
        return "RED"
    if n_gun >= ASG_GUN and n_olay >= ASG_OLAY and ort is not None and ort > 0 and tG is not None and tG >= kapi:
        return "KABUL"
    return "BELİRSİZ" + (" (kart 100. bakışta bitti: uzatma yeni sürüm mühür ister)" if n_gun >= SON_BAKIS else "")


def pencere_bosluk(T: str, takvim: list[str], csv_gun: set, n: int = IZ.AC_PENCERE) -> bool:
    """T'den önceki son n takvim işlem gününden biri açığa verisizse True (z penceresi boşluğa uzanıyor)."""
    return any(g not in csv_gun for g in [g for g in takvim if g < T][-n:])


def sonraki_gun(T: str, takvim: list[str]) -> str | None:
    s = [g for g in takvim if g > T]
    return s[0] if s else None


def haric(T: str, T1: str) -> bool:
    return T in HARIC_GUN or T1 in HARIC_GUN or T1 == HARIC_ARALIK_GUN


def yol_uc(d_h: dict, d_x: dict, k_ac: float, x_ac: float) -> tuple[float | None, float | None]:
    """T+1 içi işaretli fazla yolunun (MFE, MAE) bp; X son dolu değerle taşınır, hisse yalnız dolu dakikalarda."""
    hs = OO.ham(d_h)
    xs = OO.ham(d_x)
    if not hs or not xs:
        return None, None
    j, x, yol = 0, None, []
    for m, p in hs:
        if m < 595:
            continue
        while j < len(xs) and xs[j][0] <= m:
            x = xs[j][1]
            j += 1
        if x:
            yol.append(isaretli(k_ac, p, x_ac, x))
    return (max(yol), min(yol)) if yol else (None, None)


# ---------------------------------------------------------------- veri erişimi (testte alt sınıfla sentetik verilir)
class Veri:
    def __init__(self, bugun: str | None = None, simdi_dk: int | None = None):
        n = dt.datetime.now()
        self.bugun = bugun or n.date().isoformat()
        self.simdi_dk = n.hour * 60 + n.minute if simdi_dk is None else simdi_dk
        self.ac = IZ.aciga_oku()
        self.cekildi, self.tak = OO.hak_takvim()
        self._gunluk = None
        self._net_tl = None

    def fiyat(self, g: str) -> dict:
        return KO.fiyat_gun(g)

    def fiyat_gunleri(self, bas: str) -> list[str]:
        return sorted(p.name for p in ANLIK.glob("20*") if p.name >= bas and (p / "fiyat_1dk.json").exists()) \
            if ANLIK.exists() else []

    def yon(self, T: str) -> dict:
        if self._gunluk is None:
            import akd30_pano as P
            self._gunluk, self._net_tl = P.yukle(), P.net_tl
        return ilk5_yon_pano(self._gunluk, T, self._net_tl) or IZ.ilk5_yon_arsiv(ANLIK / T)

    def hacim(self, T: str, hs: str) -> float | None:
        """T günü ≤18:10 kümülatif işlem TL (anlik/<T>/seri_hacim, olcu_b15 ile aynı kaynak)."""
        kl = ANLIK / T / "seri_hacim"
        fs = sorted(p for p in kl.glob("*.json") if K._dk(p.stem) <= KAP_DK) if kl.exists() else []
        for p in fs[::-1]:
            try:
                v = json.loads(p.read_text(encoding="utf-8")).get(hs)
            except (OSError, ValueError, AttributeError):
                continue
            if v:
                return float(v)
        return None


def seans_gunleri(V: Veri, bas: str) -> list[str]:
    out = []
    for g in V.fiyat_gunleri(bas):
        x = V.fiyat(g).get(KIYAS) or {}
        if sum(1 for k, v in x.items() if v and 600 <= KO._dk(k) <= KAP_DK) >= SEANS_MIN_DK:
            out.append(g)
    return out


# ---------------------------------------------------------------- sayım (getiri yok)
def sayim(V: Veri, bas: str) -> dict:
    csv_gun = {g for s in V.ac.values() for g in s}
    geri = (dt.date.fromisoformat(bas) - dt.timedelta(days=TAKVIM_GERI)).isoformat()
    seans = set(seans_gunleri(V, geri))
    takvim = sorted({g for g in csv_gun if g >= geri} | seans)
    out = {k: {"liste_gun": 0, "olay": [], "eleme": Counter(), "bekliyor": 0} for k in KOLLAR}
    gun_el = Counter()
    for T in [g for g in sorted(csv_gun) if g >= bas]:
        yon = V.yon(T)
        if not yon:
            gun_el["akd_yok"] += 1
            continue
        if pencere_bosluk(T, takvim, csv_gun):
            gun_el["pencere_bosluk"] += 1
            continue
        li = IZ.aciga_liste(V.ac, T, yon)
        if li is None:
            gun_el["aciga_yok"] += 1
            continue
        T1 = sonraki_gun(T, takvim)
        for kol, yon_ad in (("ana", "satici"), ("alici", "alici")):
            sec = [r for r in li if r["ilk5"] == yon_ad]
            out[kol]["liste_gun"] += 1
            for i, r in enumerate(sec):
                o, neden = olay_kur(T, T1, r, i, V, seans)
                if neden == "bekliyor":
                    out[kol]["bekliyor"] += 1
                elif neden:
                    out[kol]["eleme"][neden] += 1
                else:
                    out[kol]["olay"].append(o)
    return {"kollar": out, "gun_eleme": gun_el, "csv_son": max(csv_gun) if csv_gun else None,
            "seans_son": max(seans) if seans else None, "seans": sorted(seans), "takvim": takvim}


def olay_kur(T: str, T1: str | None, r: dict, sira: int, V: Veri, seans: set) -> tuple[dict | None, str | None]:
    """Olay ya da eleme nedeni. Okunan fiyat bilgisi yalnız ikili (var/yok, hak eşiği)."""
    if T1 is None or T1 > V.bugun or (T1 == V.bugun and V.simdi_dk < SEANS_SONU):
        return None, "bekliyor"
    if T1 not in seans:
        return None, ("t1_fiyat_yok" if T1 < V.bugun else "bekliyor")
    if haric(T, T1):
        return None, "haric"
    h = r["h"]
    d1 = V.fiyat(T1)
    if K._acilis(d1.get(h) or {}, AC_SON_DK) is None:
        return None, "ac_yok"
    k_kap = K._kapanis(d1.get(h) or {})
    if k_kap is None:
        return None, "kap_yok"
    if K._acilis(d1.get(KIYAS) or {}, AC_SON_DK) is None or K._kapanis(d1.get(KIYAS) or {}) is None:
        return None, "xu_yok"
    k_t = K._kapanis(V.fiyat(T).get(h) or {})
    if k_t is None:
        return None, "kt_yok"
    if abs(k_kap / k_t - 1) > HAK_T or K.hak_suphe([(T1, d1.get(h) or {})], k_t) is not None:
        return None, "hak"
    if OO.takvim_aralik(V.tak, h, T, T1):
        return None, "temettu_sa"
    return {"gun": T, "t1": T1, "hs": h, "z": r["z"], "oran": r["oran"], "ilk5": r["ilk5"], "sira": sira}, None


# ---------------------------------------------------------------- puanlama (yalnız bakışta)
def puanla(o: dict, V: Veri, takvim: list[str]) -> dict:
    T, T1, h = o["gun"], o["t1"], o["hs"]
    d1, d0 = V.fiyat(T1), V.fiyat(T)
    k_ac, k_kap = K._acilis(d1[h], AC_SON_DK), K._kapanis(d1[h])
    x_ac, x_kap = K._acilis(d1[KIYAS], AC_SON_DK), K._kapanis(d1[KIYAS])
    k_t, x_t = K._kapanis(d0.get(h) or {}), K._kapanis(d0.get(KIYAS) or {})
    r = dict(o)
    r["r"] = isaretli(k_ac, k_kap, x_ac, x_kap)
    r["fazla"] = -r["r"]
    r["cc"] = isaretli(k_t, k_kap, x_t, x_kap) if k_t and x_t else None
    r["mfe"], r["mae"] = yol_uc(d1[h], d1[KIYAS], k_ac, x_ac)
    hc = V.hacim(T, h)
    r["ln_hacim"] = math.log(hc) if hc and hc > 0 else None
    onceki = [g for g in takvim if g < T]
    k_o = K._kapanis(V.fiyat(onceki[-1]).get(h) or {}) if onceki else None
    r["abs_rT"] = abs(k_t / k_o - 1) if k_t and k_o else None
    return r


def otopsi(ana: list[dict]) -> dict:
    out = {}
    for ad, g in (("kazanan", [o for o in ana if o["r"] > 0]), ("kaybeden", [o for o in ana if o["r"] <= 0])):
        def ort(k):
            v = [float(o[k]) for o in g if o.get(k) is not None]
            return float(np.mean(v)) if v else None
        out[ad] = {"n": len(g), "r": ort("r"), "cc": ort("cc"), "z": ort("z"), "oran": ort("oran"),
                   "ln_hacim": ort("ln_hacim"), "abs_rT": ort("abs_rT"), "mfe": ort("mfe"), "mae": ort("mae")}
    return out


def bakis_raporu(ana: list[dict], alici: list[dict], kart: dict, b: int) -> dict:
    kapi = OK.etkin_kapi(kart)
    z = OO.ozet(ana, "r", int(kart.get("aile_deneme") or 1))
    rg = [o for o in ana if o.get("ln_hacim") is not None and o.get("abs_rT") is not None]
    ik = {"cc_kapanis": OO.ozet(ana, "cc"), "alici_fazla": OO.ozet(alici, "fazla"),
          "hacim_kontrol": OO.ols_kume([[o["ln_hacim"], o["abs_rT"]] for o in rg], [o["r"] for o in rg],
                                       [o["gun"] for o in rg]) if rg else None}
    return {"bakis": b, "kapi_t": kapi, "birincil": z, "hukum": hukum(z, kapi), "ikincil": ik, "otopsi": otopsi(ana)}


def kos(V: Veri, kart: dict, sayim_zorla: bool = False, bakis: int | None = None) -> dict:
    bas = str(kart["baslangic"])[:10]
    sy = sayim(V, bas)
    gunl = {k: OO.olayli_gunler(sy["kollar"][k]["olay"]) for k in KOLLAR}
    out = {"kart": KART, "baslangic": bas, "bugun": V.bugun, "csv_son": sy["csv_son"], "seans_son": sy["seans_son"],
           "gun_eleme": {e: sy["gun_eleme"][e] for e in GUN_ELEME if sy["gun_eleme"][e]},
           "kollar": {k: {"liste_gun": v["liste_gun"], "olay": len(v["olay"]), "olayli_gun": len(gunl[k]),
                          "bekliyor": v["bekliyor"], "eleme": {e: v["eleme"][e] for e in ELEME_SIRA if v["eleme"][e]}}
                      for k, v in sy["kollar"].items()},
           "gunluk": dict(Counter(o["gun"] for o in sy["kollar"]["ana"]["olay"])), "bakislar": list(BAKISLAR),
           "uyari": uyarilar(sy, V)}
    n = len(gunl["ana"])
    b = OO.bakis_sec(n, BAKISLAR)
    if bakis is not None:
        if bakis not in BAKISLAR or bakis > n:
            raise SystemExit(f"bakış {bakis} geçersiz ya da ulaşılmadı (olaylı gün {n})")
        b = bakis
    if sayim_zorla or b is None:
        sonraki = min((x for x in BAKISLAR if x > n), default=None)
        out["bakis"] = None
        out["durum"] = f"SAYIM (getiri yok): olaylı gün {n}" + (f", sıradaki bakış {sonraki}" if sonraki else "")
        return out
    kesim = gunl["ana"][b - 1]
    takvim = sy["takvim"]
    ana = [puanla(o, V, takvim) for o in sy["kollar"]["ana"]["olay"] if o["gun"] <= kesim]
    alici = [puanla(o, V, takvim) for o in sy["kollar"]["alici"]["olay"] if o["gun"] <= kesim]
    out["bakis"] = b
    out["rapor"] = bakis_raporu(ana, alici, kart, b)
    out["durum"] = f"BAKIŞ {b} (≤ {kesim}): {out['rapor']['hukum']}"
    return out


def uyarilar(sy: dict, V: Veri) -> list[str]:
    """Sessiz bayatlık kalkanı: geçmiş seans günü açığa verisizse ya da hak takvimi eskiyse söyler."""
    u = []
    cs = sy["csv_son"] or ""
    eksik = [g for g in sy["seans"] if cs < g < V.bugun]
    if eksik:
        u.append(f"açığa verisi geride: CSV son gün {cs}, verisiz seans {len(eksik)} ({eksik[0]}..{eksik[-1]}) "
                 "→ python araclar/aciga_doldur.py (jeton bittiyse fintables_dogrudan.py giris)")
    ck = str(V.cekildi or "")[:10]
    if ck and (dt.date.fromisoformat(V.bugun) - dt.date.fromisoformat(ck)).days > 20:
        u.append(f"hak takvimi {ck} çekilmiş (>20 gün): bakıştan önce python araclar/hak_tazele.py")
    return u


def metin(o: dict) -> str:
    sat = [f"== {o['kart']} · olay günü ≥ {o['baslangic']} · {o['durum']}",
           f"açığa CSV son gün {o['csv_son']} · son seans {o['seans_son']}"
           + (" · gün eleme: " + " · ".join(f"{e} {n}" for e, n in o["gun_eleme"].items()) if o["gun_eleme"] else "")]
    for k, v in o["kollar"].items():
        sat.append(f"{k:<6} liste günü {v['liste_gun']:3d} · olay {v['olay']:3d} · olaylı gün {v['olayli_gun']:3d} · "
                   f"bekliyor {v['bekliyor']}" + (" | eleme: " + " · ".join(f"{e} {n}" for e, n in v["eleme"].items())
                                                  if v["eleme"] else ""))
    sat.append("ana gün: " + (" · ".join(f"{g[5:]} {n}" for g, n in sorted(o["gunluk"].items())) or "-"))
    sat += [f"UYARI: {x}" for x in o["uyari"]]
    r = o.get("rapor")
    if r:
        sat += [f"-- BAKIŞ {r['bakis']} · kapı t {r['kapi_t']:.3f} · HÜKÜM {r['hukum']}",
                OO.ozet_satir("birincil r (T+1 aç→kap)", r["birincil"]) + f" · dsr {OO.f(r['birincil']['dsr'], 3, False)}"]
        for k, z in r["ikincil"].items():
            sat.append("   " + (OO.ozet_satir(k, z) if isinstance(z, dict) and "tG" in z else f"{k}: {z}"))
        sat.append(f"   otopsi: {json.dumps(r['otopsi'], ensure_ascii=False)}")
    return "\n".join(sat)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sayim", action="store_true", help="bakışa ulaşılsa bile yalnız sayım")
    ap.add_argument("--bakis", type=int, default=None)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    kart = OK.kart_oku(KART)
    V = Veri()
    o = kos(V, kart, sayim_zorla=a.sayim, bakis=a.bakis)
    o["takvim_cekildi"] = V.cekildi
    print(json.dumps(o, ensure_ascii=False, default=str) if a.json else metin(o) + f"\nhak takvimi çekildi: {V.cekildi}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
