"""Gün içi AKD'yi portala (Kokpit /akd30) taşır: anlik.json + anlik_ozet.json -> POST /api/akd30/anlik (worker KV'ye yazar).

Site her dakika yeniden yayınlanmaz; worker (C:/dev/PORTAL/src/akd30.js) tek KV anahtarına yazar, sayfa 60 sn'de bir okur.
Sır: .env AKD30_YAZ_ANAHTAR (worker'daki secret AKD30_YAZ ile aynı; koda/log'a yazılmaz). Adres: .env AKD30_PORTAL_URL
(varsayılan https://portal.bilaly71.workers.dev). Hata döngüyü DURDURMAZ: False döner, çağıran tek satır loglar.
Elle: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_portal.py
"""
from __future__ import annotations

import json
import os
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


def gonder(zaman_asimi: float = 15) -> tuple[bool, str]:
    sir = _env("AKD30_YAZ_ANAHTAR")
    if not sir:
        return False, "AKD30_YAZ_ANAHTAR yok (.env)"
    try:
        anlik = json.loads((CIKTI / "anlik.json").read_text(encoding="utf-8"))
        ozet = json.loads((CIKTI / "anlik_ozet.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return False, f"dosya: {type(e).__name__}"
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
    ek["ta_bolge"] = ta_bolge_yuk(gun)   # 08.11: hisse başına fiyata en yakın ≤4 teknik bölge (sayfa şeridi)
    try:   # G4: alarm karnesi (akd30_karne.py, 5 dk'da bir); son 30 alarm (yük sınırı), özetler tam
        k = json.loads((CIKTI / "alarm_karne.json").read_text(encoding="utf-8"))
        if k.get("gun") != gun:
            k["alarmlar"] = []   # dünün alarmları bugüne taşınmasın (çok gün özeti kalır)
        k["alarmlar"] = sorted(k.get("alarmlar", []), key=lambda r: r["an"])[-KARNE_N:]
        if len(json.dumps(k, ensure_ascii=False, separators=(",", ":"))) > 40_000:   # çok gün tip×kurum büyürse n<5'leri at
            for o in (k.get("cok_gun") or {}).get("ozet", {}).values():
                o["tip_kurum"] = {t: v for t, v in o.get("tip_kurum", {}).items() if v.get("n", 0) >= 5}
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
    govde = json.dumps({"gun": gun, "saat": saat, "fiyat_zaman": fz, "anlik": anlik, "anlik_ozet": ozet, **ek},
                       ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    url = _env("AKD30_PORTAL_URL", "https://portal.bilaly71.workers.dev").rstrip("/") + "/api/akd30/anlik"
    istek = urllib.request.Request(url, data=govde, method="POST", headers={
        "authorization": "Bearer " + sir, "content-type": "application/json", "user-agent": "takas-analiz-akd30/1"})
    try:
        with urllib.request.urlopen(istek, timeout=zaman_asimi) as r:
            return True, f"portal {saat} ({len(govde) // 1024} KB)"   # canlı satırda yalnız hata yazılır
    except urllib.error.HTTPError as e:
        return False, f"portal HTTP {e.code}"
    except Exception as e:  # noqa: BLE001  (ağ hatası döngüyü durdurmaz)
        return False, f"portal {type(e).__name__}: {str(e)[:120]}"


if __name__ == "__main__":
    print(gonder())
