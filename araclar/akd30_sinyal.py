"""AKD30 SİNYAL MOTORU (03.12.2026, Bilal: "alarmları direkt AL/SAT sinyaline çevir; teyit gelirse giriş; takip et").

Akış (her canlı turda, akd30_canli.tur içinden; hata döngüyü durdurmaz):
  1. Bugünün BIST30 dakika panelini ARTIMLI okur (yalnız yeni seri/<HHMM>.json dosyaları; sinyal_lab ile aynı biçim).
  2. Aile adaptörleri aday üretir: F1 alarm + teknik teyit (alarm bekletilir, W dk içinde teyit gelirse giriş),
     F2 algo erken binme, F3 meta skor (modülleri ve model dosyası varsa). Kurallar KODDA DEĞİL: veri/sinyal_kural.json.
  3. Her adayın seviyesi ailenin kanıt durumundan gelir: ILERI_TEST/TERFI → "SİNYAL" (AL/SAT), BELIRSIZ/RED → "İZLEME"
     (kayda girer, puanlanır, bağırmaz). Kitaplık kararı: kanıtsız sinyal bağırmaz.
  4. Açık sinyaller takip edilir (stop / hedef / iz / zaman / 18:00), kapanınca veri/sinyal_kayit.jsonl'a yazılır.
  5. Canlı karne (aile × seviye: n, net bp, isabet, gün kümeli t) = ileri test hakemi; çıktı akd30_pano/smot.json → portal gövdesi 'smot'.
     16.12 W5: her satıra 'manset' (XU030 fazlası kayma-net, gün portföyü, maliyet veri/islem_maliyet.json) eklendi; hakem alanları aynen.
Gelecek görme yok: karar m'de ≤m veri, giriş m+1 dk fiyatı (kayıtta 'giris' bir sonraki turda doldurulur, ilk fiyat = m+1).
Elle: python akd30_sinyal.py replay 2026-12-02   (geçmiş günü dakika dakika oynatır; backtest = canlı eşliği)
      python akd30_sinyal.py karne               (canlı karne)
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics as st
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sinyal_lab as L  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
KURAL = AKD / "veri" / "sinyal_kural.json"
KAYIT = AKD / "veri" / "sinyal_kayit.jsonl"
DURUM = AKD / "veri" / "sinyal_durum.json"        # gün içi açık/bekleyen sinyaller (süreç yeniden başlarsa devam)
CIKTI = L.KOK / "akd30_pano" / "smot.json"
ANLIK = L.KOK / "anlik"
BIST30 = None
SEVIYE = {"TERFI": "SİNYAL", "ILERI_TEST": "SİNYAL"}   # diğer her durum → İZLEME


# 23.12.2026: bozulan bölüm "sinyal yok" gibi görünüyordu. Hata adı tur satırına " | sinyal_<bölüm> <Hata>" diye düşer;
# akd30_nabiz log deseni (IMZA) 30 dk'da 3 kez görünce uyarır.
_DUSEN: dict[str, str] = {}


def _dusen_satiri() -> str:
    return "".join(f" | sinyal_{k} {v}" for k, v in sorted(_DUSEN.items()))


def kurallar() -> dict:
    try:
        return json.loads(KURAL.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        _DUSEN["kural"] = type(e).__name__
        return {"aileler": {}}


# ---------------------------------------------------------------- artımlı canlı panel
_onb: dict = {"gun": None, "dosya": {}, "hacim": {}}


def _bist30() -> list[str]:
    global BIST30
    if BIST30 is None:
        import akd30_anlik
        BIST30 = list(akd30_anlik.BIST30)
    return BIST30


def canli_panel(gun: str) -> dict:
    """{hs: sd} bugünün 1 dk paneli (sinyal_lab.panel ile aynı alanlar). Yalnız yeni dakika dosyalarını okur."""
    from bt1511_dakika_veri import yogun
    import holding_analiz as H
    g = ANLIK / gun
    if _onb["gun"] != gun:
        _onb.update(gun=gun, dosya={}, hacim={})
    for p in sorted((g / "seri").glob("*.json")):
        if p.stem in _onb["dosya"]:
            continue
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
            h = json.loads((g / "seri_hacim" / p.name).read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue   # yarım yazılmış dosya: sonraki turda yeniden denenir
        _onb["dosya"][p.stem] = j
        _onb["hacim"][p.stem] = h
    try:
        fj = json.loads((g / "fiyat_1dk.json").read_text(encoding="utf-8"))["f"]
    except Exception:  # noqa: BLE001
        return {}
    xmf = L._ffill(H.ffill_tam(fj.get("XU030", {})))
    out = {}
    for hs in _bist30():
        sel, last = [], 0.0
        for stem in sorted(_onb["dosya"]):
            rows, hac = _onb["dosya"][stem].get(hs), _onb["hacim"][stem].get(hs)
            if not rows or not hac or float(hac) < last:
                continue
            last = float(hac)
            sel.append((H.dk(stem), {r[0]: r[1] for r in rows}, float(hac)))
        if len(sel) < 10 or hs not in fj:
            continue
        kur = sorted({k for s in sel for k in s[1]})
        ki = {k: i for i, k in enumerate(kur)}
        Lm = np.zeros((len(kur), len(sel)))
        for i, (_, lots, _) in enumerate(sel):
            for k, v in lots.items():
                Lm[ki[k], i] = v
        t = np.array([s[0] for s in sel])
        Ld, Hd = yogun(t, Lm, np.array([s[2] for s in sel]), 1)
        out[hs] = {"hs": hs, "gun": gun, "step": 1, "kur": kur, "ki": ki, "L": Ld, "H": L._ffill(Hd),
                   "P": L._ffill(H.ffill_tam(fj[hs])), "X": xmf,
                   # gerçek son veri dakikası: P gün sonuna kadar ileri doldurulduğu için ondan okunamaz (15.12 hatası)
                   "son": max((H.dk(k) for k in fj[hs]), default=-1)}
    return out


# ---------------------------------------------------------------- aile adaptörleri
def _stop_bp(tk: dict, k: dict) -> float:
    o = tk.get("oyn1")
    o = o if o == o and o is not None else 8.0
    return max(k.get("stop_min_bp", 25.0), k.get("stop_oyn_kat", 2.5) * o)


TEYIT = {
    "vwap": lambda tk, y: (tk.get("vwap_bp") or 0) * y > 0,
    "orb": lambda tk, y: tk.get("orb", 0) == y,
    "ema": lambda tk, y: tk.get("ema5") == y and tk.get("ema15") == y,
    "rs": lambda tk, y: (tk.get("rs15") or 0) * y > 0 and (tk.get("rvol15") or 0) > 1.3,
    "og": lambda tk, y: ((tk.get("og_ust_bp") or -1) > 0) if y > 0 else ((tk.get("og_alt_bp") or 1) < 0),
}


def teyit_sayisi(tk: dict, yon: int, adlar: list[str]) -> int:
    return sum(1 for a in adlar if a in TEYIT and TEYIT[a](tk, yon))


def alarm_listesi(gun: str) -> list[dict]:
    """Bugünün alarmları (yön çözülmüş). Tur başına BİR kez okunur (her dakika okumak replay'i dakikalarca sürdürüyordu)."""
    import akd30_karne as K
    try:
        als, _ = K.alarmlari_oku(gun)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for a in als:
        y = K.beklenen_yon(a)
        if y and a.get("an"):
            out.append({"id": a.get("id"), "hs": a.get("hisse"), "yon": y, "m": L.dk(a["an"]), "tip": a.get("tip"),
                        "kurum": a.get("kurum")})
    return out


def f1_aday(panel: dict, m: int, als: list[dict], bekleyen: dict, k: dict, ad: str = "F1") -> list[dict]:
    """Alarm + teknik teyit. bekleyen: {alarm_id: alarm} (gün içinde birikir); teyit gelen ya da süresi dolan düşer."""
    if not k.get("aktif"):
        return []
    tipler = set(k.get("tipler") or [])
    for a in als:
        if a["m"] > m or a["id"] in bekleyen or (tipler and a["tip"] not in tipler):
            continue
        if k.get("yonler") and a["yon"] not in k["yonler"]:
            continue
        sd = panel.get(a["hs"])
        if k.get("xu") and sd is not None:   # ≤m: XU030 açılıştan alarm anına yönü alarm yönüne göre ('ayni'/'ters')
            x0, x1 = sd["X"][L.ACILIS], sd["X"][a["m"]]
            xu = (x1 / x0 - 1) * a["yon"] if x0 == x0 and x1 == x1 and x0 else 0.0
            if (k["xu"] == "ters" and xu >= 0) or (k["xu"] == "ayni" and xu <= 0):
                continue
        b = dict(a, durum="bekliyor")
        if k.get("ters"):   # alarmın TERSİ (F3: gün içi alarm yön toplamı 60 dk IC −0,057; ön kayıt ILERI kartı)
            b["yon"] = -a["yon"]
        bekleyen[a["id"]] = b
    out = []
    W = int(k.get("pencere_dk", 30))
    for aid, b in bekleyen.items():
        if b["durum"] != "bekliyor":
            continue
        if m - b["m"] > W:
            b["durum"] = "teyitsiz"
            continue
        sd = panel.get(b["hs"])
        if not sd:
            continue
        tk = L.teknik(sd, m)
        if not tk:
            continue
        n = teyit_sayisi(tk, b["yon"], k.get("teyitler", ["vwap", "ema", "rs"]))
        if n >= int(k.get("en_az", 2)):
            b["durum"] = "teyit"
            stop = _stop_bp(tk, k)
            out.append({"aile": ad, "hs": b["hs"], "yon": b["yon"], "m": m, "stop_bp": round(stop, 1),
                        "hedef_R": k.get("hedef_R", 2.0), "ufuk": k.get("ufuk", 60),
                        "neden": f"{'TERS ' if k.get('ters') else ''}{b['tip']} {b['kurum'] or ''} alarmı {b['m'] // 60:02d}:{b['m'] % 60:02d} "
                                 f"+ teyit {n}/{len(k.get('teyitler', []))}", "alarm": aid})
    return out


def f2_aday(panel: dict, m: int, k: dict) -> list[dict]:
    if not k.get("aktif"):
        return []
    try:
        import sinyal_f2
    except Exception as e:  # noqa: BLE001
        _DUSEN["f2"] = type(e).__name__
        return []
    out, dusen = [], []
    for hs, sd in panel.items():
        try:
            s = sinyal_f2.canli_tespit(sd, m)
        except Exception as e:  # noqa: BLE001
            dusen.append(type(e).__name__)
            continue
        for x in (s if isinstance(s, list) else [s] if s else []):
            out.append({"aile": "F2", "hs": hs, "yon": int(x["yon"]), "m": m, "stop_bp": x.get("stop_bp"),
                        "hedef_R": x.get("hedef_R"), "ufuk": x.get("ufuk", 60), "iz_bp": x.get("iz_bp"),
                        "neden": x.get("neden", "algo erken tespit"), "kurum": x.get("kurum")})
    if len(dusen) * 2 > len(panel):           # tek hissenin eksik verisi olağan; çoğu düşüyorsa bölüm bozuk
        _DUSEN["f2"] = dusen[-1]
    return out


def f3_aday(panel: dict, m: int, k: dict) -> list[dict]:
    if not k.get("aktif") or m % 5:
        return []
    try:
        import sinyal_f3
        model = json.loads((AKD / "veri" / "sinyal_f3_model.json").read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        _DUSEN["f3"] = type(e).__name__
        return []
    sk, dusen = {}, []
    for hs, sd in panel.items():
        try:
            v = sinyal_f3.skor(sd, m, model)
        except Exception as e:  # noqa: BLE001
            dusen.append(type(e).__name__)
            continue
        if v is not None and v == v:
            sk[hs] = float(v)
    if len(dusen) * 2 > len(panel):
        _DUSEN["f3"] = dusen[-1]
    if len(sk) < 15:
        return []
    srt = sorted(sk, key=sk.get)
    q = max(1, int(len(srt) * k.get("dilim", 0.1)))
    out = []
    for hs, y in [(h, 1) for h in srt[-q:]] + [(h, -1) for h in srt[:q]]:
        if (y == 1 and not k.get("al", True)) or (y == -1 and not k.get("sat", True)):
            continue
        out.append({"aile": "F3", "hs": hs, "yon": y, "m": m, "stop_bp": k.get("stop_bp"), "hedef_R": k.get("hedef_R"),
                    "ufuk": k.get("ufuk", 60), "neden": f"meta skor {'üst' if y > 0 else 'alt'} %{int(100 * k.get('dilim', .1))}"})
    return out


def f5_aday(panel: dict, m: int, k: dict) -> list[dict]:
    """Endeks gün içi momentumu (F5): 17:00'de açılış→16:00 XU030 yönü güçlüyse son saat aynı yönde (VİOP F_XU030 vekili)."""
    if not k.get("aktif") or m != int(k.get("an_dk", 1020)) or not panel:
        return []
    X = next(iter(panel.values()))["X"]
    x0, x1 = X[L.ACILIS], X[int(k.get("olcum_dk", 960))]
    if not (x0 == x0 and x1 == x1 and x0):
        return []
    r = 1e4 * (x1 / x0 - 1)
    if abs(r) < float(k.get("esik_bp", 0)):
        return []
    return [{"aile": "F5", "hs": "XU030", "yon": 1 if r > 0 else -1, "m": m, "stop_bp": k.get("stop_bp"), "hedef_R": None,
             "ufuk": "kapanis", "neden": f"XU030 açılış→16:00 {r:+.0f} bp (gün içi momentum, son saat)"}]


# ---------------------------------------------------------------- takip
def _fiyat(sd: dict, i: int) -> float | None:
    v = sd["P"][i] if i < len(sd["P"]) else float("nan")
    return None if v != v else float(v)


def takip(s: dict, sd: dict, m: int) -> None:
    """Açık sinyali m'ye kadar ilerlet (stop/hedef/iz/zaman). s yerinde güncellenir."""
    if s["durum"] != "acik":
        return
    if s.get("giris") is None:
        e = _fiyat(sd, s["m"] + 1)
        if e is None or m < s["m"] + 1:
            return
        s["giris"], s["x_giris"] = e, float(sd["X"][s["m"] + 1])
        s["son_i"] = s["m"] + 1
    son = L.KAPANIS if isinstance(s["ufuk"], str) else min(L.KAPANIS, s["m"] + 1 + int(s["ufuk"]))
    for i in range(s["son_i"] + 1, min(m, son) + 1):
        q = _fiyat(sd, i)
        if q is None:
            continue
        r = s["yon"] * 1e4 * (q / s["giris"] - 1)
        s["mfe"], s["mae"] = max(s.get("mfe", 0.0), r), min(s.get("mae", 0.0), r)
        s["son_i"], s["anlik_bp"] = i, round(r, 1)
        st_bp, hR, iz = s.get("stop_bp"), s.get("hedef_R"), s.get("iz_bp")
        neden = ("stop" if st_bp and r <= -st_bp else "hedef" if st_bp and hR and r >= hR * st_bp
                 else "iz" if iz and s["mfe"] >= iz and r <= s["mfe"] - iz else None)
        if neden or i >= son:
            kapat(s, sd, i, neden or "zaman")
            return


def _kayma(giris) -> float | None:
    """Sozlesmeden hisse basi gidis-donus kayma bp (sinyal_lab.kayma; sozlesme yoksa 10). Hata -> None: kapanis kaydi yine yazilir."""
    try:
        return L.kayma(giris)
    except Exception:  # noqa: BLE001
        return None


def kapat(s: dict, sd: dict, i: int, neden: str) -> None:
    q = _fiyat(sd, i) or s["giris"]
    x = float(sd["X"][i]) if sd["X"][i] == sd["X"][i] else s["x_giris"]
    brut = s["yon"] * 1e4 * (q / s["giris"] - 1)
    fz = brut - s["yon"] * 1e4 * (x / s["x_giris"] - 1)
    k = _kayma(s["giris"])
    s.update(durum="kapandi", cikis=q, cikis_m=i, neden_cikis=neden, brut_bp=round(brut, 1),
             fazla_bp=round(fz, 1), net_bp=round(brut - L.MALIYET, 1),
             # 16.12 W5 EK (rapor): net_bp ESKI 10 bp tabaninda kalir (kayit dosyasinda iki anlam karismasin; D07/D05 muhru:
             # yalniz yeni alan). Ayni (kayma) taban: net_kn_bp = brut - kayma, fazla_kn_bp = XU030 fazlasi - kayma (manset).
             kayma_bp=None if k is None else round(k, 1), net_kn_bp=None if k is None else round(brut - k, 1),
             fazla_kn_bp=None if k is None else round(fz - k, 1))
    with KAYIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps({k: v for k, v in s.items() if k not in ("son_i",)}, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- tur
def _durum_oku(gun: str) -> dict:
    try:
        d = json.loads(DURUM.read_text(encoding="utf-8"))
        if d.get("gun") == gun:
            return d
    except Exception:  # noqa: BLE001
        pass
    return {"gun": gun, "acik": [], "kapanan": [], "bekleyen": {}, "gorulen": []}


def adim(d: dict, panel: dict, m: int, kr: dict, als: list[dict]) -> list[dict]:
    """Tek karar dakikası: aday üret, tekille, aç; açıkları takip et. Döner: yeni açılanlar."""
    A = kr.get("aileler", {})
    adaylar = f2_aday(panel, m, A.get("F2", {})) + f3_aday(panel, m, A.get("F3", {})) + f5_aday(panel, m, A.get("F5", {}))
    for ad, k in A.items():   # alarm türü aileler (F1 yönlü, F1T ters ...): her ailenin kendi bekleme listesi
        if k.get("tur") == "alarm" or ad == "F1":
            adaylar += f1_aday(panel, m, als, d["bekleyen"].setdefault(ad, {}), k, ad)
    yeni = []
    acik_hs = {(s["hs"], s["aile"]) for s in d["acik"] if s["durum"] == "acik"}
    for a in adaylar:
        if m + 1 > L.SON_GIRIS or (a["hs"], a["aile"]) in acik_hs:
            continue
        durum = A.get(a["aile"], {}).get("hukum", "BELIRSIZ")
        s = dict(a, gun=d["gun"], an=f"{m // 60:02d}:{m % 60:02d}", seviye=SEVIYE.get(durum, "İZLEME"),
                 hukum=durum, durum="acik", giris=None, mfe=0.0, mae=0.0)
        s["id"] = f"{d['gun']}-{a['aile']}-{a['hs']}-{s['an']}"
        d["acik"].append(s)
        acik_hs.add((a["hs"], a["aile"]))
        yeni.append(s)
    for s in d["acik"]:
        sd = panel.get(s["hs"]) or (_endeks_sd(panel) if s["hs"] == "XU030" else None)
        if s["durum"] == "acik" and sd is not None:
            takip(s, sd, m)
    d["kapanan"] += [s for s in d["acik"] if s["durum"] == "kapandi"]
    d["acik"] = [s for s in d["acik"] if s["durum"] == "acik"]
    return yeni


def _endeks_sd(panel: dict) -> dict | None:
    if not panel:
        return None
    X = next(iter(panel.values()))["X"]
    return {"hs": "XU030", "P": X, "X": X}


def son_dakika(panel: dict, an: str | None = None) -> int:
    """Karar verilebilecek son dakika = gerçek veri gelen son dakika (saatle de sınırlı).
    15.12.2026 düzeltmesi: eskiden ileri doldurulmuş P'den okunuyordu → ilk turda hep 18:00 çıkıyor, motor günü
    bayat fiyatla 18:00'e kadar 'oynatıp' son_m=1080 yazıyor, sonraki turlar hiçbir dakikayı işlemiyordu
    (03.12'den beri 0 sinyal)."""
    son = max((int(sd.get("son", L.KAPANIS)) for sd in panel.values()), default=-1)
    if an is None:
        an = dt.datetime.now().strftime("%H:%M")
    hh, mm = an.split(":")[:2]
    return min(son, int(hh) * 60 + int(mm) - 1, L.KAPANIS)


def tur(an: str | None = None) -> str:
    """Canlı tur (akd30_canli). Son işlenen dakikadan şimdiye kadar her dakika için adım atar."""
    gun = dt.date.today().isoformat()
    _DUSEN.clear()
    kr = kurallar()
    if not any(v.get("aktif") for v in kr.get("aileler", {}).values()):
        return "sinyal kapalı" + _dusen_satiri()
    panel = canli_panel(gun)
    if not panel:
        return "sinyal veri yok"
    d = _durum_oku(gun)
    son = son_dakika(panel, an)
    if d.get("son_m", 0) > son:   # 03-15.12 hatasının bıraktığı ileri atlamış durum: günü baştan kur
        d = {"gun": gun, "acik": [], "kapanan": [], "bekleyen": {}, "gorulen": []}
    bas = max(d.get("son_m", L.ACILIS + 14), L.ACILIS + 14)
    yeni, als = [], alarm_listesi(gun)
    for m in range(bas + 1, son + 1):
        yeni += adim(d, panel, m, kr, als)
    d["son_m"] = max(bas, son)
    DURUM.write_text(json.dumps(d, ensure_ascii=False, default=float), encoding="utf-8")
    yaz(d)
    s = sum(1 for x in yeni if x["seviye"] == "SİNYAL")
    return f"sinyal +{len(yeni)} ({s} bağıran) açık {len(d['acik'])} kapanan {len(d['kapanan'])}" + _dusen_satiri()


def _kisa(s: dict) -> dict:
    return {k: s.get(k) for k in ("id", "aile", "hs", "yon", "an", "seviye", "hukum", "giris", "stop_bp", "hedef_R",
                                   "ufuk", "neden", "anlik_bp", "mfe", "mae", "neden_cikis", "net_bp", "fazla_bp",
                                   "fazla_kn_bp", "kayma_bp")}


def yaz(d: dict) -> None:
    o = {"gun": d["gun"], "an": dt.datetime.now().strftime("%H:%M"), "acik": [_kisa(s) for s in d["acik"]][-30:],
         "kapanan": [_kisa(s) for s in d["kapanan"]][-40:], "karne": karne(),
         "bekleyen": [{"aile": a, "hs": b["hs"], "yon": b["yon"], "tip": b.get("tip"), "kurum": b.get("kurum"), "durum": b["durum"],
                       "an": f"{b['m'] // 60:02d}:{b['m'] % 60:02d}"}
                      for a, bb in d["bekleyen"].items() for b in list(bb.values())[-20:]], "kural": {
             a: {"hukum": v.get("hukum"), "ozet": v.get("ozet")} for a, v in kurallar().get("aileler", {}).items()}}
    CIKTI.write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":"), default=float), encoding="utf-8")


def manset(v: list[dict]) -> dict | None:
    """16.12 W5 (D03 + D04 + D10) karne MANŞETİ (yalnız gösterim/rapor): XU030 fazlası kayma-net, gün portföyü ortalaması + tG;
    ham (kıyassız) kayma-net ikinci satır. Hiçbir karar/kapı/Telegram bunu okumaz. Hata → None (döngü durmaz)."""
    try:
        f, b = L.ozet(v, "fazla_bp", 0.0), L.ozet(v, "brut_bp", 0.0)
        if "kn_gp_bp" not in f:
            return {"n": f.get("n")}
        return {"birim": "XU030 fazlası, kayma-net, gün portföyü", "net_bp": f["kn_gp_bp"], "tG": f["kn_tG"],
                "tN": f["kn_tN"], "n": f["n"], "gun": f["gun"], "isabet": f["kn_isabet"], "kayma_ort": f["kayma_ort"],
                "ham_bp": b["kn_gp_bp"], "ham_tG": b["kn_tG"]} | {
            a: f.get(c) for a, c in (("sdG", "kn_sdG"), ("mde", "kn_mde"), ("gerek_gun", "kn_gerek_gun"), ("bos_n", "bos_n"),
                                     ("net_temiz", "kn_gp_bp_temiz"), ("tG_temiz", "kn_tG_temiz")) if f.get(c) is not None}
    except Exception:  # noqa: BLE001
        return None


_BOS: dict = {}   # kayıt id -> D13 boşluk dk (kapanmış kayıt değişmez; süreç boyunca önbellek)


def _bosluk_isaretle(R: list[dict]) -> None:
    """D13 (karne yan alanı, 16.12): giriş m+1 → çıkış cikis_m penceresinde ≥3 dk ham 1 dk verisi yok (hisse ya da XU030;
    P ileri doldurulduğu için stop/çıkış bayat fiyatla hesaplanmış olabilir) → r['bosluk'] = True. Yalnız bellekte (kayıt dosyası
    yazılmaz); gün dosyası önbellekte olmayan kayıt için gün başına bir kez okunur. Hata → bayrak yok, karne eskisi gibi."""
    try:
        import karne_olcu as KO
        eks: dict = {}
        for r in R:
            if r.get("durum") == "kapandi" and r.get("id") and r["id"] not in _BOS and r.get("cikis_m") is not None:
                eks.setdefault(r["gun"], []).append(r)
        for g, rr in eks.items():
            try:
                f = json.loads((L.KOK / "anlik" / g / "fiyat_1dk.json").read_text(encoding="utf-8")).get("f") or {}
            except Exception:  # noqa: BLE001
                continue
            for r in rr:
                _BOS[r["id"]] = KO.bosluk_dk(f.get(r["hs"]), int(r["m"]) + 1, int(r["cikis_m"]), f.get("XU030"))
        for r in R:
            b = _BOS.get(r.get("id"))
            if b is not None:
                r["bosluk"] = b >= KO.BOSLUK_DK
    except Exception:  # noqa: BLE001
        return


def karne(yol: Path = KAYIT) -> dict:
    """Canlı (ileri) karne: aile × seviye. 'manset' = XU030 fazlası kayma-net (gün portföyü, 16.12 W5; gösterim).
    Üst düzey alanlar AYNEN eski hakem: net bp (ham, 10 bp maliyet sonrası), isabet, gün kümeli t + 'fazla' (brüt fazla ort);
    ON_KAYIT sinyal_0312:43-45 F1T terfi hakemi bunları okur (t ≥ 3 ve fazla > 0), değiştirilmez."""
    R = []
    if yol.exists():
        for ln in yol.read_text(encoding="utf-8").splitlines():
            try:
                R.append(json.loads(ln))
            except Exception:  # noqa: BLE001
                pass
    _bosluk_isaretle([r for r in R if r.get("kaynak") != "replay"])
    out = {}
    for r in R:
        if r.get("kaynak") == "replay":
            continue
        out.setdefault(f"{r['aile']}|{r['seviye']}", []).append(r)
    def _hakem(v: list[dict]) -> dict:   # eski alan kümesi birebir (ozet'in 16.12 ek alanları smot.json'a taşınmaz)
        o = L.ozet(v, "brut_bp")
        return {a: o[a] for a in L.OZET_ESKI if a in o} | {"fazla": L.ozet(v, "fazla_bp", 0.0).get("net_bp")}
    return {k: {"manset": manset(v)} | _hakem(v) for k, v in out.items()}


# ---------------------------------------------------------------- geçmiş günü oynat (canlı = backtest eşliği)
def replay(gun: str, kr: dict | None = None) -> list[dict]:
    kr = kr or kurallar()
    P = L.panel()
    panel = {hs: sd for (hs, g), sd in P.items() if g == gun}
    d = {"gun": gun, "acik": [], "kapanan": [], "bekleyen": {}, "gorulen": []}
    global KAYIT
    eski, KAYIT = KAYIT, Path(L.KOK / "_bos_replay.jsonl")
    try:
        als = alarm_listesi(gun)
        for m in range(L.ACILIS + 15, L.KAPANIS + 1):
            adim(d, panel, m, kr, als)
    finally:
        KAYIT = eski
        try:
            Path(L.KOK / "_bos_replay.jsonl").unlink()
        except OSError:
            pass
    return d["kapanan"]


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "replay":
        K = replay(a[1])
        print(f"{a[1]}: {len(K)} sinyal")
        for s in K[:40]:
            print(f"  {s['an']} {s['aile']} {s['hs']:<6} {'AL ' if s['yon'] > 0 else 'SAT'} {s['seviye']:<7} "
                  f"net {s['net_bp']:+.1f} bp ({s['neden_cikis']}) {s['neden']}")
        if K:
            print("manşet (XU030 fazlası kayma-net, gün portföyü):", manset([dict(s) for s in K]))
            print("ham (10 bp eski taban):", L.ozet([dict(s) for s in K], "brut_bp"))
    elif a and a[0] == "karne":
        print(json.dumps(karne(), ensure_ascii=False, indent=1))
    elif a and a[0] in ("-h", "--help"):
        print(__doc__)
    else:
        print(tur())
