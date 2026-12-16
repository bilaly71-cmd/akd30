"""D18 testi (Oturum 13, 16.12.2026): mühürlü kart AKD30-D18-ACIGA-1612 (sha 21767949, 16.12 03:53) TEK KOŞU.

Hipotez (kart): açığa satış oranı (aciga_satis_hacmi_tl / toplam_islem_hacmi_tl) hissenin önceki 10 satırına (en az 5)
göre z > 1 olan günde, o günün AKD ilk 5 alıcı + ilk 5 satıcı net TL toplamı SATICI ise ertesi gün XU030'u geçer
(y = +1), ALICI ise geride kalır (y = −1). Metrik: y·[(K1/K0 − 1) − (X1/X0 − 1)] bp, birim gün portföyü tG.

Veri yolu (Claude bağlamına satır taşınmaz, elle aktarma yok):
  açığa + günlük kapanış + XU030: Fintables MCP veri_sorgula, PORTAL/bulten/v11/fintables_dogrudan.py (aynı uç);
  STRING_AGG izinsiz → olay başına satır; z SQL'de (ROW_NUMBER öz-birleşim, önceki 10 satır ≥5, STDDEV_SAMP);
  2025 ve 2026 ayrı sorgu, LIMIT 1000 (dolarsa yarıyıla bölünür).
  AKD ilk 5 yön: veri/akd_geri_2511.csv net_lot × maliyet = net TL (akd30_izleme.ilk5_yon_arsiv tanımı).

Kullanım:  python d18_test.py [--cek]   (--cek: dolum dosyaları yoksa çeker; varsa yeniden çekmez, tek koşu)
Çıktı: veri/d18_dolum_<yıl>.json (ham sunucu satırları) · veri/d18_hak.json · veri/d18_olay.csv · veri/d18_sonuc.json
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import math
import sys
import time
import urllib.error
from collections import defaultdict
from pathlib import Path

import numpy as np

ARAC = Path(__file__).resolve().parent
VERI = ARAC.parent / "veri"
sys.path.insert(0, str(ARAC))
sys.path.insert(0, "C:/dev/PORTAL/bulten/v11")

import karne_olcu as ko  # noqa: E402
import onkayit as ok  # noqa: E402
import akd30_izleme as iz  # noqa: E402

KART = ARAC.parent / "onkayit" / "AKD30-D18-ACIGA-1612.json"
AKD_GERI = VERI / "akd_geri_2511.csv"
SON = "2026-11-11"          # akd_geri_2511.csv sonu = pencere sonu (kart)
HAK_ESIK = 0.105            # |K1/K0 − 1| > %10,5 → şirket eylemi şüphesi (kart)
SUNUCU_TAVAN = 300          # veri_sorgula LIMIT'i ne olursa olsun en çok 300 satır döner (16.12 ölçüm)
LIMIT = SUNUCU_TAVAN
BP = 1e4


# ---------------------------------------------------------------- veri çekme
def _sorgu(sql: str, amac: str) -> dict:
    import fintables_dogrudan as fd
    for den in range(5):
        try:
            t = fd.sorgu(sql, amac)
            j = json.loads(t)
            return j
        except urllib.error.HTTPError as e:
            if e.code == 429 and den < 4:
                time.sleep(30 * (den + 1))
                continue
            raise
    raise RuntimeError("çekilemedi")


def _tablo(j: dict) -> list[dict]:
    sat = [s.strip().strip("|").split("|") for s in (j.get("table") or "").splitlines() if s.strip().startswith("|")]
    if len(sat) < 2:
        return []
    bas = [x.strip() for x in sat[0]]

    def d(x):
        x = x.strip()
        try:
            return float(x)
        except ValueError:
            return x
    return [dict(zip(bas, map(d, s))) for s in sat[2:]]


def evren() -> list[str]:
    with AKD_GERI.open(encoding="utf-8") as f:
        return sorted({r["hisse"] for r in csv.DictReader(f)})


def olay_sql(kodlar: list[str], bas: str, bit: str, isinma: str, mum_bit: str) -> str:
    """z>1 olayları, olay başına satır. bas..bit olay günü; isinma = z için geçmiş başı; mum_bit = T+1 için tavan."""
    k = ",".join(f"'{x}'" for x in kodlar)
    return f"""WITH a AS (
  SELECT hisse_senedi_kodu AS k, tarih_europe_istanbul AS d,
         aciga_satis_hacmi_tl / NULLIF(toplam_islem_hacmi_tl, 0) AS o, toplam_islem_hacmi_tl AS v,
         ROW_NUMBER() OVER (PARTITION BY hisse_senedi_kodu ORDER BY tarih_europe_istanbul) AS rn
  FROM gunluk_aciga_satis_istatistikleri
  WHERE hisse_senedi_kodu IN ({k}) AND tarih_europe_istanbul >= DATE '{isinma}'
    AND tarih_europe_istanbul <= DATE '{bit}' AND toplam_islem_hacmi_tl > 0),
z AS (
  SELECT a.k, a.d, a.o, a.v, (a.o - AVG(b.o)) / NULLIF(STDDEV_SAMP(b.o), 0) AS z, COUNT(*) AS nb
  FROM a JOIN a b ON b.k = a.k AND b.rn >= a.rn - 10 AND b.rn < a.rn
  WHERE a.d >= DATE '{bas}'
  GROUP BY a.k, a.d, a.o, a.v
  HAVING COUNT(*) >= 5),
m AS (
  SELECT kod, CAST(zaman_utc AT TIME ZONE 'Europe/Istanbul' AS date) AS d, kapanis, yuksek, dusuk,
         ROW_NUMBER() OVER (PARTITION BY kod ORDER BY zaman_utc) AS rn
  FROM mumlar_gunluk_gh
  WHERE kod IN ({k}) AND zaman_utc >= TIMESTAMP '{isinma} 00:00:00' AND zaman_utc < TIMESTAMP '{mum_bit} 00:00:00'),
x AS (
  SELECT CAST(zaman_utc AT TIME ZONE 'Europe/Istanbul' AS date) AS d, kapanis
  FROM endeks_mumlar_gunluk_gh
  WHERE kod = 'XU030' AND zaman_utc >= TIMESTAMP '{isinma} 00:00:00' AND zaman_utc < TIMESTAMP '{mum_bit} 00:00:00')
SELECT z.d, z.k, ROUND(z.z::numeric, 4) AS z, ROUND(z.o::numeric, 6) AS o, z.nb, ROUND((z.v / 1e6)::numeric, 2) AS hacim_mn,
       mp.kapanis AS fm1, m0.kapanis AS f0, m1.d AS d1, m1.kapanis AS f1, m1.yuksek AS h1, m1.dusuk AS l1,
       x0.kapanis AS x0, x1.kapanis AS x1
FROM z
JOIN m m0 ON m0.kod = z.k AND m0.d = z.d
JOIN m m1 ON m1.kod = z.k AND m1.rn = m0.rn + 1
LEFT JOIN m mp ON mp.kod = z.k AND mp.rn = m0.rn - 1
JOIN x x0 ON x0.d = m0.d
JOIN x x1 ON x1.d = m1.d
WHERE z.z > 1
ORDER BY z.d, z.k
LIMIT {LIMIT}"""


def hak_sql(kodlar: list[str]) -> str:
    k = ",".join(f"'{x}'" for x in kodlar)
    return f"""SELECT hisse_senedi_kodu AS k, CAST(tarih_europe_istanbul AS text) AS t, 'temettu' AS tur
FROM hisse_senedi_temettuler WHERE hisse_senedi_kodu IN ({k})
  AND tarih_europe_istanbul >= DATE '2025-01-01' AND tarih_europe_istanbul <= DATE '2026-11-30'
UNION ALL
SELECT hisse_senedi_kodu AS k, CAST(tarih_europe_istanbul AS text) AS t, 'sermaye' AS tur
FROM hisse_senedi_sermaye_artirimlari WHERE hisse_senedi_kodu IN ({k})
  AND tarih_europe_istanbul >= DATE '2025-01-01' AND tarih_europe_istanbul <= DATE '2026-11-30'
ORDER BY 1, 2 LIMIT {LIMIT}"""


def _kirpik(j: dict, r: list) -> bool:
    """Sunucu LIMIT'i sessizce 300'e kırpar (16.12 ölçüm: LIMIT 1000 → 300 satır + not 'LIMIT 300 ile kısıtlandı')."""
    # Not "LIMIT 300 ile kısıtlandı" LIMIT > 300 yazıldığında satır sayısından bağımsız düşer (0 satırda da) → yalnız sayı.
    return len(r) >= SUNUCU_TAVAN


def _ay_dilimleri(bas: str, bit: str) -> list[tuple[str, str]]:
    a, b = dt.date.fromisoformat(bas), dt.date.fromisoformat(bit)
    out = []
    while a <= b:
        son = (a.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        out.append((a.isoformat(), min(son, b).isoformat()))
        a = son + dt.timedelta(days=1)
    return out


def _parca_cek(kodlar: list[str], bas: str, bit: str, yil: str) -> list[dict]:
    """Bir tarih aralığı: z ısınması için 75 gün geriden, T+1 için 25 gün ileriden mum. Kırpılırsa ikiye böl."""
    isinma = "2025-01-01"  # tam geçmiş: z'nin 'önceki 10 satır'ı izleme tanımıyla birebir (boşluklu hissede de)
    mum_bit = (dt.date.fromisoformat(bit) + dt.timedelta(days=25)).isoformat()
    j = _sorgu(olay_sql(kodlar, bas, bit, isinma, mum_bit), f"AKD30 D18 ön kayıtlı test, {yil} {bas[:7]} açığa z>1 olayları")
    r = _tablo(j)
    if _kirpik(j, r):
        a, b = dt.date.fromisoformat(bas), dt.date.fromisoformat(bit)
        if a >= b:
            raise RuntimeError(f"{bas} tek gün kırpıldı")
        orta = a + (b - a) // 2
        return _parca_cek(kodlar, bas, orta.isoformat(), yil) + _parca_cek(kodlar, (orta + dt.timedelta(days=1)).isoformat(), bit, yil)
    time.sleep(1.5)
    return r


def cek(kodlar: list[str]) -> None:
    for yil, (bas, bit) in (("2025", ("2025-01-01", "2025-12-31")), ("2026", ("2026-01-01", SON))):
        hedef = VERI / f"d18_dolum_{yil}.json"
        if hedef.exists():
            print(f"dolum {yil}: diskte, yeniden çekilmez ({hedef.name})")
            continue
        satir, parca = [], []
        for a, b in _ay_dilimleri(bas, bit):
            r = _parca_cek(kodlar, a, b, yil)
            parca.append([a, b, len(r)])
            satir += r
        anah = [(str(r["d"])[:10], r["k"]) for r in satir]
        if len(anah) != len(set(anah)):
            raise RuntimeError(f"{yil}: yinelenen olay satırı")
        hedef.write_text(json.dumps({"cekildi": dt.datetime.now().isoformat(timespec="seconds"), "yil": yil,
                                     "parca": parca, "satir": satir}, ensure_ascii=False), encoding="utf-8")
        print(f"dolum {yil}: {len(satir)} satır, {len(parca)} parça (en büyük {max(p[2] for p in parca)}) → {hedef.name}")
    hedef = VERI / "d18_hak.json"
    if not hedef.exists():
        j = _sorgu(hak_sql(kodlar), "AKD30 D18: evren temettü + sermaye artırımı tarihleri (hariç tutma)")
        r = _tablo(j)
        if _kirpik(j, r):
            raise RuntimeError("hak sorgusu kırpıldı")
        hedef.write_text(json.dumps({"cekildi": dt.datetime.now().isoformat(timespec="seconds"), "satir": r},
                                    ensure_ascii=False), encoding="utf-8")
        print(f"hak: {len(r)} satır → {hedef.name}")


# ---------------------------------------------------------------- AKD ilk 5 yön
def ilk5_akd_geri() -> tuple[dict, dict]:
    """{(gün, hisse): 'satici'|'alici'} ve {(gün, hisse): toplam} — akd30_izleme.ilk5_yon_arsiv ile aynı tanım
    (ilk 5 alıcı + ilk 5 satıcı net TL toplamı; net TL = net_lot × maliyet)."""
    by: dict = defaultdict(list)
    with AKD_GERI.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            try:
                v = float(r["net_lot"]) * float(r["maliyet"])
            except (TypeError, ValueError):
                continue
            by[(r["tarih"], r["hisse"])].append(v)
    yon, top = {}, {}
    for key, s in by.items():
        al = sorted((x for x in s if x > 0), reverse=True)[:5]
        sa = sorted(x for x in s if x < 0)[:5]
        v = sum(al) + sum(sa)
        top[key] = v
        if v:
            yon[key] = "satici" if v < 0 else "alici"
    return yon, top


def ortusme(yon: dict) -> dict:
    """Arşiv (takas-analiz/data/raw/anlik/<gün>/hisse_*.json) ile akd_geri yön uyumu, ortak günlerde."""
    ayni = fark = 0
    gunler = []
    for g in sorted(p.name for p in iz.ANLIK.iterdir() if p.is_dir() and p.name <= SON):
        a = iz.ilk5_yon_arsiv(iz.ANLIK / g)
        n0 = ayni + fark
        for h, y in a.items():
            if (g, h) in yon:
                ayni += yon[(g, h)] == y
                fark += yon[(g, h)] != y
        if ayni + fark > n0:
            gunler.append(g)
    return {"gun": len(gunler), "ilk": gunler[0] if gunler else None, "son": gunler[-1] if gunler else None,
            "ayni": ayni, "fark": fark, "uyum": round(ayni / (ayni + fark), 4) if ayni + fark else None}


# ---------------------------------------------------------------- istatistik
def gun_seri(olay: list[dict], alan: str) -> dict[str, float]:
    return ko.gun_portfoyu(olay, alan)


def ozet(olay: list[dict], alan: str) -> dict:
    g = gun_seri(olay, alan)
    x = np.array(list(g.values()), dtype=float)
    if len(x) < 2:
        return {"gun": len(x), "olay": sum(1 for o in olay if o.get(alan) is not None), "ort": None, "tG": None}
    sd = float(x.std(ddof=1))
    return {"gun": int(len(x)), "olay": sum(1 for o in olay if o.get(alan) is not None), "ort": round(float(x.mean()), 2),
            "sdG": round(sd, 1), "tG": round(ko.t_ort(x), 3) if ko.t_ort(x) is not None else None,
            "nw5": round(ko.nw_t(x, 5), 3) if ko.nw_t(x, 5) is not None else None,
            "pozitif_gun": f"{int((x > 0).sum())}/{len(x)}",
            "medyan": round(float(np.median(x)), 2)}


def kume_ols(y: np.ndarray, X: np.ndarray, grup: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """OLS katsayıları + gün kümeli (CR1) sd."""
    XtX_i = np.linalg.inv(X.T @ X)
    b = XtX_i @ X.T @ y
    e = y - X @ b
    G = sorted(set(grup))
    idx = {g: i for i, g in enumerate(G)}
    S = np.zeros((X.shape[1], X.shape[1]))
    toplam = defaultdict(lambda: np.zeros(X.shape[1]))
    for i, g in enumerate(grup):
        toplam[g] += X[i] * e[i]
    for v in toplam.values():
        S += np.outer(v, v)
    n, k, c = len(y), X.shape[1], len(G)
    duz = (c / (c - 1)) * ((n - 1) / (n - k)) if c > 1 else 1.0
    V = duz * XtX_i @ S @ XtX_i
    return b, np.sqrt(np.diag(V))


def dsr_hesap(olay: list[dict], alan: str, n_deneme: int) -> dict:
    x = np.array(list(gun_seri(olay, alan).values()), dtype=float)
    if len(x) < 3 or x.std(ddof=1) == 0:
        return {"dsr": None}
    sr = float(x.mean() / x.std(ddof=1))
    d = x - x.mean()
    m2 = float((d ** 2).mean())
    carp = float((d ** 3).mean() / m2 ** 1.5)
    bas = float((d ** 4).mean() / m2 ** 2)
    r = ok.dsr(sr, len(x), n_deneme, carp, bas)
    return {"N": n_deneme, "T": len(x), "sr_gozlenen": round(sr, 4), "beklenen_max_t": round(ok.beklenen_max_z(n_deneme), 3),
            "sr0": round(r["sr0"], 4) if r.get("sr0") is not None else None,
            "carpiklik": round(carp, 2), "basiklik": round(bas, 2),
            "dsr": round(r["dsr"], 4) if r.get("dsr") is not None else None}


def hukum(o: dict, d25: dict, d26: dict, kapi: float) -> str:
    ort, t, gun, n = o["ort"], o["tG"], o["gun"], o["olay"]
    if ort is None:
        return "BELIRSIZ"
    if ort <= 0 or (t is not None and t < 1 and gun >= 100):
        return "RED"
    if (t is not None and t >= kapi and gun >= 15 and n >= 30 and (d25.get("ort") or 0) > 0 and (d26.get("ort") or 0) > 0):
        return "KABUL"
    return "BELIRSIZ"


def otopsi(olay: list[dict]) -> dict:
    """Kazanan (işaretli fazla > 0) vs kaybeden: ortak özellik medyanları + MFE/MAE (T+1 yüksek/düşük, y yönünde)."""
    out = {}
    for ad, s in (("kazanan", [o for o in olay if o["fz_bp"] > 0]), ("kaybeden", [o for o in olay if o["fz_bp"] <= 0])):
        if not s:
            continue

        def med(a):
            v = [o[a] for o in s if o.get(a) is not None]
            return round(float(np.median(v)), 2) if v else None
        out[ad] = {"n": len(s), "z": med("z"), "hacim_mn": med("hacim_mn"), "abs_r0_bp": med("abs_r0_bp"),
                   "satici_pay": round(sum(o["y"] > 0 for o in s) / len(s), 3),
                   "r0_y_ters_pay": round(sum(1 for o in s if o.get("r0_bp") is not None and o["r0_bp"] * o["y"] < 0) / len(s), 3),
                   "xr_pozitif_pay": round(sum(o["xr_bp"] > 0 for o in s) / len(s), 3),
                   "mfe_bp": med("mfe_bp"), "mae_bp": med("mae_bp"), "fz_bp": med("fz_bp"),
                   "y2025_pay": round(sum(o["d"] < "2026" for o in s) / len(s), 3)}
    return out


def kova(olay: list[dict], anahtar, adlar) -> list[dict]:
    out = []
    for ad, f in adlar:
        s = [o for o in olay if f(anahtar(o))]
        oz = ozet(s, "fz_bp") if s else {"gun": 0, "olay": 0}
        out.append({"kova": ad, **{k: oz.get(k) for k in ("olay", "gun", "ort", "tG")}})
    return out


# ---------------------------------------------------------------- ana
def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    kart = json.loads(KART.read_text(encoding="utf-8"))
    kodlar = evren()
    if "--cek" in argv:
        cek(kodlar)
    dolum = {y: json.loads((VERI / f"d18_dolum_{y}.json").read_text(encoding="utf-8")) for y in ("2025", "2026")}
    hak_r = json.loads((VERI / "d18_hak.json").read_text(encoding="utf-8"))["satir"]
    hak: dict[str, set] = defaultdict(set)
    for r in hak_r:
        hak[r["k"]].add(str(r["t"])[:10])
    yon, top = ilk5_akd_geri()
    S = ko.sozlesme()

    ham, sayac = [], defaultdict(int)
    for y in ("2025", "2026"):
        for r in dolum[y]["satir"]:
            sayac[f"sql_{y}"] += 1
            d, k = str(r["d"])[:10], r["k"]
            if (d, k) not in top:
                sayac["akd_yok"] += 1
                continue
            if (d, k) not in yon:
                sayac["ilk5_sifir"] += 1
                continue
            f0, f1, x0, x1 = r["f0"], r["f1"], r["x0"], r["x1"]
            d1 = str(r["d1"])[:10]
            r1, xr = f1 / f0 - 1, x1 / x0 - 1
            fm1 = r.get("fm1")
            r0 = (f0 / fm1 - 1) if isinstance(fm1, float) and fm1 > 0 else None
            yy = 1 if yon[(d, k)] == "satici" else -1
            ts = any(d < t <= d1 for t in hak.get(k, ()))
            haric = "hak" if abs(r1) > HAK_ESIK else ("ts" if ts else ("gun" if d in ("2026-11-17",) else ""))
            h1, l1 = r.get("h1"), r.get("l1")
            mfe = mae = None
            if isinstance(h1, float) and isinstance(l1, float):
                mfe = (h1 / f0 - 1) * BP if yy > 0 else -(l1 / f0 - 1) * BP
                mae = (l1 / f0 - 1) * BP if yy > 0 else -(h1 / f0 - 1) * BP
            kb = ko.kayma_bp(f0, S)
            ham.append({"d": d, "k": k, "z": r["z"], "oran": r["o"], "nb": int(r["nb"]), "hacim_mn": r["hacim_mn"],
                        "f0": f0, "d1": d1, "r1_bp": round(r1 * BP, 2), "xr_bp": round(xr * BP, 2),
                        "r0_bp": round(r0 * BP, 2) if r0 is not None else None,
                        "abs_r0_bp": round(abs(r0) * BP, 2) if r0 is not None else None,
                        "ilk5": yon[(d, k)], "ilk5_tl_mn": round(top[(d, k)] / 1e6, 2), "y": yy,
                        "fz_bp": round(yy * (r1 - xr) * BP, 2), "e_bp": round((r1 - xr) * BP, 2),
                        "kayma_bp": round(kb, 2) if kb is not None else None,
                        "mfe_bp": round(mfe, 1) if mfe is not None else None, "mae_bp": round(mae, 1) if mae is not None else None,
                        "ts": int(ts), "haric": haric, "gun": d})
    olay = [o for o in ham if not o["haric"]]
    sayac["haric_hak"] = sum(o["haric"] == "hak" for o in ham)
    sayac["haric_ts"] = sum(o["haric"] == "ts" for o in ham)

    alan = ["d", "k", "z", "oran", "nb", "hacim_mn", "f0", "d1", "r1_bp", "xr_bp", "r0_bp", "ilk5", "ilk5_tl_mn", "y",
            "fz_bp", "kayma_bp", "mfe_bp", "mae_bp", "ts", "haric"]
    with (VERI / "d18_olay.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=alan, extrasaction="ignore")
        w.writeheader()
        w.writerows(ham)

    kapi = float(kart["kapi"]["t_min"])
    ana = ozet(olay, "fz_bp")
    d25 = ozet([o for o in olay if o["d"] < "2026"], "fz_bp")
    d26 = ozet([o for o in olay if o["d"] >= "2026"], "fz_bp")
    h = hukum(ana, d25, d26, kapi)

    # ikincil: satıcı bacağı long kayma-net, alıcı bacağı fren (brüt)
    sat = [dict(o, net_bp=o["e_bp"] - (o["kayma_bp"] or 0)) for o in olay if o["y"] > 0]
    ali = [o for o in olay if o["y"] < 0]
    sat_brut, sat_net, ali_brut = ozet(sat, "fz_bp"), ozet(sat, "net_bp"), ozet(ali, "fz_bp")

    # hacim / |r0| kontrollü regresyon: e (işaretsiz XU030 fazlası, bp) ~ 1 + y + ln(hacim) + |r0|
    rg = [o for o in olay if o["abs_r0_bp"] is not None and o["hacim_mn"] and o["hacim_mn"] > 0]
    Y = np.array([o["e_bp"] for o in rg])
    X = np.column_stack([np.ones(len(rg)), [o["y"] for o in rg], [math.log(o["hacim_mn"]) for o in rg],
                         [o["abs_r0_bp"] for o in rg]])
    b, se = kume_ols(Y, X, [o["d"] for o in rg])
    reg = {"n": len(rg), "gun": len({o["d"] for o in rg}),
           "katsayi": {ad: {"b": round(float(b[i]), 3), "se": round(float(se[i]), 3), "t": round(float(b[i] / se[i]), 2)}
                       for i, ad in enumerate(["sabit", "y", "ln_hacim", "abs_r0"])}}

    sonuc = {
        "kart": kart["kart"], "muhur": kart["muhur_tarihi"], "kosu": dt.datetime.now().isoformat(timespec="seconds"),
        "evren": len(kodlar), "sayac": dict(sayac), "olay_ham": len(ham), "olay": len(olay),
        "hukum": h, "kapi_t": kapi,
        "ana": ana, "dilim_2025": d25, "dilim_2026": d26,
        "guc": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in ko.guc(ana.get("sdG"), ana.get("gun")).items()},
        "dsr": dsr_hesap(olay, "fz_bp", int(kart["aile_deneme"])),
        "ikincil": {"satici_brut": sat_brut, "satici_kayma_net": sat_net, "alici_brut_fren": ali_brut,
                    "kayma_ort_bp": round(float(np.mean([o["kayma_bp"] for o in sat if o["kayma_bp"] is not None])), 2) if sat else None},
        "regresyon": reg,
        "ortusme": ortusme(yon),
        "otopsi": otopsi(olay),
        "kova_z": kova(olay, lambda o: o["z"], [("1-1,5", lambda v: v < 1.5), ("1,5-2", lambda v: 1.5 <= v < 2),
                                               ("2-3", lambda v: 2 <= v < 3), ("≥3", lambda v: v >= 3)]),
        "kova_r0": kova(olay, lambda o: (o["r0_bp"] or 0) * o["y"], [("r0 y'ye ters (y·r0<0)", lambda v: v < 0),
                                                                      ("r0 y yönünde (≥0)", lambda v: v >= 0)]),
        "kova_ay": kova(olay, lambda o: o["d"][:7], [(m, (lambda mm: (lambda v: v == mm))(m))
                                                    for m in sorted({o["d"][:7] for o in olay})]),
    }
    (VERI / "d18_sonuc.json").write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: sonuc[k] for k in ("hukum", "evren", "sayac", "olay_ham", "olay", "ana", "dilim_2025", "dilim_2026",
                                            "guc", "dsr", "ikincil", "regresyon", "ortusme")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
