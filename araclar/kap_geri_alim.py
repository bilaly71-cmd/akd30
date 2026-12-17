"""AKD30 B07: KAP 'Payların Geri Alınmasına İlişkin Bildirim' çekimi + işlem günü (T) eşleme + marjinal sayım.

GETİRİSİZ ve AKD'siz: bu modül AKD ile KESİŞİM hesaplamaz (ön kayıt disiplini; kesişim yalnız mühürlü puanlayıcıda).
KAP uç noktası takas_radar/aksam.py:43-91 ile aynı (POST byCriteria, girişsiz). Yanıt tavanı 2000 kayıt (17.12 ölçümü:
2025-03 ay isteği tam 2000 döndü ve yalnız 24-31.03'ü kapsadı) → istek parçası haftalık + disclosureClass=ODA; parça
tavana değerse gün gün bölünür; gün de tavandaysa 'kesik' kaydedilir.

Kullanım (C:\\dev\\akd30 içinde):
  python araclar/kap_geri_alim.py cek --bas 2024-09-01 --bit 2026-12-16
  python araclar/kap_geri_alim.py dogrula --ay 2025-03          (yerel arşiv + bir ay gün gün sınıfsız çekimle küme farkı →
                                                                veri/b07_dogrula_<ay>.json; kart v3 ayları 2025-03 ve 2026-08)
  python araclar/kap_geri_alim.py detay --n 40 --yaz <yol>      (yerel arşivdeki EVREN bildirimlerinden örneklem detayı)
  python araclar/kap_geri_alim.py detay-G [--devam]             (b07_kap_geri_alim.json'daki TÜM EVREN bildirimlerinin detayı →
                                                                veri/b07_detay_G.json; KAP isteği: yalnız Bilal onayıyla koşulur)
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import glob
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]
VERI = AKD / "veri"
CIKTI = VERI / "b07_kap_geri_alim.json"
YEREL_KAP = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data/raw/kap"   # salt okunur
DETAY_G = VERI / "b07_detay_G.json"                      # kart veri_plani.3 (detay-G çıktısı)
DOGRULA_AYLAR = ("2025-03", "2026-08")                   # kart veri_plani.2 (sabit; R5)
MUHUR = Path("C:/dev/_notlar/akd30/ON_KAYIT_MUHUR.txt")
VERI_EKI = "B07 veri eki"                                # ON_KAYIT_MUHUR.txt satırı: <zaman> | <yol> | <sha256> | B07 veri eki


def dogrula_yolu(ay: str) -> Path:
    return VERI / f"b07_dogrula_{ay}.json"


def veri_eki_dosyalari() -> list[Path]:
    """Kart veri_muhru.kural (R4): veri_plani 1-3 bitince 'B07 veri eki' satırıyla mühürlenecek KAP dosyaları."""
    return [CIKTI, DETAY_G] + [dogrula_yolu(a) for a in DOGRULA_AYLAR]

KAP_URL = "https://www.kap.org.tr/tr/api/disclosure/members/byCriteria"
KAP_LINK = "https://www.kap.org.tr/tr/Bildirim/{}"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
KONU = "Payların Geri Alınmasına İlişkin Bildirim"      # tam eşleşme ('Geri Alınan Payların Elden Çıkarılması' DIŞARIDA)
SINIF = "ODA"
TAVAN = 2000
BEKLE, HATA_BEKLE = 1.2, 60
AKSAM, SABAH, YARIM_AKSAM = "17:00:00", "10:00:00", "13:00:00"
DETAY_PENCERE = 10                                       # takvim günü: yayımdan en çok bu kadar önceki tablo satırı 'yeni'

EVREN = ("AEFES", "AKBNK", "ASELS", "ASTOR", "BIMAS", "EKGYO", "ENKAI", "EREGL", "FROTO", "GARAN", "GUBRF", "ISCTR",
         "KCHOL", "KRDMD", "MGROS", "PETKM", "PGSUS", "SAHOL", "SASA", "SISE", "TAVHL", "TCELL", "THYAO", "TOASO", "TRALT",
         "TRMET", "TTKOM", "TUPRS", "VAKBN", "YKBNK")      # = olcu_b06.EVREN (testte eşitliği denetlenir)


class KapDur(RuntimeError):
    """İkinci ardışık sunucu hatası: çekim durur, elde olan kaydedilir."""


# ---------------------------------------------------------------- KAP istek
def istek(a: str, b: str, sinif: str | None = SINIF, timeout: int = 120) -> list[dict]:
    govde = {"fromDate": a, "toDate": b, "memberType": "IGS"}
    if sinif:
        govde["disclosureClass"] = sinif
    r = urllib.request.Request(KAP_URL, data=json.dumps(govde).encode(), method="POST", headers={
        "User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json",
        "Origin": "https://www.kap.org.tr", "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu"})
    with urllib.request.urlopen(r, timeout=timeout) as f:
        v = json.loads(f.read().decode("utf-8"))
    if not isinstance(v, list):
        raise RuntimeError(f"KAP beklenmeyen yanıt: {str(v)[:200]}")
    return v


def donustur(d: dict) -> dict:
    no = d.get("disclosureIndex")
    return {"no": no, "zaman": d.get("publishDate"), "kodlar": [k.strip() for k in (d.get("stockCodes") or "").split(",")
                                                                if k.strip()],
            "sirket": d.get("kapTitle"), "konu": (d.get("subject") or "").strip(), "ozet": (d.get("summary") or "").strip(),
            "gec": d.get("isLate"), "sinif": d.get("disclosureClass"), "link": KAP_LINK.format(no)}


def geri_alim_mi(b: dict) -> bool:
    return (b.get("konu") or "").strip() == KONU


def _guvenli(f, *a, bekle: float = HATA_BEKLE, uyku=time.sleep, log=print):
    """403/429/5xx ya da ağ hatasında bir kez bekle-yeniden dene; ikincisinde KapDur."""
    for deneme in (1, 2):
        try:
            return f(*a)
        except urllib.error.HTTPError as e:
            if not (e.code in (403, 429) or e.code >= 500):
                raise
            hata = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            hata = f"ag {type(e).__name__}"
        if deneme == 2:
            raise KapDur(f"{a}: {hata} (ikinci kez)")
        log(f"  {a}: {hata} → {bekle} sn bekle")
        uyku(bekle)


def parcalar(bas: str, bit: str, adim: int) -> list[tuple[str, str]]:
    a, b, out = dt.date.fromisoformat(bas), dt.date.fromisoformat(bit), []
    while a <= b:
        c = min(b, a + dt.timedelta(days=adim - 1))
        out.append((a.isoformat(), c.isoformat()))
        a = c + dt.timedelta(days=1)
    return out


def cek(bas: str, bit: str, adim: int = 7, sinif: str | None = SINIF, bekle: float = BEKLE, istek_f=istek,
        uyku=time.sleep, log=print) -> tuple[list[dict], dict]:
    """[bas, bit] geri alım bildirimleri (tüm kodlar). Dönüş (kayıtlar no sırasıyla, meta)."""
    out, meta = {}, {"bas": bas, "bit": bit, "adim_gun": adim, "sinif_suzgeci": sinif, "istek": 0, "parca": 0,
                     "gune_bolunen": [], "kesik_gun": [], "durdu": None, "son_tamam": None, "ham_kayit": 0}

    def al(a, b):
        L = _guvenli(istek_f, a, b, sinif, uyku=uyku, log=log)
        meta["istek"] += 1
        uyku(bekle)
        return L

    try:
        for a, b in parcalar(bas, bit, adim):
            L = al(a, b)
            meta["parca"] += 1
            if len(L) >= TAVAN:
                meta["gune_bolunen"].append(a)
                L = []
                for g, _ in parcalar(a, b, 1):
                    Lg = al(g, g)
                    if len(Lg) >= TAVAN:
                        meta["kesik_gun"].append(g)
                    L += Lg
            meta["ham_kayit"] += len(L)
            for d in L:
                x = donustur(d)
                if geri_alim_mi(x):
                    out[x["no"]] = x
            meta["son_tamam"] = b
            if meta["parca"] % 10 == 0:
                log(f"  {b}: {len(out)} geri alım bildirimi, {meta['istek']} istek")
    except KapDur as e:
        meta["durdu"] = str(e)
        log(f"DURDU: {e}")
    return [out[k] for k in sorted(out)], meta


def birlestir(*listeler: list[dict]) -> list[dict]:
    """no anahtarıyla birleşim (sonraki liste aynı no'yu ezmez: ilk görülen kalır), no sırası."""
    out = {}
    for L in listeler:
        for b in L:
            out.setdefault(b["no"], b)
    return [out[k] for k in sorted(out)]


def kaydet(kayit: list[dict], meta: dict, yol: Path = CIKTI) -> Path:
    yol.parent.mkdir(parents=True, exist_ok=True)
    d = {"kaynak": f"KAP {KAP_URL} (POST, memberType IGS, disclosureClass ODA, haftalık parça; segmentler meta'da) + yerel arşiv "
                   f"{YEREL_KAP} (günlük, sınıfsız; meta.yerel); konu tam eşleşme '{KONU}'",
         "cekim": dt.datetime.now().isoformat(timespec="seconds"), "meta": meta, "n": len(kayit), "bildirimler": kayit}
    tmp = yol.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=0), encoding="utf-8")
    os.replace(tmp, yol)
    return yol


def yukle(yol: Path = CIKTI) -> list[dict]:
    return json.load(open(yol, encoding="utf-8"))["bildirimler"]


# ---------------------------------------------------------------- yayım → işlem günü (T)
def yayim(z: str) -> dt.datetime:
    for f in ("%d.%m.%Y %H:%M:%S", "%Y.%m.%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%d.%m.%Y %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return dt.datetime.strptime(z.strip(), f)
        except ValueError:
            pass
    raise ValueError(f"yayım zamanı çözülemedi: {z!r}")


def onceki(takvim: list[str], d: str) -> str | None:
    j = bisect.bisect_left(takvim, d) - 1
    return takvim[j] if j >= 0 else None


def islem_gunu(takvim: list[str], d: str) -> bool:
    j = bisect.bisect_left(takvim, d)
    return j < len(takvim) and takvim[j] == d


def T_esle(zaman: str, takvim: list[str], yarim=frozenset(), aksam: str = AKSAM, sabah: str = SABAH,
           yarim_aksam: str = YARIM_AKSAM) -> tuple[str | None, str]:
    """Yayım zamanı → işlem günü T. takvim = sıralı işlem günleri. Kural: yayım günü işlem günü değilse (hafta sonu/tatil)
    T = önceki işlem günü; işlem günüyse saat ≥ akşam eşiği (yarım günde 13:00, tam günde 17:00) → T = yayım günü;
    saat < 10:00 → T = önceki işlem günü; arası → T yok ('seans_ici', belirsiz)."""
    y = yayim(zaman)
    d, s = y.date().isoformat(), y.strftime("%H:%M:%S")
    if not islem_gunu(takvim, d):
        return onceki(takvim, d), "tatil_yayim"
    if s >= (yarim_aksam if d in yarim else aksam):
        return d, "aksam"
    if s < sabah:
        return onceki(takvim, d), "sabah"
    return None, "seans_ici"


# ---------------------------------------------------------------- detay sayfası
def detay_html(no, timeout: int = 60) -> str:
    r = urllib.request.Request(KAP_LINK.format(no), headers={"User-Agent": UA})
    with urllib.request.urlopen(r, timeout=timeout) as f:
        return f.read().decode("utf-8", "replace")


def _duz(h: str) -> str:
    t = h.replace("\\u003c", "<").replace("\\u003e", ">").replace('\\"', '"').replace("\\u0026", "&")
    t = re.sub(r"<[^>]+>", "|", t)
    t = re.sub(r"\|[\s|]*\|", "|", t)
    return re.sub(r"[ \t\r\n]+", " ", t)


def _alan(t: str, ad: str) -> str | None:
    m = re.search(re.escape(ad) + r"\s*\|([^|]*)\|", t)
    return m.group(1).strip() if m else None


def _sayi(s: str) -> float | None:
    try:
        return float(s.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _iso(tar) -> str | None:
    try:
        return dt.datetime.strptime(str(tar).strip(), "%d.%m.%Y").date().isoformat()
    except ValueError:
        return None


BASLIK, TABLO_SONU = "Geri Alım İşlemlerinin Detayları", "Ek Açıklamalar"
_TARIH, _NOMINAL = re.compile(r"\d{2}\.\d{2}\.\d{4}"), re.compile(r"[\d.]+(?:,\d+)?")


def _tablo_satirlari(seg: str) -> tuple[list[dict], int | None]:
    """'|' ayrılmış düz segment → ([{pay, tarih, nominal, fiyat}], fiyat ofseti). Satır = (pay hücresi, gg.aa.yyyy İşlem Tarihi
    hücresi, sayı nominal hücresi). TEKİLLEŞTİRME YOK: aynı gün aynı büyüklükte iki alım iki satırdır (kart metrik.Q, R3).
    Fiyat: ilk satırdan önceki başlık hücrelerinde 'İşlem Tarihi' ile 'İşlem Fiyatı' (yoksa 'Fiyat' geçen ilk başlık) arasındaki
    hücre farkı kadar sağdaki hücre; başlık bulunamazsa ya da sayı değilse None (Q'yu etkilemez, yalnız lot_birimi (c))."""
    tok = [x.strip() for x in seg.split("|")]
    yer = [k for k in range(1, len(tok) - 1) if _TARIH.fullmatch(tok[k]) and _NOMINAL.fullmatch(tok[k + 1])]
    bas = tok[:yer[0]] if yer else tok
    it = next((k for k, x in enumerate(bas) if "İşlem Tarihi" in x), None)
    fy = next((k for k, x in enumerate(bas) if "İşlem Fiyatı" in x), None)
    fy = fy if fy is not None else next((k for k, x in enumerate(bas) if "Fiyat" in x), None)
    of = fy - it if it is not None and fy is not None and fy > it else None
    sat = [{"pay": tok[k - 1], "tarih": _iso(tok[k]), "nominal": _sayi(tok[k + 1]),
            "fiyat": _sayi(tok[k + of]) if of and k + of < len(tok) else None} for k in yer]
    return sat, of


def detay_ayikla(h: str) -> dict:
    """Detay sayfası → ortaklıklar, YK karar tarihi, güncelleme/düzeltme, işlem tablosu satırları (pay, tarih, nominal, fiyat).
    Yalnız İLK başlık bölümü (BASLIK → ondan sonraki ilk TABLO_SONU) okunur; tekilleştirme yok. Başlık yok → ok False
    'tablo_yok'; TABLO_SONU yok → ok False 'tablo_sonu_yok' (eskiden 6.000 karakterde kesiyordu); başlık var satır yok → ok True,
    bos_tablo True. Bilgi alanları: baslik_sayisi, kopya_ayni (ikinci başlık kopyası varsa satırları birincisiyle aynı mı),
    esit_satir (aynı (pay, tarih, nominal, fiyat) fazlası; SİLİNMEZ), fiyat_ofset."""
    t = _duz(h)
    karar = _iso(_alan(t, "Yönetim Kurulu Karar Tarihi") or "")
    i = t.find(BASLIK)
    if i < 0:
        return {"ok": False, "neden": "tablo_yok", "karar_tarihi": karar}
    j = t.find(TABLO_SONU, i)
    if j < 0:
        return {"ok": False, "neden": "tablo_sonu_yok", "karar_tarihi": karar}
    sat, of = _tablo_satirlari(t[i:j])
    i2, kopya = t.find(BASLIK, j), None
    if i2 >= 0:
        j2 = t.find(TABLO_SONU, i2)
        kopya = _tablo_satirlari(t[i2:j2 if j2 > 0 else len(t)])[0] == sat
    say = defaultdict(int)
    for r in sat:
        say[(r["pay"], r["tarih"], r["nominal"], r["fiyat"])] += 1
    return {"ok": True, "gerceklestiren": _alan(t, "Geri Alım İşlemini Gerçekleştiren Ortaklık"),
            "konu_ortaklik": _alan(t, "Geri Alım İşlemine Konu Ortaklık"), "nitelik": _alan(t, "Geri Alım İşleminin Niteliği"),
            "guncelleme": _alan(t, "Yapılan Açıklama Güncelleme mi ?"), "duzeltme": _alan(t, "Yapılan Açıklama Düzeltme mi ?"),
            "karar_tarihi": karar, "satirlar": sat, "bos_tablo": not sat, "fiyat_ofset": of, "baslik_sayisi": t.count(BASLIK),
            "kopya_ayni": kopya, "esit_satir": sum(v - 1 for v in say.values()),
            "ek": t[j + len(TABLO_SONU):j + 1000].strip("| ")}


def detay_islem(det: dict, zaman: str, onceki: str | None = None, pencere: int = DETAY_PENCERE) -> dict:
    """KAP tablosu KÜMÜLATİF (programın tüm işlemleri; 17.12 örneklemi) → bu bildirimin YENİ işlem günleri:
    onceki (aynı şirketin bir önceki bildiriminin son işlem günü) verilirse (onceki, yayım günü] aralığındaki tablo tarihleri;
    verilmezse yalnız son tablo tarihi (≤ yayım günü, en çok `pencere` takvim günü önce). Tablo yok/boş → yeni = []
    (program açılışı vb. işlemsiz bildirim: Y üretmez)."""
    y = yayim(zaman).date()
    alt = (y - dt.timedelta(days=pencere)).isoformat()
    tum = sorted({r["tarih"] for r in det.get("satirlar", ())})
    gec = [d for d in tum if d <= y.isoformat()]
    if onceki is not None:
        yeni = [d for d in gec if d > onceki]
    else:
        yeni = [gec[-1]] if gec and gec[-1] >= alt else []
    lot = defaultdict(float)
    for r in det.get("satirlar", ()):
        if r["tarih"] in yeni and r["nominal"]:
            lot[r["tarih"]] += r["nominal"]
    return {"tum": tum, "yeni": yeni, "son": gec[-1] if gec else None, "ileri": [d for d in tum if d > y.isoformat()],
            "cok_gun": len(yeni) > 1, "lot": dict(lot)}


def uyum(T_kural: str | None, yeni: list[str]) -> str:
    if not yeni:
        return "detay_tarihsiz"
    if T_kural is None:
        return "kural_belirsiz"
    if yeni == [T_kural]:
        return "tam"
    return "icinde_cok_gun" if T_kural in yeni else "uyumsuz"


# ---------------------------------------------------------------- Y (hisse × işlem günü) + marjinal sayım
def evren_kodlari(b: dict, evren=EVREN) -> list[str]:
    ev = set(evren)
    return [k for k in b.get("kodlar", ()) if k in ev]


def Y_kur(bild: list[dict], takvim: list[str], evren=EVREN, yarim=frozenset(), detay: dict | None = None) -> tuple[dict, list]:
    """{hisse: {T: [no, …]}} + eşlenemeyenler. detay[no] verilmişse (detay_islem çıktısı) T = yeni tablo tarihleri (işlem günü
    olanlar), yoksa T_esle kuralı."""
    Y, es = defaultdict(lambda: defaultdict(list)), []
    for b in bild:
        if not geri_alim_mi(b):
            continue
        hs = evren_kodlari(b, evren)
        if not hs:
            continue
        di = (detay or {}).get(b["no"])
        if di and di.get("yeni"):
            Ts, kural = [d for d in di["yeni"] if islem_gunu(takvim, d)], "detay"
        else:
            T, kural = T_esle(b["zaman"], takvim, yarim)
            Ts = [T] if T else []
        if not Ts:
            es.append({"no": b["no"], "zaman": b["zaman"], "kodlar": hs, "kural": kural})
        for h in hs:
            for T in Ts:
                Y[h][T].append(b["no"])
    return {h: dict(v) for h, v in Y.items()}, es


def marjinal(Y: dict, pencereler: dict, evren=EVREN, haric=frozenset()) -> dict:
    """Hisse başı geri alım İŞLEM GÜNÜ sayısı, pencere başına ({ad: (a, b)} kapalı aralık). Kesişim yok."""
    out = {}
    for ad, (a, b) in pencereler.items():
        n = {h: sum(1 for T in Y.get(h, {}) if a <= T <= b and T not in haric) for h in evren}
        out[ad] = {"hisse": n, "toplam": sum(n.values()), "hisse_sayisi_pozitif": sum(1 for v in n.values() if v)}
    return out


# ---------------------------------------------------------------- B07 v2: KAP tablo Y + lot eşleşmesi + plasebo (saf)
# Kart AKD30-B07-GERIALIM-1712 v2. GETİRİSİZ ve saf: gerçek AKD ile YALNIZ mühürlü puanlayıcı çağırır (ön kayıt disiplini).
ESLES_ALT, ESLES_UST = 0.8, 2.0          # kart: 0,8·Q ≤ net_lot ≤ 2,0·Q (sınırlar dahil); tek seçim, taranmaz (K12)
ISABET_ILK = 5                            # olcu_b06.ILK ile aynı (ilk-5 net alıcı)
PLASEBO_PENCERE, PLASEBO_TAMPON, PLASEBO_MIN = 30, 2, 10
PLASEBO_PENCERELER = (30, 60, 90)        # kart v3 (R2 i): ±30 → < 10 ise ±60 → < 10 ise ±90 AKD CAL günü; hâlâ < 10 → Y düşer
PERM_N, PERM_TOHUM = 10_000, 1712
KUME_BOSLUK, KUME_MIN, BOOT_Q = 60, 8, 0.025   # R1: karar tarihi yoksa > 60 takvim günü boşluk = yeni küme; K ≥ 8; %2,5 yüzdelik
MIN_N = 30
HISSE_MIN_Y, HISSE_MIN_SAYI = 3, 4             # R8: kapı hissesi = uygun Y günü ≥ 3; en az 4 böyle hisse
HACIM_ALT, HACIM_UST = 0.5, 2.0                # R10 ikincil 7
BIRIM_ALT, BIRIM_UST = 0.99, 1.01              # R11 lot_birimi (c)
G_Y_KESIM = "2026-12-16 23:59:59"              # R12: G Y'si yalnız bu ana kadar yayımlanan tablolardan


def _pay_kodlari(pay) -> set:
    return {p.strip() for p in str(pay or "").split(",") if p.strip()}


def _program_ilk(onceki: list, z: dt.datetime, karar: str | None, bosluk: int = KUME_BOSLUK) -> bool:
    """onceki = aynı hissenin daha önce yayımlanmış bildirimleri [(yayım, karar)]. Hiçbiri aynı programda değilse True.
    Aynı program = iki karar tarihi de bilinir ve eşit, ya da biri bilinmez ve yayımlar arası ≤ bosluk takvim günü."""
    for zp, kp in onceki:
        if karar and kp:
            if karar == kp:
                return False
        elif (z - zp).days <= bosluk:
            return False
    return True


def tablo_y(detaylar: list[dict], evren=EVREN, kesim: str | None = None) -> tuple[dict, dict]:
    """KÜMÜLATİF detay tabloları → Y = {(h, T): Q_T}. Q_T = tablo 'nominal' sütunu (o gün geri alınan pay; aynı tabloda aynı
    (h, T) için birden çok satır — farklı fiyat ya da aynı büyüklük — TOPLANIR). Bildirimler (yayım zamanı, int(no)) sırasıyla;
    yayımı kesim'den sonra olan bildirim alınmaz ('kesim_sonrasi'; G: G_Y_KESIM). Her (h, T) için EN SON yayımlanan tablonun
    değeri kazanır, eski tablo farklı Q verdiyse 'fark' (fark_liste). EVREN kodu olmayan bildirim 'evren_disi'.
    Tablosuz: yalnız detay neden == 'tablo_yok' YA DA başlık var satır yok (bos_tablo) ve bildirim kendi programının ilk
    bildirimi → Y üretmez ('tablosuz', tablosuz_liste + program_ilk). Diğer her ok=False / boş tablo → 'cozulemedi'
    (cozulemedi_liste; kart: cozulemedi > 0 → G koşmaz). Satır hisseye 'pay' alanındaki kodla (virgül parçası) bağlanır;
    satırda bildirimin hiçbir kodu yoksa ve bildirim tek kodluysa ona bağlanır ('kodsuz'). Tarihi yayım gününden sonra olan satır
    alınmaz ('ileri'). Yayım saati kuralı burada KULLANILMAZ. karar[(h, T)] = kazanan tablonun YK karar tarihi (küme, R1).
    Dönüş: (Y, rapor{bildirim, kesim_sonrasi, evren_disi, tablosuz, cozulemedi, kodsuz, ileri, bos_nominal, fark, fark_liste,
    kaynak, karar, tablosuz_liste, cozulemedi_liste})."""
    ev = set(evren)
    kes = yayim(kesim) if kesim else None
    sira = sorted(detaylar, key=lambda b: (yayim(b["zaman"]), int(b.get("no") or 0)))
    Y, kaynak, karar, fark, tsz, coz, gecmis = {}, {}, {}, [], [], [], defaultdict(list)
    say = {"bildirim": 0, "kesim_sonrasi": 0, "evren_disi": 0, "tablosuz": 0, "cozulemedi": 0, "kodsuz": 0, "ileri": 0,
           "bos_nominal": 0}
    for b in sira:
        z = yayim(b["zaman"])
        if kes is not None and z > kes:
            say["kesim_sonrasi"] += 1
            continue
        say["bildirim"] += 1
        kodlar = list(b.get("kodlar") or ())
        hs = {k for k in kodlar if k in ev}
        if not hs:
            say["evren_disi"] += 1
            continue
        det = b.get("detay") or {}
        kt = det.get("karar_tarihi")
        ilk = all(_program_ilk(gecmis[h], z, kt) for h in hs)
        for h in hs:
            gecmis[h].append((z, kt))
        sat = det.get("satirlar") or []
        if not det.get("ok") or not sat:
            neden = det.get("neden") if not det.get("ok") else "bos_tablo"
            kay = {"no": b.get("no"), "zaman": b["zaman"], "h": sorted(hs), "neden": neden, "program_ilk": ilk}
            if neden == "tablo_yok" or (neden == "bos_tablo" and ilk):
                say["tablosuz"] += 1
                tsz.append(kay)
            else:
                say["cozulemedi"] += 1
                coz.append(kay)
            continue
        gun = z.date().isoformat()
        q = defaultdict(float)
        for r in sat:
            if r.get("nominal") is None:
                say["bos_nominal"] += 1
                continue
            if r["tarih"] > gun:
                say["ileri"] += 1
                continue
            tok = _pay_kodlari(r.get("pay"))
            hh = tok & hs
            if not tok & set(kodlar) and len(kodlar) == 1 and hs:
                hh = set(hs)
                say["kodsuz"] += 1
            for h in hh:
                q[(h, r["tarih"])] += float(r["nominal"])
        for k, v in sorted(q.items()):
            if k in Y and Y[k] != v:
                fark.append({"h": k[0], "T": k[1], "eski": Y[k], "yeni": v, "eski_no": kaynak[k], "yeni_no": b.get("no")})
            Y[k], kaynak[k], karar[k] = v, b.get("no"), kt
    return Y, {**say, "fark": len(fark), "fark_liste": fark, "kaynak": kaynak, "karar": karar, "tablosuz_liste": tsz,
               "cozulemedi_liste": coz}


def isabet(ilk5, Q, alt: float = ESLES_ALT, ust: float = ESLES_UST) -> tuple[bool, str | None]:
    """ilk5 = [(kurum, net_lot), …] net lot azalan sırada (olcu_b06.akd_yapisi 'sira'; yalnız ilk ISABET_ILK kullanılır).
    H = ∃ b: alt·Q ≤ net_lot_b ≤ ust·Q (sınırlar dahil, 1e-9 göreli tolerans). Birden çok eşleşmede |net_lot − Q| en küçük,
    eşitlikte kod alfabetik. Q yok / ≤ 0 → (False, None)."""
    if not Q or Q <= 0:
        return False, None
    e = 1e-9 * Q
    ad = [(abs(n - Q), k) for k, n in list(ilk5)[:ISABET_ILK] if alt * Q - e <= n <= ust * Q + e]
    return (True, min(ad)[1]) if ad else (False, None)


def plasebo_gunleri(akd_gunleri, y_gunleri, T: str, pencere: int = PLASEBO_PENCERE, tampon: int = PLASEBO_TAMPON,
                    takvim=None, bilinen=None, haric=frozenset()) -> list[str]:
    """Y günü T için plasebo günleri (aynı hisse): takvimde (kart: AKD CAL; verilmezse akd_gunleri) T'nin ±pencere işlem günü
    içindeki, hissenin AKD'li günleri. Dışarıda: T, hissenin HER Y günü ve onun ±tampon takvim günü (Y günü takvimde yoksa
    yerleşeceği konumun ±tampon komşuları), haric, ve bilinen verilmişse Y durumu bilinmeyen günler (KAP kapsamı dışı).
    T takvimde yoksa []."""
    tk = sorted(set(takvim if takvim is not None else akd_gunleri))
    ci = {d: i for i, d in enumerate(tk)}
    if T not in ci:
        return []
    i = ci[T]
    dis = set(haric) | {T}
    for y in y_gunleri:
        if y in ci:
            j = ci[y]
            dis.update(tk[max(0, j - tampon):j + tampon + 1])
        else:
            j = bisect.bisect_left(tk, y)
            dis.update(tk[max(0, j - tampon):j + tampon])
    akd = set(akd_gunleri)
    return [d for d in tk[max(0, i - pencere):i + pencere + 1]
            if d in akd and d not in dis and (bilinen is None or d in bilinen)]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson skor aralığı (%95 için z = 1,96). n = 0 → (0, 1)."""
    import math
    if n <= 0:
        return 0.0, 1.0
    p, z2 = k / n, z * z
    m = 1 + z2 / n
    c = (p + z2 / (2 * n)) / m
    y = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / m
    return max(0.0, c - y), min(1.0, c + y)


def isaret_permutasyon(d, n: int = PERM_N, tohum: int = PERM_TOHUM) -> float:
    """Eşli işaret çevirme permütasyonu, d_i = H_i − P_i. H0: d_i'nin işareti değiştirilebilir. Tek yönlü (hipotez D > 0):
    p = (1 + #{Σ s_i·d_i ≥ Σ d_i}) / (n + 1), s_i ∈ {−1, +1} eşit olasılık, random.Random(tohum) → tekrarlanabilir.
    Boş d → 1,0."""
    import random
    d = [float(x) for x in d]
    if not d:
        return 1.0
    rng, m, g, es = random.Random(tohum), len(d), sum(d), 0
    for _ in range(n):
        b = rng.getrandbits(m)
        if sum(x if (b >> i) & 1 else -x for i, x in enumerate(d)) >= g - 1e-12:
            es += 1
    return (1 + es) / (n + 1)


# ---------------------------------------------------------------- B07 v3 (hakem REVISE R1-R11): küme, uyarlanan plasebo, kapı, veri kapıları
def kume_ata(yg, karar: dict | None = None, bosluk: int = KUME_BOSLUK) -> dict:
    """R1. yg = [(h, T)], karar = {(h, T): YK karar tarihi | None} (tablo_y rapor['karar']). Küme = (h, 'K' + karar) karar
    biliniyorsa; yoksa hissenin karar tarihsiz Y günleri T sırasında, ardışık iki gün arası > bosluk takvim günü → yeni küme
    (h, 'B' + blok ilk T). Dönüş {(h, T): küme}."""
    karar, out, acik = karar or {}, {}, {}
    for h, T in sorted(set(yg)):
        kt = karar.get((h, T))
        if kt:
            out[(h, T)] = (h, "K" + kt)
            continue
        b = acik.get(h)
        if b is None or (dt.date.fromisoformat(T) - dt.date.fromisoformat(b[1])).days > bosluk:
            b = acik[h] = [T, T]
        b[1] = T
        out[(h, T)] = (h, "B" + b[0])
    return out


def _kume_topla(x, kume) -> tuple[list, list, list]:
    s, m = defaultdict(float), defaultdict(int)
    for v, k in zip(x, kume):
        s[k] += float(v)
        m[k] += 1
    ks = sorted(s)
    return ks, [s[k] for k in ks], [m[k] for k in ks]


def kume_permutasyon(d, kume, n: int = PERM_N, tohum: int = PERM_TOHUM) -> float:
    """R1 birincil p: d_k = Σ_{i∈k} d_i (küme kimliği sırasında); işaret çevirme KÜME düzeyinde = isaret_permutasyon(d_k),
    10.000 tekrar, tohum 1712, tek yönlü p = (1 + #{Σ s_k·d_k ≥ Σ d_k}) / 10.001."""
    return isaret_permutasyon(_kume_topla(d, kume)[1], n, tohum)


def kume_bootstrap_alt(H, kume, n: int = PERM_N, tohum: int = PERM_TOHUM, q: float = BOOT_Q) -> tuple[float, int]:
    """R1 KABUL ek şartı: K küme (kimlik sırasında) random.Random(tohum).randrange(K) ile iadeli K kez çekilir, p* = ΣH / Σ gün;
    n tekrarın artan sıralı değerlerinden ⌊q·n⌋. eleman (0 tabanlı; 10.000'de 250.) = alt. Dönüş (alt, K); boş → (0, 0)."""
    import random
    ks, hs, ns = _kume_topla(H, kume)
    K = len(ks)
    if not K:
        return 0.0, 0
    rng, v = random.Random(tohum), []
    for _ in range(n):
        ix = [rng.randrange(K) for _ in range(K)]
        v.append(sum(hs[i] for i in ix) / sum(ns[i] for i in ix))
    v.sort()
    return v[int(q * n + 1e-9)], K


def plasebo_uyarlanan(akd_gunleri, dis_gunleri, T: str, takvim=None, bilinen=None, haric=frozenset(),
                      pencereler=PLASEBO_PENCERELER, en_az: int = PLASEBO_MIN,
                      tampon: int = PLASEBO_TAMPON) -> tuple[list[str], int | None]:
    """R2 (i): pencereler sırayla (±30, ±60, ±90 AKD CAL günü) denenir; ilk ≥ en_az plasebo günü veren pencere kullanılır →
    (günler, pencere). Hiçbiri yetmezse (son pencerenin günleri, None) → Y günü düşer. Pencere Y günü başına kaydedilir."""
    p = []
    for w in pencereler:
        p = plasebo_gunleri(akd_gunleri, dis_gunleri, T, pencere=w, tampon=tampon, takvim=takvim, bilinen=bilinen, haric=haric)
        if len(p) >= en_az:
            return p, w
    return p, None


def plasebo_dis_gunleri(y_gunleri, bildirimler, takvim, yarim=frozenset()) -> list[str]:
    """R9: plasebodan dışlanan çapa günleri = hissenin Y günleri ∪ hissenin TÜM geri alım bildirimlerinin (tablosuz ve çözülemeyen
    dahil) T_esle günü; T_esle belirsizse ('seans_ici' ya da takvim öncesi) yayım günü. ±tampon plasebo_gunleri'nde uygulanır."""
    out = set(y_gunleri)
    for b in bildirimler:
        T, _ = T_esle(b["zaman"], takvim, yarim)
        out.add(T or yayim(b["zaman"]).date().isoformat())
    return sorted(out)


def hacim_esli(plasebo, hacim: dict, T: str, alt: float = HACIM_ALT, ust: float = HACIM_UST) -> list[str]:
    """R10 ikincil 7: plasebo günlerinden hacim[d] (= Σ|net_lot|/2) ∈ [alt·hacim[T], ust·hacim[T]] olanlar (sınırlar dahil);
    hacim[T] yok ya da 0 → []."""
    v = hacim.get(T)
    if not v:
        return []
    return [d for d in plasebo if hacim.get(d) is not None and alt * v <= hacim[d] <= ust * v]


def hisse_esit(H, hisse, min_y: int = HISSE_MIN_Y) -> tuple[float | None, int]:
    """R8: p_Y_hisse_esit = ort_h [ort_{i∈h} H_i], yalnız uygun Y günü ≥ min_y hisseler. Dönüş (değer | None, hisse sayısı)."""
    g = defaultdict(list)
    for x, h in zip(H, hisse):
        g[h].append(float(x))
    v = [sum(L) / len(L) for _, L in sorted(g.items()) if len(L) >= min_y]
    return (sum(v) / len(v) if v else None), len(v)


def en_buyuk_haric(H, P, hisse) -> dict:
    """R8: en çok uygun Y günlü hisse (eşitlikte kod alfabetik ilk) hariç n, k, p_Y, Wilson, p_P, D (KOŞULSUZ raporlanır;
    kapıya yalnız p_Y nokta tahmini girer, D bilgi)."""
    say = defaultdict(int)
    for h in hisse:
        say[h] += 1
    if not say:
        return {"h": None, "n": 0, "k": 0, "p_Y": None, "wilson": (0.0, 1.0), "p_P": None, "D": None}
    hb = min(say, key=lambda h: (-say[h], h))
    Hh = [float(x) for x, h in zip(H, hisse) if h != hb]
    Ph = [float(x) for x, h in zip(P, hisse) if h != hb]
    n, k = len(Hh), sum(Hh)
    pY, pP = (k / n, sum(Ph) / n) if n else (None, None)
    return {"h": hb, "n": n, "k": k, "p_Y": pY, "wilson": wilson(int(round(k)), n), "p_P": pP,
            "D": (pY - pP) if n else None}


def kapi_hukum(n: int, k: int, D: float, p_kume: float, boot_alt: float | None, K: int, he_p: float | None, he_sayi: int,
               haric_pY: float | None) -> tuple[str, list[str]]:
    """Kart v3 kapi.kural birebir. (1) n < 30 → BELİRSİZ. (2) çekirdek = Wilson alt(k, n) ≥ 0,50 VE D ≥ 0,25 VE küme
    permütasyon p < 0,01; tutarsa sağlamlık: küme bootstrap alt ≥ 0,50, K ≥ 8, uygun Y ≥ 3 hisse sayısı ≥ 4, hisse-eşit p_Y
    (≥ 3 Y günlü hisseler) ≥ 0,50, en büyük hisse hariç p_Y ≥ 0,50 → hepsi tutarsa KABUL, biri tutmazsa BELİRSİZ (neden listesi).
    (3) RED = Wilson üst < 0,30 YA DA D < 0,10. (4) diğer → BELİRSİZ."""
    if n < MIN_N:
        return "BELIRSIZ", ["n<30"]
    alt, ust = wilson(k, n)
    if alt >= 0.50 and D >= 0.25 and p_kume < 0.01:
        ned = [ad for ad, ok in (("boot_alt<0,50", boot_alt is not None and boot_alt >= 0.50), ("K<8", K >= KUME_MIN),
                                 ("hisse<4", he_sayi >= HISSE_MIN_SAYI), ("hisse_esit<0,50", he_p is not None and he_p >= 0.50),
                                 ("haric<0,50", haric_pY is not None and haric_pY >= 0.50)) if not ok]
        return ("KABUL", []) if not ned else ("BELIRSIZ", ned)
    if ust < 0.30 or D < 0.10:
        return "RED", [ad for ad, ok in (("wilson_ust<0,30", ust < 0.30), ("D<0,10", D < 0.10)) if ok]
    return "BELIRSIZ", []


def nihai_etiket(G: str, I60: str | None = None) -> str:
    """R7 kapi.hukum_kapsami (G × İ-60). İ-20 her zaman yalnız bilgi (girdi değil). I60 None = henüz koşulmadı."""
    if G == "KABUL":
        return {"RED": "kapali", "KABUL": "acik"}.get(I60, "acik_teyit_bekliyor")
    return "acilmaz_yeni_onkayit_adayi" if I60 == "KABUL" else "acilmaz"


_BIN = r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)"


def ek_adet(ek) -> float | None:
    m = re.search(_BIN + r"\s*adet", ek or "", re.I)
    return _sayi(m.group(1)) if m else None


def ek_tutar(ek) -> float | None:
    m = re.search(r"tutar[ıi]?\s*" + _BIN + r"\s*TL", ek or "", re.I) or re.search(_BIN + r"\s*TL\s*tutar[ıi]nda", ek or "", re.I)
    return _sayi(m.group(1)) if m else None


def birim_denetim(det: dict, zaman: str) -> dict:
    """R11 lot_birimi (a)/(c), KAP-içi (AKD'siz): son tablo günü (≤ yayım) satırları; (a) ek metni adet veriyorsa = Σ nominal mi;
    (c) ek metni toplam TL veriyorsa oran = TL / Σ(nominal × fiyat) ∈ [0,99; 1,01] → itibari 1 TL teyitli (fiyatı eksik satır
    varsa oran None)."""
    gun = yayim(zaman).date().isoformat()
    gec = [r for r in (det.get("satirlar") or ()) if r["tarih"] <= gun]
    s = max((r["tarih"] for r in gec), default=None)
    R = [r for r in gec if r["tarih"] == s]
    q = sum(r["nominal"] or 0 for r in R)
    a, tl = ek_adet(det.get("ek")), ek_tutar(det.get("ek"))
    pay = sum((r["nominal"] or 0) * r["fiyat"] for r in R) if R and all(r.get("fiyat") for r in R) else None
    oran = tl / pay if tl and pay else None
    return {"gun": s, "Q": q, "ek_adet": a, "adet_esit": (a == q) if a is not None and R else None, "ek_TL": tl, "oran": oran,
            "tl_teyit": (BIRIM_ALT <= oran <= BIRIM_UST) if oran is not None else None}


def butunluk_karari(r: dict | None) -> dict:
    """R5 veri_plani 2: fark = |yalniz_gun_gun| + |yalniz_haftalik| (TÜM kodlar); durdu ya da kesik dolu → eksik.
    gecer = fark 0 VE eksik değil. Dosya/sonuç yok → eksik."""
    if not r:
        return {"fark": None, "eksik": True, "gecer": False}
    f = len(r.get("yalniz_gun_gun") or ()) + len(r.get("yalniz_haftalik") or ())
    e = bool(r.get("durdu")) or bool(r.get("kesik"))
    return {"fark": f, "eksik": e, "gecer": f == 0 and not e}


def sha256(yol) -> str:
    return hashlib.sha256(Path(yol).read_bytes()).hexdigest()


def veri_eki_dogrula(yollar, muhur: Path = MUHUR) -> dict:
    """R4: ON_KAYIT_MUHUR.txt'de '<zaman> | <yol> | <sha256> | B07 veri eki' satırları (aynı yol için SON satır geçerli). Her yol
    için satır var mı ve sha256 dosyanınkiyle aynı mı. ok = eksik ve farkli boş."""
    kay = {}
    if Path(muhur).exists():
        for ln in Path(muhur).read_text(encoding="utf-8").splitlines():
            p = [x.strip() for x in ln.split("|")]
            if len(p) >= 4 and p[3] == VERI_EKI:
                kay[Path(p[1]).as_posix().lower()] = p[2].lower()
    eksik, farkli = [], []
    for y in yollar:
        k = Path(y).as_posix().lower()
        if k not in kay:
            eksik.append(str(y))
        elif not Path(y).exists() or sha256(y) != kay[k]:
            farkli.append(str(y))
    return {"ok": not eksik and not farkli, "eksik": eksik, "farkli": farkli}


def g_on_kapi(dogrula: dict | None, detay_meta: dict | None, tablo_rapor: dict | None, veri_eki: dict | None) -> tuple[int, list]:
    """Puanlayıcı G ön kapısı (kart veri_plani 2-4, R4-R6): DOGRULA_AYLAR'ın her biri butunluk_karari gecer; detay-G tam
    (durdu yok, cekilen = hedef); tablo_y cozulemedi = 0; veri eki sha'ları tamam. Dönüş (0 → G koşar | 3 → G sonucu yazılmaz,
    nedenler)."""
    ned = []
    for ay in DOGRULA_AYLAR:
        k = butunluk_karari((dogrula or {}).get(ay))
        if not k["gecer"]:
            ned.append(f"butunluk_{ay}: fark={k['fark']} eksik={k['eksik']}")
    m = detay_meta or {}
    if not m or m.get("durdu") or m.get("cekilen") != m.get("hedef"):
        ned.append("detay_G_eksik")
    if not tablo_rapor or tablo_rapor.get("cozulemedi", 1) > 0:
        ned.append("cozulemedi>0")
    if not (veri_eki or {}).get("ok"):
        ned.append("veri_eki")
    return (3 if ned else 0), ned


def detay_G_cek(bild: list[dict], html_f=None, bekle: float = BEKLE, uyku=time.sleep, log=print,
                eski: list[dict] | None = None) -> tuple[list[dict], dict]:
    """R6 detay-G: TÜM EVREN geri alım bildirimlerinin detay tablosu (no sırası). Tümü çekilir: tablo farkı (tablo_y.fark) ve
    tablosuz/program-ilk denetimi ara bildirimleri de ister. Her istek arası bekle; 403/429/5xx'te bir kez HATA_BEKLE, ikincisinde
    dur (meta.durdu, elde olan döner). Tek sayfa hatası → ok False (cozulemedi; devam çekiminde yeniden). eski (devam): detay ok
    ya da 'tablo_yok' olanlar yeniden çekilmez. meta{hedef, cekilen, istek, yeniden_kullanilan, durdu}."""
    html_f = html_f or detay_html
    hedef = sorted((b for b in bild if geri_alim_mi(b) and evren_kodlari(b)), key=lambda b: int(b["no"]))
    es = {o["no"]: o for o in (eski or []) if (o.get("detay") or {}).get("ok") or (o.get("detay") or {}).get("neden") == "tablo_yok"}
    out, meta = [], {"hedef": len(hedef), "cekilen": 0, "istek": 0, "yeniden_kullanilan": 0, "durdu": None}
    try:
        for b in hedef:
            if b["no"] in es:
                out.append(es[b["no"]])
                meta["yeniden_kullanilan"] += 1
                meta["cekilen"] += 1
                continue
            try:
                det = detay_ayikla(_guvenli(html_f, b["no"], uyku=uyku, log=log))
            except KapDur:
                raise
            except Exception as ex:
                det = {"ok": False, "neden": f"{type(ex).__name__}: {ex}"[:200]}
            meta["istek"] += 1
            uyku(bekle)
            out.append({**{k: b.get(k) for k in ("no", "zaman", "kodlar", "konu", "gec", "link")}, "evren": evren_kodlari(b),
                        "detay": det})
            meta["cekilen"] += 1
    except KapDur as ex:
        meta["durdu"] = str(ex)
        log(f"DURDU: {ex}")
    return out, meta


def detay_G_kaydet(out: list[dict], meta: dict, yol: Path = DETAY_G) -> Path:
    """Üst düzey sözlük ('tur' alanı yok: ON_KAYIT_MUHUR aile sayımı veri eki satırını kart saymaz)."""
    yol.parent.mkdir(parents=True, exist_ok=True)
    tmp = yol.with_suffix(".tmp")
    tmp.write_text(json.dumps({"kaynak": f"KAP detay {KAP_LINK} (detay-G)", "cekim": dt.datetime.now().isoformat(timespec="seconds"),
                               "meta": meta, "bildirimler": out}, ensure_ascii=False, indent=0), encoding="utf-8")
    os.replace(tmp, yol)
    return yol


# ---------------------------------------------------------------- yerel arşiv + doğrulama + detay örneklemi
def yerel_arsiv(dizin: Path = YEREL_KAP) -> list[dict]:
    out = {}
    for f in sorted(glob.glob(str(dizin / "*.json"))):
        d = json.load(open(f, encoding="utf-8"))
        L = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list)), [])
        for b in L:
            if geri_alim_mi(b):
                out[b["no"]] = b
    return [out[k] for k in sorted(out)]


def ornekle(bild: list[dict], n: int = 40, evren=EVREN) -> list[dict]:
    """Deterministik: EVREN bildirimleri hisseye göre; kota hisseler arasında round-robin (az bildirimli önce), hisse içinde
    zamana eşit aralıklı seçim."""
    by = defaultdict(list)
    for b in bild:
        hs = evren_kodlari(b, evren)
        if hs:
            by[hs[0]].append(b)
    for h in by:
        by[h].sort(key=lambda b: yayim(b["zaman"]))
    kota, kalan = defaultdict(int), n
    sira = sorted(by, key=lambda h: (len(by[h]), h))
    while kalan > 0 and any(kota[h] < len(by[h]) for h in sira):
        for h in sira:
            if kalan and kota[h] < len(by[h]):
                kota[h] += 1
                kalan -= 1
    sec = []
    for h in sira:
        L, k = by[h], kota[h]
        if k:
            sec += [L[round(i * (len(L) - 1) / max(1, k - 1))] for i in range(k)] if k > 1 else [L[len(L) // 2]]
    return sorted({b["no"]: b for b in sec}.values(), key=lambda b: b["no"])


def _main(argv=None) -> int:
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="k", required=True)
    c = s.add_parser("cek")
    c.add_argument("--bas", default="2024-09-01")
    c.add_argument("--bit", default="2026-12-16")
    c.add_argument("--adim", type=int, default=7)
    c.add_argument("--bekle", type=float, default=BEKLE)
    c.add_argument("--ekle", action="store_true", help="var olan CIKTI ile birleştir (devam çekimi)")
    c.add_argument("--yerel", action="store_true", help="yerel günlük KAP arşivini de birleştir")
    d = s.add_parser("dogrula")
    d.add_argument("--ay", default="2025-03")
    d.add_argument("--yaz", default=None, help="varsayılan veri/b07_dogrula_<ay>.json")
    e = s.add_parser("detay")
    e.add_argument("--n", type=int, default=40)
    e.add_argument("--bekle", type=float, default=BEKLE)
    e.add_argument("--yaz", required=True)
    g = s.add_parser("detay-G")
    g.add_argument("--bekle", type=float, default=BEKLE)
    g.add_argument("--devam", action="store_true", help="var olan çıktıdaki ok / tablo_yok kayıtları yeniden çekme")
    g.add_argument("--yaz", default=str(DETAY_G))
    a = p.parse_args(argv)
    if a.k == "detay-G":
        eski = json.load(open(a.yaz, encoding="utf-8"))["bildirimler"] if a.devam and Path(a.yaz).exists() else None
        out, m = detay_G_cek(yukle(), bekle=a.bekle, eski=eski)
        print(detay_G_kaydet(out, m, Path(a.yaz)), json.dumps(m, ensure_ascii=False))
        return 0 if m["durdu"] is None else 2
    if a.k == "cek":
        kay, m = cek(a.bas, a.bit, a.adim, bekle=a.bekle)
        meta = {"segmentler": []}
        if a.ekle and CIKTI.exists():
            eski = json.load(open(CIKTI, encoding="utf-8"))
            em = eski["meta"]
            meta = {**em, "segmentler": em.get("segmentler") or [em]}
            kay = birlestir(eski["bildirimler"], kay)
        meta["segmentler"] = meta["segmentler"] + [m]
        if a.yerel:
            yer = yerel_arsiv()
            meta["yerel"] = {"dizin": str(YEREL_KAP), "n": len(yer), "ilk": min(b["zaman"] for b in yer) if yer else None,
                             "yeni_eklenen": len({b["no"] for b in yer} - {b["no"] for b in kay})}
            kay = birlestir(kay, yer)
        meta = {k: v for k, v in meta.items() if k in ("segmentler", "yerel")}
        print(kaydet(kay, meta), len(kay), json.dumps({k: v for k, v in m.items() if k != "gune_bolunen"}, ensure_ascii=False))
        return 0 if m["durdu"] is None else 2
    if a.k == "dogrula":
        cekilen = {b["no"]: b for b in yukle()}
        ay0 = dt.date.fromisoformat(a.ay + "-01")
        ay1 = (ay0.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
        gun = {}
        try:
            for g, _ in (parcalar(ay0.isoformat(), ay1.isoformat(), 1) if a.ay != "2000-01" else []):
                L = _guvenli(istek, g, g, None)
                time.sleep(BEKLE)
                if len(L) >= TAVAN:
                    gun.setdefault("_kesik", []).append(g)
                for x in map(donustur, L):
                    if geri_alim_mi(x):
                        gun[x["no"]] = x
        except KapDur as ex:
            gun["_durdu"] = str(ex)
        gk = {k for k in gun if isinstance(k, int)}
        ck = {k for k, b in cekilen.items() if yayim(b["zaman"]).strftime("%Y-%m") == a.ay}
        yer = {b["no"]: b for b in yerel_arsiv()}
        ilk = min(yayim(b["zaman"]) for b in yer.values()).date().isoformat()
        son = max(yayim(b["zaman"]) for b in yer.values()).date().isoformat()
        cy = {k for k, b in cekilen.items() if ilk <= yayim(b["zaman"]).date().isoformat() <= son}
        r = {"ay": a.ay, "gun_gun_sinifsiz": len(gk), "haftalik_ODA": len(ck), "yalniz_gun_gun": sorted(gk - ck),
             "yalniz_haftalik": sorted(ck - gk), "n_yalniz_gun_gun": len(gk - ck), "n_yalniz_haftalik": len(ck - gk),
             "kesik": gun.get("_kesik"), "durdu": gun.get("_durdu"),
             "yerel_arsiv": {"ilk": ilk, "son": son, "yerel": len(yer), "haftalik_ODA": len(cy),
                             "n_yalniz_yerel": len(set(yer) - cy), "n_yalniz_haftalik": len(cy - set(yer)),
                             "yalniz_yerel": sorted(set(yer) - cy), "yalniz_haftalik": sorted(cy - set(yer))}}
        r["karar"] = butunluk_karari(r)                  # kart veri_plani 2 (R5): fark > 0 ya da eksik → puanlayıcı çıkış 3
        Path(a.yaz or dogrula_yolu(a.ay)).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(r, ensure_ascii=False)[:1500])
        return 0
    if a.k == "detay":
        sec = ornekle(yerel_arsiv(), a.n)
        out = []
        try:
            for b in sec:
                try:
                    det = detay_ayikla(_guvenli(detay_html, b["no"]))
                except KapDur:
                    raise
                except Exception as ex:          # tek sayfa çözülemezse kaydet, devam
                    det = {"ok": False, "neden": f"{type(ex).__name__}: {ex}"[:200]}
                time.sleep(a.bekle)
                out.append({**{k: b.get(k) for k in ("no", "zaman", "kodlar", "konu", "gec", "link")},
                            "evren": evren_kodlari(b), "detay": det,
                            "islem": detay_islem(det, b["zaman"]) if det.get("ok") else None})
        except KapDur as ex:
            out.append({"_durdu": str(ex)})
        Path(a.yaz).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print(len(out), sum(1 for o in out if o.get("detay", {}).get("ok")))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(_main())
