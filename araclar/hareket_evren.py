"""akd30_hareket.py yardımcısı: sirketler.json fiyat dosyasının gerisindeyse listeyi son güne getirir (24.12.2026).

Neden: "Dünün en çok hareket edenleri" listesi sirketler.json'dan okunur; onu ancak tam site yayını yeniler (çoğu akşam bülteninki). Yayın 20:30
zincirinden sonraya kalırsa liste bir gün eski yazılıyordu (23.12 akşamı 22.12 yazıldı). Fiyat dosyası (evren_ohlcv.csv) zincirin başında
zaten tazelenir. Formül PORTAL scripts/hisse.mjs ile aynı: g1 = son kapanış / bir önceki kapanış − 1, yalnız son piyasa gününde işlem görende.
"""
from __future__ import annotations

import datetime as dt
import math
from pathlib import Path

GERI = 60   # takvim günü; dosya hisseye göre sıralı (güne göre değil), o yüzden kuyruğu değil tamamı taranır, eski günler atlanır


def yuvarla(x: float, n: int = 2) -> float:
    """JS Math.round gibi: yarım yukarı (Python round yarımı çifte yuvarlar, sıra değişebilir)."""
    return math.floor(x * 10 ** n + 0.5) / 10 ** n


def son_gunler(evren: Path, bugun: dt.date | None = None) -> dict[str, list[tuple[str, float]]]:
    """evren_ohlcv.csv'nin son günleri: hisse -> [(gün, kapanış)] (güne göre sıralı)."""
    esik = ((bugun or dt.date.today()) - dt.timedelta(days=GERI)).isoformat()
    o: dict[str, list[tuple[str, float]]] = {}
    with evren.open(encoding="utf-8-sig") as f:
        bas = f.readline().strip().split(",")
        t, k, c = bas.index("tarih"), bas.index("hisse"), bas.index("kapanis")
        for s in f:
            if t == 0 and s[:10] < esik:
                continue
            p = s.strip().split(",")
            try:
                o.setdefault(p[k], []).append((p[t], float(p[c])))
            except (ValueError, IndexError):
                continue
    for v in o.values():
        v.sort()
    return o


def son_piyasa_gunu(fiyat: dict[str, list[tuple[str, float]]]) -> str | None:
    """Hisselerin en az yarısının işlem gördüğü son gün (birkaç hisselik kısmi gün sayılmaz)."""
    say: dict[str, int] = {}
    for v in fiyat.values():
        for g, _ in v:
            say[g] = say.get(g, 0) + 1
    return max((g for g, n in say.items() if n >= len(fiyat) / 2), default=None)


def ilerlet(liste: list[dict], evren: Path) -> tuple[list[dict], str | None]:
    """-> (liste, yeni gün). Fiyat dosyası daha yeni değilse liste aynen döner, gün None. Dosya sırası korunur (ön yüzle aynı eşitlik kuralı)."""
    son = max((x["t"] for x in liste if x.get("t")), default="")
    if not evren.exists():
        return liste, None
    fiyat = son_gunler(evren)
    gun = son_piyasa_gunu(fiyat)
    if not gun or gun <= son:
        return liste, None
    o = []
    for x in liste:
        v = [y for y in fiyat.get(x["k"], []) if y[0] <= gun]
        if len(v) < 2 or v[-1][0] != gun or not v[-2][1]:
            o.append({**x, "g1": None})
            continue
        o.append({**x, "t": gun, "c": yuvarla(v[-1][1]), "g1": yuvarla((v[-1][1] / v[-2][1] - 1) * 100)})
    return o, gun
