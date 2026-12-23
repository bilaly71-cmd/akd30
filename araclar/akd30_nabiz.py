"""AKD30 modül nabzı (15.12.2026): sessiz bozulmayı gün içinde yakalar.

Neden: 03-15.12 sinyal motoru 12 gün "sinyal +0" yazıp çalışır göründü (durum son_m=1080 ileri atlamıştı), kurum
profili 13 gün her sabah HATA verdi. İkisi de dosya "taze" göründüğü için fark edilmedi: smot.json her dakika yazılıyordu.
Bu yüzden kontroller ANLAMSAL: durumun saatle uyumu, üretim tarihi, log'da tekrar eden hata imzası.
Çıktı veri/nabiz.json (8a7f9de'den beri portal gövdesinde `nabiz`, sayfada çip); uyarı kodu başına günde bir Telegram (akd30_canli._uyar;
gönderilemezse en az UYARI_ARALIK_SN sonraki turda yeniden, günde en çok UYARI_DENEME deneme).
Geri alma: akd30_canli.tur içindeki 'nabiz' try bloğunu sil; başka yere yazmaz.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import time
import sys
from pathlib import Path

try:
    import evren   # A20: BIST30 tek kaynak; dönem sonu geçince günde bir uyarı
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parent)); import evren  # noqa: E702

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

# 16.12 P2 (W6). 10/29 seans geriye oynatma ve kapsam: _notlar/akd30/uygulama_O3/W6_nabiz_p2.md. Hepsi döngünün İÇİNDE koşar:
# döngü ölüyken/devirdeyken hiçbiri koşmaz (dış bekçi değil).
# A04 genel modül imzası: canli.tur her modül hatasını " | <modül> <HataAdı>" diye satıra yazıp yutar. Aynı modül son 30 dk'da kod hatasıyla
#   >=3 (ağ sınıfı >=10) kez görünürse uyarı. portal ağ hataları B01'in. Geri alma: IMZA_ESIK = AG_ESIK = 10**6.
IMZA = re.compile(r" \| ([^\W\d]\w*):? ([A-Z][A-Za-z]*(?:Error|Exception|Exit)|HTTP \d{3})\b")
AG_HATA = frozenset({"URLError", "TimeoutError", "ConnectionError", "ConnectionResetError", "ConnectionRefusedError",
                     "ConnectionAbortedError", "RemoteDisconnected", "IncompleteRead", "SSLError"})
IMZA_DK, IMZA_ESIK, AG_ESIK = 30, 3, 10
# A08 Fintables anahtarı: fintables_dogrudan.TOKEN (C:/dev/PORTAL/bulten/v11/fintables_dogrudan.py:28-29), ömür 168 sa; yalnız alinma +
#   expires_in okunur. Bitince ta_bolge 5m/15m sessizce Yahoo'ya düşer (tamotor/tvsiz.py:77-84 yalnız loga yazıyordu). Geri alma: ANAHTAR_SA = -1e9.
ANAHTAR = Path.home() / ".fintables_mcp" / "token.json"
ANAHTAR_SA = 24
ANAHTAR_YENILE = r"python C:\dev\PORTAL\bulten\v11\fintables_dogrudan.py giris"
# B01 site geride: akd30_portal.gonder başarıda veri/portal_son.json'a damga yazar. Seans içinde son başarı > 8 dk önce VE önceki İKİ turun
#   POST'u da başarısızsa (damga < iki önceki nabız zamanı) uyarı. Tek başarısız tur + devir/ağ boşluğu toparlanma anında uyarı vermesin diye.
SITE_GEC_DK = 8
# B03 içerik donması: data/raw/anlik/<GUN>/seri/ son 3 dosya (3 tur, 10:05-18:00) içerikçe özdeşse "icerik_donuk". Durumsuz: dosyaların
#   kendisi karşılaştırılır, ek durum dosyası yok. Geri alma: DONMA_TUR = 10**6.
DONMA = (10 * 60 + 5, 18 * 60)
DONMA_TUR = 3
# O6 W6 (16.12.2026): uyarı yalnız Telegram'a GİTTİYSE 'uyarildi'ya girer; gitmeyen kod sonraki turda yeniden denenir, kod başına
#   günde en çok UYARI_DENEME başarısız deneme (ağ kesintisinde tur başına mesaj yağmuru olmasın). Geri alma: UYARI_DENEME = 1.
UYARI_DENEME = 3
# Denemeler arası en az UYARI_ARALIK_SN (tur p50 1 dk: aralıksız 3 deneme ~3 dk'lık DNS kopmasına sığardı). Aralık dolmadan gelen turda
#   o kod denenmez, hakkı yanmaz; 3 deneme >= 10 dk'ya yayılır. Geri alma: UYARI_ARALIK_SN = 0.
UYARI_ARALIK_SN = 300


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


_BOZUK: dict[str, str] = {}   # 23.12: okunamayan dosya "sorun yok" sayılıyordu; kontrol() bunları da sorun olarak döner


def _oku(p: Path):
    for den in (0, 1):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None                  # henüz üretilmedi: arıza değil
        except Exception as e:  # noqa: BLE001
            if den:
                _BOZUK[p.name] = type(e).__name__
                return None
            time.sleep(0.2)              # tam yazılırken okunmuş olabilir


def _takvim(simdi: dt.datetime) -> list[dict]:
    """Bilanço takvimi: okunamazsa istisna (kontrol 'nabiz_takvim' yazar); biten çeyrekten 60 gün sonra hâlâ sütunu yoksa bayat."""
    import bilanco_takvim as bt
    g = simdi.date() - dt.timedelta(days=60)
    q = (g.month - 1) // 3               # g'den önce tamamlanmış son çeyrek
    bek = f"{g.year}Q{q}" if q else f"{g.year - 1}Q4"
    son = max(bt.oku()[0], default="yok")
    if son != "yok" and son >= bek:
        return []
    return [{"kod": "bilanco_takvim_eski", "ne": "bilanço takvimi geride",
             "ayrinti": f"son çeyrek {son}, beklenen {bek}; python C:\\dev\\akd30\\araclar\\bilanco_tazele.py"}]


def seri_donuk(sd: Path, n: int = DONMA_TUR) -> list[str] | None:
    """B03: seri/ klasöründeki son n dosya (HHMM.json, hepsi DONMA penceresinde) içerikçe özdeşse adlarını döndürür."""
    try:
        ad = sorted(a for a in os.listdir(sd) if len(a) == 9 and a.endswith(".json") and a[:4].isdigit())[-n:]
    except OSError:
        return None
    if len(ad) < n or not all(DONMA[0] <= int(a[:2]) * 60 + int(a[2:4]) <= DONMA[1] for a in ad):
        return None
    ozet = set()
    for a in ad:
        try:   # sıralama farkı donmayı gizlemesin: kanonik JSON özeti
            ozet.add(hashlib.sha1(json.dumps(json.loads((sd / a).read_text(encoding="utf-8")), sort_keys=True).encode()).hexdigest())
        except (OSError, ValueError):
            return None
    return ad if len(ozet) == 1 else None


def _log_imza(log_son: list[str], dk: int) -> list[dict]:
    """A04 + eski kurum_profil imzası. Eski satır (30 dk'dan eski ya da saatsiz satırda genel imza) sayılmaz."""
    out, say = [], {}
    for s in log_son:
        zamanli = s[:1] == "[" and s[3:4] == ":"
        if zamanli:   # eski satır (kod düzeltilmeden önceki) uyarı vermesin
            try:
                if not 0 <= dk - (int(s[1:3]) * 60 + int(s[4:6])) <= IMZA_DK:
                    continue
            except ValueError:
                continue
        if "kurum_profil: HATA" in s and not out:   # profil günde bir üretilir: tek görülme yeter (15.12'den beri)
            out.append({"kod": "log_kurum_profil: HATA", "ne": "log'da hata imzası", "ayrinti": "kurum_profil: HATA"})
        if not zamanli:
            continue
        for m in IMZA.finditer(s):
            mod, hata = m.group(1), m.group(2)
            ag = hata in AG_HATA
            if ag and mod == "portal":
                continue   # portal ağ hatası: A09 bir kez yeniden dener, kalıcısı B01 site_geride
            k = say.setdefault(mod, [0, 0, "", ""])   # kod hatası, ağ hatası, son kod hatası, son ağ hatası
            k[1 if ag else 0] += 1
            k[3 if ag else 2] = hata
    for mod, (n_kod, n_ag, h_kod, h_ag) in say.items():
        if n_kod >= IMZA_ESIK or n_ag >= AG_ESIK:
            h, n = (h_kod, n_kod) if n_kod >= IMZA_ESIK else (h_ag, n_ag)
            out.append({"kod": f"log_{mod}", "ne": "log'da tekrar eden modül hatası", "ayrinti": f"{mod} {h} ×{n}/{IMZA_DK} dk"})
    return out


def _anahtar(yol: Path, simdi: dt.datetime) -> list[dict]:
    """A08: Fintables anahtarı bitişe <= ANAHTAR_SA saat ya da okunamıyor."""
    k = _oku(yol)
    try:
        bitis = float(k["alinma"]) + float(k["expires_in"])
    except (TypeError, KeyError, ValueError):
        return [{"kod": "fintables_anahtar", "ne": "Fintables anahtarı okunamadı",
                 "ayrinti": f"{yol} yok/bozuk; 5m/15m bölgeleri Yahoo'ya düşer; yenile: {ANAHTAR_YENILE}"}]
    kalan = (bitis - simdi.timestamp()) / 3600
    if kalan > ANAHTAR_SA:
        return []
    return [{"kod": "fintables_anahtar", "ne": "Fintables anahtarı " + ("bitiyor" if kalan > 0 else "bitti"),
             "ayrinti": f"bitiş {dt.datetime.fromtimestamp(bitis):%d.%m %H:%M} ({max(kalan, 0):.0f} sa kaldı); "
                        f"5m/15m bölgeleri Yahoo'ya düşer; yenile: {ANAHTAR_YENILE}"}]


def _acilis(anlik: Path, simdi: dt.datetime) -> list[dict]:
    """17.12 açılış hacmi kaydı: önceki işlem günü canlı döngü koştu (fiyat_1dk.json var) ama acilis_hacim.json yazılmadı.
    Fintables 1 dk ~12 işlem günü saklar; elle doldurma o pencerede kayıpsız. Geri alma: ("acilis", ...) satırını sil."""
    tatil, g = _tatil(), simdi.date() - dt.timedelta(days=1)
    while g.weekday() >= 5 or g in tatil:
        g -= dt.timedelta(days=1)
    gd = anlik / g.isoformat()
    if not (gd / "fiyat_1dk.json").exists() or (gd / "acilis_hacim.json").exists():
        return []
    return [{"kod": "acilis_hacim_eksik", "ne": "açılış hacmi kaydı eksik",
             "ayrinti": f"{g:%d.%m} yazılmadı (Fintables anahtarı?); doldur: python C:\\dev\\akd30\\araclar\\acilis_hacim.py"}]


def _site(veri: Path, simdi: dt.datetime, iki_onceki_t: float | None) -> list[dict]:
    """B01: son başarılı portal POST'u > SITE_GEC_DK önce ve iki önceki nabızdan beri hiç başarı yok."""
    ps = _oku(veri / "portal_son.json")
    try:
        pt = float(ps["t"])
    except (TypeError, KeyError, ValueError):
        return []   # damga yok: ilk başarıya kadar bakılamaz (rapor: kapsam)
    geri = (simdi.timestamp() - pt) / 60
    if iki_onceki_t is None or pt >= iki_onceki_t or geri <= SITE_GEC_DK:
        return []
    return [{"kod": "site_geride", "ne": "site geride (portal yazılamıyor)",
             "ayrinti": f"son başarılı POST {dt.datetime.fromtimestamp(pt):%H:%M} ({geri:.0f} dk); son iki tur yollayamadı"}]


def kontrol(simdi: dt.datetime | None = None, pano: Path = PANO, veri: Path = AKD / "veri", log_son: list[str] | None = None,
            anahtar: Path | None = None, iki_onceki_t: float | None = None) -> list[dict]:
    """Bozuk bulunanları döndürür: [{kod, ne, ayrinti}]. Boş liste = sağlıklı.
    anahtar: A08 için token yolu (None = bakma). iki_onceki_t: B01 için iki tur önceki nabızın epoch'u (tur verir)."""
    simdi = simdi or dt.datetime.now()
    _BOZUK.clear()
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
        for ad in ("piyasa.json", "yakin.json"):      # 23.12: içi dünden kalan dosya yeni görünmesin (dosya saati değil, veri günü)
            d = _oku(pano / ad) if (pano / ad).exists() else None
            if d and d.get("gun") != simdi.date().isoformat():
                sorun.append({"kod": f"eski_{ad}", "ne": f"{ad} dünden kalmış", "ayrinti": f"veri günü {d.get('gun') or 'yazılmamış'}"})
        yr, xg = _oku(pano / "yorum.json") if (pano / "yorum.json").exists() else None, _oku(pano / "xu030.json") if (pano / "xu030.json").exists() else None
        if yr and xg and yr[0].get("gun") and yr[0]["gun"] < max(r["gun"] for r in xg):
            sorun.append({"kod": "yorum_eski", "ne": "pano yorumu geride", "ayrinti": f"yorum {yr[0]['gun']}, veri {max(r['gun'] for r in xg)}"})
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
    # 16.12 P2: her kontrol ayrı korunur; biri çökerse diğerleri koşar, çöküş de sessiz kalmaz (nabiz_<ad>)
    pencere = simdi.weekday() < 5 and DONMA[0] <= dk <= DONMA[1]
    for ad, f in (("log", lambda: _log_imza(log_son or [], dk)),
                  ("anahtar", lambda: _anahtar(anahtar, simdi) if anahtar is not None else []),
                  ("site", lambda: _site(veri, simdi, iki_onceki_t) if seansta else []),
                  ("seri", lambda: _donuk(pano.parent / "anlik" / simdi.date().isoformat() / "seri") if pencere else []),
                  ("acilis", lambda: _acilis(pano.parent / "anlik", simdi) if seansta else []),
                  ("takvim", lambda: _takvim(simdi)),
                  ("evren", lambda: [{"kod": "evren_donem", "ne": "BIST30 evreni yeni dönemde doğrulanmadı",
                                      "ayrinti": f"tablo {evren.TABLO_SON}'de bitiyor; araclar/evren.py DONEMLER'e yeni dönemi ekle"}]
                   if evren.donem_gecti(simdi) else [])):
        try:
            sorun += f()
        except Exception as e:  # noqa: BLE001
            sorun.append({"kod": f"nabiz_{ad}", "ne": "nabız kontrolü çöktü", "ayrinti": f"{ad} {type(e).__name__}"})
    sorun += [{"kod": f"bozuk_{ad}", "ne": "bekçi dosyayı okuyamadı", "ayrinti": f"{ad} {h}"}
              for ad, h in sorted(_BOZUK.items()) if anahtar is None or ad != Path(anahtar).name]   # anahtarın kendi uyarısı var
    if pano == PANO:
        try:   # 24.12: fiyat bölünmüş ama sermaye takviminde satır yoksa lot düzeltmesi varsayımla yapılır, bir kez uyar
            import hak_orani
            sorun += [{"kod": f"bolunme_{h}", "ne": f"{h} bölünmüş görünüyor, sermaye takviminde yok", "ayrinti": "takas-analiz araclar/sermaye_tazele.py koşulmalı"}
                      for h in hak_orani.takvimsiz(simdi.date().isoformat())]
        except Exception:  # noqa: BLE001  (nabız turu durdurmaz)
            pass
    return sorun


def _donuk(sd: Path) -> list[dict]:
    ad = seri_donuk(sd)
    if not ad:
        return []
    return [{"kod": "icerik_donuk", "ne": "AKD verisi donmuş (seri içeriği değişmiyor)",
             "ayrinti": f"seri {ad[0][:2]}:{ad[0][2:4]}-{ad[-1][:2]}:{ad[-1][2:4]} {len(ad)} tur özdeş; Fintables aynı veriyi mi döndürüyor?"}]


def tur(an: str, log_yol: Path | None = None, uyar=None, simdi: dt.datetime | None = None, cikti: Path = CIKTI,
        anahtar: Path | None = None, **kw) -> str:
    """akd30_canli turu: kontrol et, nabiz.json yaz, yeni sorunu (kod+gün) bir kez uyar. Tek satır özet döner.
    nabiz.json 't'/'t0' = bu ve önceki nabızın epoch'u (B01). anahtar verilmezse yalnız gerçek çıktıda (canlı) gerçek token okunur:
    geçici cikti'li testler makinedeki anahtarın yaşına bağlı kalmasın."""
    simdi = simdi or dt.datetime.now()
    if anahtar is None and cikti == CIKTI:
        anahtar = ANAHTAR
    son: list[str] = []
    if log_yol and log_yol.exists():
        try:
            with log_yol.open("rb") as f:
                f.seek(0, 2); n = f.tell(); f.seek(max(0, n - 40000))
                son = f.read().decode("utf-8", "replace").splitlines()[-120:]
        except OSError:
            pass
    eski = _oku(cikti) or {}
    sorun = kontrol(simdi, log_son=son, anahtar=anahtar, iki_onceki_t=eski.get("t0"), **kw)
    gun = simdi.date().isoformat()
    ayni = eski.get("gun") == gun
    uyarildi = set(eski.get("uyarildi", [])) if ayni else set()
    # O6 W6: yalnız GİTMEYEN uyarının [başarısız deneme sayısı, son deneme epoch'u] (kod -> [n, t]), gün anahtarlı; boşsa alan yazılmaz
    d0 = eski.get("deneme")
    deneme = {}
    for k, v in (d0.items() if ayni and isinstance(d0, dict) else ()):
        if isinstance(v, list) and len(v) == 2 and isinstance(v[0], int) and isinstance(v[1], (int, float)):
            deneme[k] = [v[0], v[1]]
    st = round(simdi.timestamp())
    birakti, gitmedi = [], False
    for s in sorun:
        k = s["kod"]
        n, son_t = deneme.get(k, [0, 0])
        if k in uyarildi or n >= UYARI_DENEME or gitmedi or (n and st - son_t < UYARI_ARALIK_SN):
            continue   # bu turda bir gönderim düştüyse kalan kodlar denenmez (sayılmaz): ağ yokken her biri 60 sn'ye dek bekletmesin
        # uyar False dönerse gitmedi (akd30_canli._uyar); None/True (eski sözleşme, testlerdeki list.append) = gitti
        if uyar and uyar(f"nabız: {s['ne']} ({s['ayrinti']})") is False:
            gitmedi = True
            deneme[k] = [n + 1, st]
            if n + 1 >= UYARI_DENEME:
                birakti.append(k)
            continue
        uyarildi.add(k)
    yaz = {"gun": gun, "an": an, "sorun": sorun, "uyarildi": sorted(uyarildi),
           "t": round(simdi.timestamp(), 1), "t0": eski.get("t")}
    if deneme:
        yaz["deneme"] = deneme
    cikti.write_text(json.dumps(yaz, ensure_ascii=False), encoding="utf-8")
    ek = f"; uyarı {UYARI_DENEME} denemede gitmedi: {','.join(birakti)}" if birakti else ""
    return f"nabız {'✓' if not sorun else str(len(sorun)) + ' sorun'}{ek}"
