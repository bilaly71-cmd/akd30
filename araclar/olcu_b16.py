"""B16 puanlayıcı: takas teyidi (kart onkayit/AKD30-B16-TAKAS-1712.json, mühür 17.12.2026 01:33). Kart BİREBİR.

Olay: AKD30 hissesinde T günü en büyük net alıcı (net lot, tüm AKD kodları) YB'den biriyse; Δ(T+2) = takas bakiyesi
(T+2) − (T+1), aynı kod. TEYİTLİ: Δ ≥ 0,5·x. r = [(K_h(T+10)/A_h(T+3) − 1) − (K_X(T+10)/A_X(T+3) − 1)]·1e4 (bp, brüt).
Birincil: iki kollu günlerde D_T = ort(TEYİTLİ r) − ort(TEYİTSİZ r); NW (Bartlett 7) t; kapı 2,879; iki yarı ayrı > 0.

Komutlar (Python C:/dev/takas-analiz/.venv/Scripts/python.exe):
  olcu_b16.py cek          G fiyatları (Fintables doğrudan uç, mumlar_gunluk_gh + endeks_mumlar_gunluk_gh) → veri/b16_mum.json
  olcu_b16.py muhur        veri_muhru (CSV + gecmis + AKD JSON manifestleri) yeniden hesaplanır, kartla kıyas (salt okur)
  olcu_b16.py sayim        G olay listesi + eleme sayıları + olay_referansi fark raporu (GETİRİSİZ)
  olcu_b16.py G            TEK KOŞU: mühür doğrula → hüküm + ikinciller (1-12) + otopsi → veri/b16_G.json (varsa reddeder)
  olcu_b16.py G --duzeltme "<kod hatası>"   yalnız kod hatası düzeltmesi: eski sonuç arşivlenir, fark yazılır (kart bakis_G)
  olcu_b16.py ileri [--bugun YYYY-MM-DD]   İ sayımı (T ≥ 2026-12-17, GETİRİSİZ): olay/eleme/bekliyor, takas kaynağı (a)/(b)/(c),
                           teyit oranı (G'ye karşı), iki kollu gün → bakış n/20 · n/60 → veri/b16_ileri.json (atomik)
İ-20 getirisiz sayım bu sürümde VAR (ileri); İ-60 hüküm koşusu (getiri + fiyat elemeleri) henüz yok: İ-60 kesiminden önce eklenecek.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import hashlib
import json
import math
import os
import re
import statistics
import sys
import time
import urllib.error
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ARAC = Path(__file__).resolve().parent
AKD = ARAC.parent
VERI = AKD / "veri"
sys.path.insert(0, str(ARAC))

import karne_olcu as ko  # noqa: E402
import olcu_ortak as oo  # noqa: E402
import onkayit as ok  # noqa: E402

KART = AKD / "onkayit" / "AKD30-B16-TAKAS-1712.json"
RAW = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw"
AKD_CSV = VERI / "akd_geri_2511.csv"
MUM = VERI / "b16_mum.json"
SONUC = VERI / "b16_G.json"
REF = Path("C:/dev/_notlar/akd30/uygulama_O21/b16/b16_olaylar.csv")
HAK = VERI / "d18_hak.json"

EVREN = ("AEFES", "AKBNK", "ASELS", "ASTOR", "BIMAS", "EKGYO", "ENKAI", "EREGL", "FROTO", "GARAN", "GUBRF", "ISCTR",
         "KCHOL", "KRDMD", "MGROS", "PETKM", "PGSUS", "SAHOL", "SASA", "SISE", "TAVHL", "TCELL", "THYAO", "TOASO",
         "TRALT", "TRMET", "TTKOM", "TUPRS", "VAKBN", "YKBNK")            # = olcu_b15.EVREN (kart olay_tanimi.evren)
YB = frozenset({"MLB", "GRM", "VKY", "MDS", "KVY", "OMD", "ICT", "EFG", "SKY"})
G_BAS, G_BIT = "2025-12-15", "2026-12-02"
DONDUR = "20261216"                       # G: dosya tarihi ≤ bu olan son gecmis / AKD JSON dosyaları
HARIC_T = frozenset({"2026-11-17"})
ARIFE_H_G = ("2026-03-19", "2026-05-26", "2026-10-28")
ARIFE_T_KART = ("2026-03-17", "2026-03-18", "2026-03-19", "2026-03-23", "2026-05-22", "2026-05-25", "2026-05-26",
                "2026-06-01", "2026-10-26", "2026-10-27", "2026-10-28", "2026-10-30")
TEYIT_ORAN = 0.5
HAK_ESIK = 0.105
NW_GECIKME = 7
KAPI = 2.879
AILE_N = 63
ASGARI_GUN, ASGARI_OLAY = 20, 30
CAKISMA_ARALIK = 8
PERM_N, PERM_TOHUM = 10_000, 1712
GORELI_MIN = 20
ELEME_SIRA = ("esitlik", "arife", "takas_yok", "takvim_bosluk", "bedelsiz", "hak", "fiyat_yok", "hak_suphe")
SUNUCU_TAVAN = 300


# ---------------------------------------------------------------- veri mührü
def sha(p) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _tarih(ad: str) -> str:
    return os.path.basename(ad)[-13:-5]


def gecmis_dosyalari(dondur: str = DONDUR, raw: Path = RAW) -> dict[str, str]:
    out = {}
    for h in sorted(EVREN):
        f = [x for x in sorted(glob.glob(f"{raw}/gecmis/{h}_gecmis_*.json")) if _tarih(x) <= dondur]
        if f:
            out[h] = f[-1]
    return out


def akd_json_dosyalari(dondur: str = DONDUR, raw: Path = RAW) -> list[str]:
    am = []
    for h in sorted(EVREN):
        am += [f for f in sorted(glob.glob(f"{raw}/akd/{h}_akd_*.json")) if _tarih(f) <= dondur]
    return sorted(am, key=os.path.basename)


def veri_muhru(dondur: str = DONDUR, raw: Path = RAW, csv_yol: Path = AKD_CSV) -> dict:
    """Kart veri_muhru tanımı birebir (b16_revize.py ile aynı yol)."""
    gd = gecmis_dosyalari(dondur, raw)
    gm = "".join(f"{h}:{sha(f)}\n" for h, f in gd.items())
    am = "".join(f"{os.path.basename(f)}:{sha(f)}\n" for f in akd_json_dosyalari(dondur, raw))
    return {"akd_geri_2511.csv": sha(csv_yol), "gecmis_manifest": hashlib.sha256(gm.encode()).hexdigest(),
            "akd_json_manifest": hashlib.sha256(am.encode()).hexdigest(), "gecmis_hisse": len(gd),
            "akd_json_dosya": am.count("\n")}


def muhur_dogrula(kart: dict, simdi: dict) -> list[str]:
    km = kart["veri_muhru"]
    return [f"{a}: kart {km[a][:12]}… ≠ şimdi {simdi[a][:12]}…" for a in ("akd_geri_2511.csv", "gecmis_manifest", "akd_json_manifest")
            if km[a] != simdi[a]]


# ---------------------------------------------------------------- yükleyiciler
def b36(s: str) -> int:
    s = s.strip()
    if s in ("", "-"):
        return 0
    neg = s.startswith("-")
    v = int(s.lstrip("-"), 36)
    return -v if neg else v


def gecmis_coz(g: dict) -> tuple[list[str], dict[str, dict[str, int]]]:
    """gecmis JSON → (tarihler yeniden eskiye 'YYYY-MM-DD', {kurum: {gün: bakiye}}). İlk değer en yeni etiket bakiyesi,
    sonrakiler geriye doğru fark: bakiye = kümülatif toplam (fizibilite b16.py ile aynı)."""
    tar = [f"{x[:4]}-{x[4:6]}-{x[6:8]}" for x in g["tarihler"].split(",")]
    bal = {}
    for k, s in g["kurumlar"].items():
        v = [b36(x) for x in s.split(",")]
        if len(v) != len(tar):
            continue
        c, acc = {}, 0
        for d, x in zip(tar, v):
            acc += x
            c[d] = acc
        bal[k] = c
    return tar, bal


def takas_yukle(dosyalar: dict[str, str]) -> dict[str, dict]:
    out = {}
    for h, f in dosyalar.items():
        tar, bal = gecmis_coz(json.load(open(f, encoding="utf-8")))
        out[h] = {"tar": set(tar), "bal": bal, "dosya": os.path.basename(f)}
    return out


def akd_yukle(json_dosyalar: list[str], csv_yol: Path = AKD_CSV) -> tuple[dict, dict]:
    """{(gün, hisse): [(kod, net_lot, islem_lot|None)]}. JSON (gün, hisse) düzeyinde: aynı (gün, hisse) birden çok
    dosyada ise TÜM satırlar dosya adı sırasında SON dosyadan; JSON'da olmayan (gün, hisse) CSV'den."""
    js: dict = {}
    for f in sorted(json_dosyalar, key=os.path.basename):
        d = json.load(open(f, encoding="utf-8"))
        h = os.path.basename(f).split("_akd_")[0]
        if d.get("kod") not in (None, h):
            raise RuntimeError(f"{f}: kod {d.get('kod')} ≠ dosya adı {h}")
        for gun, lst in d["gunler"].items():
            js[(gun, h)] = [(r[0], float(r[1]), (float(r[3]) if len(r) > 3 and r[3] not in (None, "") else None)) for r in lst]
    cs: dict = defaultdict(list)
    ev = set(EVREN)
    with open(csv_yol, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["hisse"] in ev:
                cs[(r["tarih"], r["hisse"])].append((r["kurum"], float(r["net_lot"]), float(r["islem_lot"]) if r.get("islem_lot") else None))
    ortak = len(set(js) & set(cs))
    akd = dict(cs)
    akd.update(js)                       # (gün, hisse) iki kaynakta da varsa JSON geçerli
    return akd, {"json_gun_hisse": len(js), "csv_gun_hisse": len(cs), "ortak_gun_hisse": ortak}


def mum_yukle(yol: Path = MUM) -> tuple[dict, dict, list[str]]:
    m = json.load(open(yol, encoding="utf-8"))
    hs = {h: {r[0]: tuple(r[1:]) for r in rows} for h, rows in m["hisse"].items()}
    xu = {r[0]: tuple(r[1:]) for r in m["xu030"]}
    return hs, xu, sorted(xu)


def hak_yukle(yol: Path = HAK) -> dict[str, list[tuple[str, str]]]:
    out = defaultdict(list)
    for r in json.load(open(yol, encoding="utf-8"))["satir"]:
        out[r["k"]].append((r["t"], r["tur"]))
    return out


# ---------------------------------------------------------------- fiyat çekimi (Fintables doğrudan uç)
def _sorgu(sql: str, amac: str) -> list[dict]:
    sys.path.insert(0, "C:/dev/PORTAL/bulten/v11")
    import fintables_dogrudan as fd
    for den in range(5):
        try:
            j = json.loads(fd.sorgu(sql, amac))
            sat = [s.strip().strip("|").split("|") for s in (j.get("table") or "").splitlines() if s.strip().startswith("|")]
            if len(sat) < 2:
                return []
            bas = [x.strip() for x in sat[0]]
            return [dict(zip(bas, (x.strip() for x in s))) for s in sat[2:]]
        except urllib.error.HTTPError as e:
            if e.code == 429 and den < 4:
                time.sleep(30 * (den + 1))
                continue
            raise
    raise RuntimeError("çekilemedi")


def _mum_sql(tablo: str, kod: str, a: str, b: str) -> str:
    return (f"SELECT CAST(zaman_utc AT TIME ZONE 'Europe/Istanbul' AS date) AS d, acilis AS a, yuksek AS y, dusuk AS l, "
            f"kapanis AS k, hacim_15_dk_gecikmeli AS v FROM {tablo} WHERE kod = '{kod}' "
            f"AND zaman_utc >= TIMESTAMP '{a} 00:00:00' AND zaman_utc < TIMESTAMP '{b} 00:00:00' ORDER BY zaman_utc LIMIT {SUNUCU_TAVAN}")


def _mum_parca(tablo: str, kod: str, a: str, b: str) -> list[dict]:
    r = _sorgu(_mum_sql(tablo, kod, a, b), f"AKD30 B16 ön kayıtlı test, {kod} günlük mum")
    if len(r) >= SUNUCU_TAVAN:
        da, db = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
        orta = (da + (db - da) // 2).isoformat()
        return _mum_parca(tablo, kod, a, orta) + _mum_parca(tablo, kod, orta, b)
    time.sleep(1.0)
    return r


def cek(yol: Path = MUM, a: str = "2025-11-20", b: str = "2026-12-17", son: str = "2026-12-16") -> None:
    if yol.exists():
        print(f"mum: diskte, yeniden çekilmez ({yol.name})")
        return

    def satir(rows):
        out = {}
        for r in rows:
            d = str(r["d"])[:10]
            if d <= son:
                out[d] = [d] + [float(r[c]) if r[c] not in ("", "None", "null") else None for c in ("a", "y", "l", "k", "v")]
        return [out[d] for d in sorted(out)]
    m = {"cekildi": dt.datetime.now().isoformat(timespec="seconds"), "kaynak": "Fintables doğrudan uç (fintables_dogrudan.sorgu)",
         "sutun": ["d", "acilis", "yuksek", "dusuk", "kapanis", "hacim_tl"], "aralik": [a, son], "hisse": {}, "xu030": None}
    m["xu030"] = satir(_mum_parca("endeks_mumlar_gunluk_gh", "XU030", a, b))
    for h in EVREN:
        m["hisse"][h] = satir(_mum_parca("mumlar_gunluk_gh", h, a, b))
        print(f"  {h}: {len(m['hisse'][h])} gün", flush=True)
    tmp = yol.with_suffix(".tmp")
    tmp.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, yol)
    print(f"mum yazıldı → {yol} (XU030 {len(m['xu030'])} gün)")


# ---------------------------------------------------------------- takvim
def arife_T(takvim: list[str], H: tuple = ARIFE_H_G) -> set[str]:
    """T ∈ [H−2, H+1] (XU030 işlem takvimi)."""
    ix = {d: i for i, d in enumerate(takvim)}
    out = set()
    for h in H:
        i = ix[h]
        out.update(takvim[max(0, i - 2): i + 2])
    return out


# ---------------------------------------------------------------- olay üretimi
def ust_alici(rows: list) -> tuple[str | None, float | None, str | None]:
    """(kod, x, durum): durum None = olay adayı; 'alici_yok' (en büyük ≤ 0) | 'esitlik'."""
    if not rows:
        return None, None, "akd_yok"
    mx = max(r[1] for r in rows)
    if mx <= 0:
        return None, None, "alici_yok"
    ust = [r[0] for r in rows if r[1] == mx]
    if len(ust) > 1:
        return None, mx, "esitlik"
    return ust[0], mx, None


def olaylar(akd: dict, takas: dict, hs: dict, xu: dict, takvim: list[str], hak: dict, bas: str = G_BAS,
            bit: str = G_BIT, yalniz_yb: bool = True, arife: set | None = None) -> tuple[list[dict], Counter, dict]:
    """Kart olay_tanimi + haric birebir. Dönüş: (olaylar, eleme sayacı, {(h, T): durum}).
    Eleme sırası ELEME_SIRA; YB dışı en büyük alıcı = olay yok ('yb_disi', eleme değil)."""
    ix = {d: i for i, d in enumerate(takvim)}
    arife = arife_T(takvim) if arife is None else arife
    out, el, durum = [], Counter(), {}
    for h in EVREN:
        H, tk = hs.get(h, {}), takas.get(h)
        for T in takvim:
            if not (bas <= T <= bit):
                continue
            if T in HARIC_T:
                el["haric_1117"] += 1
                durum[(h, T)] = "haric_1117"
                continue
            kod, x, d0 = ust_alici(akd.get((T, h)) or [])
            if d0 == "esitlik":
                if not yalniz_yb or any(r[0] in YB and r[1] == x for r in akd[(T, h)]):
                    el["esitlik"] += 1
                    durum[(h, T)] = "esitlik"
                continue
            if d0:
                el[d0] += 1
                durum[(h, T)] = d0
                continue
            if yalniz_yb and kod not in YB:
                el["yb_disi"] += 1
                durum[(h, T)] = "yb_disi"
                continue
            i = ix[T]
            if i + 10 >= len(takvim):
                el["takvim_sonu"] += 1
                durum[(h, T)] = "takvim_sonu"
                continue
            T1, T2, T3, T5, T10 = (takvim[i + k] for k in (1, 2, 3, 5, 10))
            o = {"h": h, "T": T, "kurum": kod, "x": x, "T1": T1, "T2": T2, "T3": T3, "T10": T10}

            def at(neden):
                el[neden] += 1
                cur = durum.get((h, T))
                durum[(h, T)] = (neden,) + cur[1:] if isinstance(cur, tuple) else neden   # aday sonrası eleme: aday bilgisi kalır
            if T in arife:
                at("arife")
                continue
            if tk is None or kod not in tk["bal"]:
                at("takas_yok")
                continue
            if T1 not in tk["tar"] or T2 not in tk["tar"]:
                at("takvim_bosluk")
                continue
            b1, b2 = tk["bal"][kod].get(T1), tk["bal"][kod].get(T2)
            if b1 is None or b2 is None:
                at("takas_yok")
                continue
            o["delta"] = b2 - b1
            o["oran"] = o["delta"] / x
            o["teyit"] = o["delta"] >= TEYIT_ORAN * x
            durum[(h, T)] = ("aday", kod, x, o["delta"], o["teyit"])
            hk = hak.get(h, [])
            if any(tur == "sermaye" and T <= t <= T3 for t, tur in hk):
                at("bedelsiz")
                continue
            if any(T3 < t <= T10 for t, _ in hk):
                at("hak")
                continue
            A3, K2, K10 = (H.get(T3) or (None,) * 5)[0], (H.get(T2) or (None,) * 5)[3], (H.get(T10) or (None,) * 5)[3]
            XA3, XK10 = (xu.get(T3) or (None,) * 5)[0], (xu.get(T10) or (None,) * 5)[3]
            if None in (A3, K2, K10, XA3, XK10) or min(A3, K2, K10) <= 0:
                at("fiyat_yok")
                continue
            sup = abs(A3 / K2 - 1) > HAK_ESIK
            for k in range(4, 11):
                a_, b_ = H.get(takvim[i + k]), H.get(takvim[i + k - 1])
                if a_ and b_ and a_[3] and b_[3] and abs(a_[3] / b_[3] - 1) > HAK_ESIK:
                    sup = True
            if sup:
                at("hak_suphe")
                continue
            o["r"] = ((K10 / A3 - 1) - (XK10 / XA3 - 1)) * 1e4
            o.update(_ek_alanlar(o, H, xu, takvim, i, tk))
            durum[(h, T)] = ("olay",) + durum[(h, T)][1:]
            out.append(o)
    return out, el, durum


def _ek_alanlar(o: dict, H: dict, xu: dict, takvim: list[str], i: int, tk: dict) -> dict:
    """İkincil ve otopsi alanları (hüküm vermez)."""
    g = lambda d, j: (H.get(d) or (None,) * 5)[j]          # noqa: E731
    gx = lambda d, j: (xu.get(d) or (None,) * 5)[j]        # noqa: E731
    T, T2, T3, T10 = o["T"], o["T2"], o["T3"], o["T10"]
    T5 = takvim[i + 5]
    A3, XA3 = g(T3, 0), gx(T3, 0)
    e = {}
    # (7) erken yol A(T+2) → K(T+10); (8) kısa ufuk A(T+3) → K(T+5)
    A2, XA2 = g(T2, 0), gx(T2, 0)
    e["r_erken"] = ((g(T10, 3) / A2 - 1) - (gx(T10, 3) / XA2 - 1)) * 1e4 if A2 and XA2 else None
    e["r_kisa"] = ((g(T5, 3) / A3 - 1) - (gx(T5, 3) / XA3 - 1)) * 1e4 if g(T5, 3) and gx(T5, 3) else None
    # MAE/MFE: T+3..T+10 günlük yüksek/düşük, XU030 kapanışına göre fazla (bp)
    mae = mfe = None
    for k in range(3, 11):
        d = takvim[i + k]
        if g(d, 1) and g(d, 2) and gx(d, 3):
            xr = gx(d, 3) / XA3 - 1
            lo, hi = (g(d, 2) / A3 - 1 - xr) * 1e4, (g(d, 1) / A3 - 1 - xr) * 1e4
            mae = lo if mae is None else min(mae, lo)
            mfe = hi if mfe is None else max(mfe, hi)
    e["mae"], e["mfe"] = mae, mfe
    KT = g(T, 3)
    KT1 = g(takvim[i - 1], 3) if i >= 1 else None
    e["K_T"], e["hacim_T"] = KT, g(T, 4)
    e["r_T"] = (KT / KT1 - 1) * 1e4 if KT and KT1 else None
    if i >= 5 and KT and g(takvim[i - 5], 3) and gx(T, 3) and gx(takvim[i - 5], 3):
        e["kovala"] = ((KT / g(takvim[i - 5], 3) - 1) - (gx(T, 3) / gx(takvim[i - 5], 3) - 1)) * 1e4
    else:
        e["kovala"] = None
    e["xu_pencere"] = (gx(T10, 3) / XA3 - 1) * 1e4
    e["bosluk_T3"] = (A3 / g(T2, 3) - 1) * 1e4
    e["x_tl"] = o["x"] * KT if KT else None
    # (12) aynı T+2 etiketinde CIY + DBY Δ
    cd = None
    for kk in ("CIY", "DBY"):
        b = tk["bal"].get(kk)
        if b and b.get(o["T1"]) is not None and b.get(T2) is not None:
            cd = (cd or 0) + b[T2] - b[o["T1"]]
    e["delta_ciy_dby"] = cd
    return e


def ardisik_ekle(ol: list[dict], akd: dict, takvim: list[str]) -> None:
    """Otopsi: aynı hissede aynı kurumun art arda en büyük net alıcı olduğu önceki işlem günü sayısı."""
    ix = {d: i for i, d in enumerate(takvim)}
    for o in ol:
        n, i = 0, ix[o["T"]] - 1
        while i >= 0:
            kod, _, d0 = ust_alici(akd.get((takvim[i], o["h"])) or [])
            if d0 or kod != o["kurum"]:
                break
            n += 1
            i -= 1
        o["ardisik"] = n


# ---------------------------------------------------------------- istatistik
def gun_esli(ol: list[dict], kol_a, kol_b, alan: str = "r") -> list[dict]:
    """İki kollu günler (T sırasıyla): {T, D, na, nb}. Gün başı eşit ağırlık."""
    by = defaultdict(lambda: ([], []))
    for o in ol:
        if o.get(alan) is None:
            continue
        if kol_a(o):
            by[o["T"]][0].append(o[alan])
        elif kol_b(o):
            by[o["T"]][1].append(o[alan])
    return [{"T": T, "D": float(np.mean(a) - np.mean(b)), "na": len(a), "nb": len(b)}
            for T, (a, b) in sorted(by.items()) if a and b]


def seri_ozet(s: list[dict], gecikme: int = NW_GECIKME) -> dict:
    D = np.array([x["D"] for x in s], dtype=float)
    n = len(D)
    if n == 0:
        return {"n": 0}
    h1 = math.ceil(n / 2)
    return {"n": n, "ort": float(D.mean()), "sd": float(D.std(ddof=1)) if n > 1 else None, "nw_t": ko.nw_t(D, gecikme),
            "t_basit": ko.t_ort(D), "poz_oran": float((D > 0).mean()), "yari1": float(D[:h1].mean()),
            "yari2": float(D[h1:].mean()) if n > h1 else None, "yari1_aralik": [s[0]["T"], s[h1 - 1]["T"]],
            "yari2_aralik": [s[h1]["T"], s[-1]["T"]] if n > h1 else None,
            "na": int(sum(x["na"] for x in s)), "nb": int(sum(x["nb"] for x in s))}


def hukum(z: dict, kapi: float = KAPI) -> tuple[str, str]:
    """Kart kapi.kural (G): KABUL = ort > 0, NW t ≥ kapı, iki yarı ayrı > 0, iki kollu gün ≥ 20, kol başı olay ≥ 30.
    RED = ort ≤ 0 (asgari sağlanmışken). NW tanımsız → BELİRSİZ. Arası BELİRSİZ."""
    if z.get("n", 0) < ASGARI_GUN or z.get("na", 0) < ASGARI_OLAY or z.get("nb", 0) < ASGARI_OLAY:
        return "BELİRSİZ", "asgari sağlanmadı"
    if z.get("nw_t") is None:
        return "BELİRSİZ", "NW varyansı ≤ 0 / t tanımsız"
    if z["ort"] <= 0:
        return "RED", "D ort ≤ 0"
    if z["nw_t"] >= kapi and z["yari1"] > 0 and (z["yari2"] or 0) > 0:
        return "KABUL", "ort > 0, NW t ≥ kapı, iki yarı > 0"
    neden = []
    if z["nw_t"] < kapi:
        neden.append(f"NW t {z['nw_t']:.2f} < {kapi}")
    if z["yari1"] <= 0 or (z["yari2"] or 0) <= 0:
        neden.append("bir yarı ≤ 0")
    return "BELİRSİZ", ", ".join(neden)


def permutasyon(ol: list[dict], gozlenen: float, n: int = PERM_N, tohum: int = PERM_TOHUM) -> dict:
    """(5) Teyit etiketleri aynı gün aynı kurumun olayları arasında karıştırılır; tek yönlü p = (k+1)/(n+1).
    Gün başı kol sayıları korunur → iki kollu günler sabit; yalnız onlar kullanılır."""
    iki = {x["T"] for x in gun_esli(ol, lambda o: o["teyit"], lambda o: not o["teyit"])}
    e = [o for o in ol if o["T"] in iki and o.get("r") is not None]
    if not e:
        return {"p": None}
    gun = sorted(iki)
    gi = {g: i for i, g in enumerate(gun)}
    grp = {}
    gid = np.array([grp.setdefault((o["T"], o["kurum"]), len(grp)) for o in e])
    dix = np.array([gi[o["T"]] for o in e])
    r = np.array([o["r"] for o in e])
    lab = np.array([o["teyit"] for o in e])
    sira0 = np.argsort(gid, kind="stable")             # grup sırasında olay indeksleri
    lab_s = lab[sira0]
    gid_s = gid[sira0]
    rng = np.random.default_rng(tohum)
    G = len(gun)
    na = np.bincount(dix, weights=lab.astype(float), minlength=G)
    nb = np.bincount(dix, weights=(~lab).astype(float), minlength=G)
    k = 0
    for _ in range(n):
        perm = np.lexsort((rng.random(len(e)), gid_s))  # grup içinde rastgele sıra
        yeni = np.empty(len(e), dtype=bool)
        yeni[sira0] = lab_s[perm]
        sa = np.bincount(dix, weights=r * yeni, minlength=G)
        sb = np.bincount(dix, weights=r * ~yeni, minlength=G)
        D = sa / na - sb / nb
        if D.mean() >= gozlenen - 1e-12:
            k += 1
    return {"p": (k + 1) / (n + 1), "n": n, "tohum": tohum, "grup": len(grp), "olay": len(e)}


def cakismasiz(s: list[dict], takvim: list[str], aralik: int = CAKISMA_ARALIK) -> dict:
    """(6) Açgözlü: ilk iki kollu gün, sonra bir öncekinin T'sinden ≥ 8 işlem günü sonraki ilk iki kollu gün; basit t."""
    ix = {d: i for i, d in enumerate(takvim)}
    sec, son = [], None
    for x in s:
        if son is None or ix[x["T"]] - son >= aralik:
            sec.append(x)
            son = ix[x["T"]]
    D = [x["D"] for x in sec]
    return {"n": len(D), "ort": float(np.mean(D)) if D else None, "t_basit": ko.t_ort(D), "gunler": [x["T"] for x in sec]}


def goreli_etiket(ol_tum: list[dict]) -> None:
    """(4) Kurum içi göreli: oran = Δ/x; kurumun GENİŞLEYEN medyanı (yalnız T+2 etiketi < bu olayın T+3'ü olan,
    bu olay hariç geçmiş olaylar; ≥ 20) → 'goreli' = 'ust' (oran ≥ medyan) | 'alt' | None."""
    by = defaultdict(list)
    for o in ol_tum:
        by[o["kurum"]].append(o)
    for ku, L in by.items():
        for o in L:
            gec = [p["oran"] for p in L if p is not o and p["T2"] < o["T3"]]
            o["goreli"] = None if len(gec) < GORELI_MIN else ("ust" if o["oran"] >= statistics.median(gec) else "alt")


def buyuk_etiket(ol: list[dict]) -> None:
    """(9) x ≥ o hissenin genişleyen (yalnız < T) YB olay medyanı."""
    by = defaultdict(list)
    for o in ol:
        by[o["h"]].append(o)
    for L in by.values():
        for o in L:
            gec = [p["x"] for p in L if p["T"] < o["T"]]
            o["buyuk"] = None if not gec else o["x"] >= statistics.median(gec)


def net_ekle(ol: list[dict], S: dict) -> None:
    """(2) kayma-net: r − komisyon − kayma_bp(A_h(T+3)) (gidiş-dönüş, veri/islem_maliyet.json)."""
    kom = float(S.get("komisyon_bp", 0.0))
    for o in ol:
        A3 = o.get("_A3")
        kb = ko.kayma_bp(A3, S) if A3 else None
        o["r_net"] = None if kb is None else o["r"] - kom - kb


# ---------------------------------------------------------------- G koşusu
def yukle_hepsi() -> dict:
    hs, xu, takvim = mum_yukle()
    akd, akd_bilgi = akd_yukle(akd_json_dosyalari())
    gd = gecmis_dosyalari()
    return {"hs": hs, "xu": xu, "takvim": takvim, "akd": akd, "akd_bilgi": akd_bilgi, "takas": takas_yukle(gd),
            "gecmis_tarih": sorted({_tarih(f) for f in gd.values()}), "hak": hak_yukle()}


def referans_fark(durum: dict, ref_yol: Path = REF) -> dict:
    """Kart olay_tanimi.referans: fizibilite listesi (takvim = takas ∪ AKD, fiyat/hak elemesi yok) ile kıyas.
    Puanlayıcı tarafı: arife/takas/takvim elemelerinden sonraki aday (fiyat/hak elemesinden ÖNCE)."""
    ref = {}
    with open(ref_yol, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ref[(r["h"], r["T"][:10])] = (r["kurum"], float(r["x"]), float(r["y2"]), r["teyit"] == "True")
    ben = {k: v for k, v in durum.items() if isinstance(v, tuple)}
    c = Counter()
    ornek = defaultdict(list)
    for k, (ku, x, y2, tey) in ref.items():
        b = ben.get(k)
        if b is None:
            neden = durum.get(k, "G penceresi dışı" if not (G_BAS <= k[1] <= G_BIT) else "puanlayıcı takviminde yok")
            c[f"yalniz_ref:{neden}"] += 1
            ornek[f"yalniz_ref:{neden}"].append(k)
            continue
        c[f"ortak_sonra:{b[0]}"] += 1            # ortak adayın puanlayıcıdaki sonu (olay | bedelsiz | hak | fiyat_yok | hak_suphe)
        if b[1] != ku:
            c["kurum_farkli"] += 1
            ornek["kurum_farkli"].append(k)
        elif b[4] != tey:
            c["sinif_degisti"] += 1
            ornek["sinif_degisti"].append((k, x, y2, b[2], b[3]))
        elif abs(b[2] - x) > 0.5 or abs(b[3] - y2) > 0.5:
            c["deger_farkli_sinif_ayni"] += 1
        else:
            c["eslesen"] += 1
    for k, b in ben.items():
        if k not in ref:
            c["yalniz_puanlayici"] += 1
            ornek["yalniz_puanlayici"].append(k)
    return {"ref_olay": len(ref), "puanlayici_aday": len(ben), "sayac": dict(sorted(c.items())),
            "ornek": {a: [list(map(str, v)) if isinstance(v, tuple) else v for v in L[:6]] for a, L in ornek.items()},
            "ref_sha256": sha(ref_yol)}


def _ozet_kol(L: list[dict], alanlar: list[str]) -> dict:
    out = {"n": len(L)}
    for a in alanlar:
        v = [o[a] for o in L if o.get(a) is not None]
        out[a] = float(np.median(v)) if v else None
    return out


def otopsi(ol: list[dict], s: list[dict]) -> dict:
    alan = ["r", "mae", "mfe", "x", "x_tl", "oran", "r_T", "kovala", "xu_pencere", "ardisik", "bosluk_T3"]
    iki = {x["T"] for x in s}
    oo_ = [o for o in ol if o["T"] in iki]
    res = {"tanim": "MAE/MFE = T+3..T+10 günlük düşük/yüksek ile A_h(T+3)'e göre getiri − aynı gün XU030 kapanış getirisi (bp); "
                    "kovala = T−5..T birikimli XU030 fazlası; bosluk_T3 = A(T+3)/K(T+2) − 1; ardisik = aynı kurumun aynı hissede art arda "
                    "en büyük alıcı olduğu önceki gün sayısı; medyanlar, iki kollu günlerdeki olaylar"}
    for kol, f in (("TEYITLI", lambda o: o["teyit"]), ("TEYITSIZ", lambda o: not o["teyit"])):
        K = [o for o in oo_ if f(o)]
        kaz, kay = [o for o in K if o["r"] > 0], [o for o in K if o["r"] <= 0]
        res[kol] = {"kazanan": _ozet_kol(kaz, alan), "kaybeden": _ozet_kol(kay, alan),
                    "kazanan_MLB": float(np.mean([o["kurum"] == "MLB" for o in kaz])) if kaz else None,
                    "kaybeden_MLB": float(np.mean([o["kurum"] == "MLB" for o in kay])) if kay else None,
                    "kazanan_delta_le0": float(np.mean([o["delta"] <= 0 for o in kaz])) if kaz else None,
                    "kaybeden_delta_le0": float(np.mean([o["delta"] <= 0 for o in kay])) if kay else None,
                    "kazanan_xu_yukari": float(np.mean([o["xu_pencere"] > 0 for o in kaz])) if kaz else None,
                    "kaybeden_xu_yukari": float(np.mean([o["xu_pencere"] > 0 for o in kay])) if kay else None,
                    "hisse_kaybeden_ilk5": Counter(o["h"] for o in kay).most_common(5),
                    "hisse_kazanan_ilk5": Counter(o["h"] for o in kaz).most_common(5)}
    poz = [x for x in s if x["D"] > 0]
    neg = [x for x in s if x["D"] <= 0]

    def gun_ozet(G):
        Ts = {x["T"] for x in G}
        xs = [o["xu_pencere"] for o in ol if o["T"] in Ts]
        return {"n": len(G), "D_medyan": float(np.median([x["D"] for x in G])) if G else None,
                "na_ort": float(np.mean([x["na"] for x in G])) if G else None, "nb_ort": float(np.mean([x["nb"] for x in G])) if G else None,
                "xu_pencere_medyan": float(np.median(xs)) if xs else None,
                "ay": Counter(x["T"][:7] for x in G).most_common(4)}
    res["gun_poz"], res["gun_neg"] = gun_ozet(poz), gun_ozet(neg)
    return res


def ikinciller(ol: list[dict], ol_tum: list[dict], takvim: list[str], s: list[dict], S: dict) -> dict:
    T_, F_ = (lambda o: o["teyit"]), (lambda o: not o["teyit"])
    ik = {}
    ik["1_delta_eksi"] = seri_ozet(gun_esli(ol, T_, lambda o: o["delta"] < 0))
    net_ekle(ol, S)
    gp = ko.gun_portfoyu([dict(o, gun=o["T"]) for o in ol if o["teyit"] and o.get("r_net") is not None], "r_net")
    v = list(gp.values())
    ik["2_teyitli_net"] = {"gun": len(v), "ort": float(np.mean(v)) if v else None, "tG": ko.t_ort(v), "nw_t": ko.nw_t(v, NW_GECIKME),
                          "olay": sum(1 for o in ol if o["teyit"] and o.get("r_net") is not None)}
    ik["3_mlb_ici"] = seri_ozet(gun_esli([o for o in ol if o["kurum"] == "MLB"], T_, F_))
    ik["3_mlb_disi_yb"] = seri_ozet(gun_esli([o for o in ol if o["kurum"] != "MLB"], T_, F_))
    goreli_etiket(ol_tum)
    g = [o for o in ol_tum if o.get("goreli")]
    ik["4_goreli"] = seri_ozet(gun_esli(g, lambda o: o["goreli"] == "ust", lambda o: o["goreli"] == "alt"))
    ik["4_goreli"]["olay_tum_kod"] = len(ol_tum)
    ik["4_goreli"]["olay_medyanli"] = len(g)
    ik["5_permutasyon"] = permutasyon(ol, seri_ozet(s)["ort"]) if s else {"p": None}
    ik["6_cakismasiz"] = cakismasiz(s, takvim)
    ik["7_erken_A_T2"] = seri_ozet(gun_esli(ol, T_, F_, "r_erken"))
    ik["8_kisa_T3_T5"] = seri_ozet(gun_esli(ol, T_, F_, "r_kisa"))
    buyuk_etiket(ol)
    ik["9_buyuk_alim"] = seri_ozet(gun_esli([o for o in ol if o.get("buyuk")], T_, F_))
    reg = [o for o in ol if o.get("x_tl") and o.get("hacim_T") and o.get("r_T") is not None and o["x_tl"] > 0 and o["hacim_T"] > 0]
    X = [[float(o["teyit"]), math.log(o["x_tl"]), math.log(o["hacim_T"]), abs(o["r_T"]) / 1e4, float(o["kurum"] == "MLB")] for o in reg]
    R = oo.ols_kume(X, [o["r"] for o in reg], [o["T"] for o in reg]) if reg else None
    ik["10_hacim_kontrol"] = None if R is None else {"teyit_b": R["b"][1], "teyit_t": R["t"][1], "n": R["n"], "kume": R["kume"],
                                                    "degiskenler": ["sabit", "TEYIT", "ln(AKD net TL)", "ln(hacim TL T)", "|r_T|", "MLB"],
                                                    "b": R["b"], "t": R["t"]}
    iki = {x["T"] for x in s}
    bil = {}
    for kol, f in (("TEYITLI", T_), ("TEYITSIZ", F_)):
        K = [o for o in ol if o["T"] in iki and f(o)]
        bil[kol] = {"olay": len(K), "MLB_payi": float(np.mean([o["kurum"] == "MLB" for o in K])) if K else None,
                    "kurum": Counter(o["kurum"] for o in K).most_common(6), "hisse_ilk8": Counter(o["h"] for o in K).most_common(8)}
    ik["11_bilesim"] = bil
    for o in ol:
        o["yonlenme"] = (not o["teyit"] and o["kurum"] == "MLB" and o.get("delta_ciy_dby") is not None
                         and o["delta_ciy_dby"] >= TEYIT_ORAN * (o["x"] - o["delta"]))
    ik["12_yonlenme"] = seri_ozet(gun_esli(ol, T_, lambda o: o["yonlenme"]))
    ik["12_kalan_teyitsiz"] = seri_ozet(gun_esli(ol, T_, lambda o: (not o["teyit"]) and not o["yonlenme"]))
    ik["12_yonlenme"]["olay"] = sum(1 for o in ol if o["yonlenme"])
    return ik


def G_kos(V: dict, kart: dict) -> dict:
    hs, xu, takvim, akd, takas, hak = V["hs"], V["xu"], V["takvim"], V["akd"], V["takas"], V["hak"]
    ar = arife_T(takvim)
    if sorted(ar) != list(ARIFE_T_KART):
        raise RuntimeError(f"arife T kartla uyuşmuyor: {sorted(ar)}")
    ol, el, durum = olaylar(akd, takas, hs, xu, takvim, hak)
    for o in ol:
        o["_A3"] = hs[o["h"]][o["T3"]][0]
    ol_tum, el_tum, _ = olaylar(akd, takas, hs, xu, takvim, hak, yalniz_yb=False)
    for o in ol_tum:
        o["_A3"] = hs[o["h"]][o["T3"]][0]
    ardisik_ekle(ol, akd, takvim)
    s = gun_esli(ol, lambda o: o["teyit"], lambda o: not o["teyit"])
    z = seri_ozet(s)
    hk, neden = hukum(z, kart["kapi_t"])
    sr = z["ort"] / z["sd"] if z.get("sd") else None
    ds = ok.dsr(sr, z["n"], kart["aile_deneme"]) if sr is not None else {}
    S = ko.sozlesme()
    res = {"kart": kart["kart"], "kos": dt.datetime.now().isoformat(timespec="seconds"), "hukum": hk, "neden": neden,
           "kapi_t": kart["kapi_t"], "aile_deneme": kart["aile_deneme"], "birincil": z,
           "dsr": {"sr_gozlenen": sr, "T": z["n"], **ds, "beklenen_max_t": ok.beklenen_max_z(kart["aile_deneme"])},
           "sdG_gercek": z.get("sd"), "sdG_kart": kart["guc"]["sdG_bp"],
           "olay": len(ol), "olayli_gun": len({o["T"] for o in ol}), "teyitli": sum(o["teyit"] for o in ol),
           "teyitsiz": sum(not o["teyit"] for o in ol), "eleme": dict(el), "eleme_tum_kod": dict(el_tum),
           "akd_bilgi": V["akd_bilgi"], "gecmis_dosya_tarihi": V["gecmis_tarih"], "takvim": [takvim[0], takvim[-1], len(takvim)],
           "fiyat_kaynagi": json.load(open(MUM, encoding="utf-8"))["kaynak"], "referans": referans_fark(durum),
           "seri": s, "ikincil": ikinciller(ol, ol_tum, takvim, s, S), "otopsi": otopsi(ol, s)}
    res["olaylar"] = [{k: v for k, v in o.items() if not k.startswith("_")} for o in ol]
    return res


# ---------------------------------------------------------------- İ (ileri izleme) sayımı: GETİRİSİZ
# Kart kapi.kural İLERİ İZLEME: T ≥ 2026-12-17; bakış 20 ve 60 İ iki kollu günde, kesim = b. iki kollu günün T'si (dahil).
# İ-20 getiri HESAPLAMAZ: bu bölüm fiyat dosyası açmaz, XU030'dan yalnız TARİH takvimi okur (fiyat sütunu seçilmez).
# Fiyat elemeleri (bedelsiz, hak, fiyat_yok, hak_suphe) burada UYGULANMAZ; hüküm koşusunda (İ-60) uygulanır.
I_BAS = "2026-12-17"                         # kart olay_tanimi.pencere 'İ: T ≥ 2026-12-17' (baslangic_notu)
ARIFE_H_I = ("2027-03-08",                   # Ramazan Bayramı arifesi (Pzt; bayram 9-11 Mart → H+1 = 2027-03-12)
             "2027-10-28")                   # Cumhuriyet Bayramı arifesi (Prş; 29 Ekim tatil → H+1 = 2027-11-01)
# Kurban Bayramı arifesi 2027-05-15 Cumartesi → seans yok, H'ye girmez (bayram 16-19 Mayıs; TATIL 17-19).
G_TEYIT = (1191, 1454)                       # kart guc.siklik: G getirisiz sayım TEYİTLİ 1.191 / 1.454 (%81,9; fiyat elemesiz)
ILERI = VERI / "b16_ileri.json"
I_ELEME = ("esitlik", "arife", "takas_yok", "takvim_bosluk", "takas_gec")
AYLAR = ("Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara")


def etiket(d: str) -> str:
    """'2026-12-16' → '16 Ara' (fintables txt başlık biçimi)."""
    return f"{int(d[8:10])} {AYLAR[int(d[5:7]) - 1]}"


def etiket_esit(alan: str, d: str) -> bool:
    """Başlık alanı (yılsız 'gün Ay') ISO tarih d ile aynı gün mü (gün + Türkçe ay kısaltması)."""
    p = alan.strip().split()
    return len(p) == 2 and p[0].isdigit() and p[1] in AYLAR and (int(p[0]), AYLAR.index(p[1]) + 1) == (int(d[8:10]), int(d[5:7]))


def ongoru_takvim(a: str, b: str) -> list[str]:
    """Öngörü takvimi = hafta içi − akd30_viop.TATIL (yalnız henüz işlem görmemiş günler / 'bekliyor' kararı için)."""
    import akd30_viop as av
    out, d, son = [], dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    while d <= son:
        if d.weekday() < 5 and d not in av.TATIL:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def xu030_tarihleri(a: str = I_BAS, b: str | None = None) -> list[str]:
    """XU030 günlük mum TAKVİMİ (Fintables doğrudan uç, endeks_mumlar_gunluk_gh): YALNIZ tarih sütunu seçilir (fiyat okunmaz).
    Sorgu a − 3 günden başlar (gün mumu zaman_utc'si İstanbul gece yarısı = önceki gün 21:00 UTC olabilir), sonra d ≥ a süzülür."""
    b = b or (dt.date.today() + dt.timedelta(days=2)).isoformat()
    a0 = (dt.date.fromisoformat(a) - dt.timedelta(days=3)).isoformat()
    sql = (f"SELECT CAST(zaman_utc AT TIME ZONE 'Europe/Istanbul' AS date) AS d FROM endeks_mumlar_gunluk_gh WHERE kod = 'XU030' "
           f"AND zaman_utc >= TIMESTAMP '{a0} 00:00:00' AND zaman_utc < TIMESTAMP '{b} 00:00:00' ORDER BY zaman_utc LIMIT {SUNUCU_TAVAN}")
    r = _sorgu(sql, "AKD30 B16 İ sayımı, XU030 işlem takvimi (yalnız tarih, getirisiz)")
    if len(r) >= SUNUCU_TAVAN:
        raise RuntimeError("XU030 takvimi sunucu tavanında: sorgu parçalanmalı")
    return sorted({str(x["d"])[:10] for x in r if str(x["d"])[:10] >= a})


def takvim_birlesik(gercek: list[str], bit: str) -> list[str]:
    """Gerçekleşen XU030 günleri + son gerçekleşen günden sonrası için öngörü takvimi (T+k gerçekleşince XU030'dan)."""
    g = sorted(gercek)
    a = (dt.date.fromisoformat(g[-1]) + dt.timedelta(days=1)).isoformat() if g else I_BAS
    return g + ongoru_takvim(a, bit)


def gecmis_indeks(raw: Path | None = None) -> dict[str, dict[str, str]]:
    """{hisse: {dosya tarihi 'YYYY-MM-DD': yol}}: dondurma YOK (İ nokta-zamanlı zincir)."""
    raw = RAW if raw is None else raw
    out = {}
    for h in EVREN:
        out[h] = {f"{_tarih(f)[:4]}-{_tarih(f)[4:6]}-{_tarih(f)[6:]}": f for f in sorted(glob.glob(f"{raw}/gecmis/{h}_gecmis_*.json"))}
    return out


def txt_oku(yol) -> tuple[list[str], dict[str, tuple]]:
    """fintables takas txt: başlık 'H|<T+2>|<T+1>|…' → (başlık alanları 'H' hariç, {KOD: (bakiye, Δ1g)})."""
    def sayi(s):
        try:
            return int(float(s))
        except ValueError:
            return None
    sat = [x.rstrip("\r\n") for x in open(yol, encoding="utf-8") if x.strip()]
    if not sat:
        return [], {}
    bas = sat[0].split("|")
    out = {}
    for s in sat[1:]:
        p = s.split("|")
        if len(p) >= 3:
            out[p[0].strip()] = (sayi(p[1]), sayi(p[2]))
    return [x.strip() for x in bas[1:]], out


def _gecmis_delta(yol: str, kod: str, T1: str, T2: str, onb: dict) -> tuple[str, int | None]:
    """G ile aynı sıra: kurum yok → takas_yok; T+1/T+2 etiketi tarihlerde yok → takvim_bosluk; bakiye yok → takas_yok."""
    if yol not in onb:
        tar, bal = gecmis_coz(json.load(open(yol, encoding="utf-8")))
        onb[yol] = (set(tar), bal)
    tar, bal = onb[yol]
    if kod not in bal:
        return "takas_yok", None
    if T1 not in tar or T2 not in tar:
        return "takvim_bosluk", None
    b1, b2 = bal[kod].get(T1), bal[kod].get(T2)
    if b1 is None or b2 is None:
        return "takas_yok", None
    return "ok", b2 - b1


def takas_zinciri(h: str, kod: str, T1: str, T2: str, T4: str, gidx: dict, raw: Path, bugun: str, onb: dict) -> dict:
    """Kart olay_tanimi.takas İ zinciri birebir. Dönüş {durum, delta, kaynak, dosya, uyari_T1}.
    (a) dosya tarihi = T+2 gecmis; (b) yoksa takas/<H>_fintables_<T+2>.txt, başlık 2. alanı = T+2 şartıyla (Δ1g = 3. alan;
    başlık 3. alanı ≠ T+1 → yalnız uyarı sayacı, eleme değil); (c) yoksa T+2 < dosya tarihi ≤ T+4 olan İLK gecmis dosyası
    ('takas_gec_yedek'); hiçbiri yoksa: T+4 < bugün → 'takas_gec' (atılır); değilse 'bekliyor' (dosya hâlâ gelebilir, ELENMEZ).
    Seçilen dosyada kurum/etiket sorunu → takas_yok / takvim_bosluk (zincir yalnız dosya YOKLUĞUNDA ilerler; (b) başlık şartı hariç)."""
    g = gidx.get(h, {})
    if T2 in g:
        d, v = _gecmis_delta(g[T2], kod, T1, T2, onb)
        return {"durum": d, "delta": v, "kaynak": "a", "dosya": os.path.basename(g[T2]), "uyari_T1": False}
    yol = Path(raw) / "takas" / f"{h}_fintables_{T2}.txt"
    if yol.exists():
        if str(yol) not in onb:
            onb[str(yol)] = txt_oku(yol)
        bas, sat = onb[str(yol)]
        if bas and etiket_esit(bas[0], T2):
            uy = not (len(bas) > 1 and etiket_esit(bas[1], T1))
            r = sat.get(kod)
            if r is None or r[0] is None or r[1] is None:
                return {"durum": "takas_yok", "delta": None, "kaynak": "b", "dosya": yol.name, "uyari_T1": uy}
            return {"durum": "ok", "delta": r[1], "kaynak": "b", "dosya": yol.name, "uyari_T1": uy}
    for d in sorted(g):
        if T2 < d <= T4:
            dd, v = _gecmis_delta(g[d], kod, T1, T2, onb)
            return {"durum": dd, "delta": v, "kaynak": "c", "dosya": os.path.basename(g[d]), "uyari_T1": False}
    return {"durum": "takas_gec" if T4 < bugun else "bekliyor", "delta": None, "kaynak": None, "dosya": None, "uyari_T1": False}


def ileri_olaylar(akd: dict, takvim: list[str], bugun: str, raw: Path | None = None, gidx: dict | None = None,
                  bas: str = I_BAS, H: tuple = ARIFE_H_I) -> dict:
    """İ olay sayımı (GETİRİSİZ). takvim = takvim_birlesik (gerçek XU030 + öngörü). T: bas ≤ T ≤ bugün, takvimde.
    Olay tanımı G ile aynı (ust_alici, YB, eşitlik); arife T ∈ [H−2, H+1]; takas İ zinciri. Fiyat elemeleri yok."""
    raw = RAW if raw is None else raw
    gidx = gecmis_indeks(raw) if gidx is None else gidx
    ix = {d: i for i, d in enumerate(takvim)}
    arife = arife_T(takvim, tuple(h for h in H if h in ix))
    H_eksik = [h for h in H if h not in ix]               # H takvimde seans değilse (beklenmez) raporlanır
    ol, bek, el, disi, kay, uy, onb = [], [], Counter(), Counter(), Counter(), Counter(), {}
    for h in EVREN:
        for T in takvim:
            if not (bas <= T <= bugun):
                continue
            rows = akd.get((T, h)) or []
            kod, x, d0 = ust_alici(rows)
            if d0 == "esitlik":
                if any(r[0] in YB and r[1] == x for r in rows):
                    el["esitlik"] += 1
                continue
            if d0:
                disi["akd_bekliyor" if (d0 == "akd_yok" and T >= bugun) else d0] += 1   # T akşam AKD henüz yok
                continue
            if kod not in YB:
                disi["yb_disi"] += 1
                continue
            if T in arife:
                el["arife"] += 1
                continue
            i = ix[T]
            if i + 4 >= len(takvim):
                raise RuntimeError(f"takvim T+4'ü kapsamıyor: {T}")
            T1, T2, T4 = takvim[i + 1], takvim[i + 2], takvim[i + 4]
            z = takas_zinciri(h, kod, T1, T2, T4, gidx, raw, bugun, onb)
            o = {"h": h, "T": T, "kurum": kod, "x": x, "T1": T1, "T2": T2, "T4": T4}
            if z["durum"] == "bekliyor":
                bek.append(o)
                continue
            if z["kaynak"] == "b" and z["uyari_T1"]:
                uy["b_baslik_T1_degil"] += 1
            if z["durum"] != "ok":
                el[z["durum"]] += 1
                continue
            kay[z["kaynak"]] += 1
            o.update(delta=z["delta"], oran=z["delta"] / x, teyit=z["delta"] >= TEYIT_ORAN * x, kaynak=z["kaynak"], dosya=z["dosya"])
            ol.append(o)
    ol.sort(key=lambda o: (o["T"], o["h"]))
    return {"olay": ol, "bekliyor": bek, "eleme": el, "olay_disi": disi, "kaynak": kay, "uyari": uy, "arife_T": sorted(arife), "arife_H_eksik": H_eksik}


def bakis_ilerleme(s: list[dict], bek: list[dict], bakislar=(20, 60)) -> dict:
    """n/b ilerleme; kesim = b. iki kollu günün T'si (dahil). Kesimden önce/aynı T'de bekleyen olay varsa kesim kesin değil
    (bekleyen olay yeni iki kollu gün açıp kesimi öne çekebilir)."""
    out = {}
    for b in bakislar:
        k = s[b - 1]["T"] if len(s) >= b else None
        out[str(b)] = {"n": len(s), "hedef": b, "kesim": k, "kesim_kesin": (None if k is None else not any(o["T"] <= k for o in bek))}
    return out


def ileri_kos(kart: dict, bugun: str | None = None) -> dict:
    bugun = bugun or dt.date.today().isoformat()
    try:
        gercek, tk_kaynak = xu030_tarihleri(I_BAS), "XU030 endeks_mumlar_gunluk_gh (Fintables doğrudan uç, yalnız tarih)"
    except Exception as e:                                       # uç erişilemezse öngörü; rapora yazılır
        gercek, tk_kaynak = [], f"ÖNGÖRÜ (uç erişilemedi: {type(e).__name__}: {str(e)[:120]})"
    gercek = [d for d in gercek if d <= bugun]
    bit = max(bugun, ARIFE_H_I[-1])
    takvim = takvim_birlesik(gercek, (dt.date.fromisoformat(bit) + dt.timedelta(days=60)).isoformat())
    akd, akd_bilgi = akd_yukle(akd_json_dosyalari("99999999"), AKD_CSV)   # İ: dondurma yok; (gün, hisse) SON dosya kuralı (kart)
    R = ileri_olaylar(akd, takvim, bugun)
    ol, bek = R["olay"], R["bekliyor"]
    s = [{k: x[k] for k in ("T", "na", "nb")} for x in gun_esli([dict(o, r=0.0) for o in ol], lambda o: o["teyit"], lambda o: not o["teyit"])]
    nt, n = sum(o["teyit"] for o in ol), len(ol)
    taranan = [d for d in takvim if I_BAS <= d <= bugun]
    return {"kart": kart["kart"], "kos": dt.datetime.now().isoformat(timespec="seconds"), "bugun": bugun, "getirisiz": True,
            "pencere": {"bas": I_BAS, "son_taranan_T": taranan[-1] if taranan else None, "taranan_gun": len(taranan)},
            "takvim": {"kaynak": tk_kaynak, "gercek_son": gercek[-1] if gercek else None, "gercek_gun": len(gercek),
                       "ongoru": "hafta içi − akd30_viop.TATIL", "arife_H": list(ARIFE_H_I), "arife_T": R["arife_T"], "arife_H_eksik": R["arife_H_eksik"]},
            "olay": n, "teyitli": nt, "teyitsiz": n - nt, "teyit_oran": (nt / n if n else None),
            "G_teyit_oran": G_TEYIT[0] / G_TEYIT[1], "G_teyit": list(G_TEYIT),
            "eleme": {k: R["eleme"].get(k, 0) for k in I_ELEME}, "olay_disi": dict(R["olay_disi"]),
            "bekliyor": len(bek), "kaynak": {k: R["kaynak"].get(k, 0) for k in ("a", "b", "c")},
            "kaynak_pay": {k: (R["kaynak"].get(k, 0) / n if n else None) for k in ("a", "b", "c")},
            "uyari": {"b_baslik_T1_degil": R["uyari"].get("b_baslik_T1_degil", 0)},
            "iki_kollu_gun": len(s), "bakis": bakis_ilerleme(s, bek), "son_olay_T": ol[-1]["T"] if ol else None,
            "fiyat_elemesi": "bedelsiz, hak, fiyat_yok, hak_suphe İ sayımında UYGULANMAZ (fiyat dosyası açılmaz); hüküm koşusunda (İ-60) uygulanır",
            "akd_bilgi": akd_bilgi, "seri": s, "olaylar": ol, "bekleyen": bek}


def ileri_yaz(r: dict, yol: Path | None = None) -> Path:
    yol = ILERI if yol is None else yol
    tmp = yol.with_suffix(".tmp")
    tmp.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, yol)
    return yol


def _yuzde(x):
    return "—" if x is None else f"%{100 * x:.1f}".replace(".", ",")


def ileri_metin(r: dict) -> str:
    e, k, kp, b = r["eleme"], r["kaynak"], r["kaynak_pay"], r["bakis"]
    return "\n".join([
        f"B16 İ sayımı (GETİRİSİZ) · {r['kart']} · koşu {r['kos']} · bugün {r['bugun']}",
        f"pencere T ≥ {r['pencere']['bas']} → son taranan T {r['pencere']['son_taranan_T']} ({r['pencere']['taranan_gun']} gün) · "
        f"takvim {r['takvim']['kaynak']}, gerçek son {r['takvim']['gercek_son']}",
        f"olay {r['olay']} (TEYİTLİ {r['teyitli']} / TEYİTSİZ {r['teyitsiz']}) · teyit oranı İ {_yuzde(r['teyit_oran'])} | "
        f"G {_yuzde(r['G_teyit_oran'])} ({r['G_teyit'][0]}/{r['G_teyit'][1]}, getirisiz sayım)",
        f"bekliyor {r['bekliyor']} (T+2..T+4 dosyası henüz gelebilir; elenmez)",
        "eleme: " + " · ".join(f"{x} {e[x]}" for x in I_ELEME) + f" | olay dışı: {r['olay_disi']}",
        f"takas kaynağı: (a) {k['a']} {_yuzde(kp['a'])} · (b) {k['b']} {_yuzde(kp['b'])} · (c) takas_gec_yedek {k['c']} {_yuzde(kp['c'])}"
        f" · (b) başlık 3. alan ≠ T+1 uyarısı {r['uyari']['b_baslik_T1_degil']}",
        f"iki kollu gün {r['iki_kollu_gun']} · bakış İ-20 {min(b['20']['n'], 20)}/20 (kesim {b['20']['kesim'] or '—'}) · "
        f"İ-60 {min(b['60']['n'], 60)}/60 (kesim {b['60']['kesim'] or '—'})",
        f"son İ olay T: {r['son_olay_T'] or '—'}",
        f"fiyat elemeleri: {r['fiyat_elemesi']}; getiri hesaplanmadı"])


# ---------------------------------------------------------------- yazdırma
def _f(x, n=1):
    return "—" if x is None else f"{x:+.{n}f}"


def metin(r: dict) -> str:
    z = r["birincil"]
    L = [f"B16 G · {r['kart']} · koşu {r['kos']}",
         f"HÜKÜM: {r['hukum']} ({r['neden']}) · kapı t {r['kapi_t']} · aile {r['aile_deneme']}",
         f"olay {r['olay']} (TEYİTLİ {r['teyitli']} / TEYİTSİZ {r['teyitsiz']}), olaylı gün {r['olayli_gun']}",
         f"iki kollu gün {z['n']} · olay {z['na']}/{z['nb']} · D ort {_f(z['ort'])} bp · sd {z['sd']:.1f} · NW7 t {_f(z['nw_t'], 2)} · "
         f"basit t {_f(z['t_basit'], 2)} · poz %{100 * z['poz_oran']:.1f}",
         f"yarı1 {z['yari1_aralik']} {_f(z['yari1'])} · yarı2 {z['yari2_aralik']} {_f(z['yari2'])}",
         f"DSR {r['dsr'].get('dsr')} (SR {r['dsr'].get('sr_gozlenen')}, SR0 {r['dsr'].get('sr0')}) · sdG gerçek {r['sdG_gercek']:.1f} / kart {r['sdG_kart']}",
         f"eleme: {r['eleme']}", f"referans: {r['referans']['sayac']}"]
    for k, v in r["ikincil"].items():
        if isinstance(v, dict) and "ort" in v and "n" in v:
            L.append(f"  ik {k}: n {v['n']} ort {_f(v.get('ort'))} NW t {_f(v.get('nw_t'), 2)} y1 {_f(v.get('yari1'))} y2 {_f(v.get('yari2'))}")
        else:
            L.append(f"  ik {k}: {json.dumps(v, ensure_ascii=False, default=str)[:300]}")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="B16 puanlayıcı (AKD30-B16-TAKAS-1712)")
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
        return 0
    m = veri_muhru()
    fark = muhur_dogrula(kart, m)
    print(f"veri_muhru: {'TAMAM' if not fark else 'FARKLI'} (gecmis {m['gecmis_hisse']} hisse, AKD JSON {m['akd_json_dosya']} dosya)")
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
        ol, el, durum = olaylar(V["akd"], V["takas"], V["hs"], V["xu"], V["takvim"], V["hak"])
        s = gun_esli([dict(o, r=0.0) for o in ol], lambda o: o["teyit"], lambda o: not o["teyit"])
        print(f"takvim {V['takvim'][0]} → {V['takvim'][-1]} ({len(V['takvim'])}) · AKD {V['akd_bilgi']} · gecmis {V['gecmis_tarih']}")
        print(f"olay {len(ol)} · TEYİTLİ {sum(o['teyit'] for o in ol)} · iki kollu gün {len(s)} · kol olay {sum(x['na'] for x in s)}/{sum(x['nb'] for x in s)}")
        print(f"eleme {dict(el)}")
        print(json.dumps(referans_fark(durum), ensure_ascii=False)[:1500])
        return 0
    res = G_kos(V, kart)
    if SONUC.exists():
        eski = json.load(open(SONUC, encoding="utf-8"))
        arsiv = SONUC.with_name(f"b16_G_{eski['kos'][:19].replace(':', '').replace('-', '')}.json")
        os.replace(SONUC, arsiv)
        res["duzeltme"] = {"neden": a.duzeltme, "eski": arsiv.name, "eski_hukum": eski["hukum"],
                           "eski_ort": eski["birincil"]["ort"], "eski_nw_t": eski["birincil"]["nw_t"]}
    tmp = SONUC.with_suffix(".tmp")
    tmp.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, SONUC)
    print(metin(res))
    print(f"yazıldı → {SONUC}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
