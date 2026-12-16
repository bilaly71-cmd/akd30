"""Açılış seansı hacmi günlük kaydı (17.12.2026, O9 M4 ardılı).

Neden: L1/L2/L4 girişi 09:56 fiyatı = açılış seansı eşleşmesi (M4, defter C-AKD30-OLCU-1612-0956). O fiyatta kaç lot / kaç TL
eşleştiği kayma modelinin girdisi; Fintables mumlar_1dk_gh yalnız ~12 işlem günü saklıyor → her gün kendi diskimize yazıyoruz.

Ne yazar: data/raw/anlik/<GUN>/acilis_hacim.json (fiyat_1dk.json'un yanında), hisse başına:
  a_fiyat / a_lot / a_tl / a_mum  : 10:00 öncesi mum(lar) = açılış seansı eşleşmesi (09:55 TR = 06:55 UTC mumu)
  d1_fiyat / d1_lot / d1_tl       : 10:00 mumu = sürekli işlemin ilk dakikası
  gun_lot / gun_tl / n_mum         : günün 1 dk mum toplamı (kapanış seansı dahil)
  a_pay                            : a_tl / gun_tl (açılışın gün hacmindeki payı)
Birim: lot = islem_adedi_15_dk_gecikmeli (pay adedi; THYAO 15.12 09:55 = 96.394 lot ≈ 32 M TL), tl = hacim_15_dk_gecikmeli.
"tam": hacim sütunları 15 dk gecikmeli; gün 18:30'dan önce çekildiyse gün toplamı eksik olabilir → tam=false, sonraki koşu tazeler.

Tetik: akd30_gunsonu.tur (canlı döngünün kapanış adımı) arka_baslat() ile ayrı süreçte; bekletmez. Her koşu son ESIK_IS_GUNU
işlem gününde dosyası olmayan ya da tam olmayan günleri doldurur (makine kapalı / anahtar bitmiş günler kendiliğinden kapanır).
Kaynak: Fintables MCP doğrudan uç (C:/dev/PORTAL/bulten/v11/fintables_dogrudan.py; anahtar 7 günde biter, nabız A08 uyarır).
Elle:  python C:/dev/akd30/araclar/acilis_hacim.py            (eksik günleri doldur)
       python C:/dev/akd30/araclar/acilis_hacim.py --gun 2026-12-16 [--kuru]
       python C:/dev/akd30/araclar/acilis_hacim.py --ozet   (diskteki günlerin dağılımı)
Geri alma: akd30_gunsonu.tur'daki arka_baslat çağrısını sil; yazılan dosyalar salt veri, hiçbir hesap okumuyor.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

ARAC = Path(__file__).resolve().parent
AKD = ARAC.parent
KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
ANLIK = KOK / "data/raw/anlik"
AD = "acilis_hacim.json"
LOG = AKD / "logs" / "acilis_hacim.log"
FD_YOL = "C:/dev/PORTAL/bulten/v11"
KAYNAK = "fintables mumlar_1dk_gh"
UTC_FARK = 3                   # TR = UTC+3 (yaz saati yok)
ESIK_IS_GUNU = 10              # geriye bakış: Fintables 1 dk saklaması ~12 işlem günü (16.12 ölçüm), payla 10
BUGUN_EN_ERKEN = dt.time(10, 20)   # 09:55 mumu 15 dk gecikmeli hacimle 10:10'da oturur
TAM_SAAT = dt.time(18, 30)     # 18:10 kapanış + 15 dk gecikme + pay
KIYAS = "XU030"                # endeks: hacim yok, istenmez
AMAC = "AKD30 acilis seansi hacmi gunluk kaydi (kayma modeli girdisi)"


def _tatil() -> set:
    try:
        sys.path.insert(0, str(ARAC))
        from akd30_viop import TATIL
        return {dt.date.fromisoformat(str(t)) if not isinstance(t, dt.date) else t for t in TATIL}
    except Exception:  # noqa: BLE001
        return set()


def is_gunleri(bugun: dt.date, n: int, tatil: set | None = None) -> list[dt.date]:
    """bugün dahil geriye n işlem günü (eskiden yeniye)."""
    tatil = _tatil() if tatil is None else tatil
    out, g = [], bugun
    while len(out) < n:
        if g.weekday() < 5 and g not in tatil:
            out.append(g)
        g -= dt.timedelta(days=1)
    return out[::-1]


def yol(gun: str, anlik: Path = ANLIK) -> Path:
    return anlik / gun / AD


def kodlar(gun: str, anlik: Path = ANLIK) -> list[str]:
    """O günün fiyat_1dk evreni (BIST100, endeks hariç); dosya yoksa en yakın önceki günün evreni."""
    adaylar = sorted((p for p in anlik.glob("*/fiyat_1dk.json") if p.parent.name <= gun), key=lambda p: p.parent.name, reverse=True)
    for p in adaylar:
        try:
            k = sorted(x for x in json.loads(p.read_text(encoding="utf-8")).get("f", {}) if x != KIYAS)
        except Exception:  # noqa: BLE001
            continue
        if len(k) >= 25:
            return k
    return []


def sql(gun: str, kod: list[str]) -> str:
    g = dt.date.fromisoformat(gun)
    u = lambda h, m: f"TIMESTAMP '{dt.datetime.combine(g, dt.time(h, m)) - dt.timedelta(hours=UTC_FARK):%Y-%m-%d %H:%M:%S}'"  # noqa: E731
    once, ilk = f"zaman_utc < {u(10, 0)}", f"zaman_utc = {u(10, 0)}"
    lot, tl = "islem_adedi_15_dk_gecikmeli", "hacim_15_dk_gecikmeli"
    liste = ",".join(f"'{k}'" for k in kod)
    ne = lambda f, kosul, x: f"{f}(CASE WHEN {kosul} THEN {x} END)"  # noqa: E731  (sunucu FILTER kabul etmiyor, 17.12)
    return (f"SELECT kod, {ne('COUNT', once, '1')} AS a_mum, {ne('MAX', once, 'kapanis')} AS a_fiyat, "
            f"{ne('MIN', once, 'kapanis')} AS a_fiyat_min, {ne('SUM', once, lot)} AS a_lot, "
            f"{ne('SUM', once, tl)} AS a_tl, {ne('MAX', ilk, 'kapanis')} AS d1_fiyat, "
            f"{ne('SUM', ilk, lot)} AS d1_lot, {ne('SUM', ilk, tl)} AS d1_tl, "
            f"SUM({lot}) AS gun_lot, SUM({tl}) AS gun_tl, COUNT(*) AS n_mum "
            f"FROM mumlar_1dk_gh WHERE kod = ANY(ARRAY[{liste}]) AND zaman_utc >= {u(9, 0)} AND zaman_utc < {u(19, 0)} "
            f"GROUP BY kod ORDER BY kod LIMIT 300")


def _sayi(x: str):
    x = (x or "").strip()
    if x in ("", "null", "None", "NULL"):
        return None
    try:
        f = float(x)
    except ValueError:
        return x
    return int(f) if f.is_integer() else f


def ayristir(yanit: str) -> list[dict]:
    """veri_sorgula yanıtı (JSON içinde markdown tablo) -> [{kolon: değer}]."""
    try:
        t = json.loads(yanit).get("table") or ""
    except (ValueError, AttributeError):
        t = yanit
    sat = [s.strip().strip("|").split("|") for s in t.splitlines() if s.strip().startswith("|")]
    if len(sat) < 2:
        return []
    bas = [x.strip() for x in sat[0]]
    return [{b: (v.strip() if b == "kod" else _sayi(v)) for b, v in zip(bas, s)} for s in sat[2:]]


def _sorgu(q: str) -> str:
    sys.path.insert(0, FD_YOL)
    import fintables_dogrudan as fd
    for den in range(4):
        try:
            return fd.sorgu(q, AMAC)
        except urllib.error.HTTPError as e:
            if e.code == 429 and den < 3:
                time.sleep(30 * (den + 1))
                continue
            raise
    raise RuntimeError("çekilemedi")


def kayit(gun: str, satirlar: list[dict], simdi: dt.datetime) -> dict:
    h = {}
    for r in satirlar:
        k = r.pop("kod")
        if r.get("a_fiyat_min") == r.get("a_fiyat"):
            r.pop("a_fiyat_min", None)
        for a in ("a_tl", "d1_tl", "gun_tl"):
            if isinstance(r.get(a), float):
                r[a] = round(r[a])
        r["a_pay"] = round(r["a_tl"] / r["gun_tl"], 4) if r.get("a_tl") and r.get("gun_tl") else None
        h[k] = r
    return {"gun": gun, "z": simdi.isoformat(timespec="seconds"), "kaynak": KAYNAK,
            "tam": simdi >= dt.datetime.combine(dt.date.fromisoformat(gun), TAM_SAAT),
            "birim": {"lot": "islem_adedi_15_dk_gecikmeli (pay adedi)", "tl": "hacim_15_dk_gecikmeli"},
            "aciklama": "a_* = 10:00 oncesi mum(lar) = acilis seansi eslesmesi; d1_* = 10:00 mumu; gun_* = gunun 1 dk toplami",
            "h": h}


def yaz(d: dict, anlik: Path = ANLIK) -> Path:
    p = yol(d["gun"], anlik)
    p.parent.mkdir(parents=True, exist_ok=True)
    gecici = p.with_suffix(".tmp")
    gecici.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(gecici, p)
    return p


def gun_cek(gun: str, simdi: dt.datetime | None = None, anlik: Path = ANLIK, kuru: bool = False, sorgu=None) -> str:
    """Tek gün: sorgula + yaz. Döner: tek satır durum."""
    simdi = simdi or dt.datetime.now()
    kod = kodlar(gun, anlik)
    if not kod:
        return f"{gun}: evren yok"
    sat = ayristir((sorgu or _sorgu)(sql(gun, kod)))
    sat = [r for r in sat if r.get("kod")]
    if not sat:
        return f"{gun}: veri yok (saklama dışı ya da tatil)"
    d = kayit(gun, sat, simdi)
    ac = sum(1 for r in d["h"].values() if r.get("a_tl"))
    m = f"{gun}: {len(d['h'])}/{len(kod)} hisse, açılış eşleşmesi {ac}, tam={'evet' if d['tam'] else 'hayır'}"
    if kuru:
        return m + " (kuru)"
    yaz(d, anlik)
    return m


def eksik(simdi: dt.datetime | None = None, anlik: Path = ANLIK, n: int = ESIK_IS_GUNU, tatil: set | None = None) -> list[str]:
    """Son n işlem gününde dosyası olmayan ya da tam olmayan günler (bugün yalnız BUGUN_EN_ERKEN sonrası)."""
    simdi = simdi or dt.datetime.now()
    out = []
    for g in is_gunleri(simdi.date(), n, tatil):
        if g == simdi.date() and simdi.time() < BUGUN_EN_ERKEN:
            continue
        p = yol(g.isoformat(), anlik)
        try:
            tam = json.loads(p.read_text(encoding="utf-8")).get("tam") if p.exists() else None
        except Exception:  # noqa: BLE001
            tam = None
        if not tam:
            out.append(g.isoformat())
    return out


def doldur(simdi: dt.datetime | None = None, anlik: Path = ANLIK, sorgu=None) -> str:
    simdi = simdi or dt.datetime.now()
    gunler = eksik(simdi, anlik)
    if not gunler:
        return "açılış hacmi: eksik gün yok"
    m = []
    for g in gunler:
        try:
            m.append(gun_cek(g, simdi, anlik, sorgu=sorgu))
        except Exception as e:  # noqa: BLE001
            m.append(f"{g}: {type(e).__name__}: {str(e)[:120]}")
            if "TOKEN" in str(e):
                break   # anahtar yoksa diğer günler de düşer; nabız A08 zaten uyarır
    return "açılış hacmi | " + " | ".join(m)


def arka_baslat() -> str:
    """Gün sonu kancası: ayrı süreçte doldur (canlı turu bekletmez). Hata fırlatmaz."""
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        f = open(LOG, "a", encoding="utf-8")   # noqa: SIM115 (alt süreç kapanana kadar açık kalır)
        bayrak = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == "nt" else 0
        subprocess.Popen([sys.executable, str(Path(__file__).resolve())], stdout=f, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, cwd=str(AKD), creationflags=bayrak)
        return "açılış hacmi arka planda"
    except Exception as e:  # noqa: BLE001
        return f"açılış hacmi {type(e).__name__}"


def ozet(anlik: Path = ANLIK) -> str:
    sat = []
    for p in sorted(anlik.glob(f"*/{AD}")):
        d = json.loads(p.read_text(encoding="utf-8"))
        tl = sorted(r["a_tl"] for r in d["h"].values() if r.get("a_tl"))
        pay = sorted(r["a_pay"] for r in d["h"].values() if r.get("a_pay"))
        q = lambda a, x: a[min(len(a) - 1, int(x * len(a)))] if a else None  # noqa: E731
        sat.append(f"{d['gun']} tam={'E' if d['tam'] else 'H'} n={len(d['h'])} eşleşme={len(tl)} "
                   f"açılış TL p10 {q(tl, .1):,} p50 {q(tl, .5):,} · pay p50 %{(q(pay, .5) or 0) * 100:.2f}")
    return "\n".join(sat) or "kayıt yok"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    arg = sys.argv[1:]
    if "--ozet" in arg:
        print(ozet())
    elif "--gun" in arg:
        print(gun_cek(arg[arg.index("--gun") + 1], kuru="--kuru" in arg))
    else:
        print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {doldur()}", flush=True)
