"""15.11 S2: sayfanın karar alanları (hafif gövdeye üç üst düzey anahtar; SOZLESME §5).

  gunun_olayi(gun)      -> null | {gun, hisse, degisim_pct, kurum, kurum_adi, kurum_net_mn_tl, kurum_pay_pct, tur,
                           kurum_toplam_mn_tl, kurum_toplam_haric_mn_tl, metin}
  olaylar(alarmlar)     -> [{id, hisse, kurum, tip, taraf, ilk, son, say, kisa}]  (yeniden eskiye)
  tip_karne()           -> {tip: {n_alarm, n_gun, isabet_pct, isabet_ga, fazla_bp, etiket}}

Alarm KURALI değişmez, ham alarmlar[].mesaj değişmez (akd30_karne.py ayrıştırıyor); burası yalnız okur.
Girdi (yalnız okur): data/raw/anlik/<GUN>/{seri,seri_hacim}/<HHMM>.json + fiyat_1dk.json; data/raw/akd30_karne/<GUN>.json.
Yöntem ve varsayımlar: _notlar/akd30/uygulama_1511/S2.md.
Elle: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_olay.py [--gun 2026-11-13] [--yaz <dosya>]
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
sys.path.insert(0, str(AKD / "araclar"))
import akd30_anlik  # noqa: E402

ANLIK = KOK / "data/raw/anlik"
KARNE = KOK / "data/raw/akd30_karne"
MN = 1e6

# ------------------------------------------------------------------ eşikler (SOZLESME §1, §5)
OLAY_FIYAT = 5.0        # |gün değişimi| >= %5
OLAY_KURUM = 5.0        # |kurum net / hisse hacmi| >= %5
PENCERE_DK = 60         # aynı (hisse, kurum, aile, taraf) alarmları: önceki alarmdan <= 60 dk sonra gelirse aynı olay
KISA_MAX = 90
OLAY_MAX = 60
UFUK = "30"             # karne ufku (+30 dk; gun_sonu ve sayfa karnesiyle aynı)
def _sozlesme_bp(yedek: float = 20.0) -> float:
    """16.12 (W5 bağlama 7): gidiş-dönüş maliyet tabanı = veri/islem_maliyet.json `stres_bp` en büyüğü (bugün 20 bp,
    sözleşmenin stres satırı). Yeni anahtar yok; dosya yok/bozuk/boş liste → eski elle sabit 20 bp."""
    try:
        v = float(max(json.loads((AKD / "veri/islem_maliyet.json").read_text(encoding="utf-8"))["stres_bp"]))
        return v if 0 < v < 1e4 else yedek
    except Exception:  # noqa: BLE001
        return yedek


KANIT_GUN, KANIT_ISABET = 20, 70.0
MALIYET_BP = _sozlesme_bp()   # etiket() 'kanıt' eşiği: fazla_bp > 20 (karar sayısı aynı, kaynağı sözleşme; okunamazsa 20)
HARIC_GUN = {"2026-11-17"}

# tip ailesi: yalnız aynı tarafa işaret eden kurum akışı alarmları birleşir (dönüş kademeleri + ani akış)
AILE = {"alis_satisa": "akis", "satis_alisa": "akis", "ani_alis": "akis", "ani_satis": "akis",
        "faz_degisimi": "faz", "ayrisma": "ayrisma", "piyasa_donusu": "piyasa", "ta_akd": "ta", "ta": "ta"}


def _oku(yol: Path):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _son(klasor: Path) -> dict | None:
    """Klasördeki en son HHMM.json (gün sonu durumu)."""
    try:
        dosyalar = sorted(p for p in klasor.glob("*.json") if p.stem.isdigit())
    except OSError:
        return None
    return _oku(dosyalar[-1]) if dosyalar else None


def _sayi(x: float, n: int = 1) -> str:
    return f"{abs(x):,.{n}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _tl(x: float) -> str:
    """İşaretli TL kısa: +864 mn / −1,31 mr."""
    s = "+" if x >= 0 else "−"
    return f"{s}{_sayi(x / 1e9, 2)} mr" if abs(x) >= 1e9 else f"{s}{_sayi(x / MN, 0)} mn"


def _pct(x: float, n: int = 2) -> str:
    return ("+" if x >= 0 else "−") + "%" + _sayi(x, n)


# ------------------------------------------------------------------ 1) günün olayı
def _kurum_net(gun: str) -> tuple[dict, dict]:
    """{hisse: [[kurum, net_lot, net_tl]...]}, {hisse: hacim_tl}. Önce sayfanın kaynağı hisse_<KOD>.json
    (akd30_anlik: net lot × kurum ort. fiyatı, hacim = kurum işlem TL / 2); dosyası olmayan hisse için seri son anlığı
    (hisse_sade size × net.cost: fiyat tabanı farklı, 13.11 ASTOR BofA −859 vs −864 mn)."""
    g = ANLIK / gun
    seri: dict = {}
    hacim: dict = {}
    for h in akd30_anlik.BIST30:
        k = _oku(g / f"hisse_{h}.json")
        if not k or not k.get("satirlar") or k.get("veri_gunu") not in (None, gun):
            continue
        sat = k["satirlar"]
        seri[h] = [[s["kurum"], s.get("net_lot") or 0, akd30_anlik.net_tl(s)] for s in sat]
        hacim[h] = sum(s.get("hacim") or 0 for s in sat) / 2
    s2, h2 = _son(g / "seri") or {}, _son(g / "seri_hacim") or {}
    for h, sat in s2.items():
        if h not in seri:
            seri[h], hacim[h] = sat, h2.get(h) or 0
    return seri, hacim


def gunun_olayi(gun: str) -> dict | None:
    """Kural: |fiyat| >= %5 ya da |kurum net / hacim| >= %5; yoksa None.
    Aday = hisse; hissenin kurumu = |net TL| en büyük kurum (tüm kurumlar, seri son anlığı).
    Sıra: tur 'ikisi' > 'fiyat' > 'kurum', sonra |kurum net TL| büyük olan. Veri eksikse None (uydurma yok)."""
    g = ANLIK / gun
    fd = _oku(g / "fiyat_1dk.json")
    seri, hacim = _kurum_net(gun)
    if not seri or not hacim or not fd:
        return None
    f, onc = fd.get("f") or {}, fd.get("onceki") or {}
    toplam: dict[str, float] = {}
    for sat in seri.values():
        for k, _lot, tl in sat:
            toplam[k] = toplam.get(k, 0.0) + tl
    adaylar = []
    for h, sat in seri.items():
        hv, s, o = hacim.get(h) or 0, f.get(h) or {}, onc.get(h)
        if not hv or not sat:
            continue
        dg = (float(s[max(s)]) / float(o) - 1) * 100 if s and o else None
        k, _lot, net = max(sat, key=lambda r: abs(r[2]))
        pay = net / hv * 100
        fz, kz = dg is not None and abs(dg) >= OLAY_FIYAT, abs(pay) >= OLAY_KURUM
        if not (fz or kz):
            continue
        tur = "ikisi" if fz and kz else "fiyat" if fz else "kurum"
        adaylar.append(({"ikisi": 3, "fiyat": 2, "kurum": 1}[tur], abs(net), h, dg, k, net, pay, tur))
    if not adaylar:
        return None
    _, _, h, dg, k, net, pay, tur = max(adaylar)
    ad = akd30_anlik.ad(k)
    kt = toplam.get(k, 0.0)
    metin = (f"{h} {_pct(dg) if dg is not None else 'fiyat yok'} · {ad} {_tl(net)} TL net "
             f"{'alış' if net > 0 else 'satış'} (hacmin %{_sayi(abs(pay))}'i) · {ad} 30 hissede {_tl(kt)}, "
             f"{h} hariç {_tl(kt - net)}")
    return {"gun": gun, "hisse": h, "degisim_pct": None if dg is None else round(dg, 2), "kurum": k, "kurum_adi": ad,
            "kurum_net_mn_tl": round(net / MN, 1), "kurum_pay_pct": round(pay, 2), "tur": tur,
            "kurum_toplam_mn_tl": round(kt / MN, 1), "kurum_toplam_haric_mn_tl": round((kt - net) / MN, 1),
            "aday_n": len(adaylar), "metin": metin}


# ------------------------------------------------------------------ 2) olaylar (alarm tekrarlarını birleştir)
def dk(an: str) -> int:
    return int(an[:2]) * 60 + int(an[3:5])


def taraf(a: dict) -> str:
    """Kurumun (ya da ilk 5 kurumun) o anki akış tarafı; yön iddiası değil, ne yaptığı."""
    t = a.get("tip")
    if t in ("satis_alisa", "ani_alis"):
        return "alis"
    if t in ("alis_satisa", "ani_satis"):
        return "satis"
    if t == "piyasa_donusu":   # tepe > 0: alıcıydı, şimdi geri veriyor (satıyor)
        return "satis" if (a.get("tepe_tl") or 0) > 0 else "alis"
    if t == "faz_degisimi":
        return "alis" if "-t-" in (a.get("id") or "") or "toplama" in (a.get("mesaj") or "") else "satis"
    if t == "ayrisma":
        return "alis" if a.get("beklenen") == "yukari" else "satis"
    s = a.get("simdi_tl")
    if s:
        return "alis" if s > 0 else "satis"
    return "alis" if ((a.get("ta") or {}).get("yon") == "long") else "satis"


_TR = {"hedefe_vardi": "hedefe vardı", "bolgede": "bölgede", "bolgeye_giris": "bölgeye giriş", "kirilim": "kırılım",
       "supurme_geri_alim": "süpürme geri alım", "direnc": "direnç", "ust": "üst", "imb": "dengesizlik",
       "likidite": "likidite", "talep": "talep", "arz": "arz", "destek": "destek", "range": "range", "alt": "alt"}


def _kisa(a: dict, say: int, tr: str) -> str:
    t, h = a.get("tip"), a.get("hisse")
    ad = a.get("kurum_adi") or akd30_anlik.ad(a.get("kurum") or "") or ""
    tepe, simdi = a.get("tepe_tl"), a.get("simdi_tl") or 0
    kez = f" · {say} alarm" if say > 1 else ""
    if t in ("alis_satisa", "satis_alisa", "piyasa_donusu"):
        yer = "piyasa" if t == "piyasa_donusu" else h
        once = "alıcıydı" if (tepe or 0) > 0 else "satıcıydı"
        geri = f", %{round((a.get('geri_pay') or 0) * 100)} geri" if a.get("geri_pay") is not None else ""
        s = f"{ad} · {yer}: net {once} (en çok {_tl(tepe or 0)}){geri}, şimdi {_tl(simdi)}{kez}"
    elif t in ("ani_alis", "ani_satis"):
        s = f"{ad} · {h}: ani {'alım' if tr == 'alis' else 'satış'}, gün neti {_tl(simdi)}{kez}"
    elif t == "faz_degisimi":
        sk = (a.get("skor") or [None])[0]
        s = f"{h}: ilk 5 kurumda güçlü {'toplama' if tr == 'alis' else 'dağıtım'}" + (f" (skor {_pct(sk, 1)})" if sk is not None else "") + kez
    elif t == "ayrisma":
        r = a.get("ref") or []
        uc = "dip" if a.get("beklenen") == "yukari" else "tepe"
        s = f"{h}: yeni gün içi {uc}, ilk 5 kurum neti" + (f" {_tl(r[2] * MN)} → {_tl(r[4] * MN)}" if len(r) >= 5 else " ayrıştı") + kez
    elif t in ("ta_akd", "ta"):
        z = a.get("ta") or {}
        olay = _TR.get(str(z.get("olay") or ""), str(z.get("olay") or "olay").replace("_", " "))
        tur = " ".join(_TR.get(p, p) for p in str(z.get("tur") or "").split("_"))
        s = f"{h} {z.get('tf') or ''} {tur}: {olay}" + (f" · {ad}" if ad else "") + kez
    else:
        s = f"{h} · {ad}: {t}{kez}"
    s = " ".join(s.split())
    return s if len(s) <= KISA_MAX else s[:KISA_MAX - 1].rstrip() + "…"


def olaylar(alarmlar: list[dict], gun: str | None = None) -> list[dict]:
    """(hisse, kurum, tip ailesi, taraf) aynı ve önceki alarmdan <= PENCERE_DK sonra → aynı olay. Yeniden eskiye, en çok OLAY_MAX."""
    acik: dict[tuple, dict] = {}
    out: list[dict] = []
    for a in sorted((a for a in alarmlar if a.get("an") and a.get("tip")), key=lambda a: a["an"]):
        tr = taraf(a)
        anahtar = (a.get("hisse"), a.get("kurum") or "", AILE.get(a["tip"], a["tip"]), tr)
        o = acik.get(anahtar)
        if o and dk(a["an"]) - dk(o["son"]) <= PENCERE_DK:
            o["son"], o["say"] = a["an"], o["say"] + 1
            o["_son"] = a
            if a["tip"] not in o["_tipler"]:
                o["_tipler"].append(a["tip"])
        else:
            g = gun or str(a.get("id", ""))[:10]
            o = {"id": f"{g}-{anahtar[0]}-{anahtar[1] or '-'}-{anahtar[2]}-{tr}-{a['an'].replace(':', '')}",
                 "hisse": a.get("hisse"), "kurum": a.get("kurum") or "", "tip": a["tip"], "taraf": tr,
                 "ilk": a["an"], "son": a["an"], "say": 1, "_son": a, "_tipler": [a["tip"]]}
            acik[anahtar] = o
            out.append(o)
    for o in out:
        o["kisa"] = _kisa(o.pop("_son"), o["say"], o["taraf"])
        t = o.pop("_tipler")
        if len(t) > 1:
            o["tipler"] = t
    out.sort(key=lambda o: (o["son"], o["ilk"]), reverse=True)
    return out[:OLAY_MAX]


# ------------------------------------------------------------------ 3) tip karnesi (gün kümeli)
_T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
         11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
         25: 2.060, 30: 2.042, 40: 2.021, 60: 2.000}


def _t(df: int) -> float:
    for k in sorted(_T975):
        if df <= k:
            return _T975[k]
    return 1.96


def gun_kumeli(gunler: list[tuple[int, int]]) -> tuple[float | None, list[float] | None]:
    """[(isabet_g, n_g)] → (oran %, %95 aralık [alt, üst] %). Oran = ΣH/ΣN; SE gün kümeli (oran tahmincisi,
    G/(G-1) düzeltmesi), kritik değer t(G-1). G < 2 → aralık None."""
    N = sum(n for _, n in gunler)
    if not N:
        return None, None
    p = sum(h for h, _ in gunler) / N
    G = sum(1 for _, n in gunler if n)
    if G < 2:
        return round(100 * p, 1), None
    se = math.sqrt(G / (G - 1) * sum((h - p * n) ** 2 for h, n in gunler)) / N
    w = _t(G - 1) * se
    return round(100 * p, 1), [round(100 * max(0.0, p - w), 1), round(100 * min(1.0, p + w), 1)]


def etiket(n_gun: int, isabet: float | None, ga: list[float] | None, fazla_bp: float | None) -> str:
    if n_gun >= KANIT_GUN and isabet is not None and isabet >= KANIT_ISABET and fazla_bp is not None and fazla_bp > MALIYET_BP:
        return "kanit"
    if ga and ga[0] <= 50.0 <= ga[1]:
        return "yazi-tura"
    return "ipucu"


def tip_karne(arsiv: Path | None = None) -> dict:
    """Karne arşivinden (tüm günler, +30 dk) tip başına. n_alarm = puanlanan (nötr hariç) alarm, n_gun = puanlı alarmı
    olan gün; isabet ham getiri yönüyle (sayfadaki karneyle aynı tanım); fazla_bp = XU030'a göre yönlü fazla getiri ort.
    (bp). Puanlanmayan tip (ör. ta_akd: beklenen yön yok) n_alarm 0, etiket 'ipucu' (TA'nın kendi karnesi ta_karne.json)."""
    arsiv = arsiv or KARNE
    tip: dict[str, dict] = {}
    for p in sorted(arsiv.glob("*.json")):
        d = _oku(p)
        if not d or not d.get("sonuclar"):
            continue
        g = d.get("gun") or p.stem
        if g in HARIC_GUN:   # 30.11: 17.11 tamamen karne dışı (KARAR); önceden n_gun'a giriyordu
            continue
        for r in d["sonuclar"]:
            t = tip.setdefault(r.get("tip") or "?", {"gun": {}, "fz": [], "ham": 0})
            t["ham"] += 1
            u = (r.get("u") or {}).get(UFUK) or {}
            if u.get("durum") not in ("tamam", "son_fiyat") or not r.get("yon") or u.get("getiri") is None:
                continue
            y = 1 if r["yon"] == "yukari" else -1
            if u.get("fazla") is not None:
                t["fz"].append(u["fazla"] * y)
            if u["getiri"] == 0:   # nötr: ne isabet ne ıska (akd30_karne ile aynı)
                continue
            h, n = t["gun"].get(g, (0, 0))
            t["gun"][g] = (h + (1 if u.get("isabet") else 0), n + 1)
    out = {}
    for k, t in sorted(tip.items()):
        gl = list(t["gun"].values())
        isb, ga = gun_kumeli(gl)
        fz = round(100 * sum(t["fz"]) / len(t["fz"]), 1) if t["fz"] else None
        ng = sum(1 for _, n in gl if n)
        out[k] = {"n_alarm": sum(n for _, n in gl), "n_gun": ng, "isabet_pct": isb, "isabet_ga": ga, "fazla_bp": fz,
                  "etiket": etiket(ng, isb, ga, fz)}
    return out


_TK = {"imza": None, "v": None}


def tip_karne_onbellekli() -> dict:
    """Canlı döngü (5 dk) için: arşiv dosyalarının (ad, boy, mtime) imzası değişmediyse önceki sonuç."""
    try:
        imza = tuple((p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(KARNE.glob("*.json")))
    except OSError:
        imza = None
    if imza is None or imza != _TK["imza"]:
        _TK["v"], _TK["imza"] = tip_karne(), imza
    return _TK["v"]


def alanlar(gun: str, alarmlar: list[dict] | None) -> dict:
    """Portal hafif gövdesine eklenecek üç anahtar. Hata fırlatmaz: sorunlu alan None (sayfa sessizce gizler)."""
    out: dict = {"gunun_olayi": None, "olaylar": None, "tip_karne": None, "arsi": None}
    try:
        out["gunun_olayi"] = gunun_olayi(gun)
    except Exception:  # noqa: BLE001
        pass
    try:
        out["olaylar"] = olaylar([a for a in (alarmlar or []) if str(a.get("id", "")).startswith(gun)] or [], gun)
    except Exception:  # noqa: BLE001
        pass
    try:
        out["tip_karne"] = tip_karne_onbellekli()
    except Exception:  # noqa: BLE001
        pass
    try:   # 30.11 alarm RSI motoru: birim karnesi (tip × kural × kurum, gün kümeli) + not şampiyonu durumu (≤ 4 KB)
        import akd30_rsi_alarm
        out["arsi"] = akd30_rsi_alarm.ozet()
    except Exception:  # noqa: BLE001
        pass
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--gun", default=None)
    ap.add_argument("--yaz", default=None, help="çıktı JSON dosyası (örnek)")
    x = ap.parse_args()
    import datetime as _dt
    gun = x.gun or _dt.date.today().isoformat()
    d = _oku(KOK / "data/raw/akd30_pano/alarm_durum.json") or {}
    al = d.get("alarmlar") if d.get("gun") == gun else None
    if al is None:   # geçmiş gün: karne arşivindeki alarm yok (mesaj alanı arşivde tutulmuyor) → replay
        import akd30_alarm
        al = akd30_alarm.replay(gun).alarmlar
    v = {"gun": gun, **alanlar(gun, al)}
    metin = json.dumps(v, ensure_ascii=False, indent=1)
    if x.yaz:
        Path(x.yaz).write_text(metin + "\n", encoding="utf-8")
    print(metin[:6000])
