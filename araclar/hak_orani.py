"""Hak günü düzeltmesi, tek kaynak: temettü, bedelsiz (bölünme) ve bedelli gününde eski fiyatı ve lotu bugünkü ölçeğe çevirir. Ağ yok.

Neden (24.12.2026): günler arası her hesap ham kapanışla yapılıyordu. TCELL 09.12 temettü gününde panel −%6,56 yazdı, gerçek −%1,74;
GUBRF'nin bekleyen 1'e 4 bedelsizinde gün −%75, 10 günlük Bizim (BMK) maliyeti 263 yerine 757 çıkacaktı (araclar/bolunme_prova.py).
Kaynak kendi içinde: Fintables hak günü SABAHI önceki kapanışı düzeltilmiş verir (fiyat_1dk.json `onceki`), dünkü dosyamız hamdır.
  oran = bugünkü `onceki` / dünkü son fiyat.   Ölçüm 06.11-23.12: 3.434 hisse-günün 3.426'sı tam 1, sapan 8'inin hepsi temettü günü.
Lot yalnız bedelsizde değişir; oranı sermaye takviminden gelir (takas-analiz data/raw/mcp/sermaye_artirim.csv, her akşam 20:30).

  oran(h, g)            g sabahı dünkü fiyat kaçla çarpıldı (1.0 = hak yok; temettü 0,95, 1'e 4 bölünme 0,25)
  fiyat_kat(h, a, b)    a gününün fiyatını b gününün ölçeğine çeviren çarpan, bütün haklar (getiri hesabı)
  olcek(h, a, b)        aynı çarpan, yalnız sermaye işlemi (ekranda gösterilen eski fiyat: temettüde kapanış olduğu gibi kalır)
  lot_kat(h, a, b)      a gününün lotunu b gününün pay adedine çeviren çarpan
  takvimsiz(g)          fiyatı bölünmüş ama takvimde olmayan hisseler (nabız uyarır)
"""
from __future__ import annotations

import csv
import json
import math
import os
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]
KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
ANLIK = KOK / "data/raw/anlik"
TAKVIM = KOK / "data/raw/mcp/sermaye_artirim.csv"
ONBELLEK = AKD / "veri/_onbellek/hak_orani.json"
ILK = "2026-11-06"          # 04.11'e kadar dakika kaydı kapanış müzayedesinden önce bitiyordu: fark hak değil, eksik kayıt
ESIK = 5e-4                 # altı: fiyat yuvarlaması
SERMAYE = 0.12              # günlük marj ±%10: üstü ancak sermaye işlemidir
_m: dict = {"son": {}, "oran": {}, "disk": None, "gun": None, "tak": None}


def _oku(g: str) -> dict:
    """Günün fiyat_1dk.json içeriği; bugünkü dosya canlı döngüde bellekte (akd30_alarm.fiyat_dosya), yeniden okunmaz."""
    A = sys.modules.get("akd30_alarm")
    if A is not None and getattr(A, "ANLIK", None) == ANLIK:
        try:
            return A.fiyat_dosya(g) or {}
        except Exception:  # noqa: BLE001
            pass
    try:
        return json.loads((ANLIK / g / "fiyat_1dk.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def gunler() -> list[str]:
    """fiyat_1dk.json'u olan seans günleri (klasör sayısı değişmedikçe bellekten)."""
    try:
        im = ANLIK.stat().st_mtime_ns
    except OSError:
        return []
    if not _m["gun"] or _m["gun"][0] != (ANLIK, im):
        _m["gun"] = ((ANLIK, im), sorted(p.name for p in ANLIK.glob("20??-??-??") if (p / "fiyat_1dk.json").exists()))
    return _m["gun"][1]


def _son(g: str, d: dict | None = None) -> dict:
    """{hisse: günün son fiyatı}; kapanışa (18:00+) kadar kaydı olmayan hisse yok."""
    if g not in _m["son"]:
        out = {}
        for h, f in ((d or _oku(g)).get("f") or {}).items():
            k = max((t for t in f if t <= "18:15"), default="")
            if k >= "18:00" and f[k]:
                out[h] = float(f[k])
        _m["son"][g] = out
    return _m["son"][g]


def takvim() -> dict:
    """{hisse: [(hak günü, bedelsiz kesir, bedelli kesir, dağıtıldı mı)]}"""
    try:
        im = (TAKVIM, TAKVIM.stat().st_mtime_ns)
    except OSError:
        return {}
    if not _m["tak"] or _m["tak"][0] != im:
        t: dict = {}
        with open(TAKVIM, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                bz, bl = (float(r[k] or 0) / 100 for k in ("bedelsiz", "bedelli"))
                if bz > 0 or bl > 0:
                    t.setdefault(r["hisse"], []).append((r["tarih"][:10], bz, bl, str(r.get("dagitildi")) == "1"))
        _m["tak"] = (im, t)
    return _m["tak"][1]


def _hesapla(g: str) -> dict:
    d = _oku(g)
    onceki, ot = d.get("onceki") or {}, d.get("onceki_tarih") or {}
    out, olculen = {}, set()
    for h, c in onceki.items():
        s = _son(ot[h]).get(h) if ot.get(h) and ot[h] < g else None
        if s and c and ot[h] >= "2026-11-05":
            olculen.add(h)
            if abs(c / s - 1) > ESIK:
                out[h] = round(c / s, 6)
    for h, l in takvim().items():             # dünkü dosyamız yoksa (PC kapalı) takvimden: kuramsal oran, rüçhan 1 TL
        for t, bz, bl, tamam in l:
            if t == g and tamam and h not in olculen:
                p = _son(ot[h]).get(h) if ot.get(h) else None
                out[h] = round((1 + (bl / p if p else 0)) / (1 + bz + bl), 6)
    return out


def oranlar(g: str) -> dict:
    """{hisse: oran}: yalnız 1'den farklı olanlar. Bitmiş gün diske bir kez yazılır; içinde bulunulan gün her çağrıda dosyadan."""
    if g < ILK:
        return {}
    import datetime as dt
    bugun = dt.date.today().isoformat()
    if g >= bugun:
        n = len(_oku(g).get("onceki") or {})
        if _m["oran"].get(g, (None,))[0] != n:
            _m["oran"][g] = (n, _hesapla(g))
        return _m["oran"][g][1]
    if g not in _m["oran"]:
        if _m["disk"] is None:
            try:
                _m["disk"] = json.loads(ONBELLEK.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                _m["disk"] = {}
        if g not in _m["disk"]:
            _m["disk"][g] = _hesapla(g)
            if "pytest" not in sys.modules and ANLIK == Path("C:/dev/takas-analiz/data/raw/anlik") and _oku(g).get("onceki"):
                try:
                    ONBELLEK.parent.mkdir(parents=True, exist_ok=True)
                    tmp = ONBELLEK.with_suffix(f".{os.getpid()}.tmp")
                    tmp.write_text(json.dumps(dict(sorted(_m["disk"].items())), separators=(",", ":")), encoding="utf-8")
                    os.replace(tmp, ONBELLEK)
                except OSError:
                    pass
        _m["oran"][g] = (-1, _m["disk"][g])
    return _m["oran"][g][1]


def oran(h: str, g: str) -> float:
    return oranlar(g).get(h, 1.0)


def _olay(h: str, a: str, b: str) -> list[tuple]:
    """a < hak günü ≤ b olan sermaye artırımları; `dağıtıldı` henüz işaretlenmemişse (hak günü akşamı) fiyatın bölünmüş olması şart."""
    return [(t, bz, bl) for t, bz, bl, tamam in takvim().get(h, ()) if a < t <= b
            and (tamam or abs(math.log(oran(h, t)) + math.log(1 + bz + bl)) < 0.35 * math.log(1 + bz + bl))]


def _sermaye_mi(h: str, g: str, r: float) -> bool:
    return abs(r - 1) >= SERMAYE or any(t == g for t, *_ in takvim().get(h, ()))


def fiyat_kat(h: str, a: str, b: str) -> float:
    k = 1.0
    for g in gunler():
        if a < g <= b:
            k *= oran(h, g)
    return k


def olcek(h: str, a: str, b: str) -> float:
    k = 1.0
    for g in gunler():
        if a < g <= b:
            r = oran(h, g)
            if r != 1 and _sermaye_mi(h, g, r):
                k *= r
    return k


def lot_kat(h: str, a: str, b: str) -> float:
    k, bilinen = 1.0, set()
    for t, bz, _ in _olay(h, a, b):
        k *= 1 + bz
        bilinen.add(t)
    for g in gunler():                        # takvimde yok ama fiyat bölünmüş: bedelsiz say (160 işlemin 121'i öyle), nabız uyarır
        if a < g <= b and g not in bilinen and oran(h, g) <= 1 - SERMAYE:
            k /= oran(h, g)
    return k


def akd_satir(s: list, k: float) -> list:
    """[kurum, net_lot, maliyet, islem_lot, islem_tl] → yeni pay adedi (TL aynı)."""
    return s if k == 1 else [s[0], s[1] * k, s[2] / k if s[2] else s[2], s[3] * k if s[3] else s[3], *s[4:]]


def takvimsiz(g: str) -> list[str]:
    t = takvim()
    return sorted(h for h, r in oranlar(g).items() if abs(r - 1) >= SERMAYE and not any(x[0] == g for x in t.get(h, ())))


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    for g_ in gunler():
        for h_, r_ in sorted(oranlar(g_).items()):
            print(g_, f"{h_:6} ×{r_:.4f}", "sermaye işlemi" if _sermaye_mi(h_, g_, r_) else f"temettü %{100 * (1 - r_):.2f}",
                  "TAKVİMDE YOK" if h_ in takvimsiz(g_) else "")
