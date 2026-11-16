"""Gün içi AKD'yi portala (Kokpit /akd30) taşır: anlik.json + anlik_ozet.json -> POST /api/akd30/anlik (worker KV'ye yazar).

Site her dakika yeniden yayınlanmaz; worker (C:/dev/PORTAL/src/akd30.js) tek KV anahtarına yazar, sayfa 60 sn'de bir okur.
Sır: .env AKD30_YAZ_ANAHTAR (worker'daki secret AKD30_YAZ ile aynı; koda/log'a yazılmaz). Adres: .env AKD30_PORTAL_URL
(varsayılan https://portal.bilaly71.workers.dev). Hata döngüyü DURDURMAZ: False döner, çağıran tek satır loglar.
Elle: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_portal.py
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
CIKTI = KOK / "data/raw/akd30_pano"
ENV = KOK / ".env"
KARNE_N = 30


def _env(ad: str, vars_: str = "") -> str:
    if os.environ.get(ad):
        return os.environ[ad].strip()
    if ENV.exists():
        for s in ENV.read_text(encoding="utf-8").splitlines():
            if s.startswith(ad + "="):
                return s.split("=", 1)[1].strip().strip('"')
    return vars_


def ta_bolge_yuk(gun: str | None, n: int = 4) -> dict | None:
    """08.11: ta_bolge.json → {hisse: [{tur,yon,tf,lo,hi,guc,durum}]} fiyata en yakın n bölge. Fiyat: bugünün son 1 dk kapanışı,
    yoksa bölge dosyasındaki fiyat. durum: fiyat bölgeyi yönünün tersine geçtiyse "kırıldı". Hata/yok → None (sayfa çizmez)."""
    try:
        b = json.loads((CIKTI / "ta_bolge.json").read_text(encoding="utf-8"))
        if gun and b.get("gun") != gun:
            return None
        try:
            f1 = json.loads((KOK / "data/raw/anlik" / b["gun"] / "fiyat_1dk.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            f1 = {}
        out = {}
        for h, v in (b.get("hisseler") or {}).items():
            seri = f1.get(h) or {}
            p = seri[max(seri)] if seri else v.get("fiyat")
            if not p:
                continue
            bl = sorted(v.get("bolgeler") or [], key=lambda z: 0 if z["lo"] <= p <= z["hi"] else min(abs(p - z["lo"]), abs(p - z["hi"])))
            out[h] = [{"tur": z.get("tur"), "yon": z.get("yon"), "tf": z.get("tf"), "lo": z["lo"], "hi": z["hi"], "guc": z.get("guc"),
                       "durum": "kırıldı" if (z.get("yon") == "long" and p < z["lo"]) or (z.get("yon") == "short" and p > z["hi"]) else "taze"}
                      for z in bl[:n]]
        return out or None
    except Exception:  # noqa: BLE001
        return None


# 13.11 (U6): canlı gövde hafif + ağır. Ağır = yakin (yakın izleme) + pencere.p (1/5/15/20/30/60 dk kart/ısı/piyasa)
# + pencere.skor'un dilim anahtarları (g hariç). Sayfa ağırı yalnız onu kullanan bölüm açıkken çeker (dilim seçili, kurum odası,
# yakın izleme, yüzen pencere). Hafif pencere.p yalnız {w: {bas, bit}} (dilim düğmeleri) + p['5'].kart ("Şimdi" şeridi her zaman).
AGIR_P_KALAN = {"5": ("kart",)}
# 16.11 (S6 bütçe): hafif gövde 40 KB gzip bütçesi. Hafifte son HAFIF_ALARM alarm kalır (sayfa son olayları ve ham "?"
# metnini buradan okur), eskiler agir["alarmlar_eski"]'ne taşınır — veri kaybı yok. Fırsat defterinin işlem satırları
# (firsat.gunici.defter.satir) ağıra gider; özet (defter.ozet) hafifte kalır, sayfa satırları defter bölümü açılınca çeker.
HAFIF_ALARM = 20
HAFIF_BUTCE = 40960   # 40 KB gzip; aşarsa bol() sırayla alarm kırpar, sonra devir/mg'yi ağıra atar (hepsi agir'de kalır)
HAFIF_DEFTER_SATIR = 3   # son 3 işlem satırı hafifte kalsın: defter sekmesi "kayıt yok" demesin, özet + son kayıtlar görünsün


def bol(d: dict) -> tuple[dict, dict]:
    """Eski biçim gövdeyi (yakin + tam pencere) hafif + ağır olarak böler; girdiyi değiştirmez."""
    hafif = dict(d)
    agir = {"yakin": hafif.pop("yakin", None), "p": None, "skor": None, "etki": None}
    pen = hafif.get("pencere")
    if isinstance(pen, dict):
        pen = dict(pen)
        p = pen.get("p")
        if isinstance(p, dict):
            agir["p"] = p
            pen["p"] = {w: {k: v[k] for k in ("bas", "bit", *AGIR_P_KALAN.get(w, ())) if k in v}
                        for w, v in p.items() if isinstance(v, dict)}
        if pen.get("etki") is not None:
            agir["etki"] = pen.pop("etki")   # kart içi "alım başından beri" satırı; sayfada her okuması korumalı (yoksa satır çizilmez)
        sk = pen.get("skor")
        if isinstance(sk, dict):
            agir["skor"] = {w: v for w, v in sk.items() if w != "g"}
            pen["skor"] = {w: v for w, v in sk.items() if w == "g"}
        hafif["pencere"] = pen
    al = hafif.get("alarmlar")
    agir["alarmlar_eski"] = None
    if isinstance(al, list) and len(al) > HAFIF_ALARM:
        agir["alarmlar_eski"] = al[:-HAFIF_ALARM]
        hafif["alarmlar"] = al[-HAFIF_ALARM:]
    agir["defter_satir"] = None
    fr = hafif.get("firsat")
    gi = fr.get("gunici") if isinstance(fr, dict) else None
    df = gi.get("defter") if isinstance(gi, dict) else None
    sat = df.get("satir") if isinstance(df, dict) else None
    if isinstance(sat, list) and len(sat) > HAFIF_DEFTER_SATIR:
        agir["defter_satir"] = sat
        fr = dict(fr); gi = dict(gi); df = dict(df)
        df["satir"] = sat[-HAFIF_DEFTER_SATIR:]
        gi["defter"] = df; fr["gunici"] = gi; hafif["firsat"] = fr
    return _butceye_indir(hafif, agir)


def _gz(d: dict) -> int:
    import gzip
    return len(gzip.compress(_js(d), 6))


def _butceye_indir(hafif: dict, agir: dict) -> tuple[dict, dict]:
    """Hafif gövde HAFIF_BUTCE'yi aşıyorsa en az zararlı sırayla kırpar; kesilen her şey agir'e taşınır (veri kaybı yok)."""
    if _gz(hafif) <= HAFIF_BUTCE:
        return hafif, agir
    al = hafif.get("alarmlar")
    while isinstance(al, list) and len(al) > 8 and _gz(hafif) > HAFIF_BUTCE:
        kes = max(1, len(al) - 8 if len(al) - 8 < 4 else 4)
        agir["alarmlar_eski"] = al[:kes] + (agir.get("alarmlar_eski") or [])
        al = al[kes:]
        hafif["alarmlar"] = al
    for anah in ("devir", "mg"):   # kart içi ek katmanlar (dün devreden, mini grafik); sayfada okuması korumalı
        pen = hafif.get("pencere")
        if _gz(hafif) <= HAFIF_BUTCE or not (isinstance(pen, dict) and pen.get(anah) is not None):
            continue
        pen = dict(pen)
        agir[anah] = pen.pop(anah)
        hafif["pencere"] = pen
    return hafif, agir


_ESKI_WORKER = {"t": 0.0}   # yeni gövdeyi tanımayan worker görülünce eski biçime geç (5 dk sonra yeniden dene)


def _post(url: str, sir: str, govde: bytes, zaman_asimi: float) -> dict:
    istek = urllib.request.Request(url, data=govde, method="POST", headers={
        "authorization": "Bearer " + sir, "content-type": "application/json", "user-agent": "takas-analiz-akd30/1"})
    with urllib.request.urlopen(istek, timeout=zaman_asimi) as r:
        try:
            return json.loads(r.read().decode("utf-8") or "{}")
        except ValueError:
            return {}


def karar_alanlari(gun: str | None) -> dict:
    """15.11 S2 (akd30_olay): hafif gövdeye üç anahtar. Alarm kaynağı alarm_durum.json (günün TÜM alarmları; alarmlar.json
    son 60 ile sınırlı, birleştirme eksik kalırdı). Hiçbir hata gövdeyi düşürmez."""
    bos = {"gunun_olayi": None, "olaylar": None, "tip_karne": None}
    if not gun:
        return bos
    try:
        import sys
        sys.path.insert(0, str(AKD / "araclar"))
        import akd30_olay
        try:
            d = json.loads((CIKTI / "alarm_durum.json").read_text(encoding="utf-8"))
            al = d.get("alarmlar") if d.get("gun") == gun else []
        except (OSError, ValueError):
            al = []
        return akd30_olay.alanlar(gun, al or [])
    except Exception:  # noqa: BLE001
        return bos


def govde_kur() -> dict:
    """POST gövdesi (eski/tam biçim: yakin + tam pencere üst düzeyde). Dosya okunamazsa OSError/ValueError."""
    anlik = json.loads((CIKTI / "anlik.json").read_text(encoding="utf-8"))
    ozet = json.loads((CIKTI / "anlik_ozet.json").read_text(encoding="utf-8"))
    fz = None
    try:
        fz = json.loads((CIKTI / "anlik_fiyat.json").read_text(encoding="utf-8")).get("zaman")
    except (OSError, ValueError):
        pass
    gun = next((r["gun"] for r in ozet if r.get("gun")), None)
    saat = max((r["saat"] for r in ozet if r.get("saat")), default="")
    ek = {}   # akd30_alarm.py: piyasa özeti + alarmlar (aynı tek POST; yoksa null)
    for ad, dosya in (("piyasa", "piyasa.json"), ("piyasa100", "piyasa100.json"), ("alarmlar", "alarmlar.json"),
                      ("pencere", "pencere.json"), ("yakin", "yakin.json"), ("endeks", "endeks.json"), ("firsat", "firsat.json")):   # firsat: akis payi/ayrisma/algo okuması (firsat_canli.py, ~8 KB)
        #    # endeks: F_XU030 nabzı (05.11); G1: 5/20/60 dk, 10 dk önce, fiyat etkisi; yakin: dakika dakika izleme
        try:
            ek[ad] = json.loads((CIKTI / dosya).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ek[ad] = [] if ad == "alarmlar" else None
    if isinstance(ek.get("firsat"), dict):
        ek["firsat"].pop("sozluk", None)   # 13.11: sayfa okumuyor
    ek["ta_bolge"] = ta_bolge_yuk(gun)   # 08.11: hisse başına fiyata en yakın ≤4 teknik bölge (sayfa şeridi)
    try:   # G4: alarm karnesi (akd30_karne.py, 5 dk'da bir); son 30 alarm (yük sınırı), özetler tam
        k = json.loads((CIKTI / "alarm_karne.json").read_text(encoding="utf-8"))
        if k.get("gun") != gun:
            k["alarmlar"] = []   # dünün alarmları bugüne taşınmasın (çok gün özeti kalır)
        k["alarmlar"] = sorted(k.get("alarmlar", []), key=lambda r: r["an"])[-KARNE_N:]
        for o in (k.get("cok_gun") or {}).get("ozet", {}).values():   # 13.11: sayfa okumuyor (~37 KB/dk ölü yük)
            o.pop("tip_kurum", None)
        ek["karne"] = k
    except (OSError, ValueError, KeyError, TypeError):
        ek["karne"] = None
    try:   # G5: gün sonu özeti (18:10 sonrası yazılır; sayfa ertesi gün 10:30'a kadar "Dün" diye gösterir)
        ek["gunsonu"] = json.loads((CIKTI / "gun_sonu.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ek["gunsonu"] = None
    try:   # strateji defteri (akd30_strateji.py; ≤ 6 KB): 17:55 liste, S1-S5 bugün + birikimli karne
        ek["strateji"] = json.loads((CIKTI / "strateji.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ek["strateji"] = None
    ek.update(karar_alanlari(gun))   # 15.11 S2: gunun_olayi, olaylar, tip_karne (SOZLESME §5; hata → None)
    return {"gun": gun, "saat": saat, "fiyat_zaman": fz, "anlik": anlik, "anlik_ozet": ozet, **ek}


def _js(d: dict) -> bytes:
    return json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def gonder(zaman_asimi: float = 15) -> tuple[bool, str]:
    sir = _env("AKD30_YAZ_ANAHTAR")
    if not sir:
        return False, "AKD30_YAZ_ANAHTAR yok (.env)"
    try:
        d = govde_kur()
    except (OSError, ValueError) as e:
        return False, f"dosya: {type(e).__name__}"
    saat = d.get("saat", "")
    url = _env("AKD30_PORTAL_URL", "https://portal.bilaly71.workers.dev").rstrip("/") + "/api/akd30/anlik"
    try:
        if time.time() - _ESKI_WORKER["t"] > 300:   # tek POST: worker hafifi ve ağırı ayrı satırlara yazar (13.11: 30→5 dk; yayından önce açılan döngü 30 dk eski biçimde kalıyordu)
            hafif, agir = bol(d)
            govde = _js({**hafif, "agir": agir})
            yanit = _post(url, sir, govde, zaman_asimi)
            if "agir" in yanit:
                return True, f"portal {saat} ({len(govde) // 1024} KB)"   # canlı satırda yalnız hata yazılır
            _ESKI_WORKER["t"] = time.time()   # eski worker 'agir'ı tanımaz (yakin/pencere.p kaybolur) → aynı dakika eski biçimle yeniden
        govde = _js(d)
        _post(url, sir, govde, zaman_asimi)
        return True, f"portal {saat} ({len(govde) // 1024} KB, eski bicim)"
    except urllib.error.HTTPError as e:
        return False, f"portal HTTP {e.code}"
    except Exception as e:  # noqa: BLE001  (ağ hatası döngüyü durdurmaz)
        return False, f"portal {type(e).__name__}: {str(e)[:120]}"


if __name__ == "__main__":
    print(gonder())
