"""akd30 strateji kitabı → canlı sinyal üreticisi (18.11.2026, Bilal: "kitabın hepsini sayfaya sök, sinyal olarak").
Sözleşme (tek kaynak): C:/dev/_notlar/akd30/strateji_1811/KITAP_SINYAL_SOZLESME.md ; kurallar STRATEJI_KITABI.md.
Gölge: Telegram YOK, yalnız sayfa (PANO/kitap.json ≤ 8 KB, portal yükünde `kitap`) + karne. Hüküm ≥ 20 gün; "tutuyor" yalnız keşif sonrası bağ düzeltmeli gün-t ≥ 3,5 (hukum()). LLM yok.

Sinyaller (yalnız <= t verisi):
  L1-L4 gün sonu (≥ 18:10, ertesi gün geçerli): son AKD anlık görüntüsünden günlük pay = kurum net TL / hisse işlem TL
        (seri/seri100 satırı [kurum, net lot, net TL], seri_hacim = kümülatif işlem TL; bt1511_gunluk pay tanımının canlı karşılığı).
  G1 PS (bt1511_sinyal.gun_sinyal aynen; t sonrası NaN maskeli) + kosmus (son 60 dk ham fiyat ≥ +%1).
  G2 MDS metaemir alım başlangıcı (bt1511_algo.tespit X=0,10: 20 dk penceresinde ≥14 artı dakika, pay ≥ %10, boşluk yok;
        bölüm sonu nedensel: önceki bölüm t'ye kadar bitmediyse yeni başlangıç sayılmaz). Yalnız 1 dk veri (BIST30): tanım dakika sayar.
  G3 önceki işlem gününün L1 listesindeki hisse, fiyat gün açılışının ≥ %0,5 altında (fib: null; Z6 bandı çok günlü 5m OHLC ister).
Aynı hisse + aynı kod 60 dk içinde tekrar etmez. 17.11 tamamen ve 16.11 12:40-14:43 karne/geçmiş dışı.
Arşiv: TAKAS_KOK/data/raw/akd30_kitap/<GUN>.json (sinyal + sonuç). Canlı: akd30_canli her tur tur(an) (hata fırlatmaz).
Kullanım: python akd30_kitap.py --gun G [--an HH:MM] [--yaz]   |   python akd30_kitap.py --geri G1 G2 ...
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_karar as KR   # noqa: E402  (22.12: kitap.karar + gizli kurallar)
import bt1511_sinyal as BS   # noqa: E402  (gun_sinyal: PS tanımı)
try:   # 16.12 W5 ölçü modülü (salt okunur). Yoksa/bozuksa karne eski davranışa düşer (hüküm fz_bp + gün-t): canlı turu durdurmasın
    import karne_olcu as KO   # noqa: E402
except Exception:  # noqa: BLE001
    KO = None

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
ANLIK = KOK / "data/raw/anlik"
PANO = KOK / "data/raw/akd30_pano"
ARSIV = KOK / "data/raw/akd30_kitap"
N = 1100
LISTE_AN = "18:10"
SURUM = 1
BUTCE = 8000
HARIC_GUN = {"2026-11-17"}
HARIC_ARALIK = {"2026-11-16": (12 * 60 + 40, 14 * 60 + 43)}
# O8 bedelsiz bekçisi: BIST pay piyasası günlük fiyat marjı baz fiyatın ±%10'u (baz = önceki kapanış; hak günü düzeltilmiş baz).
# 16.12 doğrulama: fiyat_1dk 3.131 hisse-gün (02.11-15.12) gün fiyatı/önceki kapanış tam [0,9000, 1,1000]; Fintables BIST100
# 2024-26 72.689 hisse-gün yalnız 2 aşım (AKCNS 24.03.25, AYGAZ 02.04.25: ikisi de temettü ex günü). ±%12 = marj + 2 puan tampon.
HAK_ESIK = 0.12
TERS_L = ("IYM", "GRM", "AYX")
UFUK = {"G1": 60, "G2": 15, "G3": 60}
YON = {"L1": 1, "L2": -1, "L3": 1, "L4": -1, "G1": -1, "G2": -1, "G3": 1}
KURAL = [  # kod, ad, tur, yon, kanit, eylem
    ("L1", "BofA listesi", "gunsonu", "long", "g", "Yarın uzun açacaksan: bunlar (hisse seçimi, endeks değil). Boy: eşit"),
    ("L2", "Ters akış alıcı, BofA satıcı", "gunsonu", "short", "s", "Zayıf: yeni alım yapma"),
    ("L3", "BofA satış serisi bitti", "gunsonu", "long", "s", "Satış serisi bitti: kısa varsa kapat"),
    ("L4", "Bilanço tepki günü", "gunsonu", "short", "s", "Bilanço günü: açılıştan kapanışa kısa eğilim"),
    ("G1", "Patlama sönümü (PS)", "gunici", "short", "g", "Koşmuş: uzundaysan kâr al (60 dk)"),
    ("G2", "Midas metaemir alımı", "gunici", "short", "s", "Midas topluyor: 15 dk bekle"),
    ("G3", "Liste giriş anı", "gunici", "long", "s", "Listede, giriş anı yaklaşıyor (zamanlama; yön endeksten)"),
]
KAPALI = [
    "Kart A: süpürme + robot short (7 yeni günde −0,24R)",
    "Kart C: liste + Fib birlikte (11 gün +0,14R, z 1,7; liste dışından farksız)",
    "PS kısa kartı (yapı stopu dar; 70 hissede −0,32R)",
    "BofA satıcı short",
    "Fraktal süpürme × BofA",
    "\"Dip süpürüldü döner\" (70 hissede 60 dk −17 bp)",
]
SABIT = "Gün içi kartların kazancı çoğunlukla endeksin o günkü yönü (beta)"
SINIR = {"L1": 12, "L2": 8, "L3": 8, "L4": 8}
TUTMAZ_EYLEM = "Karnede tutmuyor: işlem listesi değil, yalnız izle"
# 15.12.2026 (GELISIM_4x20 D01/D02, hakem O3): karne hükmü. GUN_MIN gün altı "izleme". Asimetrik kapı: tüm dönem ya da
# (≥ GUN_MIN gün) keşif sonrası net ≤ 0 → "tutmuyor" (keşif günleri yalnız yukarı şişirir, olumsuz hüküm güvenli);
# "tutuyor" yalnız keşif sonrası seriden: ≥ GUN_MIN gün, net > 0 VE gün-t ≥ KAPI_T; arası "belirsiz".
# gün-t = gün ortalamaları üzerinden t (aynı günün olayları tek gözlem).
# 24.12.2026 KAPI_T 3 → 3,5 ve bağ düzeltmesi (_gun_tb). Eski not "yanlış 'tutuyor' ≈ %0,4" tek bakış içindi; karneye HER GÜN bakılıyor ve
# ardışık günler bağlı (kurallarda ort. r 0,16; L1 0,36). Etkisiz kuralın bir yılda en az bir gün "tutuyor" damgası (7 kuraldan en az biri):
# eski kapı r=0 %2 (%14) · r=0,16 %6 (%33) · r=0,36 %14 (%65); yeni kapı %0,4 (%3) · %1 (%7) · %1,7 (%11). Bedel: 0,3 sd/gün gerçek etkiyi
# 125 günde yakalama %76 → %53, 250 günde %98 → %92. Değiştiği gün hiçbir kural eşiğe yakın değildi (en yüksek keşif sonrası t 1,72).
# Ölçüm: D:/dev/bilal-klon/kayit/surekli/karne_bakis/ (bakis_sim.py, SONUC.md).
GUN_MIN = 20
KAPI_T = 3.5
# Keşif bitişi sonuca bakmadan, belgelenmiş doğum tarihinden (sonrası örneklem dışı): G1 = PS keşfi 02-13.11 dakika verisi
# (_notlar/akd30/backtest_1511/RAPOR.md:6); öteki kurallar kitapla 18.11'de yazıldı (18.11 yeniden sınav, STRATEJI_KITABI.md:3).
KESIF_BITIS = {"L1": "2026-11-18", "L2": "2026-11-18", "L3": "2026-11-18", "L4": "2026-11-18",
               "G1": "2026-11-13", "G2": "2026-11-18", "G3": "2026-11-18"}
# 16.12.2026 (GELISIM_4x20 W5 bağlama 1-3, _notlar/akd30/uygulama_O3/W5_olcu.md:113-127): hüküm birimi gün portföyü
# (eskisi olay ortalaması fz_bp + gün-t: birimler uyuşmuyordu). Fren kartı (G1, G2: elde olanı yönetir, işlem açmaz) brüt gün
# portföyünden; giriş kartı (G3, L1-L4) kayma-net gün portföyünden (sözleşme veri/islem_maliyet.json: komisyon + gidiş-dönüş
# 1 fiyat adımı). Eski hüküm durum_eski'de yan yana (geçiş haftası); fz_bp ve t aynen. Sözleşme/karne_olcu okunamazsa ya da
# birim ölçülemezse (hiçbir olayın fiyatı yok) eski hüküm. KAPI mantığı, GUN_MIN, KAPI_T aynen.
FREN = ("G1", "G2")
HUKUM_ALAN = {"gp_bp": ("gun", "t"), "kayma_net_gp_bp": ("kn_gun", "t_kn")}   # hüküm alanı -> (gün sayısı, gün-t) alanları
TB_ALAN = {"t": "tb", "t_kn": "tb_kn"}   # gün-t -> bağ düzeltmeli gün-t; "tutuyor" kapısı bunu okur, ekranda ve sıralamada ham t kalır
_BZC: dict = {}                  # D13 olay boşluğu önbelleği (gün, hs, i0, i1) -> dk (küçük; gün dosyası tutulmaz)
D11_DETAY = ("guc_ayr", "d13")   # D11/D13 ayrıntısı kitap.json'a inmez (BUTCE); kompakt "guc"/"bos" iner (_gk)
W5_DETAY = ("gp_bp", "tN", "kayma_bp", "kayma_n", "kn_gun", "kayma_net_gp_bp", "t_kn", "basabas_adim")  # kitap.json'a inmez (BUTCE)
BAG_DETAY = ("tb", "tb_kn")      # bağ düzeltmeli gün-t yalnız hüküm içindir; kitap.json'a inmez (BUTCE)

_C: dict = {}        # gun -> {"seri": {stem: (imza, veri)}, "hac": .., "s100": ..}
_KC: dict = {}       # arşiv yolu -> (imza, karne satırları): geçmiş gün dosyası değişmedikçe yeniden okunmaz (karne her turda)
_FC: dict = {}       # gun -> (imza, f)
_DURUM = {"son": None}


# ---------------------------------------------------------------- yardımcılar
def _oku(yol: Path):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _yaz(yol: Path, d) -> int:
    yol.parent.mkdir(parents=True, exist_ok=True)
    m = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    tmp = yol.with_suffix(".tmp")
    tmp.write_text(m, encoding="utf-8")
    tmp.replace(yol)
    return len(m.encode("utf-8"))


def _dk(s: str) -> int:
    s = s.replace(":", "")
    return int(s[:2]) * 60 + int(s[2:4])


def _an(d: int) -> str:
    return f"{d // 60:02d}:{d % 60:02d}"


def _r(v, n=0):
    if v is None or not np.isfinite(v):
        return None
    return int(round(v)) if n == 0 else round(float(v), n)


def islem_gunleri() -> list[str]:
    import akd30_viop
    out = []
    for p in ANLIK.iterdir() if ANLIK.exists() else []:
        try:
            g = dt.date.fromisoformat(p.name)
        except ValueError:
            continue
        if akd30_viop.seans_gunu(g) and (p / "fiyat_1dk.json").exists():
            out.append(p.name)
    return sorted(out)


def _onceki(gun: str, gunler: list[str]) -> str | None:
    on = [g for g in gunler if g < gun]
    return on[-1] if on else None


def _sonraki(gun: str, gunler: list[str], n: int = 1) -> str | None:
    s = [g for g in gunler if g > gun]
    return s[n - 1] if len(s) >= n else None


def _haric_mi(gun: str, m: int, h: int) -> bool:
    if gun in HARIC_GUN:
        return True
    a = HARIC_ARALIK.get(gun)
    return bool(a) and m <= a[1] and m + 1 + h >= a[0]


# ---------------------------------------------------------------- veri (artımlı önbellek; dosya imzası değişmedikçe tekrar okunmaz)
def _klasor(kl: Path, d: dict, son_dk: int, donustur) -> None:
    if not kl.exists():
        return
    with os.scandir(kl) as it:
        for e in it:
            if not e.name.endswith(".json"):
                continue
            stem = e.name[:-5]
            try:
                if _dk(stem) > son_dk:
                    continue
                st = e.stat()
            except (OSError, ValueError):
                continue
            im = (st.st_mtime_ns, st.st_size)
            if stem in d and d[stem][0] == im:
                continue
            j = _oku(Path(e.path))
            if j is not None:   # yarım yazılmış dosya: sonraki turda tekrar
                d[stem] = (im, donustur(j))


def _d_seri(j):
    return {hs: {r[0]: (r[1], r[2] if len(r) > 2 else 0) for r in rows} for hs, rows in j.items() if rows}


def _d_s100(j):
    return {"seri": _d_seri(j.get("seri") or {}), "hacim": j.get("hacim") or {}}


def gun_veri(gun: str, son_dk: int = 1099) -> dict:
    c = _C.setdefault(gun, {"seri": {}, "hac": {}, "s100": {}})
    for g in sorted(_C)[:-2]:   # bellek: en çok 2 gün
        _C.pop(g, None)
    g = ANLIK / gun
    _klasor(g / "seri", c["seri"], son_dk, _d_seri)
    _klasor(g / "seri_hacim", c["hac"], son_dk, lambda j: j)
    _klasor(g / "seri100", c["s100"], son_dk, _d_s100)
    # hisse başına görüntü sözlüğü {hs: {stem: (dk, işlem TL, MDS lot, satırlar)}}; yalnız imzası değişen dosya yeniden işlenir
    bir = c.setdefault("bir", {}); s1 = c.setdefault("s1", {}); s5 = c.setdefault("s5", {})
    for stem, (im, j) in c["seri"].items():
        h = c["hac"].get(stem)
        if not h or bir.get(("1", stem)) == (im, h[0]):
            continue
        bir[("1", stem)] = (im, h[0]); m = _dk(stem)
        for hs, rows in j.items():
            hac = h[1].get(hs)
            if hac:
                s1.setdefault(hs, {})[stem] = (m, float(hac), rows.get("MDS", (0, 0))[0], rows)
    for stem, (im, j) in c["s100"].items():
        if bir.get(("5", stem)) == im:
            continue
        bir[("5", stem)] = im; m = _dk(stem)
        for hs, rows in j["seri"].items():
            hac = j["hacim"].get(hs)
            if hac:
                s5.setdefault(hs, {})[stem] = (m, float(hac), rows.get("MDS", (0, 0))[0], rows)
    return c


def fiyat(gun: str, bugun: str | None = None) -> dict:
    if gun == (bugun or dt.date.today().isoformat()):
        try:
            import akd30_alarm as A
            f = A.fiyat_dosya(gun).get("f")
            if f:
                return f
        except Exception:  # noqa: BLE001
            pass
    yol = ANLIK / gun / "fiyat_1dk.json"
    try:
        st = yol.stat()
    except OSError:
        return {}
    im = (st.st_mtime_ns, st.st_size)
    if gun not in _FC or _FC[gun][0] != im:
        _FC[gun] = (im, (_oku(yol) or {}).get("f", {}) or {})
        for k in [x for x in sorted(_FC) if x != gun][:-5]:   # 19.11: istenen gün silinmez (eski gün KeyError veriyordu)
            _FC.pop(k, None)
    return _FC[gun][1]


def _vek(d: dict, son_dk: int) -> np.ndarray:
    """dakika vektörü, ileri doldurulmuş, son_dk sonrası NaN (look-ahead yok)."""
    v = np.full(N, np.nan)
    son = min(son_dk, 1090)
    for k, x in d.items():
        m = int(k[:2]) * 60 + int(k[-2:])
        if m <= son and x is not None:
            v[m] = x
    ix = np.where(np.isfinite(v), np.arange(N), -1)
    ix = np.maximum.accumulate(ix)
    out = np.where(ix >= 0, v[np.clip(ix, 0, None)], np.nan)
    out[son + 1:] = np.nan
    return out


def _acilis(d: dict, son_dk: int) -> float | None:
    ks = sorted((_dk(k), x) for k, x in d.items() if 595 <= _dk(k) <= min(son_dk, 630) and x)
    return float(ks[0][1]) if ks else None


def _kapanis(d: dict, son_dk: int = 1090) -> float | None:
    ks = sorted((_dk(k), x) for k, x in d.items() if _dk(k) <= min(son_dk, 1090) and x)
    return float(ks[-1][1]) if ks else None


def hak_suphe(gun_fiyat: list, c0: float | None) -> tuple[str, float] | None:
    """O8 bedelsiz bekçisi. gun_fiyat = [(gün, {dakika: fiyat}), ...] sırayla (D, s] günleri, c0 = D kapanışı (ham fiyat_1dk).
    Her gün: gün içi (09:55-18:10) fiyatların medyanı / önceki mevcut kapanış; |oran − 1| ≥ HAK_ESIK → (gün, oran), yoksa None.
    Medyan: tek hatalı baskı ya da bayat 09:56 ilk fiyatı (MGROS 11.11) tetiklemez. Marj ±%10 olduğundan normal günde imkânsız:
    oran 0,88 altı = bedelsiz/bölünme/bedelli (ham seride sahte düşüş), 1,12 üstü = sermaye azaltımı/birleşme (sahte yükseliş).
    Kapsam (Fintables BIST100 2024-26, 49 sermaye artırımı): oranı bilinen 35 bedelsizin 34'ü ≥%100 (oran ≤ 0,55) → her gün yakalanır;
    %25 altı bedelsiz (CWENE %7,8) yükselen günde kaçabilir (büyük temettü mertebesi). Büyük temettü + taban günü de yakalanabilir (o da hak)."""
    onceki = c0
    for g, d in gun_fiyat:
        xs = [float(x) for k, x in (d or {}).items() if x and 595 <= _dk(k) <= 1090]
        if not xs:
            continue
        if onceki:
            q = float(np.median(xs)) / onceki
            if abs(q - 1) >= HAK_ESIK:
                return g, round(q, 4)
        onceki = _kapanis(d) or onceki
    return None


def anlik_seriler(gun: str, son_dk: int) -> list[dict]:
    """gun_oku mantığı (hacim monoton süzgeci, BIST30 1 dk öncelikli, seri100 5 dk), yalnız <= son_dk dosyaları.
    Fark (nedensellik): gün sonu '>= 30 görüntü' süzgeci yok (gün içinde geleceği bilmek olurdu); en az 3 görüntü."""
    c = gun_veri(gun, son_dk)
    fj = fiyat(gun)
    X = _vek(fj.get("XU030", {}), son_dk)
    out = []
    for hs in sorted(set(c["s1"]) | set(c["s5"])):
        step = 1 if hs in c["s1"] else 5
        sn = [v for v in (c["s1"] if step == 1 else c["s5"])[hs].values() if v[0] <= son_dk]
        if hs not in fj or len(sn) < 3:
            continue
        sn.sort(key=lambda s: s[0])
        h = np.array([s[1] for s in sn])
        keep = h >= np.r_[0.0, np.maximum.accumulate(h)[:-1]]   # gun_oku hacim monoton süzgeci (vektör)
        sel = [s for s, k in zip(sn, keep) if k]
        t = np.array([s[0] for s in sel]); tol = 3 if step == 1 else 7
        m = np.arange(N); j = np.searchsorted(t, m, side="right") - 1
        ok = (j >= 0) & (m - t[np.clip(j, 0, None)] <= tol) & (m <= son_dk)
        # PS kuralı kurum payı kullanmaz (gun_sinyal'de MLB/ters yalnız ED/bağlam için); G2 için yalnız MDS lotu yeterli
        L = np.full((1, N), np.nan, dtype=np.float32); L[0, ok] = np.array([s[2] for s in sel], dtype=float)[j[ok]]
        Hd = np.full(N, np.nan); Hd[ok] = h[keep][j[ok]]
        out.append({"hs": hs, "gun": gun, "step": step, "kur": ["MDS"], "L": L, "H": Hd,
                    "P": _vek(fj[hs], son_dk), "X": X, "son": (sel[-1][0], sel[-1][3], sel[-1][1])})
    return out


# ---------------------------------------------------------------- gün içi sinyaller
def _sonuc(e: np.ndarray, m: int, h: int, yon: int) -> float | None:
    j = min(m + 1 + h, 1090)
    if m + 1 >= N or not (np.isfinite(e[j]) and np.isfinite(e[m + 1])):
        return None
    return float(yon * (e[j] - e[m + 1]) * 1e4)


def _p0(P: np.ndarray, m: int) -> float | None:
    """W5 giriş fiyatı (p0): _sonuc'un giriş dakikası m+1. P = fiyat(gun) → _vek: anlik/<gün>/fiyat_1dk.json dakika fiyatı
    (bugün akd30_alarm.fiyat_dosya), ileri doldurulmuş, son_dk sonrası NaN. Canlı kenarda m+1 henüz yoksa m (olay anı son fiyatı);
    hesapla her turda günü yeniden ürettiği için sonraki turda m+1 ile yenilenir. Giriş karne_olcu._yol_gunici ile aynı (m+1)."""
    for i in (m + 1, m):
        if 0 <= i < len(P) and np.isfinite(P[i]) and P[i] > 0:
            return round(float(P[i]), 4)
    return None


def _tekil(olay: list[dict]) -> list[dict]:
    son, out = {}, []
    for o in sorted(olay, key=lambda o: (o["an"], o["k"], o["hs"])):
        key = (o["k"], o["hs"]); m = _dk(o["an"])
        if key in son and m - son[key] < 60:
            continue
        son[key] = m; out.append(o)
    return out


def g1(sd: list[dict], son_dk: int, gun: str) -> list[dict]:
    out = []
    E = {s["hs"]: s for s in sd}
    for r in BS.gun_sinyal(sd):
        if r["kural"] != "PS":
            continue
        m = _dk(r["saat"])
        if m > son_dk:
            continue
        s = E[r["hs"]]; P = s["P"]
        with np.errstate(all="ignore"):
            e = np.log(P) - np.log(s["X"])
        b = max(m - 60, 600)
        while b < m and not np.isfinite(P[b]):
            b += 1
        kos = bool(np.isfinite(P[b]) and P[b] > 0 and P[m] / P[b] - 1 >= 0.01)
        o = {"k": "G1", "hs": r["hs"], "an": r["saat"], "p15": round(r["son15_bp"] / 100, 2), "vr": round(r["hacim_hizi"], 1),
             "kosmus": kos}
        p0 = _p0(P, m)
        if p0:
            o["p0"] = p0
        if m + 61 <= son_dk:
            o["fz_bp"] = _r(_sonuc(e, m, 60, -1))
        if _haric_mi(gun, m, 60):
            o["haric"] = 1
        out.append(o)
    return out


def g2(sd: list[dict], son_dk: int, gun: str, X: float = 0.10, lo: int = 620, hi: int = 1050) -> list[dict]:
    out = []
    for s in sd:
        if s["step"] != 1 or "MDS" not in s["kur"]:
            continue
        L = s["L"][s["kur"].index("MDS")].astype(float); Hh = s["H"]; P = s["P"]
        F = np.full(N, np.nan); F[1:] = L[1:] - L[:-1]
        cp = np.cumsum(np.nan_to_num(F > 0)); cb = np.cumsum(np.isnan(F))
        t = np.arange(21, N)
        np_ = cp[t] - cp[t - 20]; nb_ = cb[t] - cb[t - 20]
        with np.errstate(all="ignore"):
            net = L[t] - L[t - 20]; h20 = Hh[t] - Hh[t - 20]
            sh = np.where(h20 > 0, net * P[t] / np.where(h20 > 0, h20, np.nan), np.nan)
            C = (np_ >= 14) & (sh >= X) & (nb_ == 0)
        Cp = np.zeros_like(C); Cp[1:] = C[:-1]
        D10 = np.full(N, np.nan); D10[10:] = L[10:] - L[:-10]
        with np.errstate(all="ignore"):
            e = np.log(P) - np.log(s["X"])
        bit = -1
        for ti in np.flatnonzero(C & ~Cp):
            tm = int(t[ti])
            if tm < lo or tm > hi or tm > son_dk or tm < bit:
                continue
            row = D10[tm + 1:min(1091, son_dk + 1)]
            with np.errstate(invalid="ignore"):
                w = np.flatnonzero(~(row > 0))
            if len(w):
                bit = tm + 1 + int(w[0])
                if not np.isfinite(D10[bit]):   # tespit: veri boşluğu → gün sonuna dek sürer; canlı kenarda (t) → sürüyor
                    bit = 1091 if bit < son_dk else 10 ** 6
            else:
                bit = 10 ** 6   # sürüyor (t'ye kadar bitmedi)
            o = {"k": "G2", "hs": s["hs"], "an": _an(tm), "dk": int(min(bit, son_dk + 1, 1091) - (tm - 20))}
            p0 = _p0(P, tm)
            if p0:
                o["p0"] = p0
            if tm + 16 <= son_dk:
                o["fz_bp"] = _r(_sonuc(e, tm, 15, -1))
            if _haric_mi(gun, tm, 15):
                o["haric"] = 1
            out.append(o)
    return out


def g3(gun: str, son_dk: int, liste_l1: list[str]) -> list[dict]:
    if not liste_l1:
        return []
    fj = fiyat(gun)
    X = _vek(fj.get("XU030", {}), son_dk)
    out = []
    for hs in liste_l1:
        d = fj.get(hs)
        if not d:
            continue
        ac = _acilis(d, son_dk)
        if not ac:
            continue
        P = _vek(d, son_dk)
        with np.errstate(all="ignore"):
            e = np.log(P) - np.log(X)
        for m in range(605, min(1050, son_dk) + 1, 5):
            if np.isfinite(P[m]) and P[m] <= ac * 0.995:
                o = {"k": "G3", "hs": hs, "an": _an(m), "acilis_fark": round((P[m] / ac - 1) * 100, 2), "fib": None}
                p0 = _p0(P, m)
                if p0:
                    o["p0"] = p0
                if m + 61 <= son_dk:
                    o["fz_bp"] = _r(_sonuc(e, m, 60, 1))
                if son_dk >= 1090:
                    o["fz_kap_bp"] = _r(_sonuc(e, m, 1090 - m - 1, 1))
                if _haric_mi(gun, m, 60):
                    o["haric"] = 1
                out.append(o)
    return out


# ---------------------------------------------------------------- gün sonu listeleri
def _son_pay(sd: list[dict]) -> dict:
    """{hs: (mlb, ters)}: son AKD görüntüsünde net TL / kümülatif işlem TL."""
    out = {}
    for s in sd:
        m, rows, hac = s["son"]
        if hac <= 0:
            continue
        mlb = rows.get("MLB", (0, 0))[1] / hac
        ters = sum(rows.get(k, (0, 0))[1] for k in TERS_L) / hac
        out[s["hs"]] = (float(mlb), float(ters))
    return out


def _bilanco_yarin(gun: str) -> list[tuple[str, str]]:
    try:
        import pandas as pd
        import akd30_viop
        import evren
        import firsat_gunluk as fg
        g = pd.Timestamp(gun)
        yarin = pd.Timestamp(akd30_viop.sonraki_seans(g.date()))
        tak = fg.seans_takvimi(g - pd.Timedelta(days=10), g + pd.Timedelta(days=12))
        out = []
        for h, _, z in fg.bilanco_olaylar():
            if fg.tepki_gunu(z, tak) == yarin and h in evren.liste(yarin):
                out.append((h, f"bilanço {z:%d.%m %H:%M}"))
        return sorted(set(out))
    except Exception:  # noqa: BLE001
        return []


def listeler(gun: str, pay: dict, xu_bp: int | None, gunler: list[str]) -> dict:
    boy = "eşit"   # 17.12 Bilal: D14 (C-AKD30-D14-BOY-1712) eksi gün tam / artı gün yarım kuralını desteklemedi → eşit boy
    L1 = sorted(([h, m, t] for h, (m, t) in pay.items() if m >= 0.02 and t < 0.02), key=lambda x: -x[1])
    L2 = sorted(([h, m, t] for h, (m, t) in pay.items() if t >= 0.02 and m <= -0.02), key=lambda x: -x[2])
    # L3: önceki geçerli günlerde (17.11 hariç) üst üste MLB pay ≤ −%1, bugün > −%1
    gecmis = [g for g in gunler if g < gun and g not in HARIC_GUN][::-1][:12]
    hist = []
    for g in gecmis:
        a = _oku(ARSIV / f"{g}.json") or {}
        hist.append(a.get("mlb") or _mlb_ham(g))
    L3 = []
    for h, (m, _) in pay.items():
        if m <= -0.01:
            continue
        k = 0
        for hm in hist:
            v = hm.get(h)
            if v is None or v > -0.01:
                break
            k += 1
        if k >= 3:
            L3.append([h, k])
    L3.sort(key=lambda x: -x[1])
    L4 = _bilanco_yarin(gun)
    return {"an": None, "boy": boy, "xu030_gun_bp": xu_bp,
            "L1": [{"k": "L1", "hs": h, "mlb": round(m * 100, 1), "ters": round(t * 100, 1)} for h, m, t in L1],
            "L2": [{"k": "L2", "hs": h, "mlb": round(m * 100, 1), "ters": round(t * 100, 1)} for h, m, t in L2],
            "L3": [{"k": "L3", "hs": h, "seri": k} for h, k in L3],
            "L4": [{"k": "L4", "hs": h, "not": n} for h, n in L4]}


def _mlb_ham(gun: str) -> dict:
    """Arşivi olmayan geçmiş gün: yalnız son seri/seri100/seri_hacim dosyası (kümülatif; 3 dosya)."""
    g = ANLIK / gun
    out = {}
    try:
        def son(kl):
            fs = sorted(p for p in (g / kl).glob("*.json") if _dk(p.stem) <= 1099)
            for p in fs[::-1]:
                j = _oku(p)
                if j:
                    return p.stem, j
            return None, None
        st, s30 = son("seri"); _, hv = son("seri_hacim"); _, s100 = son("seri100")
        for src, hac in (((s100 or {}).get("seri") or {}, (s100 or {}).get("hacim") or {}), (s30 or {}, hv or {})):
            for hs, rows in src.items():
                h = hac.get(hs)
                if rows and h:
                    d = {r[0]: r[2] for r in rows if len(r) > 2}
                    out[hs] = round(d.get("MLB", 0) / float(h), 4)
    except Exception:  # noqa: BLE001
        pass
    return out


# ---------------------------------------------------------------- gün hesabı + sonuç doldurma
def hesapla(gun: str, an: str) -> dict:
    son_dk = _dk(an)
    gunler = islem_gunleri()
    fj = fiyat(gun)
    xu = fj.get("XU030", {})
    ac, sk = _acilis(xu, son_dk), _kapanis(xu, son_dk)
    xu_bp = _r((sk / ac - 1) * 1e4) if ac and sk else None
    onc = _onceki(gun, gunler)
    dun = (_oku(ARSIV / f"{onc}.json") or {}) if onc else {}
    l1_dun = [x["hs"] for x in ((dun.get("liste") or {}).get("L1") or [])]
    sd = anlik_seriler(gun, son_dk)
    gi = _tekil(g1(sd, son_dk, gun) + g2(sd, son_dk, gun) + g3(gun, son_dk, l1_dun))
    a = {"gun": gun, "surum": SURUM, "an": an, "xu030_gun_bp": xu_bp, "liste_dun": onc if dun.get("liste") else None,
         "gunici": gi, "liste": None, "mlb": None}
    if an >= LISTE_AN:
        pay = _son_pay(sd)
        a["mlb"] = {h: round(m, 4) for h, (m, _) in pay.items()}
        a["liste"] = listeler(gun, pay, xu_bp, gunler)
        a["liste"]["an"] = an
        _liste_p0(a["liste"], fj, son_dk)
    return a


def _liste_p0(liste: dict, fj: dict, son_dk: int) -> None:
    """W5 p0 (liste satırı): olay anı = liste anı (≥ 18:10); fiyat(gun) dakika serisinin son_dk'ya kadar son fiyatı (_kapanis).
    L3 girişi tam bu fiyat (D kapanışı); L1/L2/L4 girişi ertesi gün açılışı (olay anında bilinmez) → p0 adım büyüklüğü vekili."""
    for kod in ("L1", "L2", "L3", "L4"):
        for x in liste.get(kod) or []:
            p = _kapanis(fj.get(x["hs"]) or {}, son_dk)
            if p:
                x["p0"] = round(float(p), 4)


def _oc(fj: dict, hs: str) -> float | None:
    d = fj.get(hs)
    if not d:
        return None
    o, c = _acilis(d, 1090), _kapanis(d, 1090)
    return (c / o - 1) if o and c else None


def sonuc_doldur(bugun: str, an: str) -> int:
    """Liste öğelerinin sonucunu sonraki günlerin verisinden doldurur (yalnız sonuç günü kapandıysa). Dolan öğe sayısı."""
    gunler = islem_gunleri()
    n = 0
    for p in sorted(ARSIV.glob("*.json")) if ARSIV.exists() else []:
        a = _oku(p)
        if not a or not a.get("liste") or a["gun"] >= bugun:
            continue
        D = a["gun"]; deg = False
        for kod in ("L1", "L2", "L3", "L4"):
            for x in a["liste"].get(kod) or []:
                if "fz_bp" in x or x.get("haric"):
                    continue
                if kod == "L3":
                    s = _sonraki(D, gunler, 5)
                    if not s or s > bugun or (s == bugun and an < LISTE_AN):
                        continue
                    f0, f1 = fiyat(D, bugun), fiyat(s, bugun)
                    c0, c1 = _kapanis(f0.get(x["hs"], {})), _kapanis(f1.get(x["hs"], {}))
                    x0, x1 = _kapanis(f0.get("XU030", {})), _kapanis(f1.get("XU030", {}))
                    if not (c0 and c1 and x0 and x1):
                        continue
                    hk = hak_suphe([(g, fiyat(g, bugun).get(x["hs"]) or {}) for g in gunler if D < g <= s], c0)
                    if hk:   # O8: pencerede kurumsal işlem boşluğu → ham fiyatla sahte getiri; olay karne dışı, nedeni kayıtlı
                        x["haric"] = 1; x["haric_neden"] = "hak"; x["hak"] = list(hk); x["sonuc_gun"] = s
                        deg = True
                        continue
                    x["fz_bp"] = _r(YON[kod] * ((c1 / c0 - 1) - (x1 / x0 - 1)) * 1e4); x["sonuc_gun"] = s
                    deg = True; n += 1
                    continue
                s = _sonraki(D, gunler, 1)
                if not s or s > bugun or (s == bugun and an < LISTE_AN):
                    continue
                if s in HARIC_GUN:
                    x["haric"] = 1; x["sonuc_gun"] = s; deg = True
                    continue
                f1 = fiyat(s, bugun)
                r, rx = _oc(f1, x["hs"]), _oc(f1, "XU030")
                if r is None or rx is None:
                    continue
                x["fz_bp"] = _r(YON[kod] * (r - rx) * 1e4); x["sonuc_gun"] = s
                if kod == "L1":
                    ev = [v for h in (a.get("mlb") or {}) if h != "XU030" for v in [_oc(f1, h)] if v is not None]
                    if ev:
                        x["fz_evren_bp"] = _r((r - float(np.mean(ev))) * 1e4)
                deg = True; n += 1
        if deg:
            _yaz(p, a)
    return n


# ---------------------------------------------------------------- karne + görünüm
def _sozlesme() -> dict | None:
    """W5 ölçü sözleşmesi (veri/islem_maliyet.json, karne_olcu.sozlesme). Modül yok, dosya okunamaz ya da alan eksikse None →
    karne eski davranış (hüküm fz_bp + gün-t): canlı döngüde istisna turu durdurur; yanlış birimle hüküm yerine bilinen eski hüküm."""
    if KO is None:
        return None
    try:
        S = KO.sozlesme()
        float(S["komisyon_bp"]); float(S["kayma"]["gidis_donus_adim"]); KO.adim(100.0, S["fiyat_adim_tablosu"])
        return S
    except Exception:  # noqa: BLE001
        return None


def _arsiv_satir(p: Path, fiyatli: bool) -> list:
    """Arşiv dosyası → [(kod, (gun, fz_bp, fz_evren_bp, fiyat))]. İmza (mtime, boyut) değişmedikçe önbellekten (geçmiş gün sonucu
    değişmez; bugünün dosyası her tur yenilenir). fiyat = p0 (16.12+ olay anında yazılır); p0'sız eski olayda aynı tanım
    anlik/<gün>/fiyat_1dk.json'dan karne_olcu yoluyla (gün içi KO.vek[m+1], liste KO._ac_kap kapanışı); bulunamazsa None."""
    try:
        st = p.stat()
    except OSError:
        return []
    im = (st.st_mtime_ns, st.st_size, fiyatli)
    c = _KC.get(str(p))
    if c and c[0] == im:
        return c[1]
    a = _oku(p)
    if a is None:
        return []                                     # yarım yazılmış dosya: önbelleğe girmez, sonraki turda tekrar
    out: list = []
    D = a.get("gun") if a else None
    fj: list = []                                     # o günün fiyat_1dk'sı yalnız gerekirse, tek kez; fonksiyon bitince bırakılır

    def fy(hs: str, m: int | None = None) -> float | None:
        if not fiyatli:
            return None
        try:
            if not fj:
                fj.append((_oku(ANLIK / D / "fiyat_1dk.json") or {}).get("f") or {})
            d = fj[0].get(hs)
            if not d:
                return None
            return KO._ac_kap(d)[2] if m is None else _p0(KO.vek(d), m)
        except Exception:  # noqa: BLE001  (fiyat yok → o olay kayma-net dışında, kayma_n sayar)
            return None

    fjs: dict = {}

    def bz(hs: str, gun: str | None, i0: int | None, i1: int) -> int | None:
        """D13: pencerede ham 1 dk verisi (hisse ya da XU030) olmayan en uzun ardışık dakika; ölçülemezse None.
        i0 None = liste olayı: sonuç günü açılış → kapanış. Gün dosyası bu fonksiyonda bir kez okunur, bitince bırakılır."""
        if not fiyatli or KO is None or not gun:
            return None
        anahtar = (gun, hs, i0, i1)
        if anahtar in _BZC:                           # pencere geçmişte: sonuç değişmez, gün dosyası yeniden okunmaz
            return _BZC[anahtar]
        if i0 is not None and gun == dt.date.today().isoformat():
            return None                               # bugünün gün içi olayı: canlı turda fiyat_1dk okunmaz, ertesi gün ölçülür
        try:
            if gun not in fjs:
                fjs[gun] = fj[0] if (gun == D and fj) else ((_oku(ANLIK / gun / "fiyat_1dk.json") or {}).get("f") or {})
            f = fjs[gun]
            if i0 is None:
                i0 = KO._ac_kap(f.get(hs))[0]
                if i0 is None:
                    return None
            _BZC[anahtar] = KO.bosluk_dk(f.get(hs), i0, i1, f.get("XU030"))
            return _BZC[anahtar]
        except Exception:  # noqa: BLE001  (veri yok → bayrak yok, olay ana seride aynen)
            return None

    if a and D not in HARIC_GUN:
        kodlar = {k for k, *_ in KURAL}
        for o in a.get("gunici") or []:
            if o.get("fz_bp") is not None and not o.get("haric") and o["k"] in kodlar:
                m0 = _dk(o["an"]) + 1
                out.append((o["k"], (D, o["fz_bp"], None, o.get("p0") or fy(o["hs"], _dk(o["an"])),
                                     bz(o["hs"], D, m0, min(m0 + UFUK.get(o["k"], 60), 1090)))))
        for kod in ("L1", "L2", "L3", "L4"):
            for x in ((a.get("liste") or {}).get(kod) or []):
                if x.get("fz_bp") is not None and not x.get("haric"):
                    out.append((kod, (D, x["fz_bp"], x.get("fz_evren_bp"), x.get("p0") or fy(x["hs"]),
                                      None if kod == "L3" else bz(x["hs"], x.get("sonuc_gun"), None, 1090))))
    _KC[str(p)] = (im, out)
    return out


def karne() -> dict:
    S = _sozlesme()
    try:
        return _karne(S)
    except Exception:  # noqa: BLE001  W5 yolunda beklenmedik hata → eski davranış (sözleşmesiz yol eskisi gibi fırlatır)
        if S is None:
            raise
        return _karne(None)


def _karne(S: dict | None) -> dict:
    v = {k: [] for k, *_ in KURAL}
    for p in sorted(ARSIV.glob("*.json")) if ARSIV.exists() else []:
        for k, x in _arsiv_satir(p, S is not None):
            v[k].append(x)
    out = {}
    for k, r in v.items():
        d = _seri(r, k == "L1", S)                    # üst alanlar = tüm dönem (eski anlam aynen)
        kb = KESIF_BITIS.get(k)
        oos = _seri([x for x in r if x[0] > kb], k == "L1", S) if kb else d
        if kb:
            d["kesif_bitis"] = kb
            d["oos"] = oos                            # keşif sonrası (örneklem dışı): tüm dönemle yan yana
        d["durum_eski"] = hukum(d, oos)               # olay ortalaması fz_bp + gün-t (15.12 hükmü; geçiş haftası yan yana)
        d["hukum_alan"] = hukum_alani(k, d) or "fz_bp"
        d["durum"] = hukum(d, oos, k)
        try:
            d.update(_guc_d13(k, r, d, kb, S))        # D11/D13 yan alanları: durum/hüküm bunları OKUMAZ (ön kayıt aynen)
        except Exception:  # noqa: BLE001
            pass
        out[k] = d
    return out


def _guc_d13(k: str, r: list, d: dict, kb: str | None, S: dict | None) -> dict:
    """D11 güç/MDE + D16 (L1 evren fazlası) + D13 veri boşluğu yan alanları. Seri = hüküm alanının (hukum_alan) gün portföyü:
    gp_bp / fz_bp → brüt fazla, kayma_net_gp_bp → fz − komisyon − kayma (fiyatlı olay). MDE@gün = 2,80·sdG/√gün,
    gerek_gun = ⌈(2,80·sdG/5)²⌉, gerek_gun_kapi = z 4,34 (KAPI_T + 0,84). d13: x[4] ≥ 3 dk boşluk → ana seriden düşmüş 'temiz'."""
    if KO is None:
        return {}
    al = d.get("hukum_alan") or "fz_bp"
    kom = float(S["komisyon_bp"]) if S else 0.0

    def gs(rr: list) -> list:
        g: dict = {}
        for x in rr:
            if al == "kayma_net_gp_bp":
                f = x[3] if len(x) > 3 else None
                ky = KO.kayma_bp(f, S) if f and S else None
                if ky is None:
                    continue
                g.setdefault(x[0], []).append(x[1] - kom - ky)
            else:
                g.setdefault(x[0], []).append(x[1])
        return [float(np.mean(v)) for _, v in sorted(g.items())]

    def gc(rr: list) -> dict:
        s = gs(rr)
        sd = float(np.std(s, ddof=1)) if len(s) > 1 else None
        a, b = KO.guc(sd, len(s)), KO.guc(sd, len(s), z=KAPI_T + KO.Z_80)
        return {"alan": al, "gun": len(s), "sdG": None if sd is None else round(sd, 1),
                "mde": None if a["mde"] is None else round(a["mde"], 1), "gerek_gun": a["gerek_gun"],
                "gerek_gun_kapi": b["gerek_gun"], "hedef_bp": KO.HEDEF_BP}

    out: dict = {"guc_ayr": gc(r)}
    if kb:
        out["guc_ayr"]["oos"] = gc([x for x in r if x[0] > kb])
    gx: dict = {}
    for x in r:
        if x[2] is not None:
            gx.setdefault(x[0], []).append((x[1], x[2]))
    if len(gx) > 1:   # D16: aynı olaylarda XU030 fazlası ↔ evren fazlası (arşivde yalnız L1'de var)
        sx = [float(np.mean([a for a, _ in v])) for _, v in sorted(gx.items())]
        se = [float(np.mean([b for _, b in v])) for _, v in sorted(gx.items())]
        tx, te = KO.t_ort(sx), KO.t_ort(se)
        out["guc_ayr"]["ev"] = {"gun": len(sx), "sdG_xu": round(float(np.std(sx, ddof=1)), 1),
                                "sdG_ev": round(float(np.std(se, ddof=1)), 1),
                                "tG_xu": None if tx is None else round(tx, 2), "tG_ev": None if te is None else round(te, 2)}
    olc = [x for x in r if len(x) > 4 and x[4] is not None]
    if olc:
        bos = lambda x: len(x) > 4 and x[4] is not None and x[4] >= KO.BOSLUK_DK  # noqa: E731
        tem = [x for x in r if not bos(x)]
        ts = _seri(tem, k == "L1", S)
        too = _seri([x for x in tem if x[0] > kb], k == "L1", S) if kb else ts
        ga, ta = HUKUM_ALAN.get(al, ("gun", "t"))
        out["d13"] = {"olcu_n": len(olc), "bos_n": sum(bos(x) for x in olc), "temiz_n": len(tem), "temiz_gun": ts.get(ga),
                      "temiz_deger": ts.get(al), "temiz_t": ts.get(ta), "durum_temiz": hukum(ts, too, k)}
    return out


def _gk(d: dict) -> dict:
    """D11/D13 kompakt (kitap.json, yalnız gösterim): "guc": [sdG, gün, MDE@gün, +5 bp için gün] (hüküm alanı, tüm dönem),
    "bos": [≥3 dk boşluklu olay n, boşluksuz hüküm alanı değeri]. Ölçülmediyse alan yok."""
    out: dict = {}
    g = d.get("guc_ayr") or {}
    if g.get("mde") is not None:
        out["guc"] = [g["sdG"], g["gun"], g["mde"], g["gerek_gun"]]
    b = d.get("d13") or {}
    if b.get("olcu_n"):
        out["bos"] = [b["bos_n"], b.get("temiz_deger")]
    return out


def _gun_t(gunler: dict) -> float | None:
    """Gün-t: her günün olay ortalaması tek gözlem; t = ort / (sd / √gün). < 2 gün ya da sd 0 → None."""
    m = np.array([np.mean(x) for x in gunler.values()], dtype=float)
    if len(m) < 2:
        return None
    sd = float(m.std(ddof=1))
    return round(float(m.mean()) / (sd / np.sqrt(len(m))), 2) if sd > 0 else None


def _gun_tb(gunler: dict) -> float | None:
    """Bağ düzeltmeli gün-t: ardışık günler aynı yöne gidiyorsa (r > 0) gün sayısı olduğundan fazla bilgi gibi görünür; t, √((1−r)/(1+r))
    ile küçülür. r = gün ortalamalarının 1 gecikmeli ilişkisi + 1/n (küçük örnek sapması), 0..0,8. Ters bağ (r < 0) t'yi büyütmez."""
    t = _gun_t(gunler)
    if t is None:
        return None
    x = np.array([np.mean(gunler[g]) for g in sorted(gunler)], dtype=float)
    x -= x.mean()
    r = min(max(float(x[1:] @ x[:-1]) / float(x @ x) + 1 / len(x), 0.0), 0.8)
    return round(t * float(np.sqrt((1 - r) / (1 + r))), 2)


def _seri(r: list, evren: bool, S: dict | None = None) -> dict:
    """[(gun, fz_bp, fz_evren_bp[, fiyat])] → {n, gun, isabet, fz_bp (olay ortalaması), [fz_evren_bp], t (gün-t, brüt)} aynen;
    S (W5 sözleşmesi) verilirse _w5 alanları eklenir."""
    gunler: dict = {}
    for x in r:
        gunler.setdefault(x[0], []).append(x[1])
    fz = [x[1] for x in r]
    d = {"n": len(r), "gun": len(gunler), "isabet": round(float(np.mean(np.array(fz) > 0)), 2) if fz else None,
         "fz_bp": _r(float(np.mean(fz))) if fz else None}
    if evren:
        ev = [x[2] for x in r if x[2] is not None]
        d["fz_evren_bp"] = _r(float(np.mean(ev))) if ev else None
    d["t"], d["tb"] = _gun_t(gunler), _gun_tb(gunler)
    if S is not None and fz:
        d.update(_w5(r, gunler, fz, S))
    return d


def _w5(r: list, gunler: dict, fz: list, S: dict) -> dict:
    """W5 alanları (karne_olcu.olcu ile aynı tanım; tek fark: fiyatı bulunamayan olay medyanla doldurulmaz, kayma-net dışında kalır):
    gp_bp = gün portföyü brüt ortalaması (her gün olaylarının eşit ağırlıklı ortalaması tek gözlem; gün-t'si = t);
    tN = naif olay t (olaylar bağımsız sayılır, yalnız bilgi); kayma_bp = olay başı ort. gidiş-dönüş kayma (fiyatı olanlar);
    kayma_n = fiyatı bulunamayıp kayma-net dışında kalan olay sayısı; kayma_net_gp_bp = gün portföyü (fz − komisyon − kayma),
    kn_gun / t_kn = o serinin gün sayısı ve gün-t'si; basabas_adim = (gp_bp − komisyon) / ort. 1 adım bp."""
    kom = float(S["komisyon_bp"])
    kn_g: dict = {}
    ky, ad = [], []
    for x in r:
        f = x[3] if len(x) > 3 else None
        k = KO.kayma_bp(f, S) if f else None
        if k is None:
            continue
        ky.append(k)
        ad.append(KO.adim_bp(f, S))
        kn_g.setdefault(x[0], []).append(x[1] - kom - k)
    gp = float(np.mean([np.mean(v) for v in gunler.values()]))
    kn = [float(np.mean(v)) for v in kn_g.values()]
    tN = KO.t_ort(fz)
    oa = float(np.mean(ad)) if ad else 0.0
    return {"gp_bp": round(gp, 1), "tN": None if tN is None else round(tN, 2),
            "kayma_bp": round(float(np.mean(ky)), 1) if ky else None, "kayma_n": len(r) - len(ky),
            "kn_gun": len(kn), "kayma_net_gp_bp": round(float(np.mean(kn)), 1) if kn else None, "t_kn": _gun_t(kn_g), "tb_kn": _gun_tb(kn_g),
            "basabas_adim": round((gp - kom) / oa, 2) if oa > 0 else None}


def hukum_alani(k: str | None, tum: dict) -> str | None:
    """W5 hüküm alanı: fren (G1, G2) gp_bp, giriş (G3, L1-L4) kayma_net_gp_bp. k yok ya da alan ölçülemediyse
    (sözleşme yok / hiçbir olayın fiyatı yok) None → eski birim fz_bp."""
    if k is None:
        return None
    alan = "gp_bp" if k in FREN else "kayma_net_gp_bp"
    return alan if tum.get(alan) is not None else None


def hukum(tum: dict, oos: dict, k: str | None = None) -> str:
    """D02 asimetrik kapı (sabitler GUN_MIN, KAPI_T üstte). tum: tüm dönem, oos: keşif sonrası seri.
    k verilirse W5 birimi (hukum_alani: alanın kendi gün sayısı ve gün-t'si), verilmezse eski birim (fz_bp + t)."""
    alan = hukum_alani(k, tum)
    if alan:
        ga, ta = HUKUM_ALAN[alan]
        tum, oos = ({"gun": s.get(ga) or 0, "fz_bp": s.get(alan), "t": s.get(ta), "tb": s.get(TB_ALAN[ta])} for s in (tum, oos))
    if tum["gun"] < GUN_MIN:
        return "izleme"
    if (tum["fz_bp"] or 0) <= 0 or (oos["gun"] >= GUN_MIN and (oos["fz_bp"] or 0) <= 0):
        return "tutmuyor"
    tb = oos.get("tb")
    if oos["gun"] >= GUN_MIN and ((oos["t"] if tb is None else tb) or 0) >= KAPI_T:
        return "tutuyor"
    return "belirsiz"


def _yuzde(bp) -> str:
    return "?" if bp is None else f"{'−' if bp < 0 else '+'}{abs(bp) / 100:.2f}%".replace(".", ",")


def _hk(d: dict) -> dict:
    """16.12 O7: hüküm alanının (hukum_alan) TÜM DÖNEM değeri + gün-t, kitap.json'a kompakt {"hk": [değer, t]} (t 1 ondalık).
    Yalnız gösterim (portal kart satırı); hüküm hesabı bunu okumaz. Alan eski birim (fz_bp) ya da ölçülmemişse {} (sayfa eski metin)."""
    al = d.get("hukum_alan")
    if al not in HUKUM_ALAN or d.get(al) is None:
        return {}
    t = d.get(HUKUM_ALAN[al][1])
    return {"hk": [float(d[al]), None if t is None else round(float(t), 1)]}


_EV: dict = {}


def evren_fark() -> dict:
    """{kod: (bp, gün-t, gün)}: kısa kuralın listesi aynı pencerede işaretsiz hisselere göre ne yaptı (+ = geride kaldı). Akşam
    ölçümü (olcu_evren_taban.py --yaz); dosya yok/bozuksa akd30_karar.EVREN sabiti. Eksik kural da sabitten dolar."""
    p = PANO / "evren_fark.json"
    try:
        im = p.stat().st_mtime_ns
        if _EV.get("im") != im:
            k = json.loads(p.read_text(encoding="utf-8"))["kural"]
            _EV.update(im=im, d={**KR.EVREN, **{x: (float(v[0]), float(v[1]), int(v[2])) for x, v in k.items() if x in KR.EVREN}})
        return _EV["d"]
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return KR.EVREN


def gorunum(gun: str, an: str, a: dict) -> dict:
    gunler = islem_gunleri()
    if a.get("liste"):
        lst, kaynak = a["liste"], gun
    else:
        onc = _onceki(gun, gunler)
        lst = ((_oku(ARSIV / f"{onc}.json") or {}).get("liste") if onc else None)
        kaynak = onc if lst else None
    xu = a.get("xu030_gun_bp")
    zaman = "açılıştan" if an < LISTE_AN else "açılıştan kapanışa"   # A15: xu = an/açılış (hesapla), önceki kapanışa göre değil
    rejim = {"xu030_gun_bp": xu, "boy": "eşit", "metin": f"XU030 {zaman} {_yuzde(xu)} · yarın liste eşit boy", "sabit": SABIT}
    yarin = []
    kr = karne()
    giz = {k for k in kr if KR.gizli(k, kr[k])}   # 22.12: gizli kural sayfaya inmez (arşiv + karne sürer; geri alma akd30_karar.GIZLE)
    for kod in ("L1", "L2", "L3", "L4"):
        if kod in giz:
            continue
        for x in ((lst or {}).get(kod) or [])[:SINIR[kod]]:
            yarin.append({k: v for k, v in x.items() if k not in ("fz_bp", "fz_evren_bp", "sonuc_gun", "haric", "haric_neden", "hak", "p0", "boy")})
    gi = [{k: v for k, v in o.items() if k not in ("fz_bp", "fz_kap_bp", "haric", "p0")} for o in (a.get("gunici") or []) if o.get("k") not in giz][-40:]
    evf = evren_fark()
    kar = KR.karar(gun, an, yarin, gi, kr, evf)
    # 16.12 W5: kitap.json karnesine yalnız durum_eski + hukum_alan iner; W5 ayrıntısı (W5_DETAY) BUTCE'yi yemesin (karne() tam)
    # 16.12 O7 (portal): + kompakt "hk" = hüküm alanının sayısı (sayfa "XU030 + iken tutmuyor" çelişkisini göstermesin; hafif gzip +~60 B)
    kr = {k: {a_: ({b: w for b, w in v.items() if b not in W5_DETAY + BAG_DETAY} if a_ == "oos" and isinstance(v, dict) else v)
              for a_, v in d.items() if a_ not in W5_DETAY + D11_DETAY + BAG_DETAY} | _hk(d) | _gk(d)
          | ({"ev": list(evf[k])} if k in evf else {}) for k, d in kr.items()}   # 23.12: Klasik ile Kitap aynı sayıyı yazsın
    # 15.12.2026: ≥20 gün karnede tutmayan kural "bunları al" diye önerilmez; hüküm eylem metnine iner (sayfa vurgular)
    kurallar = [{"k": k, "ad": ad, "tur": tur_, "yon": yon, "kanit": kn, "karne": kr[k],
                 "eylem": (TUTMAZ_EYLEM if kr[k].get("durum") == "tutmuyor" else ey)}
                for k, ad, tur_, yon, kn, ey in KURAL]
    d = {"gun": gun, "saat": an, "surum": SURUM, "rejim": rejim, "yarin": yarin, "liste_kaynak_gun": kaynak,
         "gunici": gi, "kurallar": kurallar, "karar": kar,
         "kapali": KAPALI + ([f"{', '.join(sorted(giz))}: maliyet sonrası zarar yazıyor; ölçüm sürüyor, şart: {KR.KAPI_METIN}"] if giz else [])}
    while len(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > BUTCE and (d["gunici"] or d["yarin"] or kar["satir"]):
        if d["gunici"]:
            d["gunici"] = d["gunici"][5:]
        elif d["yarin"]:
            d["yarin"] = d["yarin"][:-2]
        else:
            kar["satir"] = kar["satir"][:-1]
    return d


# ---------------------------------------------------------------- canlı tur + elle kip
def calis(gun: str, an: str, yaz_kitap: bool = True) -> tuple[dict, int]:
    a = hesapla(gun, an)
    _yaz(ARSIV / f"{gun}.json", a)
    if an >= LISTE_AN:
        sonuc_doldur(gun, an)
    b = _yaz(PANO / "kitap.json", gorunum(gun, an, a)) if yaz_kitap else 0
    return a, b


def tur(an: str, gun: str | None = None) -> str:
    """akd30_canli her turda çağırır; ≥ 4 dk arayla (18:10 sonrası her tur) hesaplar. Hata fırlatmaz."""
    t0 = time.perf_counter()
    try:
        gun = gun or dt.date.today().isoformat()
        if an < "10:00" or gun in HARIC_GUN:
            return "kitap -"
        m = _dk(an); son = _DURUM["son"]
        if son and son[0] == gun and (m - son[1] < 4 and an < LISTE_AN or m == son[1]):
            return "kitap -"
        _DURUM["son"] = (gun, m)
        a, b = calis(gun, an)
        ms = (time.perf_counter() - t0) * 1000
        return f"kitap {ms:.0f} ms {len(a['gunici'])} olay {b} B" + (" liste" if a.get("liste") else "")
    except Exception as e:  # noqa: BLE001
        return f"kitap {type(e).__name__}: {str(e)[:80]}"


def main(arg: list[str]) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if "--geri" in arg:
        gs = [g for g in arg[arg.index("--geri") + 1:] if not g.startswith("--")]
        for g in sorted(gs):
            if g in HARIC_GUN:
                print(g, "hariç (17.11 kuralı)"); continue
            t0 = time.perf_counter()
            a = hesapla(g, "18:15")
            _yaz(ARSIV / f"{g}.json", a)
            n = sonuc_doldur(g, "18:15")
            L = a.get("liste") or {}
            print(g, f"{time.perf_counter() - t0:.1f} sn", "olay", len(a["gunici"]),
                  "liste", {k: len(L.get(k) or []) for k in ("L1", "L2", "L3", "L4")}, "dolan", n, flush=True)
        print(json.dumps(karne(), ensure_ascii=False))
        return
    gun = arg[arg.index("--gun") + 1] if "--gun" in arg else dt.date.today().isoformat()
    an = arg[arg.index("--an") + 1] if "--an" in arg else (dt.datetime.now().strftime("%H:%M")
                                                            if gun == dt.date.today().isoformat() else "18:15")
    t0 = time.perf_counter()
    if "--yaz" in arg:
        a, b = calis(gun, an)
        print(f"{gun} {an}: {(time.perf_counter() - t0) * 1000:.0f} ms, {len(a['gunici'])} olay, kitap.json {b} B")
    else:
        a = hesapla(gun, an)
        print(f"{gun} {an}: {(time.perf_counter() - t0) * 1000:.0f} ms (yazılmadı)")
    print(json.dumps(gorunum(gun, an, a), ensure_ascii=False)[:2500])


if __name__ == "__main__":
    main(sys.argv[1:])
