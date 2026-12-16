"""BIST30 gün içi AKD kartı: anlik kayıtlarından hisse başına ilk 5 net alıcı / ilk 5 net satıcı (TL).

Kaynak: data/raw/anlik/<GUN>/hisse_<KOD>.json (`python -m takas_radar anlik KOD... --tazele 0` yazar; Fintables
işlem ekranı önbelleği, kredisiz). Net TL = net lot × kurumun ortalama işlem fiyatı ("mal"; yoksa net maliyet),
akd30_pano.py ile aynı tanım. Hisse hacmi = kurum işlem TL toplamı / 2 (her işlemin alıcı + satıcı tarafı var).
Fiyat (opsiyonel): data/raw/akd30_pano/anlik_fiyat.json {"zaman": "...", "fiyat": {KOD: {"son_fiyat": x, "degisim": y}}}
(Fintables MCP hisse_senetleri.son_fiyat / gunici_getiri; Claude oturumu yazar). Yoksa null.

Çıktı: data/raw/akd30_pano/anlik.json, anlik_ozet.json
Kullanım: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_anlik.py [KOD ...] [--gun YYYY-MM-DD]
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
sys.path.insert(0, str(KOK))
from takas_radar.kurum_adi import kisa_ad, kisa_ad30  # noqa: E402

try:
    import evren  # noqa: E402  A20: BIST30 tek kaynak (araclar/evren.py)
except ModuleNotFoundError:   # dosya yoluyla yüklenince araclar/ sys.path'te olmayabilir
    sys.path.insert(0, str(Path(__file__).resolve().parent)); import evren  # noqa: E402,E702

BIST30 = list(evren.BIST30)
ANLIK = KOK / "data/raw/anlik"
CIKTI = KOK / "data/raw/akd30_pano"


def ad(kod: str) -> str:
    return kisa_ad30(kod)


def net_tl(s: dict) -> float:
    fiyat = s.get("mal") or s.get("net_mal") or 0
    return s["net_lot"] * fiyat


def main(kodlar: list[str], gun: str) -> None:
    gdir = ANLIK / gun
    fyol = CIKTI / "anlik_fiyat.json"
    fiyat = json.loads(fyol.read_text(encoding="utf-8")).get("fiyat", {}) if fyol.exists() else {}
    satirlar, ozet, eksik = [], [], []
    for k in kodlar:
        yol = gdir / f"hisse_{k}.json"
        kayit = json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else None
        if kayit and kayit.get("veri_gunu") not in (None, gun):
            kayit = None   # eski günün verisi: bugün sayılmaz
        f = fiyat.get(k) or {}
        if not kayit or not kayit.get("satirlar"):
            eksik.append(k)
            ozet.append({"hisse": k, "gun": gun, "saat": None, "son_fiyat": f.get("son_fiyat"), "degisim": f.get("degisim"),
                         "hacim_tl": None, "veri": "yok"})
            continue
        saat = dt.datetime.fromisoformat(kayit["okuma"]).strftime("%H:%M")
        sat = kayit["satirlar"]
        hacim = sum(s.get("hacim") or 0 for s in sat) / 2
        mlb = sum(net_tl(s) for s in sat if s["kurum"] == "MLB")   # BofA net (sayfada sıralama)
        ozet.append({"hisse": k, "gun": gun, "saat": saat, "son_fiyat": f.get("son_fiyat"), "degisim": f.get("degisim"),
                     "hacim_tl": round(hacim) if hacim else None, "veri": "var", "mlb_net_tl": round(mlb)})
        tl = [(s, net_tl(s)) for s in sat]
        alici = sorted([t for t in tl if t[1] > 0], key=lambda t: -t[1])[:5]
        satici = sorted([t for t in tl if t[1] < 0], key=lambda t: t[1])[:5]
        for taraf, liste in (("alici", alici), ("satici", satici)):
            for i, (s, v) in enumerate(liste, 1):
                satirlar.append({"hisse": k, "gun": gun, "saat": saat, "taraf": taraf, "sira": i, "kurum": s["kurum"],
                                 "kurum_adi": ad(s["kurum"]), "net_tl": round(v), "net_lot": int(s["net_lot"]),
                                 "pay": round(abs(v) / hacim * 100, 1) if hacim else None})
    CIKTI.mkdir(parents=True, exist_ok=True)
    for ad_, rows in (("anlik", satirlar), ("anlik_ozet", ozet)):
        (CIKTI / f"{ad_}.json").write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"anlik {len(satirlar)} satır | ozet {len(ozet)} | veri var {len(ozet) - len(eksik)} | yok {eksik}")


if __name__ == "__main__":
    arg = sys.argv[1:]
    gun = dt.date.today().isoformat()
    if "--gun" in arg:
        i = arg.index("--gun"); gun = arg[i + 1]; del arg[i:i + 2]
    main([a.upper() for a in arg] or BIST30, gun)
