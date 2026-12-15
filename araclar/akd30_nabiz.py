"""AKD30 modül nabzı (15.12.2026): sessiz bozulmayı gün içinde yakalar.

Neden: 03-15.12 sinyal motoru 12 gün "sinyal +0" yazıp çalışır göründü (durum son_m=1080 ileri atlamıştı), kurum
profili 13 gün her sabah HATA verdi. İkisi de dosya "taze" göründüğü için fark edilmedi: smot.json her dakika yazılıyordu.
Bu yüzden kontroller ANLAMSAL: durumun saatle uyumu, üretim tarihi, log'da tekrar eden hata imzası.
Çıktı veri/nabiz.json (8a7f9de'den beri portal gövdesinde `nabiz`, sayfada çip); uyarı kodu başına günde bir Telegram (akd30_canli._uyar).
Geri alma: akd30_canli.tur içindeki 'nabiz' try bloğunu sil; başka yere yazmaz.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

AKD = Path(__file__).resolve().parent.parent
PANO = Path("C:/dev/takas-analiz/data/raw/akd30_pano")
CIKTI = AKD / "veri" / "nabiz.json"
SEANS = (dt.time(10, 20), dt.time(17, 55))      # sinyal motorunun gerçek çalışma penceresi
SINYAL_GEC_DK = 12                              # son_m şimdiden bu kadar geri kalırsa "durmuş"
PROFIL_GUN = 4                                  # üretim (uretim) yaşı, takvim günü: profil üreticisi ölürse
PROFIL_VERI_IS_GUNU = 1                         # 16.12 A03: profil veri günü (tarih = akd.csv son günü) bugünden en çok 1 işlem günü geride
#   (akd.csv akşam 20:30'da D-1'i ekler; seans içinde tarih = D-1 normal). 02-14.12'de akd.csv değişmedi, uretim 4 gün eşiğini bekledi.
DOSYA_GEC_DK = 8                                # 16.12 A03 (25 -> 8): nabız turun İÇİNDE, yazımlardan SONRA koşar (akd30_canli.tur); bayatlık =
#   modül 8 dk üst üste yazmadı. Döngü ölü/devirdeyken nabız hiç koşmaz (o durum ayrı iş). 10 seans geriye oynatma: tur aralığı p50 1, p95 3,
#   max 14 dk; 8 dk eşikte yanlış alarm 0 (25 dk'da da 0). Geri alma: 25.


def _tatil() -> set:
    """BIST resmî tatilleri (akd30_viop.TATIL, 2026-2027); okunamazsa boş küme (tatil ertesi en çok bir yanlış uyarı)."""
    try:
        from akd30_viop import TATIL
        return set(TATIL)
    except Exception:  # noqa: BLE001
        return set()


def is_gunu_fark(eski: dt.date, bugun: dt.date, tatil: set | None = None) -> int:
    """eski'den sonra bugüne kadar (bugün dahil) kaç işlem günü geçti. Hafta sonu ve resmî tatil sayılmaz."""
    tatil = _tatil() if tatil is None else tatil
    n, g = 0, eski + dt.timedelta(days=1)
    while g <= bugun:
        n += g.weekday() < 5 and g not in tatil
        g += dt.timedelta(days=1)
    return n


def _oku(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def kontrol(simdi: dt.datetime | None = None, pano: Path = PANO, veri: Path = AKD / "veri", log_son: list[str] | None = None) -> list[dict]:
    """Bozuk bulunanları döndürür: [{kod, ne, ayrinti}]. Boş liste = sağlıklı."""
    simdi = simdi or dt.datetime.now()
    sorun: list[dict] = []
    seansta = simdi.weekday() < 5 and SEANS[0] <= simdi.time() <= SEANS[1]
    dk = simdi.hour * 60 + simdi.minute
    if seansta:
        d = _oku(veri / "sinyal_durum.json")
        if d is not None and d.get("gun") == simdi.date().isoformat():
            son = int(d.get("son_m", 0))
            if son > dk + 1:
                sorun.append({"kod": "sinyal_ileri", "ne": "sinyal durumu saatten ileride",
                              "ayrinti": f"son_m {son // 60:02d}:{son % 60:02d} > şimdi {simdi:%H:%M} (03-15.12 hatası)"})
            elif dk - son > SINYAL_GEC_DK and dk - (10 * 60 + 14) > SINYAL_GEC_DK:
                sorun.append({"kod": "sinyal_geri", "ne": "sinyal motoru ilerlemiyor",
                              "ayrinti": f"son_m {son // 60:02d}:{son % 60:02d}, şimdi {simdi:%H:%M}"})
        for ad in ("anlik.json", "alarmlar.json", "smot.json"):
            p = pano / ad
            if p.exists() and (simdi.timestamp() - p.stat().st_mtime) / 60 > DOSYA_GEC_DK:
                sorun.append({"kod": f"bayat_{ad}", "ne": f"{ad} güncellenmiyor",
                              "ayrinti": f"son yazım {dt.datetime.fromtimestamp(p.stat().st_mtime):%H:%M}"})
    pf = _oku(pano / "kurum_profil.json")
    if pf and pf.get("uretim"):
        try:
            yas = (simdi - dt.datetime.fromisoformat(pf["uretim"])).days
            if yas > PROFIL_GUN:
                sorun.append({"kod": "profil_bayat", "ne": "kurum profili bayat", "ayrinti": f"üretim {pf['uretim'][:10]} ({yas} gün)"})
        except ValueError:
            pass
    if seansta and pf and pf.get("tarih"):   # 16.12 A03: veri günü; seans penceresinde (10:20+), ilk turdaki arka plan yeniden üretimi bitmiş olur
        try:
            fark = is_gunu_fark(dt.date.fromisoformat(str(pf["tarih"])[:10]), simdi.date())
            if fark > PROFIL_VERI_IS_GUNU:
                sorun.append({"kod": "profil_veri_bayat", "ne": "kurum profili verisi eski",
                              "ayrinti": f"veri günü {str(pf['tarih'])[:10]} ({fark} işlem günü geride; akd.csv akşam çekimi?)"})
        except ValueError:
            pass
    for s in log_son or []:   # son 30 dk tekrar eden hata imzası: "kurum_profil: HATA", "sinyal OverflowError" vb.
        if s[:1] == "[" and s[3:4] == ":":   # eski satır (kod düzeltilmeden önceki) uyarı vermesin
            try:
                if not 0 <= dk - (int(s[1:3]) * 60 + int(s[4:6])) <= 30:
                    continue
            except ValueError:
                continue
        for imza in ("kurum_profil: HATA", "sinyal OverflowError", "sinyal KeyError", "sinyal ValueError"):
            if imza in s and not any(x["kod"] == f"log_{imza}" for x in sorun):
                sorun.append({"kod": f"log_{imza}", "ne": "log'da hata imzası", "ayrinti": imza})
    return sorun


def tur(an: str, log_yol: Path | None = None, uyar=None, simdi: dt.datetime | None = None, cikti: Path = CIKTI, **kw) -> str:
    """akd30_canli turu: kontrol et, nabiz.json yaz, yeni sorunu (kod+gün) bir kez uyar. Tek satır özet döner."""
    simdi = simdi or dt.datetime.now()
    son: list[str] = []
    if log_yol and log_yol.exists():
        try:
            with log_yol.open("rb") as f:
                f.seek(0, 2); n = f.tell(); f.seek(max(0, n - 40000))
                son = f.read().decode("utf-8", "replace").splitlines()[-120:]
        except OSError:
            pass
    sorun = kontrol(simdi, log_son=son, **kw)
    eski = _oku(cikti) or {}
    gun = simdi.date().isoformat()
    uyarildi = set(eski.get("uyarildi", [])) if eski.get("gun") == gun else set()
    for s in sorun:
        if s["kod"] not in uyarildi:
            uyarildi.add(s["kod"])
            if uyar:
                uyar(f"nabız: {s['ne']} ({s['ayrinti']})")
    cikti.write_text(json.dumps({"gun": gun, "an": an, "sorun": sorun, "uyarildi": sorted(uyarildi)}, ensure_ascii=False), encoding="utf-8")
    return f"nabız {'✓' if not sorun else str(len(sorun)) + ' sorun'}"
