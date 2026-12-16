"""B15S puanlayıcı (17.12.2026): ön kayıt AKD30-B15S-SAVUNMA-1712 tanımına BİREBİR. Kart geçerli: betik ile kart
çelişirse kart kazanır. SALT OKUR, hiçbir dosya yazmaz; canlı modüllere dokunmaz.

Olay kümesi: AKD30-B15-MALIYET-1612 'ana' kolu (olcu_b15.hisse_gun kol='ana', değiştirilmez). Her olayda baskın alıcının
(10 günün 1. net alıcısı) T günü kümülatif net lotu N(t) gün içi AKD serisinden okunur:
  TAKAS_KOK/data/raw/anlik/<T>/seri/<HHMM>.json {hisse: [[kurum, net_lot, net_TL], ...]} (tüm kurumlar, Σnet = 0).
  N(t): etiketi ≤ t olan ve [hisse] anahtarını taşıyan SON dosya; yoksa ya da t − etiket > 5 dk → bilinmiyor;
  hisse var, kurum satırı yok → 0; t < 09:55 → 0.
  u = m − 1, b = m − 31, Δ = N(u) − N(b) → S (Δ > 0) · Ç (Δ < 0) · P (Δ = 0) · B (bilinmiyor).
Birincil: S olaylarının 60 dk kayma-net XU030 fazlası (olcu_b15.puanla_olay 'r'), gün portföyü tG; kapı etkin_kapi(kart).
Hüküm kuralı B15 ile aynı biçimde (olcu_b15.hukum): S olaylı gün ≥ 20 ve S olay ≥ 30 asgari.
Yorum kuralı (hüküm değiştirmez): fark_Ç = S ort − Ç ort + Welch t (gün portföyü günleri); fark_ana = S ort − ana ort.
İkincil: Ç, P/B sayısı, 30 dk, brüt, DOZ (pay = Δ_TL / pencere işlem TL, medyan ayrımı), PLASEBO-S2 (2. net alıcı Δ),
  S ∩ N(u) > 0, MLB, kırılma oranı S/Ç, hacim kontrol.

BAKIŞ KURALI: S olaylı gün 20/40/60/80'e ulaşmadan getiri HESAPLANMAZ; yalnız sayım. Bakışta kesim = b. S olaylı gün;
Ç, P ve B15 ana da aynı kesime kadar. --gecmis yalnız dokunuşa kadar sayar (fiyat m'ye, AKD m−1'e kadar).
Komut: python araclar/olcu_b15s.py [--sayim] [--bakis B] [--json] [--gecmis BAS BIT]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import karne_olcu as KO  # noqa: E402
import olcu_b15 as B  # noqa: E402
import olcu_ortak as OO  # noqa: E402
import onkayit as OK  # noqa: E402

KART = "AKD30-B15S-SAVUNMA-1712"
BASLANGIC = "2026-12-17"
ACIK = 9 * 60 + 55          # 09:55: öncesinde gün içi işlem yok → N = 0
PAY_DK = 1                  # u = m − 1
PEN_DK = 30                 # b = u − 30 = m − 31
YAS_DK = 5                  # etiket yaşı en çok 5 dk
WELCH_ESIK = 1.96
SINIFLAR = ("S", "C", "P", "B")


class Veri(B.Veri):
    """Gerçek veri (testte alt sınıfla sentetik verilir)."""

    def __init__(self):
        super().__init__()
        self._et: dict[str, list[tuple[int, Path]]] = {}
        self._js: dict[str, dict] = {}

    def _etiketler(self, T: str, klasor: str) -> list[tuple[int, Path]]:
        key = f"{T}/{klasor}"
        if key not in self._et:
            d = B.ANLIK / T / klasor
            self._et[key] = sorted((KO._dk(f"{p.stem[:2]}:{p.stem[2:]}"), p) for p in d.glob("*.json")) if d.exists() else []
        return self._et[key]

    def _oku(self, p: Path) -> dict:
        k = str(p)
        if k not in self._js:
            try:
                self._js[k] = json.loads(p.read_text(encoding="utf-8")) or {}
            except (OSError, ValueError):
                self._js[k] = {}
        return self._js[k]

    def seri_son(self, T: str, t: int, klasor: str, hs: str) -> tuple[int | None, object]:
        """(etiket dk, d[hs]) etiketi ≤ t olan ve [hs] anahtarını taşıyan son dosya (çekim hatasında hisse dosyada
        yoktur); yoksa (None, None)."""
        for e, p in reversed(self._etiketler(T, klasor)):
            if e > t:
                continue
            d = self._oku(p)
            if hs in d:
                return e, d[hs]
        return None, None

    def ikinci_alici(self, T: str, hs: str) -> str | None:
        """PLASEBO-S2: maliyet_hesap 'alici' sira 2 kurumu (karisik / taban şartı yok)."""
        import akd30_pano as P
        pen = B.pencere(T, self.gunler)
        gunluk = {g: self.akd.get(hs, {}).get(g) for g in pen if (self.akd.get(hs) or {}).get(g)}
        if len(gunluk) < B.PENCERE:
            return None
        r = next((r for r in P.maliyet_hesap(gunluk, pen, self.fiyat_k(hs, pen))
                  if r["taraf"] == "alici" and r["sira"] == 2), None)
        return r["kurum"] if r else None


def N_at(V: Veri, T: str, hs: str, kurum: str, t: int) -> tuple[float | None, float | None]:
    """(net_lot, net_TL) kümülatif, kart 'seri' tanımı birebir; bilinmiyorsa (None, None)."""
    if t < ACIK:
        return 0.0, 0.0
    e, d = V.seri_son(T, t, "seri", hs)
    if e is None or t - e > YAS_DK:
        return None, None
    r = next((x for x in d or [] if x[0] == kurum), None)
    return (float(r[1]), float(r[2] or 0)) if r else (0.0, 0.0)


def hacim_at(V: Veri, T: str, hs: str, t: int) -> float | None:
    """Kümülatif işlem TL (anlik/<T>/seri_hacim), aynı etiket ve bayatlık kuralı; t < 09:55 → 0."""
    if t < ACIK:
        return 0.0
    e, v = V.seri_son(T, t, "seri_hacim", hs)
    if e is None or t - e > YAS_DK or v is None:
        return None
    return float(v)


def sinif(V: Veri, T: str, hs: str, kurum: str | None, m: int) -> dict:
    """{'sinif', 'D', 'D_tl', 'Nu'}: u = m − 1, b = m − 31."""
    u, b = m - PAY_DK, m - PAY_DK - PEN_DK
    if not kurum:
        return {"sinif": "B", "D": None, "D_tl": None, "Nu": None}
    Nu, Tu = N_at(V, T, hs, kurum, u)
    Nb, Tb = N_at(V, T, hs, kurum, b)
    if Nu is None or Nb is None:
        return {"sinif": "B", "D": None, "D_tl": None, "Nu": Nu}
    D = Nu - Nb
    return {"sinif": "S" if D > 0 else ("C" if D < 0 else "P"), "D": D, "D_tl": Tu - Tb, "Nu": Nu}


def doz_payi(V: Veri, o: dict) -> float | None:
    u, b = o["m"] - PAY_DK, o["m"] - PAY_DK - PEN_DK
    hu, hb = hacim_at(V, o["gun"], o["hs"], u), hacim_at(V, o["gun"], o["hs"], b)
    if hu is None or hb is None or o.get("D_tl") is None or hu - hb <= 0:
        return None
    return o["D_tl"] / (hu - hb)


# ---------------------------------------------------------------- sayım (getiri yok)
def sayim(V: Veri, sab: dict, bas: str, bit: str | None = None, dokunusa_kadar: bool = False) -> dict:
    """{'olay': [ana olaylar + sınıf], 'eleme': Counter (B15 elemeleri), 'hisse_gun': n}. 17.11 tamamen dışarıda."""
    out = {"olay": [], "eleme": Counter(), "hisse_gun": 0}
    for T in V.gunler:
        if T < bas or (bit and T > bit) or T in sab["HARIC_GUN"]:
            continue
        for hs in B.EVREN:
            out["hisse_gun"] += 1
            o, neden = B.hisse_gun(T, hs, "ana", V, sab, dokunusa_kadar)
            if not o:
                out["eleme"][neden] += 1
                continue
            o.update(sinif(V, T, hs, o.get("kurum"), o["m"]))
            k2 = V.ikinci_alici(T, hs)
            o["kurum2"] = k2
            o["sinif2"] = sinif(V, T, hs, k2, o["m"])["sinif"] if k2 else "B"
            out["olay"].append(o)
    return out


def kol(olay: list[dict], s: str) -> list[dict]:
    return [o for o in olay if o.get("sinif") == s]


# ---------------------------------------------------------------- bakış (getiri YALNIZ burada)
def welch(a: list[float], b: list[float]) -> float | None:
    if len(a) < 2 or len(b) < 2:
        return None
    va, vb = np.var(a, ddof=1) / len(a), np.var(b, ddof=1) / len(b)
    return float((np.mean(a) - np.mean(b)) / math.sqrt(va + vb)) if va + vb > 0 else None


def yorum(fark: float | None, wt: float | None) -> str:
    """Kart kapi.yorum_kurali birebir (hükmü değiştirmez): Welch t yoksa (Ç kolu yok, n < 2, payda 0) belirsiz."""
    if fark is None or wt is None:
        return "ayrım belirsiz (Welch t yok)"
    if fark <= 0:
        return "AKD şartı ayırmıyor: alarm B15 tanımıyla (savunma şartsız)"
    if wt is not None and wt >= WELCH_ESIK:
        return "AKD ayırıyor: alarm savunma şartıyla"
    return "ayrım belirsiz: savunma şartı bilgi satırı, filtre değil"


def _gp(olay: list[dict], alan: str = "r") -> list[float]:
    return list(KO.gun_portfoyu(olay, alan).values())


def bakis_raporu(puan: list[dict], kart: dict, b: int, eleme: dict) -> dict:
    kapi = OK.etkin_kapi(kart)
    N = int(kart.get("aile_deneme") or 1)
    S_, C_ = kol(puan, "S"), kol(puan, "C")
    z = OO.ozet(S_, "r", N)
    zc, za = OO.ozet(C_, "r"), OO.ozet(puan, "r")
    fark = (z["ort"] - zc["ort"]) if z["ort"] is not None and zc["ort"] is not None else None
    wt = welch(_gp(S_), _gp(C_))
    rap = {"bakis": b, "kapi_t": kapi, "birincil": z, "hukum": B.hukum(z, kapi), "eleme": eleme,
           "yorum": {"fark_C": fark, "welch_t": wt, "fark_ana": (z["ort"] - za["ort"]) if z["ort"] is not None
                     and za["ort"] is not None else None, "karar": yorum(fark, wt),
                     "ortak_gun": len(set(KO.gun_portfoyu(S_, "r")) & set(KO.gun_portfoyu(C_, "r")))}}
    pay = [o for o in S_ if o.get("pay") is not None]
    med = float(np.median([o["pay"] for o in pay])) if pay else None
    S2, C2 = [o for o in puan if o.get("sinif2") == "S"], [o for o in puan if o.get("sinif2") == "C"]
    z2s, z2c = OO.ozet(S2, "r"), OO.ozet(C2, "r")
    f2 = (z2s["ort"] - z2c["ort"]) if z2s["ort"] is not None and z2c["ort"] is not None else None
    ik = {"cikis": zc, "ana": za, "sayi": dict(Counter(o.get("sinif") for o in puan)),
          "r30": OO.ozet(S_, "r30"), "brut": OO.ozet(S_, "brut"),
          "doz": {"medyan_pay": med, "ust": OO.ozet([o for o in pay if o["pay"] > med], "r") if pay else None,
                  "alt": OO.ozet([o for o in pay if o["pay"] <= med], "r") if pay else None},
          "plasebo_s2": {"S2": z2s, "C2": z2c, "fark_C2": f2,
                         "not": ("etki maliyet sahibine özgü değil, genel büyük alıcı akışı"
                                 if f2 is not None and fark is not None and f2 >= fark else None)},
          "bugun_alici": OO.ozet([o for o in S_ if (o.get("Nu") or 0) > 0], "r"),
          "mlb": OO.ozet([o for o in S_ if o.get("kurum") == "MLB"], "r"),
          "kirilma": {"S": float(np.mean([o["kirilma"] for o in S_])) if S_ else None,
                      "C": float(np.mean([o["kirilma"] for o in C_])) if C_ else None}}
    rg = [o for o in S_ if o.get("ln_hacim") is not None and o.get("abs_ac_m") is not None]
    ik["hacim_kontrol"] = OO.ols_kume([[o["ln_hacim"], o["abs_ac_m"]] for o in rg], [o["r"] for o in rg],
                                      [o["gun"] for o in rg]) if rg else None
    rap["ikincil"] = ik
    ot = B.otopsi(S_)
    for ad, g in (("kazanan", [o for o in S_ if o["r"] > 0]), ("kaybeden", [o for o in S_ if o["r"] <= 0])):
        ot[ad].update(D=float(np.mean([o["D"] for o in g])) if g else None,
                      pay=float(np.mean([o["pay"] for o in g if o.get("pay") is not None]))
                      if any(o.get("pay") is not None for o in g) else None,
                      nu_poz=float(np.mean([(o.get("Nu") or 0) > 0 for o in g])) if g else None,
                      s2=dict(Counter(o.get("sinif2") for o in g)))
    rap["otopsi"] = ot
    return rap


def kos(V: Veri, sab: dict, S: dict, kart: dict, bas: str = BASLANGIC, bit: str | None = None, sayim_zorla: bool = False,
        bakis: int | None = None, dokunusa_kadar: bool = False) -> dict:
    sy = sayim(V, sab, bas, bit, dokunusa_kadar)
    olay = sy["olay"]
    gS = OO.olayli_gunler(kol(olay, "S"))
    out = {"kart": KART, "aralik": [bas, bit], "derinlik": "dokunuşa kadar" if dokunusa_kadar else "tam",
           "hisse_gun": sy["hisse_gun"], "ana_olay": len(olay), "ana_olayli_gun": len(OO.olayli_gunler(olay)),
           "sinif": {s: len(kol(olay, s)) for s in SINIFLAR},
           "sinif_gun": {s: len(OO.olayli_gunler(kol(olay, s))) for s in SINIFLAR},
           "eleme": {e: sy["eleme"][e] for e in B.ELEME_SIRA if sy["eleme"][e]},
           "gunluk": [(o["gun"], o["hs"], o.get("kurum"), OO.an(o["m"]), o["sinif"], o.get("D")) for o in olay],
           "bakislar": kart.get("bakislar")}
    n = len(gS)
    b = OO.bakis_sec(n, kart.get("bakislar"))
    if bakis is not None:
        if bakis not in (kart.get("bakislar") or []) or bakis > n:
            raise SystemExit(f"bakış {bakis} geçersiz ya da ulaşılmadı (S olaylı gün {n})")
        b = bakis
    if sayim_zorla or dokunusa_kadar or b is None:
        sonraki = min((x for x in kart.get("bakislar") or [] if x > n), default=None)
        out["bakis"] = None
        out["durum"] = f"SAYIM (getiri yok): S olaylı gün {n}" + (f", sıradaki bakış {sonraki}" if sonraki else "")
        return out
    kesim = gS[b - 1]
    puan = []
    for o in olay:
        if o["gun"] <= kesim:
            r = B.puanla_olay(o, V, S)
            r["pay"] = doz_payi(V, r)
            puan.append(r)
    out["bakis"] = b
    out["rapor"] = bakis_raporu(puan, kart, b, out["eleme"])
    out["durum"] = f"BAKIŞ {b} (≤ {kesim}): {out['rapor']['hukum']} · {out['rapor']['yorum']['karar']}"
    return out


def metin(o: dict) -> str:
    sat = [f"== {o['kart']} · {o['aralik'][0]}..{o['aralik'][1] or 'son'} · derinlik {o['derinlik']} · {o['durum']}",
           f"ana olay {o['ana_olay']} ({o['ana_olayli_gun']} gün) · sınıf {o['sinif']} · olaylı gün {o['sinif_gun']}",
           "eleme: " + (" · ".join(f"{e} {n}" for e, n in o["eleme"].items()) or "-")]
    sat += [f"  {g} {hs} {k} {t} {s} {d if d is None else round(d)}" for g, hs, k, t, s, d in o["gunluk"]]
    r = o.get("rapor")
    if r:
        y = r["yorum"]
        sat += [f"-- BAKIŞ {r['bakis']} · kapı t {r['kapi_t']:.3f} · HÜKÜM {r['hukum']}",
                OO.ozet_satir("birincil S r (60 dk kayma-net)", r["birincil"]) + f" · dsr {OO.f(r['birincil']['dsr'], 3, False)}",
                f"   yorum: fark_Ç {OO.f(y['fark_C'])} · Welch t {OO.f(y['welch_t'], 2)} · fark_ana {OO.f(y['fark_ana'])}"
                f" → {y['karar']}"]
        for k, z in r["ikincil"].items():
            sat.append("   " + (OO.ozet_satir(k, z) if isinstance(z, dict) and "tG" in z
                                else f"{k}: {json.dumps(z, ensure_ascii=False, default=str)}"))
        sat.append(f"   otopsi: {json.dumps(r['otopsi'], ensure_ascii=False, default=str)}")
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
