"""akd30_fiyat.json'daki eksik günlük kapanışları canlı döngünün 1 dk fiyat kayıtlarından doldurur (tur6, 05.11.2026).

Sorun: akd30_pano.py (10 gün paneli) yalnız akd30_fiyat.json'daki günleri kullanır; dosya elle (Claude oturumu)
doldurulduğu için 30.10'dan sonra pano donmuştu. Kaynak: TAKAS_KOK/data/raw/anlik/<GUN>/fiyat_1dk.json
(akd30_canli yazar; Fintables udf 1 dk). Kapanış önceliği:
  1) o günün 1 dk serisinin 18:15'e kadarki son değeri, kapanış müzayedesi kayıtlıysa (son dakika ≥ 18:05)
  2) değilse ertesi işlem gününün dosyasındaki "onceki" (onceki_tarih == gün ise)
  24.12: "onceki" temettü/bölünme gününde DÜZELTİLMİŞ gelir (TCELL 08.12: 81,55 yerine 77,55); dosya ham kapanış tutar, düzeltme hak_orani'nda.
Var olan değer DEĞİŞMEZ (yalnız eksik gün eklenir). Hafta sonu / dosyasız gün atlanır.

Kullanım: <python> C:/dev/akd30/araclar/akd30_fiyat_doldur.py   (aksam.cmd, akd30_pano.py'den önce)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]
KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
FIYAT = AKD / "araclar" / "akd30_fiyat.json"
ANLIK = KOK / "data" / "raw" / "anlik"
SON_DK = "18:15"


def _oku(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def kapanislar(anlik_kok: Path) -> dict[str, dict[str, float]]:
    """{sembol: {gun: kapanış}} — anlik/<gun>/fiyat_1dk.json dosyalarından."""
    dosyalar = sorted(p for p in anlik_kok.glob("*/fiyat_1dk.json") if len(p.parent.name) == 10)
    out: dict[str, dict[str, float]] = {}
    kesin: set = set()
    for p in dosyalar:
        d = _oku(p)
        if not isinstance(d, dict):
            continue
        gun = p.parent.name
        for s, seri in (d.get("f") or {}).items():   # 2) gün içi son değer
            if not isinstance(seri, dict):
                continue
            dk = [t for t in seri if t <= SON_DK]
            if dk:
                if max(dk) >= "18:05":
                    kesin.add((s, gun)); out.setdefault(s, {})[gun] = float(seri[max(dk)])
                out.setdefault(s, {}).setdefault(gun, float(seri[max(dk)]))
        ot = d.get("onceki_tarih") or {}
        for s, v in (d.get("onceki") or {}).items():   # 1) resmi önceki kapanış (üstüne yazar: daha güvenilir)
            g = ot.get(s) if isinstance(ot, dict) else None
            if g and isinstance(v, (int, float)) and v > 0 and (s, g) not in kesin:
                out.setdefault(s, {})[g] = float(v)
    return out


def _donem_kodlari() -> list[str]:
    try:
        import evren
    except ModuleNotFoundError:
        sys.path.insert(0, str(Path(__file__).resolve().parent)); import evren  # noqa: E702
    return sorted({k for d in evren.DONEMLER for k in d[3]})


def doldur(fiyat: dict, kap: dict, yeni: list[str] | None = None) -> list[str]:
    """Eksik (sembol, gün) çiftlerini ekler; fiyat dosyasındaki semboller + evren tablosundaki bütün dönemlerin kodları
    (23.12: dönem başında giren hisse dosyada yoktu, pano KeyError ile düşerdi). Eklenen günleri döner."""
    eklenen: set[str] = set()
    for s in (yeni if yeni is not None else _donem_kodlari()):
        if s not in fiyat and kap.get(s):
            fiyat[s] = {}
    for s, gunler in fiyat.items():
        for g, v in (kap.get(s) or {}).items():
            if g not in gunler:
                gunler[g] = round(v, 4)
                eklenen.add(g)
        fiyat[s] = dict(sorted(gunler.items()))
    return sorted(eklenen)


def main() -> int:
    fiyat = _oku(FIYAT)
    if not isinstance(fiyat, dict) or "XU030" not in fiyat:
        print("akd30_fiyat_doldur: fiyat dosyası yok/bozuk:", FIYAT)
        return 1
    eklenen = doldur(fiyat, kapanislar(ANLIK))
    if not eklenen:
        print("akd30_fiyat_doldur: eksik gün yok")
        return 0
    eksik = [s for s in fiyat if eklenen[-1] not in fiyat[s]]
    tmp = FIYAT.with_suffix(".tmp")
    tmp.write_text(json.dumps(fiyat, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FIYAT)
    print("akd30_fiyat_doldur: eklenen günler", ",".join(eklenen), "| son günde eksik sembol:", eksik or "yok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
