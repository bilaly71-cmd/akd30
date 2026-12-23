"""ALARM RSI MOTORU (30.11.2026, Bilal: "geçmiş sinyallerden ders çıkar, kendi kendini geliştir, çalışmadı diye silme").
RSI = Recursive Self-Improvement (gösterge DEĞİL; bkz. rsi_motor.py, gün içi uzun kural için aynı fikir).

Alarm KURALI ve yönü değişmez. Bu dosya alarmların karnesinden üç şey üretir, her akşam (kapanış turu) yeniden:
  1) BİRİM KARNESİ: tip × kural × kurum (ör. "satis_alisa|MLB", "ta_akd|K8"). Ölçü XU030'a göre YÖNLÜ FAZLA getiri
     (bp, +15/+30/+60 dk). İsabet = fazla > 0 oranı. Güven aralığı ve t GÜN KÜMELİ (aynı günün alarmları bağımsız değil;
     30.11 otopsisi: alarm başına t≈2 olan etkiler gün kümeli t<1,3 çıktı).
  2) OTOPSİ: her alarm bir sınıfa düşer → birimin baskın sınıfı neyin düzeltileceğini söyler:
       temiz (15/30/60 hepsi +) · gec (15'te −, 60'ta +: sabır) · geri_aldi (15/30'da +, 60'ta −: erken kâr al)
       · hic (hepsi ≤0: yer/zaman yanlış). En iyi ufuk ve "ters" bayrağı (gün kümeli t ≤ −2 ve iki yarıda da −) bilgi olarak.
  3) NOT ŞAMPİYONU (özyineleme): alarm bağlamından (birim, kurum, saat, piyasaya göre trend, eşzamanlı getiri, ilk/tekrar,
     yön) puan kartı (kova puanı = n/(n+K) × (kova ort − genel ort), tavanlı; tek özellik veto edemez) → A/B/C/D.
     Genom = {özellikler, K, tavan, ufuk}. Her gece mutasyonlar YÜRÜYEN PENCEREDE sınanır (gün d yalnız < d günlerinden
     öğrenilen kartla notlanır). KAPI: A−D gün farkı t ≥ KAPI_T, gün oranı ≥ %60, iki yarıda da +, ≥ 10 test günü.
     Geçen şampiyon olur; geçemeyen silinmez → "aday" listesinde kalır, yeni veriyle tekrar denenir.
     Başarılı mutasyon türünün seçilme ağırlığı ×1,5, başarısızın ×0,9 (taban 0,2: hiçbir yol kapanmaz).
     Şampiyon yokken not YALNIZ bilgi; sayfada "kanıtlamadı" yazar, alarm sırası/sesi değişmez.
Çoklu deneme (K3): toplam deneme sayısı dosyada tutulur; KAPI_T denemeyle hafif yükselir.
DONDU (23.12.2026): 3) aramadır ve durdu (ARAMA_DONDU); 1) ve 2) puanlamadır, her akşam sürer. Kanıt ve geri açma: sabitin üstündeki not.
Hariç: 17.11 tamamen, 16.11 12:40-14:43; 18:00 sonrası alarm (kapanış seansı; fiyat değişmez, puanlanamaz).
Çıktı: veri/alarm_rsi.json (tam) · özet `ozet()` → akd30_olay.tip_karne["_birim"/"_rsi"] (sayfa okur).
Kullanım: python akd30_rsi_alarm.py [--yaz] [--rakip 24] [--tohum 7]
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import math
import os
import random
import statistics as st
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]
KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
KARNE = KOK / "data/raw/akd30_karne"
CIKTI = AKD / "veri/alarm_rsi.json"
ANLIK = KOK / "data/raw/anlik"   # <GUN>/fiyat_1dk.json: on30/konum (30.11 2. nesil, KOVALAMA_KAYIT_3011)
HARIC_GUN = {"2026-11-17"}
HARIC_ARALIK = {"2026-11-16": ("12:40", "14:43")}
SON_AN = "18:00"
UFUKLAR = ("15", "30", "60")
TOP_KURUM = ("MLB", "IYM", "YKR", "AKM", "GRM", "TBY")
OZELLIK = ("birim", "kurum", "saat", "trend", "es", "ilk", "yon", "on30", "konum", "xu")
XU_ESIK = 5.0        # bp, ön kayıt 03.12 (sinyal_0312): XU030 açılış→alarm anı yönü × alarm yönü; |x|<5 = düz
XU_DOSYA = AKD / "veri/alarm_teknik.jsonl"   # sinyal_f1.alarm_teknik (kapanış turunda yenilenir)
ON30_ESIK = (-14.0, 22.0)   # bp, ön kayıt tercilleri (30.11, 1.013 alarm) sabit: sonradan oynanmaz
KONUM_ESIK = (0.25, 0.70)
KIRP = 60.0           # bp; tek alarm ortalamayı sürüklemesin
ILK_GUN = 5           # yürüyen pencere: ilk 5 gün yalnız eğitim
KAPI_T, KAPI_ORAN, KAPI_GUN = 2.5, 0.60, 10
MUT_TUR = ("ozellik_ekle", "ozellik_cikar", "K", "tavan", "ufuk")
SURUM = 3   # 03.12: xu (F1/F3: kazanç endeks günü yönünden; alarm endekse karşıyken ters iz)

# C10 (23.12.2026): not ARAMASI donduruldu. 30.11-23.12 arası 268 deneme, en iyi t 1,79 (kapı 3,11), şampiyon hiç çıkmadı; her akşam 9-17 yeni
# deneme yalnız kendi kapısını yükseltiyordu (defter C-AKD30-ALARM-CANLI: RED). Duran: nesil() ve yalnız onu besleyen alarm_teknik.jsonl tazelemesi.
# Süren: birim karnesi (puanlama; sayfadaki 'bu tür' satırı). Son adaylar, ağırlık, sayaç ve kapı dosyada aynen taşınır.
ARAMA_DONDU = "23.12.2026"   # geri açma tek satır: "" yap; arama kaldığı sayaçtan sürer, ilk akşam alarm_teknik.jsonl baştan yazılır


# ------------------------------------------------------------------ veri
def _dk(an: str) -> int:
    return int(an[:2]) * 60 + int(an[3:5])


def _birim(tip: str, aid: str, kurum: str | None) -> str:
    if tip in ("ta", "ta_akd"):
        p = (aid or "").split("-")
        return f"{tip}|{p[4] if len(p) > 4 else '?'}"
    return f"{tip}|{kurum or ''}"


def _fiyat(g: str) -> dict:
    """fiyat_1dk.json 'f' ({hisse: {HH:MM: fiyat}}); yoksa {} (özellikler 'yok' olur)."""
    p = ANLIK / g / "fiyat_1dk.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("f") or {}
    except (OSError, ValueError):
        return {}


def _at(seri: dict, m: int, tol: int = 3):
    for k in range(tol + 1):
        v = seri.get(f"{(m - k) // 60:02d}:{(m - k) % 60:02d}")
        if v:
            return v
    return None


def _kosu(f: dict, h: str | None, an: str, y: int) -> dict:
    """Alarm ÖNCESİ (an dahil, sonrası yok): on30 = yönlü son 30 dk hisse − BIST30 eşit ağırlık (bp);
    konum = yönlü gün içi konum 0..1 (1 = alarm yönünde günün ucunda)."""
    seri = f.get(h) if h else None
    if not seri:
        return {"on30": None, "konum": None}
    m = _dk(an)
    p1, p0 = _at(seri, m), _at(seri, m - 30)
    rs = [b / a - 1 for k, sr in f.items() if not k.startswith("X")
          for a, b in [(_at(sr, m - 30), _at(sr, m))] if a and b]
    on30 = round(1e4 * y * ((p1 / p0 - 1) - st.mean(rs)), 1) if p1 and p0 and len(rs) >= 10 else None
    pre = [v for k, v in seri.items() if k <= an and v]
    kon = None
    if p1 and len(pre) >= 5 and max(pre) > min(pre):
        kon = (p1 - min(pre)) / (max(pre) - min(pre))
        kon = round(kon if y > 0 else 1 - kon, 3)
    return {"on30": on30, "konum": kon}


def _xu_harita() -> dict:
    """{alarm id: XU030 açılış→alarm anı getirisi × alarm yönü (bp)}; dosya yoksa boş (özellik 'yok' olur)."""
    h = {}
    try:
        for ln in XU_DOSYA.read_text(encoding="utf-8").splitlines():
            r = json.loads(ln)
            t = r.get("teknik") or {}
            if t.get("r_acilis") is not None and t.get("rs_acilis") is not None:
                h[r["id"]] = (t["r_acilis"] - t["rs_acilis"]) * r["yon"]
    except (OSError, ValueError, KeyError):
        pass
    return h


def satirlar(arsiv: Path | None = None) -> list[dict]:
    """Karne arşivinden puanlanabilir, görünen nüfus alarmları (yönlü fazla bp)."""
    out = []
    xh = _xu_harita()
    for p in sorted((arsiv or KARNE).glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        g = d.get("gun") or p.stem
        if g in HARIC_GUN:
            continue
        ha = HARIC_ARALIK.get(g)
        fy = _fiyat(g)
        for s in d.get("sonuclar") or []:
            y = {"yukari": 1, "asagi": -1}.get(s.get("yon"))
            an = str(s.get("an") or "")[:5]
            if not y or s.get("kyn") == "olay" or len(an) < 5 or an >= SON_AN:
                continue
            if ha and ha[0] <= an <= ha[1]:
                continue
            r = {"g": g, "an": an, "tip": s.get("tip") or "?", "kurum": s.get("kurum"), "yon": y, "trend": s.get("trend"),
                 "ilk": bool(s.get("ilk")), "es": s.get("es"), "birim": _birim(s.get("tip") or "?", s.get("id", ""), s.get("kurum"))}
            r.update(_kosu(fy, s.get("hisse"), an, y))
            r["xu"] = xh.get(s.get("id"))
            for u in UFUKLAR:
                v = (s.get("u") or {}).get(u) or {}
                ok = v.get("durum") in ("tamam", "son_fiyat") and v.get("fazla") is not None
                r["f" + u] = round(100 * v["fazla"] * y, 2) if ok else None
            if r["f30"] is not None:
                out.append(r)
    return out


def ozellik(r: dict, f: str) -> str:
    if f == "birim":
        return r["birim"]
    if f == "kurum":
        return r["kurum"] if r["kurum"] in TOP_KURUM else "diger"
    if f == "saat":
        d = _dk(r["an"])
        return "10" if d < 660 else "11-12" if d < 780 else "13-15" if d < 960 else "16+"
    if f == "trend":
        return str(r["trend"])
    if f == "es":
        return "yok" if r["es"] is None else ("ayni" if r["es"] * r["yon"] > 0 else "ters")
    if f == "ilk":
        return str(r["ilk"])
    if f == "yon":
        return str(r["yon"])
    if f == "xu":
        v = r.get("xu")
        return "yok" if v is None else "ayni" if v > XU_ESIK else "ters" if v < -XU_ESIK else "duz"
    if f in ("on30", "konum"):
        v = r.get(f)
        a, b = ON30_ESIK if f == "on30" else KONUM_ESIK
        return "yok" if v is None else "dus" if v < a else "orta" if v < b else "yuk"
    raise KeyError(f)


# ------------------------------------------------------------------ istatistik
def gun_t(gunluk: list[float]) -> float | None:
    if len(gunluk) < 3:
        return None
    sd = st.stdev(gunluk)
    return round(st.mean(gunluk) / (sd / math.sqrt(len(gunluk))), 2) if sd > 0 else None


def sinif(r: dict) -> str | None:
    a, b, c = r.get("f15"), r.get("f30"), r.get("f60")
    if None in (a, b, c):
        return None
    if a > 0 and b > 0 and c > 0:
        return "temiz"
    if c > 0:
        return "gec"
    if a > 0 or b > 0:
        return "geri_aldi"
    return "hic"


def birim_karne(R: list[dict], min_gun: int = 3) -> dict:
    G = collections.defaultdict(list)
    for r in R:
        G[r["birim"]].append(r)
    out = {}
    for b, rs in sorted(G.items()):
        gunler = sorted({r["g"] for r in rs})
        if len(gunler) < min_gun:
            continue
        o = {"n": len(rs), "n_gun": len(gunler)}
        en_iyi, en_iyi_t = None, None
        for u in UFUKLAR:
            gm = collections.defaultdict(list)
            for r in rs:
                if r["f" + u] is not None:
                    gm[r["g"]].append(max(-KIRP, min(KIRP, r["f" + u])))
            gl = [st.mean(v) for _, v in sorted(gm.items())]
            if not gl:
                continue
            xs = [x for v in gm.values() for x in v]
            t = gun_t(gl)
            o[u] = {"fz_bp": round(st.mean(xs), 1), "isabet": round(100 * sum(x > 0 for x in xs) / len(xs)),
                    "t_gun": t, "gun_arti": f"{sum(x > 0 for x in gl)}/{len(gl)}"}
            if t is not None and (en_iyi_t is None or t > en_iyi_t):
                en_iyi, en_iyi_t = u, t
        h = len(gunler) // 2
        g30 = collections.defaultdict(list)
        for r in rs:
            g30[r["g"]].append(r["f30"])
        ya = [st.mean(g30[g]) for g in gunler[:h] if g30[g]]
        yb = [st.mean(g30[g]) for g in gunler[h:] if g30[g]]
        o["yari"] = [round(st.mean(ya), 1) if ya else None, round(st.mean(yb), 1) if yb else None]
        sn = collections.Counter(s for s in (sinif(r) for r in rs) if s)
        top = sum(sn.values()) or 1
        o["otopsi"] = {k: round(100 * v / top) for k, v in sn.most_common()}
        o["en_iyi_ufuk"] = en_iyi
        t30 = (o.get("30") or {}).get("t_gun")
        if t30 is not None and t30 <= -2 and all(x is not None and x < 0 for x in o["yari"]):
            o["etiket"] = "ters"
        elif t30 is not None and t30 >= 2 and all(x is not None and x > 0 for x in o["yari"]) and o["n_gun"] >= 10:
            o["etiket"] = "aday"
        else:
            o["etiket"] = "belirsiz"
        o["ders"] = ders(o)
        out[b] = o
    return out


def ders(o: dict) -> str:
    """Birimin tek cümlelik dersi (otopsi sınıfından; kural değiştirmez, okuyucuya ne yapacağını söyler)."""
    ot = o.get("otopsi") or {}
    bas = max(ot, key=ot.get) if ot else None
    u = o.get("en_iyi_ufuk")
    if o.get("etiket") == "ters":
        return "Fiyat çoğunlukla alarmın tersine gitti: yön sinyali değil, kalabalığın son hamlesi gibi oku."
    if bas == "geri_aldi":
        return "Önce veriyor sonra geri alıyor: varsa kârı 15-30 dk içinde al, 60 dk taşıma."
    if bas == "gec":
        return "Geç çalışıyor: ilk 15 dk ters gidebilir, karar için 60 dk bekle."
    if bas == "hic":
        return "Çoğu hiç çalışmadı: tek başına işlem nedeni değil, başka teyit ara."
    if bas == "temiz" and u:
        return f"Çalıştığında temiz çalışıyor; en iyi ufuk +{u} dk."
    return "Ders yok: şans payı yüksek, izlemede."


# ------------------------------------------------------------------ not kartı + yürüyen pencere
def _kirp(x: float) -> float:
    return max(-KIRP, min(KIRP, x))


def egit(tr: list[dict], G: dict) -> dict:
    u = "f" + G["ufuk"]
    tr = [r for r in tr if r[u] is not None]
    if not tr:
        return {"m": 0.0, "T": {}, "q": [0, 0, 0]}
    m = st.mean(_kirp(r[u]) for r in tr)
    T = {}
    for f in G["oz"]:
        k = collections.defaultdict(list)
        for r in tr:
            k[ozellik(r, f)].append(_kirp(r[u]))
        T[f] = {v: round(max(-G["tavan"], min(G["tavan"], len(x) / (len(x) + G["K"]) * (st.mean(x) - m))), 2) for v, x in k.items()}
    mod = {"m": m, "T": T}
    p = sorted(puan(mod, r) for r in tr)
    mod["q"] = [p[int(len(p) * a)] for a in (0.25, 0.5, 0.75)]
    return mod


def puan(mod: dict, r: dict) -> float:
    return sum(t.get(ozellik(r, f), 0.0) for f, t in mod["T"].items())


def notla(mod: dict, r: dict) -> str:
    p, q = puan(mod, r), mod["q"]
    if p >= q[2] and p > q[0]:
        return "A"
    if p <= q[0]:   # eşit puanlar (ikili kova) alt çeyrekte kalsın; yoksa D hiç oluşmaz
        return "D"
    return "B" if p >= q[1] else "C"


def yuru(R: list[dict], G: dict) -> dict:
    """Yürüyen pencere: her test günü yalnız önceki günlerden öğrenilen kartla notlanır. Sonuç gün kümeli A−D."""
    u = "f" + G["ufuk"]
    gunler = sorted({r["g"] for r in R})
    nt = collections.defaultdict(list)
    fark = []
    for i, g in enumerate(gunler):
        if i < ILK_GUN:
            continue
        mod = egit([r for r in R if r["g"] < g], G)
        te = [r for r in R if r["g"] == g and r[u] is not None]
        k = collections.defaultdict(list)
        for r in te:
            n = notla(mod, r)
            k[n].append(r[u])
            nt[n].append(r[u])
        if k["A"] and k["D"]:
            fark.append(st.mean(k["A"]) - st.mean(k["D"]))
    h = len(fark) // 2
    return {"n_gun": len(fark), "t": gun_t(fark), "oran": round(sum(x > 0 for x in fark) / len(fark), 2) if fark else None,
            "yari": [round(st.mean(fark[:h]), 1) if fark[:h] else None, round(st.mean(fark[h:]), 1) if fark[h:] else None],
            "not": {n: {"n": len(v), "fz_bp": round(st.mean(v), 1), "isabet": round(100 * sum(x > 0 for x in v) / len(v))}
                    for n, v in sorted(nt.items()) if v}}


def kapi_t(deneme: int) -> float:
    """Çoklu deneme cezası: her 10 kat denemede +0,25 (100 deneme → 3,0)."""
    return round(KAPI_T + 0.25 * math.log10(max(1, deneme)), 2)


def gecer(s: dict, deneme: int) -> bool:
    y = s.get("yari") or [None, None]
    return (s["n_gun"] >= KAPI_GUN and s["t"] is not None and s["t"] >= kapi_t(deneme) and (s["oran"] or 0) >= KAPI_ORAN
            and all(x is not None and x > 0 for x in y))


def _skor(s: dict) -> float:
    return s["t"] if s.get("t") is not None else -9.0


def mutasyon(G: dict, agirlik: dict, rnd: random.Random) -> tuple[dict, str]:
    tur = rnd.choices(MUT_TUR, weights=[agirlik[m] for m in MUT_TUR])[0]
    Y = {"oz": list(G["oz"]), "K": G["K"], "tavan": G["tavan"], "ufuk": G["ufuk"]}
    if tur == "ozellik_ekle":
        dis = [f for f in OZELLIK if f not in Y["oz"]]
        if dis:
            Y["oz"].append(rnd.choice(dis))
    elif tur == "ozellik_cikar" and len(Y["oz"]) > 1:
        Y["oz"].remove(rnd.choice(Y["oz"]))
    elif tur == "K":
        Y["K"] = rnd.choice([10, 20, 40, 80, 160])
    elif tur == "tavan":
        Y["tavan"] = rnd.choice([5, 10, 15, 25])
    elif tur == "ufuk":
        Y["ufuk"] = rnd.choice(UFUKLAR)
    Y["oz"] = sorted(Y["oz"], key=OZELLIK.index)
    return Y, tur


def _anahtar(G: dict) -> str:
    return json.dumps({k: G[k] for k in ("oz", "K", "tavan", "ufuk")}, sort_keys=True)


def onceki() -> dict:
    try:
        return json.loads(CIKTI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def nesil(R: list[dict], eski: dict, rakip: int = 24, tohum: int | None = None) -> dict:
    """Bir gecelik özyineleme turu. Şampiyon (varsa) yeni veriyle yeniden sınanır; düşerse adaya iner (silinmez)."""
    rnd = random.Random(tohum)
    agirlik = {m: float((eski.get("agirlik") or {}).get(m, 1.0)) for m in MUT_TUR}
    deneme = int(eski.get("deneme", 0))
    adaylar = {(_anahtar(a["genom"])): a for a in (eski.get("adaylar") or [])}
    sampiyon = eski.get("sampiyon")
    olay = []
    taban = {"oz": list(OZELLIK), "K": 40, "tavan": 15, "ufuk": "30"}
    havuz = [sampiyon["genom"]] if sampiyon else []
    havuz += [a["genom"] for a in sorted(adaylar.values(), key=lambda a: -_skor(a["sonuc"]))[:3]]
    havuz = havuz or [taban]
    # 1) şampiyon + en iyi adaylar yeni veriyle yeniden
    for G in havuz:
        s = yuru(R, G)
        deneme += 1
        adaylar[_anahtar(G)] = {"genom": G, "sonuc": s, "tur": "yeniden"}
    if sampiyon:
        s = adaylar[_anahtar(sampiyon["genom"])]["sonuc"]
        if not gecer(s, deneme):
            olay.append(f"şampiyon kapıdan düştü (t {s['t']}) → adaya indi, silinmedi")
            sampiyon = None
    # 2) mutasyonlar
    ata = (sampiyon or {}).get("genom") or havuz[0]
    en_iyi = max(_skor(a["sonuc"]) for a in adaylar.values())
    for _ in range(rakip):
        Y, tur = mutasyon(ata, agirlik, rnd)
        k = _anahtar(Y)
        if k in adaylar and adaylar[k].get("tur") != "yeniden":
            continue
        s = yuru(R, Y)
        deneme += 1
        adaylar[k] = {"genom": Y, "sonuc": s, "tur": tur}
        if _skor(s) > en_iyi:
            agirlik[tur] = min(5.0, agirlik[tur] * 1.5)
            en_iyi = _skor(s)
            ata = Y
        else:
            agirlik[tur] = max(0.2, agirlik[tur] * 0.9)
    # 3) kapı
    gecen = [a for a in adaylar.values() if gecer(a["sonuc"], deneme)]
    if gecen:
        b = max(gecen, key=lambda a: _skor(a["sonuc"]))
        if not sampiyon or _skor(b["sonuc"]) > _skor(adaylar[_anahtar(sampiyon["genom"])]["sonuc"]):
            sampiyon = {"genom": b["genom"], "sonuc": b["sonuc"], "tarih": dt.date.today().isoformat()}
            olay.append(f"yeni şampiyon: {b['genom']} (t {b['sonuc']['t']})")
    elif sampiyon:
        sampiyon["sonuc"] = adaylar[_anahtar(sampiyon["genom"])]["sonuc"]
    sirali = sorted(adaylar.values(), key=lambda a: -_skor(a["sonuc"]))[:12]
    return {"sampiyon": sampiyon, "adaylar": sirali, "agirlik": {k: round(v, 3) for k, v in agirlik.items()},
            "deneme": deneme, "kapi_t": kapi_t(deneme), "olay": olay}


def _dondur(eski: dict) -> dict:
    """Arama donmuşken nesil() yerine: son arama durumu aynen taşınır; genom sınanmaz, deneme sayacı ve kapı artmaz."""
    deneme = int(eski.get("deneme", 0))
    return {"sampiyon": eski.get("sampiyon"), "adaylar": eski.get("adaylar") or [], "agirlik": eski.get("agirlik") or {},
            "deneme": deneme, "kapi_t": eski.get("kapi_t") or kapi_t(deneme), "olay": []}


def calistir(yaz: bool = False, rakip: int = 24, tohum: int | None = None, arsiv: Path | None = None) -> dict:
    R = satirlar(arsiv)
    eski = onceki()
    simdi = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    soy = list(eski.get("soy") or [])
    if ARAMA_DONDU:
        N = {**_dondur(eski), "arama_dondu": ARAMA_DONDU}
    else:
        N = nesil(R, eski, rakip, tohum)
        en = N["adaylar"][0] if N["adaylar"] else None
        soy = soy[-29:] + [{"tarih": simdi, "n": len(R), "gun": len({r["g"] for r in R}),
                            "en_iyi_t": en["sonuc"]["t"] if en else None, "sampiyon": bool(N["sampiyon"]), "olay": N["olay"]}]
    out = {"surum": SURUM, "tarih": simdi, "n_alarm": len(R), "gunler": sorted({r["g"] for r in R}),
           "birim": birim_karne(R), **N, "soy": soy}
    if yaz:
        CIKTI.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def gunluk(bugun: str | None = None) -> str:
    """Canlı döngünün kapanış turu için: bugün koşmadıysa karneyi (arama açıksa bir nesli de) çalıştırır ve yazar. Döner: kısa durum."""
    bugun = bugun or dt.date.today().isoformat()
    if str(onceki().get("tarih", ""))[:10] == bugun:
        return "arsi: bugün koştu"
    if not ARAMA_DONDU:   # xu özelliğini yalnız arama okur, birim karnesi okumaz: donmuşken bu tazeleme de durur
        try:   # 03.12: xu özelliğinin kaynağı (alarm anı teknik/akış) bugünle yenilenir; hata → eski dosya, özellik 'yok'
            import sinyal_f1
            import sinyal_lab
            sinyal_lab.panel.cache_clear()
            sinyal_f1.alarm_teknik(sinyal_lab.panel())
        except Exception:  # noqa: BLE001
            pass
    d = calistir(yaz=True)
    if ARAMA_DONDU:
        return f"arsi: {d['n_alarm']} alarm puanlandı, alarm araması donduruldu ({ARAMA_DONDU}), deneme {d['deneme']} sabit"
    en = (d.get("adaylar") or [{}])[0].get("sonuc") or {}
    return f"arsi: {d['n_alarm']} alarm, deneme {d['deneme']}, şampiyon {'var' if d['sampiyon'] else 'yok'}, en iyi t {en.get('t')}"


def ozet(d: dict | None = None) -> dict | None:
    """Sayfa için küçük özet (tip_karne içine `_birim` ve `_rsi`). Dosya yoksa None."""
    d = d if d is not None else onceki()
    if not d.get("birim"):
        return None
    b = {}
    for k, o in d["birim"].items():
        if o["n_gun"] < 5:   # az günlü birim sayfaya gitmez (tip karnesi yeter)
            continue
        u = (o.get("30") or {})
        b[k] = {"n": o["n"], "g": o["n_gun"], "fz": u.get("fz_bp"), "is": u.get("isabet"), "t": u.get("t_gun"),
                "e": o["etiket"], "d": o["ders"], "u": o.get("en_iyi_ufuk")}
    s = d.get("sampiyon")
    en = (d.get("adaylar") or [{}])[0].get("sonuc") or {}
    kn = f"kendini kanıtlamadı, arama {d['arama_dondu']} tarihinde donduruldu" if d.get("arama_dondu") else "henüz kendini kanıtlamadı"
    rsi = {"tarih": d.get("tarih"), "deneme": d.get("deneme"), "kapi_t": d.get("kapi_t"), "sampiyon": bool(s),
           "en_iyi_t": en.get("t"), "metin": ("Not şampiyonu var: A/B/C/D risk çarpanı olarak okunabilir." if s else
                                              f"Kalite notu {kn} (en iyi A−D t {str(en.get('t')).replace('.', ',')}, kapı {str(d.get('kapi_t')).replace('.', ',')}); not yalnız bilgi.")}
    return {"_birim": b, "_rsi": rsi}


def _yazdir(d: dict) -> None:
    print(f"{d['n_alarm']} alarm, {len(d['gunler'])} gün · deneme {d['deneme']} · kapı t {d['kapi_t']} · şampiyon: {bool(d['sampiyon'])}"
          + (f" · arama donduruldu ({d['arama_dondu']})" if d.get("arama_dondu") else ""))
    for o in d["olay"]:
        print("  olay:", o)
    print("  ağırlık:", d["agirlik"])
    for a in d["adaylar"][:5]:
        s = a["sonuc"]
        print(f"  aday t {s['t']} oran {s['oran']} yarı {s['yari']} {a['genom']} ← {a['tur']}")
    print("BİRİM (30 dk, gün kümeli):")
    for k, o in sorted(d["birim"].items(), key=lambda x: -((x[1].get('30') or {}).get('t_gun') or -9)):
        u = o.get("30") or {}
        print(f"  {k:22s} n{o['n']:4d} g{o['n_gun']:2d} fz {u.get('fz_bp'):+6.1f} %{u.get('isabet')} t {u.get('t_gun')} "
              f"yarı {o['yari']} {o['etiket']:8s} {o['otopsi']}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if any(x.startswith("-") and x not in ("--yaz", "--rakip", "--tohum") for x in a):
        print(__doc__.strip().splitlines()[-1])
        sys.exit(0)
    rk = int(a[a.index("--rakip") + 1]) if "--rakip" in a else 24
    th = int(a[a.index("--tohum") + 1]) if "--tohum" in a else None
    _yazdir(calistir("--yaz" in a, rk, th))
