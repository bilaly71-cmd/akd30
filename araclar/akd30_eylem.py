"""akd30 satır eylem notu (19.11.2026, tur 7 A8; Bilal: seansta telefonda her hisse satırında TEK eylem notu).

Ana sayfa omurga satırının "neden" yuvasına (yeni satır yok) hisse başına en çok bir not: kanıtlı [#], ipucu [~].
Gün içi kanıtın tamamı FREN yönünde (kâr al / uzun açma / kovalama / bekle); alım fikri yalnız akşam listesinden.
Hesap burada (17.11 proje kararı: sayfa kendi hesabını yapmaz); sayfa `eylem.h[KOD]`u olduğu gibi yazar.

Kaynak: _notlar/akd30/tur7_1911/A7_DEGER.md (yuva + dil) · A1_GUNLUK_ETKI.md + veri/etki_gunluk.json (A1 günlük
kurum × pay kovası hücreleri, kopya) · A1_KAYIT.md H1 (ön kayıtlı yön) · akd30_kitap.py (kitap.json gün içi G1/G2).

Öncelik (hisse başına ilk eşleşen kazanır):
  1. G1 + kosmus, son 60 dk                → "Kâr al: koşmuş + patlama (60 dk)"                       [#]
     YALNIZ G1 kitap karnesi "tutuyor" iken (16.12 Bilal: belirsizde susar → hisse alttaki sıraya düşer).
  2. IYM hücresi (🟢/🟡, n ≥ 30, ön kayıtlı yön) → "İş %p alıcı: 5 gün zayıf eğilim" / "İş %p satıcı: 5 gün güçlü eğilim"
  3. MLB yalnız ALIM hücresi                → "BofA %p alıcı: yarın listede (hisse seçimi)"  (MLB satışı bilgi taşımıyor)
  4. G2 Midas metaemir, son 15 dk           → "Midas topluyor: 15 dk bekle"                             [~]
  5. diğer ön kayıtlı kurum hücresi (ON_KAYIT: GRM, AYX alım; 19.11 tablosunda 🟢/🟡 hücreleri yok → not yok).
     Yönü önceden yazılmamış kurumlar (IYF, AKM, HLY, HSY, …) not ÜRETMEZ.
Şekil hücre etiketinden (🟢 → "#", 🟡 → "~"). Eşik sabit sayı DEĞİL: canlı pay hangi kovaya düşüyorsa o hücre karar verir.
İşaret tuzağı: anlik `pay` = kurum net TL / hisse işlem TL × 100 ve SATICI satırında işaretsiz → yön YALNIZ `taraf`tan.
Gün içi notlar (1, 4) bugünün kitap.json'undan ve sürekli işlem bitene dek (≤ 18:00): akşam/gece ekranında bayat fiil
kalmaz (A7 "Gizle: bayat/kapanışta gün içi not"). Bütçe: ham JSON ≤ 1500 B (aşarsa en düşük öncelikli not düşer).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

SURUM = 1
TABLO = Path(__file__).resolve().parents[1] / "veri" / "etki_gunluk.json"
BUTCE = 1500            # ham JSON bayt; portal hafif gövdesinde kalır
MAKS = 48               # not metni karakter (390 px telefonda 13 px tek satır ≈ 330 px)
N_MIN = 30              # A1: "notu yalnız 🟢/🟡 VE n ≥ 30 kovada göster"
G1_DK, G2_DK = 60, 15   # gün içi olay penceresi (dk)
MLB_MIN = 5.0           # 19.11 şef: BofA notu yalnız günlük pay ≥ %5 ([5,10) ertesi gün +16 bp t 2,7; [2,5) +0)
GUNICI_SON = "18:00"    # sürekli işlem sonu; sonrası gün içi fiil yazılmaz
SEKIL = {"🟢": "#", "🟡": "~"}
# Ön kayıtlı yön: taraf → beklenen ileri fazla getiri işareti (A1_KAYIT.md H1: MLB alım > 0; IYM, GRM, AYX alım < 0).
# IYM satış tarafı: brief kural 2 (şef, 19.11; A1 (−10,−5] f5 +71 🟢). Burada olmayan kurum/taraf → not yok (keşif hücresi).
ON_KAYIT = {"IYM": {"al": -1, "sat": 1}, "MLB": {"al": 1}, "GRM": {"al": -1}, "AYX": {"al": -1}}
G1_M = "Kâr al: koşmuş + patlama (60 dk)"
G2_M = "Midas topluyor: 15 dk bekle"


def _dk(s) -> int | None:
    try:
        s = str(s).strip().replace(":", "")
        if len(s) == 3:
            s = "0" + s
        return int(s[:2]) * 60 + int(s[2:4]) if len(s) >= 4 else None
    except (TypeError, ValueError):
        return None


def _js(d) -> bytes:
    return json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def tablo_yukle(yol: Path | str = TABLO) -> dict | None:
    """A1 günlük etki tablosu (veri/etki_gunluk.json). Yoksa/bozuksa None (yalnız gün içi kurallar çalışır)."""
    try:
        d = json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and isinstance(d.get("kurumlar"), dict) else None


def _sinir(k) -> tuple[float, float, bool, bool]:
    """Kova adı → (alt, üst, alt dahil, üst dahil): '<=-10', '(-10,-5]', '[2,5)', '>=10' …"""
    k = str(k).strip()
    if k[:2] in ("<=", ">="):
        v = float(k[2:])
        return (-math.inf, v, False, True) if k[0] == "<" else (v, math.inf, True, False)
    if k[:1] in ("<", ">"):
        v = float(k[1:])
        return (-math.inf, v, False, False) if k[0] == "<" else (v, math.inf, False, False)
    if not k or k[0] not in "([" or k[-1] not in ")]":
        raise ValueError(k)
    a, b = (float(x) for x in k[1:-1].split(","))
    return a, b, k[0] == "[", k[-1] == "]"


def hucre(tablo: dict | None, kurum: str, pay: float) -> dict | None:
    """Canlı payın (işaretli, %) düştüğü kova hücresi; tabloda yoksa None."""
    kr = ((tablo or {}).get("kurumlar") or {}).get(kurum)
    for c in (kr.get("kovalar") if isinstance(kr, dict) else None) or []:
        try:
            a, b, ad, bd = _sinir(c["k"])
        except (KeyError, TypeError, ValueError):
            continue
        if (pay > a or (ad and pay == a)) and (pay < b or (bd and pay == b)):
            return c
    return None


def _hucre_oku(c, kurum: str, taraf: str) -> tuple[str, int, str] | None:
    """Hücre not üretir mi → (şekil, y, ufuk). Şart: 🟢/🟡, n ≥ N_MIN, baskın ufkun (|t| büyük olan) işareti = ön kayıtlı yön."""
    if not isinstance(c, dict) or c.get("etiket") not in SEKIL:
        return None
    beklenen = ON_KAYIT.get(kurum, {}).get(taraf)
    try:
        if beklenen is None or float(c.get("n") or 0) < N_MIN:
            return None
        t1, t5 = c.get("t1"), c.get("t5")
        bes = t5 is not None and (t1 is None or abs(float(t5)) >= abs(float(t1)))
        bp = float(c.get("f5_bp" if bes else "f1_bp"))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(bp) or bp == 0 or (1 if bp > 0 else -1) != beklenen:
        return None
    return SEKIL[c["etiket"]], beklenen, ("5 gün" if bes else "yarın")


def _kurum(satirlar: list[dict], kurum: str) -> tuple[str, float, str] | None:
    """Hissenin ilk 5 alıcı/satıcı satırında kurum → (taraf 'al'|'sat', işaretli pay %, ad). Yön YALNIZ `taraf`tan."""
    bul = [r for r in satirlar if r.get("kurum") == kurum and r.get("taraf") in ("alici", "satici")]
    if not bul or len({r["taraf"] for r in bul}) != 1:
        return None   # listede yok ya da iki tarafta birden (bozuk) → not yok
    r = bul[0]
    try:
        p = abs(float(r.get("pay")))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(p):
        return None
    return ("al", p, str(r.get("kurum_adi") or kurum)) if r["taraf"] == "alici" else ("sat", -p, str(r.get("kurum_adi") or kurum))


def _kes(m: str) -> str:
    return m if len(m) <= MAKS else m[:MAKS - 1] + "…"


def _yz(p: float) -> str:
    return str(int(abs(p) + 0.5))


def _egilim(ad: str, p: float, taraf: str, y: int, ufuk: str) -> str:
    return _kes(f"{ad[:12]} %{_yz(p)} {'alıcı' if taraf == 'al' else 'satıcı'}: {ufuk} {'güçlü' if y > 0 else 'zayıf'} eğilim")


_KARNE_KAPI: dict = {}


def _kitap_durum(kod: str) -> str | None:
    """Kitap karnesinde kuralın durumu (izleme / belirsiz / tutuyor / tutmuyor). Süreç başına günde bir okunur,
    tüm kurallar tek okumada; hata → None."""
    import datetime as _dt
    g = _dt.date.today().isoformat()
    if _KARNE_KAPI.get("gun") != g:
        try:
            import akd30_kitap
            _KARNE_KAPI.update(gun=g, v={k: d.get("durum") for k, d in akd30_kitap.karne().items()})
        except Exception:  # noqa: BLE001
            _KARNE_KAPI.update(gun=g, v={})
    return _KARNE_KAPI["v"].get(kod)


def mlb_karne_tutmuyor() -> bool:
    """15.12.2026: kitap L1 (BofA listesi) ileri karnesi ≥20 günde 'tutmuyor' ise (28 gün, XU030'a −12 bp, evrene ≈0)
    "BofA alıcı: yarın listede" notu basılmaz; karne düzelirse kendiliğinden geri gelir. Hata → False."""
    return _kitap_durum("L1") == "tutmuyor"


def g1_karne_tutuyor() -> bool:
    """16.12.2026 Bilal: "G1 notu belirsizde sussun". "Kâr al" notu yalnız G1 kitap karnesi 'tutuyor' iken basılır
    (keşif sonrası ≥20 gün, bağ düzeltmeli gün-t ≥ 3,5); izleme / belirsiz / tutmuyor ya da karne okunamazsa susar, hisse alttaki
    kurallara düşer. Karne 'tutuyor'a çıkarsa not kendiliğinden geri gelir."""
    return _kitap_durum("G1") == "tutuyor"


def _not(satirlar: list[dict], g1: bool, g2: bool, tablo) -> tuple[tuple, dict] | None:
    """Tek hissenin notu (öncelik sırası, ilk eşleşen) → (sıra anahtarı, not) ya da None."""
    if g1 and g1_karne_tutuyor():
        return (1, 0.0), {"m": G1_M, "k": "#", "y": -1, "kyn": "G1"}
    if g2:   # 19.11 şef: zaman kritik fren (15 dk) günlük ufuklu notun önünde (A7 sırası)
        return (2, 0.0), {"m": G2_M, "k": "~", "y": -1, "kyn": "G2"}
    for sira, kurum in ((3, "IYM"), (4, "MLB")):
        kp = _kurum(satirlar, kurum)
        if not kp or (kurum == "MLB" and kp[0] != "al"):   # MLB satışı not üretmez (A1: bilgi taşımıyor)
            continue
        if kurum == "MLB" and (kp[1] < MLB_MIN or mlb_karne_tutmuyor()):   # 19.11 şef: A1 %2-5 kovası ertesi gün +0 (t 0,1) → "yarın listede" yanıltır
            continue
        h = _hucre_oku(hucre(tablo, kurum, kp[1]), kurum, kp[0])
        if not h:
            continue
        sekil, y, ufuk = h
        m = (_egilim("İş", kp[1], kp[0], y, ufuk) if kurum == "IYM"
             else _kes(f"BofA %{_yz(kp[1])} alıcı: yarın listede (hisse seçimi)"))
        return (sira, -abs(kp[1])), {"m": m, "k": sekil, "y": y, "kyn": kurum}
    aday = []
    for kurum in ON_KAYIT:
        if kurum in ("IYM", "MLB"):
            continue
        kp = _kurum(satirlar, kurum)
        h = _hucre_oku(hucre(tablo, kurum, kp[1]), kurum, kp[0]) if kp else None
        if h:
            aday.append(((h[0] != "#", -abs(kp[1])), kurum, kp, h))
    if aday:
        _, kurum, (taraf, p, ad), (sekil, y, ufuk) = min(aday)
        return (5, -abs(p)), {"m": _egilim(ad, p, taraf, y, ufuk), "k": sekil, "y": y, "kyn": kurum}
    return None


def hesapla(anlik, kitap: dict | None, tablo: dict | None, an: str) -> dict | None:
    """anlik.json satırları + kitap.json (gün içi G1/G2) + A1 tablosu → {"surum", "an", "h": {KOD: {m, k, y, kyn}}}.
    Veri yok/bozuk → None; not yoksa h boş. Portal bunu try/except içinde çağırır (hata gövdeyi düşürmez)."""
    if isinstance(anlik, dict):
        anlik = anlik.get("anlik")
    m_an = _dk(an)
    if not isinstance(anlik, list) or not anlik or m_an is None:
        return None
    hs: dict[str, list[dict]] = {}
    gun = None
    for r in anlik:
        if isinstance(r, dict) and r.get("hisse"):
            hs.setdefault(str(r["hisse"]), []).append(r)
            gun = gun or r.get("gun")
    if not hs:
        return None
    g1, g2 = set(), set()
    gi = kitap.get("gunici") if isinstance(kitap, dict) and kitap.get("gun") == gun else None
    if isinstance(gi, list) and m_an <= _dk(GUNICI_SON):
        for o in gi:
            m = _dk(o.get("an")) if isinstance(o, dict) else None
            if m is None or m > m_an:
                continue
            if o.get("k") == "G1" and o.get("kosmus") is True and m_an - m <= G1_DK:
                g1.add(o.get("hs"))
            elif o.get("k") == "G2" and m_an - m <= G2_DK:
                g2.add(o.get("hs"))
    notlar = []
    for kod, sat in hs.items():
        n = _not(sat, kod in g1, kod in g2, tablo)
        if n:
            notlar.append((n[0], kod, n[1]))
    notlar.sort(key=lambda t: (t[0], t[1]))
    out = {"surum": SURUM, "an": an, "h": {}}
    for _, kod, n in notlar:
        out["h"][kod] = n
        if len(_js(out)) > BUTCE:   # bütçe: kalan (daha düşük öncelikli) notlar düşer
            del out["h"][kod]
            break
    return out
