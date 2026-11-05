"""F_XU030 "Endeks nabzı" (05.11.2026, Bilal: "endeks vadelisinde kim alıyor görünmüyor, Aralık vadesinde anlık trade ediyorum, sinyal").

Fikir: vadelide kurum görünmez, ama endeksi asıl iten akış spotta görünür. Spot AKD'de yabancı kurum pratikte yalnız
BofA (MLB): AKD'deki öbür "yabancı" kodlar (Citi/Deutsche/GS/HSBC saklama) aracı kurum listesinde yok.
Sınama (akd30_endeks_kanit.py, 13 hisse, 508 gün, 10.2024 → 11.2026):
  - aynı gün: BofA net TL / işlem TL ↔ XU030 günlük getiri  Spearman 0,54 (iki yarıda 0,49 / 0,60) → "endeksi kim itiyor" okuması
  - gün içi pilot (4 gün, 30 hisse): 30 dk pencerede aynı pencere 0,43, SONRAKİ pencere ~0 → gün içi öngörü YOK, yalnız nabız
  - gün sonu AYRIŞMA (fiyat ile BofA ters yönde; ön kayıt yalnız işaret): ertesi seans (açılış→kapanış) BofA yönünde %61,7
    (n=162; yarılar %58 / %66). Kapanış-kapanış regresyonunda bugünün getirisi sabitken BofA t=2,5.
    Canlı kural |BofA payı| ≥ %0,5 (eşik taraması 0/0,25/0,5/1 hepsi %61,7–63,7, keşif): n=113, %63,7 (yarılar %59,7 / %68,6);
    fiyat↑ BofA↓ → %65,5 düşüş (n=58, ort −%0,16; taban %53,7) · fiyat↓ BofA↑ → %61,8 yükseliş (n=55, ort +%0,22; taban %46,3).
Çıktı: data/raw/akd30_pano/endeks.json (canlı, her tur) + endeks_karne.json (akşam; ileri sınama defteri).
Vadeli baz sapması (viop.json, Aralık) yalnız bağlam: geçmişi yok, deftere yazılır, ≥20 gün sonra sınanır.

Kullanım: akd30_canli.tur() → tur(an) · akşam: <python> akd30_endeks.py aksam [GUN]
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
ANLIK = KOK / "data/raw/anlik"
CIKTI = KOK / "data/raw/akd30_pano"
KURUM = "MLB"
OLU = 0.5            # |BofA payı| % altı "zayıf akış": sinyal yok (eşik taraması 0/0,25/0,5/1: isabet 61,7–63,7, hepsi iki yarıda ≥%58)
GUCLU_AKIS = 2.2      # |BofA net / işlem| %; 508 günde |değer|in üst üçte biri (2,17)
GUCLU_FIYAT = 0.5     # |XU030 günlük| %; keşifte ayrışma isabeti bu eşikte %60 (cc) / %68 (gap)
PENCERE = 30          # dk, "son 30 dk" okuması
GECMIS = {   # akd30_endeks_kanit.py "ayrisma_esikli" 0.5 satırı (05.11.2026); ertesi seans = açılış→kapanış
    "kaynak": "13 hisse, 508 gün (10.2024–11.2026), BofA net TL / işlem TL",
    "ayni_gun_rho": 0.54,
    "ayrisma": {"n": 113, "isabet": 63.7, "yarilar": [59.7, 68.6]},
    "arti_eksi": {"n": 58, "asagi": 65.5, "ort": -0.16, "taban_asagi": 53.7},   # fiyat↑ BofA↓
    "eksi_arti": {"n": 55, "yukari": 61.8, "ort": 0.22, "taban_yukari": 46.3},  # fiyat↓ BofA↑
}


def _oku(yol: Path):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _dk(hhmm: str) -> int:
    hhmm = hhmm.replace(":", "")
    return int(hhmm[:2]) * 60 + int(hhmm[2:4])


def _y(x: float) -> str:
    """Türkçe yüzde: −%0,16 / +%0,22."""
    return ("+" if x > 0 else "−" if x < 0 else "") + "%" + f"{abs(x):.2f}".replace(".", ",")


def _isaret(x: float) -> int:
    return (x > 0) - (x < 0)


def bofa_toplam(seri: dict, hacim: dict) -> tuple[float, float]:
    """seri: {hisse: [[kurum, net_lot, net_tl], ...]} (kümülatif) · hacim: {hisse: işlem TL}. → (BofA net TL, toplam işlem TL)."""
    net = sum(r[2] for satir in seri.values() for r in satir if r[0] == KURUM)
    return float(net), float(sum(v for k, v in hacim.items() if k in seri))


def xu_fiyat(f: dict, an: str) -> float | None:
    """an (HH:MM) dakikasına kadarki son XU030 1 dk değeri."""
    x = (f.get("f") or {}).get("XU030") or {}
    s = [k for k in x if k <= an]
    return x[max(s)] if s else None


def durum(xu: float | None, pay: float | None) -> str:
    if xu is None or pay is None or xu == 0:
        return "yok"
    if abs(pay) < OLU:
        return "zayif"
    return "uyum" if _isaret(xu) == _isaret(pay) else "ayrisma"


def yarin(xu: float, pay: float) -> dict:
    """Gün sonu kuralı (sınanan biçim: yalnız işaret). Uyumda sinyal yok."""
    d = durum(xu, pay)
    if d != "ayrisma":
        return {"yon": 0, "metin": f"BofA akışı zayıf (işlemin %{OLU:.1f}'inden az): sinyal yok.".replace("0.5", "0,5") if d == "zayif"
                else "Fiyat ile BofA aynı yönde: ertesi seans için sinyal yok."}
    guclu = abs(pay) >= GUCLU_AKIS and abs(xu) >= GUCLU_FIYAT
    if xu > 0:
        g = GECMIS["arti_eksi"]
        m = (f"Endeks yükseldi ama BofA sattı. Geçmişteki {g['n']} benzer günde ertesi seans düşüş oranı %{g['asagi']:.0f} "
             f"(ort. {_y(g['ort'])}; tüm günlerde %{g['taban_asagi']:.0f}).")
        return {"yon": -1, "guclu": guclu, "metin": m}
    g = GECMIS["eksi_arti"]
    m = (f"Endeks düştü ama BofA aldı. Geçmişteki {g['n']} benzer günde ertesi seans yükseliş oranı %{g['yukari']:.0f} "
         f"(ort. {_y(g['ort'])}; tüm günlerde %{g['taban_yukari']:.0f}).")
    return {"yon": 1, "guclu": guclu, "metin": m}


def baz(viop: dict | None) -> dict | None:
    """viop.json → XU030 Aralık (yakın endeks vadesi) farkı / beklenen / sapma (bağlam, sınanmadı)."""
    for s in (viop or {}).get("satir") or []:
        if s.get("k") == "XU030" and s.get("v"):
            v = s["v"][0]
            return {"vade": v.get("kod"), "vadeli": v.get("f"), "spot": s.get("spot"), "fark": v.get("fark"),
                    "beklenen": v.get("beklenen"), "sapma": v.get("sapma"), "saat": (viop or {}).get("saat")}
    return None


def hesapla(gun_dir: Path, an: str | None = None, viop: dict | None = None) -> dict | None:
    seri_dir = gun_dir / "seri"
    anlar = sorted(p.stem for p in seri_dir.glob("*.json")) if seri_dir.exists() else []
    if an:
        anlar = [a for a in anlar if a <= an.replace(":", "")]
    if not anlar:
        return None
    f = _oku(gun_dir / "fiyat_1dk.json") or {}
    onceki = (f.get("onceki") or {}).get("XU030")

    def nokta(a: str):
        s, h = _oku(seri_dir / f"{a}.json"), _oku(gun_dir / "seri_hacim" / f"{a}.json")
        if not s or not h:
            return None
        net, hv = bofa_toplam(s, h)
        return {"an": f"{a[:2]}:{a[2:]}", "net": net, "hv": hv, "n": len(s), "xu": xu_fiyat(f, f"{a[:2]}:{a[2:]}")}

    son = nokta(anlar[-1])
    if not son or son["hv"] <= 0:
        return None
    hedef = _dk(anlar[-1]) - PENCERE
    once_a = [a for a in anlar if _dk(a) <= hedef]
    once = nokta(once_a[-1]) if once_a else None
    pay = son["net"] / son["hv"] * 100
    xu = (son["xu"] / onceki - 1) * 100 if son["xu"] and onceki else None
    out = {"gun": gun_dir.name, "an": son["an"], "hisse": son["n"], "bofa_net": round(son["net"]), "hacim": round(son["hv"]),
           "pay": round(pay, 2), "xu030": son["xu"], "xu_deg": round(xu, 2) if xu is not None else None,
           "durum": durum(xu, pay), "guclu_akis": abs(pay) >= GUCLU_AKIS, "esik": {"akis": GUCLU_AKIS, "fiyat": GUCLU_FIYAT}}
    if once and son["hv"] > once["hv"] and once["xu"] and son["xu"]:
        p30 = (son["net"] - once["net"]) / (son["hv"] - once["hv"]) * 100
        x30 = (son["xu"] / once["xu"] - 1) * 100
        out["son30"] = {"bas": once["an"], "pay": round(p30, 2), "xu_deg": round(x30, 2), "durum": durum(x30, p30)}
    if son["an"] >= "18:00" and xu is not None:
        out["yarin"] = yarin(xu, pay)
    out["baz"] = baz(viop)
    out["gecmis"] = GECMIS
    return out


def tur(an: str, gun: str | None = None) -> str:
    gun = gun or dt.date.today().isoformat()
    e = hesapla(ANLIK / gun, viop=_oku(CIKTI / "viop.json"))
    if not e:
        return "endeks yok"
    k = _oku(CIKTI / "endeks_karne.json")
    if k:
        e["karne"] = karne_ozet(k)
    (CIKTI / "endeks.json").write_text(json.dumps(e, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return f"endeks BofA %{e['pay']:+.2f} XU {e['xu_deg']:+.2f} {e['durum']}" if e["xu_deg"] is not None else "endeks fiyatsız"


# ------------------------------------------------------------------ akşam: ileri sınama defteri
def seans(f: dict) -> tuple[float | None, float | None]:
    """Bir günün XU030 açılış (10:00 ve sonrası ilk 1 dk) ve kapanış (18:10'a kadar son 1 dk)."""
    x = (f.get("f") or {}).get("XU030") or {}
    ac = [k for k in x if k >= "10:00"]
    kp = [k for k in x if k <= "18:10"]
    return (x[min(ac)] if ac else None), (x[max(kp)] if kp else None)


def karne_yaz(gun: str, defter: list) -> list:
    """gun'ün gün sonu kaydını ekler/yeniler; önceki açık kayıtların sonucunu (ertesi seans) doldurur."""
    e = hesapla(ANLIK / gun, an="18:15", viop=None)
    vi = _oku(CIKTI / "viop.json")
    kayit = None
    if e and e.get("xu_deg") is not None:
        y = yarin(e["xu_deg"], e["pay"])
        kayit = {"gun": gun, "an": e["an"], "pay": e["pay"], "xu_deg": e["xu_deg"], "durum": e["durum"], "yon": y["yon"],
                 "guclu": y.get("guclu", False), "baz": baz(vi) if (vi or {}).get("gun") == gun else None}
        defter = [r for r in defter if r["gun"] != gun] + [kayit]
    defter.sort(key=lambda r: r["gun"])
    for i, r in enumerate(defter[:-1]):
        if r.get("sonuc") is None:
            ac, kp = seans(_oku(ANLIK / defter[i + 1]["gun"] / "fiyat_1dk.json") or {})
            if ac and kp:
                r["sonuc"] = {"gun": defter[i + 1]["gun"], "oc": round((kp / ac - 1) * 100, 2)}
    return defter


def karne_ozet(defter: list) -> dict:
    s = [r for r in defter if r.get("yon") and r.get("sonuc")]
    isabet = sum(1 for r in s if r["yon"] * r["sonuc"]["oc"] > 0)
    return {"basla": defter[0]["gun"] if defter else None, "gun": len(defter), "sinyal": len(s), "isabet": isabet,
            "son": defter[-5:]}


def aksam(gun: str | None = None) -> str:
    gun = gun or dt.date.today().isoformat()
    yol = CIKTI / "endeks_karne.json"
    defter = karne_yaz(gun, _oku(yol) or [])
    yol.write_text(json.dumps(defter, ensure_ascii=False, indent=0), encoding="utf-8")
    o = karne_ozet(defter)
    return f"akd30_endeks: {o['gun']} gün, {o['sinyal']} sonuçlu sinyal, {o['isabet']} isabet"


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "aksam":
        print(aksam(sys.argv[2] if len(sys.argv) > 2 else None))
    else:
        print(tur(dt.datetime.now().strftime("%H:%M")))
