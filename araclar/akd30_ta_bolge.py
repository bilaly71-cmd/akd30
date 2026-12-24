"""AKD30 teknik bölge dosyası (LLM'siz): BIST30 + XU030 için gün içi bölgeler -> ta_bolge.json (TASARIM.md Şema 1).

Kaynak: Efloud sistemi klon.py olguları (Bilal'in TV çizimlerinin kaynağı) + o günün setup kayıtları.
klon modülü import edilir, yalnız veri + olgular(s) çağrılır; PNG / kilit / görüş / TV JS üretilmez.
Veri: tamotor. 09.12.2026'dan beri TV askıda (TV_ASKIDA.txt): BIST mumları tamotor/tvsiz.py ile Fintables'tan, Fintables
çekilemezse Yahoo'dan (~15 dk gecikmeli); TV açılınca yine TradingView. Gerçek kaynak "veri" alanında ve log satırındaki
[..] etiketinde (A07, 16.12.2026): tv | fintables | yahoo | binance; karışıksa '+' ile (ör. fintables+yahoo = en az bir
seri Yahoo'ya düştü). Etiket tamotor önbellek kaydının "kaynak" alanından okunur (kaynak_etiket); tamotor değişmez.

Kullanım (venv: "C:\\dev\\teknik analiz\\.venv\\Scripts\\python.exe"; numpy + tamotor orada):
  akd30_ta_bolge.py --tam              1D,1H,15m,5m (seans öncesi, ~1-2 dk)
  akd30_ta_bolge.py --hizli            yalnız 15m,5m; dosyadaki 1D/1H bölgeleri aynen kalır (15 dk'da bir)
  akd30_ta_bolge.py --sembol THYAO     tek sembol (dosyadaki diğer semboller korunur)
  akd30_ta_bolge.py --kuru             yazmadan özet bas
  --setup-tarih 20261106               setup kaydı gününü elle ver (test; varsayılan = bölge günü)

Eşleme kuralları (vekil, test edilmedi; varsayımlar satır yorumlarında):
  kons -> orta noktası fiyatın üstündeyse arz, altındaysa talep; OB talep/arz (klon d['talep'/'arz']) aynen
  lik ust/alt -> likidite_ust/alt (fiyat ±0,1 ATR dar bant); imb -> imb_ust/imb_alt (yalnız açık / kısmen dolmuş)
  range (aktif, yoksa dış) lo/hi/eq -> range_alt/range_ust/range_eq (±0,1 ATR); trend destek/direnç -> destek/direnc (bugünkü değer)
  range kırılmışsa ölçülü hareket (range yüksekliği) -> hedef
  guc 1-5 = TF ağırlığı (1D 5, 1H 4, 15m 3, 5m 2) - 1 + güç eki (-1/0/+1)
  gecersiz: long -> lo - 0,25 ATR(tf), short -> hi + 0,25 ATR(tf); hedef: yön tarafında ilk 2 likidite/range ucu (aynı ya da üst TF)
  uzaklık süzgeci 1D/1H ±%8, 15m/5m ±%3; TF başına ≤8 bölge; örtüşen aynı aile bölgeler birleşir (üst TF kazanır)
Her sembol hatası sessiz geçer (stderr + "hatalar"); dosya atomik yazılır (tmp + replace). Yatırım tavsiyesi değildir.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
CIKTI = KOK / "data" / "raw" / "akd30_pano" / "ta_bolge.json"
KLON_DIZIN = Path(r"C:\dev\efloud-kayit\sistem")
SETUP_DIZIN = Path(r"C:\dev\robot\kayit")
TV_ASKIDA = Path(r"C:\dev\bin\TV_ASKIDA.txt")   # A07: önbellek kaydında "kaynak" alanı yoksa etiket yedeği (tvsiz şalteri)
SURUM = 1

try:
    import evren  # noqa: E402  A20: BIST30 tek kaynak (araclar/evren.py)
except ModuleNotFoundError:   # dosya yoluyla yüklenince araclar/ sys.path'te olmayabilir
    sys.path.insert(0, str(Path(__file__).resolve().parent)); import evren  # noqa: E402,E702

BIST30 = list(evren.BIST30)   # liste kopyası: aşağıda `+ ["XU030"]` liste ister
SEMBOLLER = BIST30 + ["XU030"]

# Toplu ön çekim (24.12.2026): Fintables saatlik kotası sembol sembol çekimde her saatin 4. koşusunda bitiyordu. TF -> (tvsiz tablosu,
# gün atlayınca sorgu başına kod, 15 dakikalık boşlukta sorgu başına kod); cevap 300 satırı aşarsa tvsiz o parçayı kendisi tek tek çeker.
TOPLU = {"1D": ("gunluk", 60, 60), "1H": ("saatlik", 24, 60), "15m": ("15dk", 7, 60), "5m": ("5dk", 2, 20)}
TF_TAM = ["1D", "1H", "15m", "5m"]
TF_HIZLI = ["15m", "5m"]
TF_AGIRLIK = {"1D": 5, "1H": 4, "15m": 3, "5m": 2}
TF_SIRA = {"1D": 0, "1H": 1, "15m": 2, "5m": 3}
UZAK = {"1D": 0.08, "1H": 0.08, "15m": 0.03, "5m": 0.03}
TF_MAKS = 8
DAR_ATR = 0.10          # lik / range ucu / trend çizgisi bant yarı genişliği
GECERSIZ_ATR = 0.25
SETUP_ATR = 0.25        # setup koşulunda bölge yoksa giris ± 0,25 ATR(5m)
HEDEF_MIN_ATR = 0.25    # hedef, bölgenin ucundan en az bu kadar ötede olmalı (bitişik seviye hedef sayılmaz)
ISCI = 4                # paralel sembol (08.11 ölçüm: 6 işçide TV 10060 zaman aşımları -> Yahoo düşüşü; 4 + 1 TV tekrarı)
TV_TEKRAR = 1           # TV zaman aşımında sembol başı tekrar

YON_TUR = {"talep": "long", "imb_alt": "long", "destek": "long", "range_alt": "long", "likidite_alt": "long",
           "arz": "short", "imb_ust": "short", "direnc": "short", "range_ust": "short", "likidite_ust": "short",
           "range_eq": "notr"}
# Birleştirme ailesi: aynı ailede örtüşen bölgeler birleşir (talep ≈ imb_alt alan bölgesi; lik/hedef/eq kendi başına)
AILE = {"talep": "alan_alt", "imb_alt": "alan_alt", "arz": "alan_ust", "imb_ust": "alan_ust",
        "likidite_alt": "uc_alt", "range_alt": "uc_alt", "likidite_ust": "uc_ust", "range_ust": "uc_ust"}


# ---------------------------------------------------------------- saf yardımcılar (testli; numpy/klon gerektirmez)
def yuvarla(x):
    if x is None:
        return None
    x = float(x)
    return round(x, 2) if abs(x) >= 10 else round(x, 4)


def bolge_gunu(simdi: dt.datetime) -> dt.date:
    """Bölgelerin hizmet ettiği seans günü: hafta sonu -> pazartesi; hafta içi 18:30 sonrası -> sonraki iş günü."""
    g = simdi.date()
    if simdi.weekday() < 5 and simdi.time() >= dt.time(18, 30):
        g += dt.timedelta(days=1)
    from akd30_viop import seans_gunu, sonraki_seans      # 23.12: 31.12 akşamı 01.01 (tatil) için bölge üretiliyordu
    return g if seans_gunu(g) else sonraki_seans(g)


def sayi_tr(t: str) -> float:
    """'332,75' -> 332.75 ; '11.250,5' -> 11250.5 ; '31.4' -> 31.4"""
    t = t.strip()
    if "," in t:
        return float(t.replace(".", "").replace(",", "."))
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", t):
        return float(t.replace(".", ""))
    return float(t)


_ARALIK = re.compile(r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)\s*[-–]\s*(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)")


def kosul_bolge(kosul: str, giris: float):
    """Koşul metninde girişi içeren ilk 'a-b' aralığı (lo, hi); yoksa None. Saat aralıkları (16:15) eşleşmez: ':' rakamı ayırır."""
    for m in _ARALIK.finditer(kosul or ""):
        try:
            a, b = sayi_tr(m.group(1)), sayi_tr(m.group(2))
        except ValueError:
            continue
        lo, hi = min(a, b), max(a, b)
        if lo < hi and lo <= giris <= hi and (hi - lo) / giris < 0.05:    # %5'ten geniş aralık bölge değil (bağlam)
            return lo, hi
    return None


def setup_bolge(st: dict, atr5: float | None, tazelendi: str) -> dict:
    """Setup kaydı -> setup_giris bölgesi."""
    giris = float(st["giris"])
    yon = st.get("yon") if st.get("yon") in ("long", "short") else "notr"
    ar = kosul_bolge(st.get("kosul", ""), giris)
    if ar:
        lo, hi, kay = ar[0], ar[1], "koşuldaki bölge"
    else:
        w = SETUP_ATR * (atr5 or giris * 0.002)    # ATR yoksa ≈ %0,2 (vekil)
        lo, hi, kay = giris - w, giris + w, "giriş ±0,25 ATR5m"
    hed = [float(st[k]) for k in ("hedef1", "hedef2") if st.get(k) is not None]
    return {"id": f"{st['kod']}-setup-{st.get('saat', '')}-{giris:g}", "tur": "setup_giris", "yon": yon,
            "tf": st.get("tf") or "5m", "lo": yuvarla(lo), "hi": yuvarla(hi), "guc": 4, "kaynak": "setup",
            "not": f"setup {st.get('kurgu', '')} {st.get('saat', '')} ({kay})".strip(),
            "gecersiz": yuvarla(st.get("stop")), "hedef": [yuvarla(x) for x in hed], "tazelendi": tazelendi,
            "dokunus": None, "yas_gun": 0, "yuvarlak": yuvarlak_mi(lo, hi),
            "setup": {k: st.get(k) for k in ("saat", "kurgu", "giris", "stop", "hedef1", "hedef2", "kosul")}}


def setup_oku(gun: str, dizin: Path = SETUP_DIZIN) -> dict:
    """setup_<YYYYAAGG>*.json -> {kod: [kayıt]}; aynı kod+yön+giriş tekrarında sonraki dosya kazanır."""
    out: dict = {}
    for f in sorted(glob.glob(str(dizin / f"setup_{gun}*.json"))):
        try:
            veri = json.loads(Path(f).read_text(encoding="utf-8-sig"))
        except Exception as e:
            print(f"UYARI setup {f}: {str(e)[:80]}", file=sys.stderr)
            continue
        for st in veri if isinstance(veri, list) else veri.get("setuplar", []):
            if not isinstance(st, dict) or not st.get("kod") or st.get("giris") is None:
                continue
            L = out.setdefault(st["kod"].upper(), [])
            L[:] = [x for x in L if (x.get("yon"), x.get("giris")) != (st.get("yon"), st.get("giris"))]
            L.append(st)
    return out


def _guc(tf: str, ek: int) -> int:
    return max(1, min(5, TF_AGIRLIK[tf] - 1 + ek))


def yas_gun(tarih, bugun: dt.date | None = None):
    """Olgu tarih alanı ('17.09.2025 09:00') -> bugüne takvim günü; yoksa None."""
    try:
        g = dt.datetime.strptime(str(tarih)[:10], "%d.%m.%Y").date()
    except (TypeError, ValueError):
        return None
    return ((bugun or dt.date.today()) - g).days


YUVARLAK_ORAN = 0.002


def yuvarlak_mi(lo: float, hi: float) -> bool:
    """Bölge kenarı (lo, hi ya da dar bantta orta) fiyat kademesindeki yuvarlak sayıya %0,2 içinde mi.
    Kademe = 5 x 10^(basamak-2): 297 -> 5 (295, 300); 50 -> 0,5 (50,00); 6,5 -> 0,05; 11.000 -> 500.
    Gerekçe: _notlar/akd30/ta/ARASTIRMA.md (Chung & Bellotti 2021, Osler: yuvarlak sayıda emir yığılması)."""
    import math
    ref = (lo + hi) / 2
    if ref <= 0:
        return False
    adim = 5 * 10 ** (math.floor(math.log10(ref)) - 2)
    for x in (lo, hi, ref):
        en_yakin = round(x / adim) * adim
        if en_yakin > 0 and abs(x - en_yakin) / x <= YUVARLAK_ORAN:
            return True
    return False


def _bolge(sem, tf, tur, lo, hi, guc, kaynak_tip, notu, atr, yon=None, dokunus=None, tarih=None):
    yon = yon or YON_TUR.get(tur, "notr")
    if tur == "hedef":         # ölçülü hareket hedefi bir giriş bölgesi değil: geçersizlik/hedef yok
        gec = None
    elif yon == "long":
        gec = lo - GECERSIZ_ATR * atr
    elif yon == "short":
        gec = hi + GECERSIZ_ATR * atr
    else:
        gec = None
    return {"id": f"{sem}-{tf}-{kaynak_tip}-{lo:.2f}", "tur": tur, "yon": yon, "tf": tf, "lo": float(lo), "hi": float(hi),
            "guc": int(guc), "kaynak": "klon", "not": notu, "gecersiz": gec, "hedef": [],
            "dokunus": dokunus, "yas_gun": yas_gun(tarih)}


def _ob_dokunus(durum):
    durum = str(durum or "")
    return 0 if durum.startswith("taze") else (1 if durum.startswith("1 kez") else None)


def adaylar(sem: str, d: dict) -> list[dict]:
    """Tek TF olgu sözlüğü (klon.olgular çıktısı ya da olgular.json'daki tf öğesi) -> aday bölgeler (süzgeçsiz)."""
    tf, f, a = d["tf"], float(d["fiyat"]), float(d["atr"])
    w = DAR_ATR * a
    out = []
    # konsolidasyon: tüm bantlar (klon d['kons']); taraf orta noktaya göre (fiyat içindeyse orta noktası hangi yandaysa)
    for z in d.get("kons") or []:
        mid = (z["lo"] + z["hi"]) / 2
        tur = "arz" if mid > f else "talep"
        ek = 1 if (z.get("onem", 0) >= 5 or z.get("dokunus", 0) >= 6) else (-1 if z.get("onem", 0) < 3 else 0)
        out.append(_bolge(sem, tf, tur, z["lo"], z["hi"], _guc(tf, ek), "kons",
                          f"{tf} konsolidasyon, {z.get('dokunus', 0)} dokunuş, önem {z.get('onem', 0)}", a,
                          dokunus=z.get("dokunus"), tarih=z.get("tarih")))
    # order block talep/arz (klon zaten fiyata göre ayırıyor: talep hi <= f+0,5ATR, arz lo >= f-0,5ATR)
    for taraf in ("talep", "arz"):
        for z in d.get(taraf) or []:
            ek = 0 if str(z.get("durum", "")).startswith("taze") else -1
            out.append(_bolge(sem, tf, taraf, z["lo"], z["hi"], _guc(tf, ek), "ob", f"{tf} OB {taraf} ({z.get('durum', '')})", a,
                              dokunus=_ob_dokunus(z.get("durum")), tarih=z.get("tarih")))
    # likidite: dar bant
    lik = d.get("lik") or {}
    for taraf, tur in (("ust", "likidite_ust"), ("alt", "likidite_alt")):
        for z in lik.get(taraf) or []:
            p = float(z["fiyat"])
            clean = "clean" in str(z.get("tur", ""))
            ek = 1 if (clean or z.get("guc", 1) >= 2) else 0
            out.append(_bolge(sem, tf, tur, p - w, p + w, _guc(tf, ek), "lik", f"{tf} likidite {z.get('tur', '')} {yuvarla(p)} (alınmadı)", a,
                              dokunus=2 if clean else None, tarih=z.get("tarih")))   # clean = eşit tepe/dip -> 2 dokunuş
    # imbalance: yalnız açık / kısmen dolmuş (imb_yeni = yeni dolmuş, alınmaz)
    for anahtar, tur in (("imb_alt", "imb_alt"), ("imb_ust", "imb_ust")):
        for z in d.get(anahtar) or []:
            durum = str(z.get("durum", ""))
            if not (durum == "açık" or durum.startswith("kısmen")):
                continue
            out.append(_bolge(sem, tf, tur, z["lo"], z["hi"], _guc(tf, 0 if durum == "açık" else -1), "imb", f"{tf} imbalance {durum}", a, tarih=z.get("tarih")))
    # range: aktif varsa o, yoksa dış range (range_sec)
    rg = d.get("range") or {}
    r = rg.get("aktif") or rg.get("dis")
    if r and r.get("hi", 0) > r.get("lo", 0):
        ad = "aktif" if rg.get("aktif") else "dış"
        for tur, p in (("range_alt", r["lo"]), ("range_ust", r["hi"]), ("range_eq", r["eq"])):
            # kırılmış uç rol değiştirir (flip): bant tamamen fiyatın öbür yanındaysa; fiyat bant içindeyse asıl rol kalır
            kirik = (tur == "range_alt" and p - w > f) or (tur == "range_ust" and p + w < f)
            yon = "notr" if tur == "range_eq" else ({"range_alt": "long", "range_ust": "short"}[tur] if not kirik
                                                     else {"range_alt": "short", "range_ust": "long"}[tur])
            flip = " (kırıldı, rol değişti)" if kirik else ""
            out.append(_bolge(sem, tf, tur, p - w, p + w, _guc(tf, 0 if tur != "range_eq" else -1), "range",
                              f"{tf} {ad} range {tur.split('_')[1]} {yuvarla(p)}{flip}", a, yon=yon))
        # formasyon hedefi: range kapanışla dışarıdaysa ölçülü hareket (range yüksekliği kadar)
        h = r["hi"] - r["lo"]
        if f > r["hi"]:
            p = r["hi"] + h
            out.append(_bolge(sem, tf, "hedef", p - w, p + w, _guc(tf, -1), "hedef", f"{tf} range yukarı kırılımı ölçülü hedef {yuvarla(p)}", a, yon="long"))
        elif f < r["lo"]:
            p = r["lo"] - h
            out.append(_bolge(sem, tf, "hedef", p - w, p + w, _guc(tf, -1), "hedef", f"{tf} range aşağı kırılımı ölçülü hedef {yuvarla(p)}", a, yon="short"))
    # trend çizgisi: bugünkü değer, taraf fiyata göre
    for anahtar, tur in (("trend_destek", "destek"), ("trend_direnc", "direnc")):
        t = d.get(anahtar)
        if t and t.get("deger_simdi"):
            p = float(t["deger_simdi"])
            gercek = "destek" if p < f else "direnc"      # çizgi kırıldıysa rolü fiyata göre
            ek = 1 if t.get("temas", 0) >= 4 else 0
            out.append(_bolge(sem, tf, gercek, p - w, p + w, _guc(tf, ek), "trend",
                              f"{tf} trend {anahtar.split('_')[1]} çizgisi bugün {yuvarla(p)}, {t.get('temas', 0)} temas", a,
                              dokunus=t.get("temas")))
    # sağduyu: talep fiyatın tamamen üstünde / arz tamamen altında olamaz (kons orta nokta kuralı bunu zaten sağlar; OB için güvence)
    out = [b for b in out if not (b["yon"] == "long" and b["tur"] in ("talep", "imb_alt") and b["lo"] > f)
           and not (b["yon"] == "short" and b["tur"] in ("arz", "imb_ust") and b["hi"] < f)]
    return out


def hedef_havuzu(d: dict) -> list[float]:
    """Hedef adayları: likidite + range uçları (aktif/dış)."""
    p = [float(z["fiyat"]) for k in ("ust", "alt") for z in (d.get("lik") or {}).get(k, [])]
    rg = d.get("range") or {}
    for ad in ("aktif", "dis"):
        r = rg.get(ad)
        if r:
            p += [float(r["lo"]), float(r["hi"])]
    return p


def hedef_ata(b: dict, havuz: list[float], atr: float) -> list[float]:
    m = HEDEF_MIN_ATR * atr
    if b["yon"] == "long":
        L = sorted({x for x in havuz if x > b["hi"] + m})
    elif b["yon"] == "short":
        L = sorted({x for x in havuz if x < b["lo"] - m}, reverse=True)
    else:
        return []
    return L[:2]


def uzak_mi(b: dict, fiyat: float) -> bool:
    mesafe = 0.0 if b["lo"] <= fiyat <= b["hi"] else min(abs(b["lo"] - fiyat), abs(b["hi"] - fiyat))
    return mesafe / fiyat > UZAK[b["tf"]]


def _ortusur(a: dict, b: dict) -> bool:
    return a["lo"] <= b["hi"] and b["lo"] <= a["hi"]


def secim(bolgeler: list[dict], fiyat: float, korunan: list[dict] | None = None) -> list[dict]:
    """Uzaklık süzgeci + aile içi örtüşme birleştirme (üst TF, sonra güç kazanır) + TF başına ≤ TF_MAKS.
    korunan: daha önce seçilmiş (ör. --hizli'de dosyadaki 1D/1H) bölgeler; onlara örtüşen alt TF bölgesi birleşir."""
    kalan = [b for b in bolgeler if not uzak_mi(b, fiyat)]

    def skor(b):     # üst TF önce; aynı TF'de güçlü ve yakın önce
        mes = 0.0 if b["lo"] <= fiyat <= b["hi"] else min(abs(b["lo"] - fiyat), abs(b["hi"] - fiyat)) / fiyat
        return (TF_SIRA[b["tf"]], -(b["guc"] - mes / UZAK[b["tf"]] * 2))
    kalan.sort(key=skor)
    secilen = list(korunan or [])
    sayac: dict = {}
    for b in kalan:
        if sayac.get(b["tf"], 0) >= TF_MAKS:
            continue
        aile = AILE.get(b["tur"], b["tur"])
        es = next((s for s in secilen if AILE.get(s["tur"], s["tur"]) == aile and s["yon"] == b["yon"] and _ortusur(s, b)), None)
        if es is not None:
            ek = f"+{b['tf']} {b['tur']}"
            if ek not in es["not"]:
                es["not"] = f"{es['not']}; {ek}"
            if es["tf"] != b["tf"] and es["guc"] < 5 and not es.get("_korunan"):   # dosyadan gelenin gücü her 15 dk şişmesin      # farklı TF teyidi güç ekler
                es["guc"] += 1 if b["tf"] not in es.get("_teyit", []) else 0
                es.setdefault("_teyit", []).append(b["tf"])
            continue
        secilen.append(b)
        sayac[b["tf"]] = sayac.get(b["tf"], 0) + 1
    for s in secilen:
        s.pop("_teyit", None)
        s.pop("_korunan", None)
    return secilen


def bitir(bolgeler: list[dict], havuzlar: dict, atr: dict, tazelendi: str) -> list[dict]:
    """Hedef (aynı ya da üst TF havuzu), yuvarlama, tekil id."""
    gor = set()
    for b in bolgeler:
        if b.get("kaynak") == "klon":
            havuz = [x for tf, L in havuzlar.items() if TF_SIRA[tf] <= TF_SIRA[b["tf"]] for x in L]
            if not b.get("hedef") and b["tur"] != "hedef":
                b["hedef"] = [yuvarla(x) for x in hedef_ata(b, havuz, atr.get(b["tf"]) or 0.0)]
            for k in ("lo", "hi", "gecersiz"):
                b[k] = yuvarla(b[k])
            b.setdefault("tazelendi", tazelendi)
        b["yuvarlak"] = yuvarlak_mi(b["lo"], b["hi"])
        b.setdefault("dokunus", None)
        b.setdefault("yas_gun", None)
        i, n = b["id"], 2
        while b["id"] in gor:
            b["id"] = f"{i}-{n}"
            n += 1
        gor.add(b["id"])
    return bolgeler


# ---------------------------------------------------------------- yedek: günlük pivot (akd30_seviye mantığı, pandas'sız)
def yedek_pivot(sem: str, tazelendi: str) -> dict | None:
    """klon çalışmazsa evren_ohlcv.csv günlük pivotları -> 1D destek/direnc (akd30_seviye._kume ile)."""
    import csv
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import akd30_seviye as S
    satir = []
    with open(S.CSV, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("hisse") == sem:
                satir.append((r["tarih"], float(r["yuksek"]), float(r["dusuk"]), float(r["kapanis"])))
    satir.sort()
    if satir:                    # 24.12: dosya dün akşamki ölçekte; bugün temettü/bölünme varsa bugünün ölçeğine
        import hak_orani
        k = hak_orani.fiyat_kat(sem, satir[-1][0], bolge_gunu(dt.datetime.now()).isoformat())
        satir = [(x[0], *(v * k for v in x[1:])) for x in satir] if k != 1 else satir
    satir = satir[-S.PENCERE:]
    if len(satir) < 25:
        return None
    hi, lo, f = [x[1] for x in satir], [x[2] for x in satir], satir[-1][3]
    ph, pl, K = [], [], S.K
    for i in range(K, len(satir) - K):
        if hi[i] == max(hi[i - K:i + K + 1]):
            ph.append(hi[i])
        if lo[i] == min(lo[i - K:i + K + 1]):
            pl.append(lo[i])
    tr = [max(hi[j], satir[j - 1][3]) - min(lo[j], satir[j - 1][3]) for j in range(1, len(satir))]
    atr = sum(tr[-14:]) / min(14, len(tr))
    w = DAR_ATR * atr
    bol = [_bolge(sem, "1D", "direnc" if p > f else "destek", p - w, p + w, 3, "pivot", f"1D günlük pivot {yuvarla(p)} (yedek)", atr)
           for p in S._kume(ph + pl)]
    for b in bol:
        b["kaynak"] = "pivot"
    bol = secim(bol, f)
    return {"fiyat": yuvarla(f), "atr": {"1D": yuvarla(atr)}, "trend": {}, "veri": "evren_ohlcv (yedek)",
            "bolgeler": bitir(bol, {"1D": ph + pl}, {"1D": atr}, tazelendi)}


# ---------------------------------------------------------------- klon (canlı veri)
_KLON = None


def klon():
    global _KLON
    if _KLON is None:
        sys.path.insert(0, str(KLON_DIZIN))
        import klon as K   # tamotor + numpy; ağır import (~15 sn soğuk)
        _KLON = K
    return _KLON


# A07 (16.12.2026): etiket eskiden yalnız önbellek ANAHTARINDAN ("tv") türüyordu -> TV askıdayken de hep "[tv]". tamotor'un
# "tv" anahtarlı kaydı TV askıdayken tvsiz.py'den gelir ve sözlüğünde gerçek kaynağı yazar ("Fintables (TV askıda)",
# "Fintables+Yahoo (TV askıda)", "Yahoo (TV askıda)"; TV açıkken "TradingView"). tamotor'a dokunulmaz, yalnız okunur.
_SIRA = ("tv", "fintables", "binance", "yahoo")


def _yahoo_izi() -> bool:
    """tvsiz bu süreçte "Fintables kullanılamadı; Yahoo'ya düşüldü" dedi mi (tamotor durumunu yalnız okur)."""
    try:
        m = sys.modules.get("tamotor.tvsiz")
        return bool(m and getattr(m, "_FIN", {}).get("uyarildi"))
    except Exception:  # noqa: BLE001
        return False


def seri_kaynak(v, askida: bool, yahoo_izi: bool = False) -> str:
    """Tek önbellek kaydının kaynağı. Son mumların geldiği yer esas: 'Fintables+Yahoo' = Fintables kuyruğu + eski geçmiş
    Yahoo gövdesi -> fintables. Alan yoksa: TV askıda değil -> tv; askıda -> Yahoo izi varsa yahoo, yoksa fintables."""
    if v is None:
        return "yahoo"     # TV/tvsiz çekimi düştü: veri.py bu seriyi Yahoo'dan aldı (BIST ~15 dk gecikmeli)
    k = str(v.get("kaynak") or "").strip().lower() if isinstance(v, dict) else ""
    if not k:
        return ("yahoo" if yahoo_izi else "fintables") if askida else "tv"
    for ad, onek in (("fintables", "fintables"), ("yahoo", "yahoo"), ("binance", "binance"), ("tv", "tradingview")):
        if k.startswith(onek):
            return ad
    return re.sub(r"[^a-z0-9_]+", "", k.split()[0])[:20] or "bilinmiyor"


def kaynak_etiket(cache: dict, askida: bool | None = None, yahoo_izi: bool | None = None) -> str:
    """tamotor Kaynak.cache -> 'tv' | 'fintables' | 'yahoo' | karışık 'fintables+yahoo' … ("tv" anahtarı hiç yoksa
    'yahoo': eski davranış, TAMOTOR_KAYNAK=yahoo). Log satırında [..] içinde basılır: yahoo düşüşü gün başına sayılabilir."""
    if askida is None:
        try:
            askida = TV_ASKIDA.exists()
        except OSError:
            askida = False
    if yahoo_izi is None:
        yahoo_izi = _yahoo_izi()
    kume = {seri_kaynak(v, askida, yahoo_izi) for k, v in cache.items() if isinstance(k, tuple) and k and k[0] == "tv"}
    if not kume:
        return "yahoo"
    return "+".join(sorted(kume, key=lambda x: (_SIRA.index(x) if x in _SIRA else len(_SIRA), x)))


def olgu_al(sem: str, tfler: list[str]) -> tuple[dict, str]:
    """{tf: olgu} + gerçek veri kaynağı etiketi (kaynak_etiket). Yalnız klon.olgular; PNG/kilit/görüş yok."""
    K = klon()
    kay = K.V.Kaynak(sem)
    for deneme in range(1 + TV_TEKRAR):
        D = {}
        for tf in tfler:
            s = kay.seri(tf)
            if tf != "1D":
                s = K._hatali_mum_temizle(s)     # klon.main ile aynı (1M/1W/1D dışı)
            D[tf] = K.olgular(s)
        bos = [k for k, v in kay.cache.items() if k[0] == "tv" and v is None]
        if not bos or deneme == TV_TEKRAR:
            break
        # Gün içi veri Yahoo'dan olmaz (kalite kuralı): TV zaman aşımında Yahoo'ya düşen çekimi TV'den bir kez daha dene
        time.sleep(2)
        for k in bos + [k for k in list(kay.cache) if k[0] != "tv"]:
            kay.cache.pop(k, None)
    return D, kaynak_etiket(kay.cache)


def sembol_isle(sem: str, tfler: list[str], eski: dict | None, setuplar: list, tazelendi: str) -> dict:
    D, kaynak = olgu_al(sem, tfler)
    son_tf = tfler[-1]
    fiyat = float(D[son_tf]["fiyat"])
    atr = {tf: float(d["atr"]) for tf, d in D.items()}
    trend = {tf: d["yapi"]["trend"] for tf, d in D.items()}
    havuz = {tf: hedef_havuzu(d) for tf, d in D.items()}
    korunan = []
    if eski:     # --hizli: dosyadaki üst TF bölgeleri, atr, trend aynen
        for tf in ("1D", "1H"):
            if tf not in tfler:
                if tf in (eski.get("atr") or {}):
                    atr[tf] = eski["atr"][tf]
                if tf in (eski.get("trend") or {}):
                    trend[tf] = eski["trend"][tf]
        korunan = [dict(b, _korunan=True, **{"not": re.sub(r"; \+(15m|5m) [a-z_]+", "", b.get("not", ""))})
                   for b in eski.get("bolgeler", []) if b.get("tf") in ("1D", "1H") and b.get("tur") != "setup_giris"
                   and b.get("tf") not in tfler]     # önceki hızlı koşunun alt TF birleşme notları silinir
    aday = [b for d in D.values() for b in adaylar(sem, d)]
    bol = secim(aday, fiyat, korunan)
    bol = bitir(bol, havuz, atr, tazelendi)
    for st in setuplar:
        bol.append(setup_bolge(st, atr.get("5m"), tazelendi))
    bol.sort(key=lambda b: (b["tur"] != "setup_giris", -b["hi"]))
    return {"fiyat": yuvarla(fiyat), "atr": {tf: yuvarla(atr[tf]) for tf in TF_TAM if tf in atr},
            "trend": {tf: trend[tf] for tf in TF_TAM if tf in trend}, "veri": kaynak,
            "son_mum": D[son_tf].get("son_tarih"), "bolgeler": bol}


def oku(yol: Path) -> dict:
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except Exception:
        return {}


def yaz_atomik(yol: Path, veri: dict):
    yol.parent.mkdir(parents=True, exist_ok=True)
    tmp = yol.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(veri, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, yol)


def toplu_on_cekim(semboller: list[str], tfler: list[str], kip: str) -> bool:
    """TV askıdayken BIST mum önbelleğini toplu sorguyla tazeler; hepsi olduysa bu süreçte 10 dk taze sayılır (62 istek -> 3). -> oldu mu
    Hata hiçbir şeyi bozmaz: seri() eskisi gibi sembol sembol çeker."""
    if len(semboller) < 4 or not TV_ASKIDA.exists():
        return False
    try:
        from tamotor import tvsiz
        for tf in tfler:
            ek, gunluk, hizli = TOPLU[tf]
            tvsiz.toplu_tazele(semboller, ek, hizli if kip == "hizli" else gunluk)
    except Exception as e:  # noqa: BLE001
        print(f"UYARI toplu ön çekim olmadı, tek tek çekiliyor: {type(e).__name__}: {str(e)[:100]}", file=sys.stderr)
        return False
    os.environ["TVSIZ_TAZE_SN"] = "600"
    return True


def calistir(kip: str, semboller: list[str], kuru: bool, setup_tarih: str | None, yol: Path = CIKTI, isci: int = ISCI) -> dict:
    simdi = dt.datetime.now()
    gun = bolge_gunu(simdi)
    tazelendi = simdi.strftime("%H:%M")
    eski_dosya = oku(yol)
    ayni_gun = eski_dosya.get("gun") == gun.isoformat()
    eski_h = eski_dosya.get("hisseler", {}) if ayni_gun or kip == "hizli" else {}
    tfler = TF_TAM if kip == "tam" else TF_HIZLI
    st = setup_oku(setup_tarih or gun.strftime("%Y%m%d"))
    hatalar, sureler = {}, {}

    def is_(sem):
        t0 = time.time()
        try:
            eski = eski_h.get(sem) if kip == "hizli" else None
            if kip == "hizli" and not eski:     # üst TF yoksa hızlı kip tam koşar (ilk koşu)
                r = sembol_isle(sem, TF_TAM, None, st.get(sem, []), tazelendi)
            else:
                r = sembol_isle(sem, tfler, eski, st.get(sem, []), tazelendi)
        except Exception as e:
            hatalar[sem] = f"{type(e).__name__}: {str(e)[:120]}"
            print(f"HATA {sem}: {hatalar[sem]}", file=sys.stderr)
            r = None
            if sem in eski_h:                       # dosyayı bozma: önceki kayıt kalır
                r = dict(eski_h[sem], bayat=True)
            elif kip == "tam":
                try:
                    r = yedek_pivot(sem, tazelendi)
                except Exception as e2:
                    print(f"HATA yedek {sem}: {str(e2)[:80]}", file=sys.stderr)
        sureler[sem] = round(time.time() - t0, 1)
        return sem, r

    t0 = time.time()
    klon()      # ağır importu iş parçacıklarından önce bir kez yap
    t_import = round(time.time() - t0, 1)
    toplu_on_cekim(semboller, tfler, kip)
    with ThreadPoolExecutor(max_workers=isci) as ex:
        sonuc = dict(ex.map(is_, semboller))
    hisseler = dict(eski_dosya.get("hisseler", {})) if (ayni_gun or kip == "hizli") else {}
    for sem, r in sonuc.items():
        if r is not None:
            hisseler[sem] = r
    cikti = {"gun": gun.isoformat(), "uretim": simdi.strftime("%H:%M:%S"), "surum": SURUM, "kip": kip,
             "sure_sn": round(time.time() - t0, 1), "import_sn": t_import, "hatalar": hatalar, "hisseler": hisseler}
    if not kuru:
        yaz_atomik(yol, cikti)
    return cikti


def ozet(c: dict, semboller: list[str]):
    print(f"gün {c['gun']} üretim {c['uretim']} kip {c['kip']} süre {c['sure_sn']} sn (import {c['import_sn']}) hata {len(c['hatalar'])}")
    for sem in semboller:
        h = c["hisseler"].get(sem)
        if not h:
            print(f"{sem}: yok")
            continue
        say = {}
        for b in h["bolgeler"]:
            say[b["tf"]] = say.get(b["tf"], 0) + 1
        print(f"{sem} {h['fiyat']} [{h.get('veri')}] bölge {len(h['bolgeler'])} {say}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--tam", action="store_true", help="1D,1H,15m,5m (varsayılan)")
    g.add_argument("--hizli", action="store_true", help="yalnız 15m,5m; dosyadaki 1D/1H kalır")
    ap.add_argument("--sembol", nargs="*", help="yalnız bu sembol(ler)")
    ap.add_argument("--kuru", action="store_true", help="yazma, özet bas")
    ap.add_argument("--setup-tarih", help="YYYYAAGG (varsayılan: bölge günü)")
    ap.add_argument("--isci", type=int, default=ISCI)
    a = ap.parse_args()
    sem = [s.upper() for s in a.sembol] if a.sembol else SEMBOLLER
    c = calistir("hizli" if a.hizli else "tam", sem, a.kuru, a.setup_tarih, isci=a.isci)
    ozet(c, sem)
    if a.kuru and len(sem) <= 3:
        for s in sem:
            for b in (c["hisseler"].get(s) or {}).get("bolgeler", []):
                print(json.dumps(b, ensure_ascii=False))


if __name__ == "__main__":
    main()
