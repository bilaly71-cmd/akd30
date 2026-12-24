"""AKD30 strateji defteri: 5 kural, kâğıt üstü ileri kayıt (02.11.2026). LLM yok, kurallı; işlem açmaz.

Kurallar (tanımlar sabit; kanıt cümleleri portal sayfasında, public/akd30.js STR_TANIM):
  S1 Kapanış devri (aday): hisse + (degisim > 0) ve 1. alıcı MLB; |degisim| ≥ 9,5 (tavan/taban yakını) elenir.
     Giriş kapanış, çıkış ertesi işlem günü açılış (fiyat_1dk ilk fiyat). İsabet = getiri > 0.
  S2 Rol skoru kaba (B): MLB ilk 3 alıcıda + GRM ilk 3 satıcıda. Çıkış 5. işlem günü kapanışı (ort. getiri);
     isabet = 5 gün içinde önce +%1 (kanıtla aynı ölçü), ayrıca −%1 stop dokunuşu işaretlenir.
  S3 Garanti büyük satıcı (B): GRM ilk 2 satıcıda ve pay ≥ %5. Ertesi seans 1 dk fiyatla önce +%1 (isabet) mi önce −%1 mi.
  S4 Piyasa yönü süzgeci (ipucu): yeni tetik yok; alarm karnesinden 30′ isabet, XU030 yönünde a/b ve ters a/b (gün + birikimli).
  S5 Maliyet testi (hipotez): dünden devreden en büyük 3 alıcının (gün sonu "Yarına devreden") maliyeti; fiyat maliyete
     %0,3 yaklaşınca dokunuş, 60 dk sonra maliyetin üstünde mi (isabet).
  S6 Vurguncu tersi (hipotez, kontrarian; C 03.11): D günü hisse ≥ +%5 VE ilk 2 alıcıdan biri kurum_profil.json'da
     vurguncu (akd30_kurum.vurguncu_mu). Tavan (≥ %9,5) elenmez, `tv` ile işaretlenir. Ölçü ertesi seans: açılış → kapanış
     (`r`, beklenti aşağı: isabet = r < 0) ve açılış boşluğu `gap` = açılış / D kapanış − 1 (açılış > D kapanış mı).
     akd30_kurum modülü ya da profil yoksa S6 "veri yok" (hata yok; tetik boş, kontra_durum.S6).
  S7 Ters Top-5 (kontrol, kontrarian kol): gün sonu Top-5 skoru (akd30_alarm.skor; ilk 5 alıcı − ilk 5 satıcı net TL /
     hisse işlem TL) ≤ −5 (dağıtım) olan en güçlü dağıtımdaki en çok 3 hisse; |degisim| ≥ 9,5 elenir (S1 ile simetrik).
     Beklenti yukarı; ölçü S1 ile aynı (giriş kapanış, çıkış ertesi açılış, isabet r > 0) → karnede S1 ile yan yana.
  S8 BIL-M1 MLB alıp yükseltiyor (hipotez, KÂĞIT; canlı alarm yok): MLB'nin D günü net alımı hissenin kendi geçmişinde
     üst %10 (akd30_kurum.yuzdelik_al(h, 'MLB', net_tl) ≥ 0,90) VE hisse günü ≥ +%1; |degisim| ≥ 9,5 elenir. Ufuk 3 iş günü,
     iki yönlü: sonuç 3. gün kapanış getirisi `r` + 3 gün içinde ilk ±%1 dokunuş yönü `y` (S2 ölçüsü). Yüzdelik yoksa
     (BIST30'da çoğu hissede < 40 gün) durum S8 "veri yok", tetik boş. Kullanıcı metni: "kısa tutuş" (vurguncu değil).
     Sonuç yalnız günlük arşivde (karne()/portal yükü değişmez); özet: s8_ozet().
Küme: aynı gün tetikler tek küme. Liste en çok 3 hisse: önce çok kurallı (S1-S3 kesişimi), sonra MLB net TL.
  13.11 (S-STRATEJI): S1 tek başına tetiklenen satır "ipucu":1 alır (aday değil), tek kurallıların da altına iner;
  Telegram 17:55'te ana listeden ayrı, sonda "İpucu" satırı.
S6/S7/S8 ana listeye girmez: ayrı alt liste `liste_k` {S6, S7, S8} (her biri en çok 3).
Karne: n, isabet a/b (nötr hariç), ortalama getiri (puan); n < 20 → ipucu (yüzde verilmez).

Dosyalar: data/raw/akd30_strateji/<GUN>.json (tetik + sonuç + devreden), birikimli karne + portal görünümü
data/raw/akd30_pano/strateji.json (akd30_portal.gonder `strateji` anahtarı, ≤ 6 KB). Telegram günde 1 (17:55, bayrak <GUN>.tg).
Çağrı: akd30_canli.tur → tur(an) (hata fırlatmaz). Elle: python araclar/akd30_strateji.py [--gun G] [--an HH:MM] [--yaz]
"""
from __future__ import annotations

import datetime as dt
import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hak_orani as hak  # noqa: E402

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
PANO = KOK / "data/raw/akd30_pano"
ARSIV = KOK / "data/raw/akd30_strateji"
ANLIK = KOK / "data/raw/anlik"
KARNE_ARSIV = KOK / "data/raw/akd30_karne"
LISTE_AN, KAPANIS_AN, TG_SON = "17:55", "18:10", "18:15"
TAVAN, S3_PAY, S5_YAKIN, S5_DK, S2_GUN, ESIK = 9.5, 5.0, 0.3, 60, 5, 1.0
EN_COK, MIN_N, HEDEF_GUN, GERI_GUN = 3, 20, 20, 20
# 17.11 T2_C #9: S1 n68, isabet %43,9 -> rozet "aday" değil "ipucu" (tetik + karne aynen sürer)
KURAL = {"S1": ("Kapanış devri", "ipucu"), "S2": ("Rol skoru (kaba)", "B"), "S3": ("Garanti büyük satıcı", "B"),
         "S4": ("Piyasa yönü süzgeci", "ipucu"), "S5": ("Maliyet testi", "hipotez"),
         "S6": ("Kısa tutuş tersi", "hipotez"), "S7": ("Ters Top-5", "kontrol"),
         "S8": ("BIL-M1 MLB alıp yükseltiyor", "hipotez")}
S6_ESIK, S7_ESIK = 5.0, -5.0
GOLGE_K = ("S6", "S7")   # 17.11 T2_C #14/#15: tetik + arşiv + karne sürer, ekran/Telegram'da yok (gölge)
S8_YUZ, S8_ESIK, S8_GUN = 90.0, 1.0, 3   # tur6 05.11: yüzdelik 0-100 ölçeğinde (önce 0.90 yazılıydı → süzgeç fiilen kapalıydı)
_YOK = object()           # kontra_tetik(yuz=_YOK): S8 hesaplanmaz (eski çağrılar)
SONUC_KURAL = ("S1", "S2", "S3", "S6", "S7", "S8")
NOT = "Eğitim amaçlıdır, yatırım tavsiyesi değildir."
_FC: dict = {}            # geçmiş gün fiyat_1dk önbelleği {gun: (imza, f)}
_XC: dict = {}            # geçmiş günün yalnız XU030 serisi {gun: (imza, [(HH:MM, fiyat)])}; gün başına ~480 nokta, hepsi bellekte kalır
_DURUM = {"son_dolum": ""}


def _oku(yol: Path):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _yaz(yol: Path, d) -> int:
    yol.parent.mkdir(parents=True, exist_ok=True)
    m = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    yol.write_text(m, encoding="utf-8")
    return len(m.encode("utf-8"))


def _dk(an: str) -> int:
    return int(an[:2]) * 60 + int(an[3:5])


def _an(d: int) -> str:
    return f"{d // 60:02d}:{d % 60:02d}"


# ---------------------------------------------------------------- fiyat (fiyat_1dk.json; dakika sonu kapanışı)
def _fiyat(gun: str, bugun: str) -> dict:
    """{hisse: {HH:MM: fiyat}}. Bugün akd30_alarm önbelleğinden (canli yazar), geçmiş günler imzalı kendi önbelleğinden."""
    if gun == bugun:
        try:
            import akd30_alarm as A
            return A.fiyat_dosya(gun).get("f", {}) or {}
        except Exception:  # noqa: BLE001
            pass
    yol = ANLIK / gun / "fiyat_1dk.json"
    try:
        st = yol.stat()
    except OSError:
        return {}
    im = (st.st_mtime_ns, st.st_size)
    if gun not in _FC or _FC[gun][0] != im:
        f = (_oku(yol) or {}).get("f", {}) or {}
        _FC[gun] = (im, f)
        _XC[gun] = (im, _seri(f, "XU030"))
        for g in [g for g in sorted(_FC) if g != gun][:-7]:   # bellek: en çok 8 gün; az önce yüklenen gün atılmaz (23.12: atılınca KeyError, karnenin XU030 farkı sonuçların %19-35'inden hesaplanıyordu)
            _FC.pop(g, None)
        return f
    return _FC[gun][1]


def _xu_seri(gun: str, bugun: str) -> list[tuple[str, float]]:
    """Günün XU030 dakika serisi. Geçmiş gün bir kez okunur; dosya değişirse (imza) yenilenir."""
    if gun != bugun and gun in _XC:
        try:
            st = (ANLIK / gun / "fiyat_1dk.json").stat()
            if _XC[gun][0] == (st.st_mtime_ns, st.st_size):
                return _XC[gun][1]
        except OSError:
            pass
    return _seri(_fiyat(gun, bugun), "XU030")


def _islem_gunleri() -> list[str]:
    import akd30_viop
    """fiyat_1dk.json'u olan hafta içi günler (tatil/kesinti günleri yok sayılır; 5 gün sayımı buna göre)."""
    out = []
    for p in ANLIK.iterdir() if ANLIK.exists() else []:
        try:
            g = dt.date.fromisoformat(p.name)
        except ValueError:
            continue
        if akd30_viop.seans_gunu(g) and (p / "fiyat_1dk.json").exists():
            out.append(p.name)
    return sorted(out)


def _seri(f: dict, h: str) -> list[tuple[str, float]]:
    return [(k, float(v)) for k, v in sorted((f.get(h) or {}).items()) if v]


# ---------------------------------------------------------------- tetik + liste
def tetikler(anl: list[dict], oz: list[dict]) -> tuple[dict, list]:
    o = {r["hisse"]: r for r in oz}
    ust: dict = {}
    for r in anl:
        ust.setdefault((r["hisse"], r["taraf"]), {})[r["sira"]] = r

    def ilk(h, taraf, n):
        s = ust.get((h, taraf), {})
        return [s[i] for i in range(1, n + 1) if i in s]

    t: dict = {"S1": [], "S2": [], "S3": []}
    el = []
    for h in sorted(o):
        r = o[h]
        fy, dg = r.get("son_fiyat"), r.get("degisim")
        if not fy:
            continue
        a1 = ilk(h, "alici", 1)
        if dg is not None and dg > 0 and a1 and a1[0]["kurum"] == "MLB":
            if abs(dg) >= TAVAN:
                el.append({"h": h, "k": "S1", "neden": "tavan yakını", "d": dg})
            else:
                t["S1"].append({"h": h, "g": fy, "d": dg, "tl": a1[0]["net_tl"]})
        if any(x["kurum"] == "MLB" for x in ilk(h, "alici", 3)) and any(x["kurum"] == "GRM" for x in ilk(h, "satici", 3)):
            t["S2"].append({"h": h, "g": fy, "d": dg})
        g = [x for x in ilk(h, "satici", 2) if x["kurum"] == "GRM" and (x.get("pay") or 0) >= S3_PAY]
        if g:
            t["S3"].append({"h": h, "g": fy, "d": dg, "pay": g[0]["pay"]})
    return t, el


def _vurguncu_fn():
    """akd30_kurum.vurguncu_mu ya da None (modül/profil yok → S6 'veri yok')."""
    try:
        import akd30_kurum
        if not akd30_kurum.profil():
            return None
        return akd30_kurum.vurguncu_mu
    except Exception:  # noqa: BLE001
        return None


def _yuzdelik_fn():
    """akd30_kurum.yuzdelik_al ya da None (modül/profil yok → S8 'veri yok')."""
    try:
        import akd30_kurum
        if not akd30_kurum.profil():
            return None
        return akd30_kurum.yuzdelik_al
    except Exception:  # noqa: BLE001
        return None


def s8_tetik(oz: list[dict], yuz=False) -> tuple[list, list, str | None]:
    """BIL-M1: MLB net alımı kendi geçmişinde üst %10 VE gün ≥ +%1. Döner (tetik, elenen, durum 'veri yok' | None)."""
    if yuz is False:
        yuz = _yuzdelik_fn()
    if yuz is None:
        return [], [], "veri yok"
    t, el, hesap, aday = [], [], 0, 0
    for r in sorted(oz, key=lambda r: r["hisse"]):
        h, net = r["hisse"], r.get("mlb_net_tl") or 0
        if net <= 0:
            continue
        aday += 1
        try:
            p = yuz(h, "MLB", net)
        except Exception:  # noqa: BLE001
            p = None
        if p is None:
            continue
        hesap += 1
        fy, dg = r.get("son_fiyat"), r.get("degisim")
        if p < S8_YUZ or not fy or dg is None or dg < S8_ESIK:
            continue
        if abs(dg) >= TAVAN:
            el.append({"h": h, "k": "S8", "neden": "tavan/taban yakını", "d": dg})
            continue
        t.append({"h": h, "g": fy, "d": dg, "p": round(p, 3), "m": net})
    return t, el, ("veri yok" if aday and not hesap else None)


def top5_skor(anl: list[dict], oz: list[dict]) -> dict:
    """Gün sonu Top-5 skoru (akd30_alarm.skor ile tek kaynak): {hisse: skor%}. Hacim yoksa hisse yok."""
    import akd30_alarm
    hv = {r["hisse"]: r.get("hacim_tl") for r in oz}
    sat: dict = {}
    for r in anl:
        sat.setdefault(r["hisse"], []).append([r["kurum"], r.get("net_lot") or 0, r.get("net_tl") or 0])
    out = {}
    for h, x in sat.items():
        sk = akd30_alarm.skor(x, hv.get(h) or 0)
        if sk:
            out[h] = sk[0]
    return out


def kontra_tetik(anl: list[dict], oz: list[dict], vurg=False, yuz=_YOK) -> tuple[dict, list, dict]:
    """S6 + S7 (+ S8: yuz verilirse; False → gerçek yüzdelik) tetikleri. Döner (tetik, elenen, durum {S6/S8: 'veri yok'?})."""
    if vurg is False:
        vurg = _vurguncu_fn()
    o = {r["hisse"]: r for r in oz}
    ilk2: dict = {}
    for r in anl:
        if r.get("taraf") == "alici" and r.get("sira") in (1, 2):
            ilk2.setdefault(r["hisse"], []).append(r["kurum"])
    t: dict = {"S6": [], "S7": []}
    el, durum = [], {}
    if vurg is None:
        durum["S6"] = "veri yok"
    else:
        for h in sorted(o):
            fy, dg = o[h].get("son_fiyat"), o[h].get("degisim")
            if not fy or dg is None or dg < S6_ESIK:
                continue
            v = [k for k in ilk2.get(h, []) if vurg(h, k)]
            if v:
                x = {"h": h, "g": fy, "d": dg, "k": v}
                if dg >= TAVAN:
                    x["tv"] = 1
                t["S6"].append(x)
    try:
        sk = top5_skor(anl, oz)
    except Exception:  # noqa: BLE001
        sk, durum["S7"] = {}, "veri yok"
    for h in sorted(sk, key=lambda h: (sk[h], h)):
        r = o.get(h) or {}
        fy, dg = r.get("son_fiyat"), r.get("degisim")
        if sk[h] > S7_ESIK or not fy:
            continue
        if dg is not None and abs(dg) >= TAVAN:
            el.append({"h": h, "k": "S7", "neden": "tavan/taban yakını", "d": dg})
            continue
        t["S7"].append({"h": h, "g": fy, "d": dg, "sk": sk[h]})
    if yuz is not _YOK:
        t["S8"], e8, d8 = s8_tetik(oz, yuz)
        el += e8
        if d8:
            durum["S8"] = d8
    return t, el, durum


def liste_k(t: dict) -> dict:
    """S6/S7 ayrı alt liste (ana listeyi şişirmez): S6 en yüksek değişim, S7 en güçlü dağıtım; her biri en çok 3."""
    out = {"S6": [{"h": x["h"], "k": x["k"]} | ({"tv": 1} if x.get("tv") else {})
                  for x in sorted(t.get("S6") or [], key=lambda x: (-x["d"], x["h"]))[:EN_COK]],
           "S7": [{"h": x["h"], "sk": x["sk"]} for x in (t.get("S7") or [])[:EN_COK]]}
    if "S8" in t:   # S8: en yüksek MLB yüzdeliği önde; yük şemasına yeni anahtar yok (liste_k içinde)
        out["S8"] = [{"h": x["h"], "p": x["p"]} for x in sorted(t["S8"], key=lambda x: (-x["p"], x["h"]))[:EN_COK]]
    return out


def k_gorunur(lk: dict | None) -> dict:
    """liste_k çıktısının ekrana/Telegram'a çıkan kısmı: gölge kurallar (S6/S7) ayıklanır.
    Arşiv (gün dosyasındaki `liste_k`) dokunulmaz -> eski günler ve karne hattı birebir aynı kalır."""
    return {k: v for k, v in (lk or {}).items() if k not in GOLGE_K}


def liste_sec(t: dict, oz: list[dict]) -> list[dict]:
    mlb = {r["hisse"]: r.get("mlb_net_tl") or 0 for r in oz}
    k: dict = {}
    for kid in ("S1", "S2", "S3"):
        for x in t[kid]:
            k.setdefault(x["h"], []).append(kid)
    sira = sorted(k, key=lambda h: (-len(k[h]), k[h] == ["S1"], -mlb.get(h, 0), h))   # 13.11: S1 yalnız en alta
    return [{"h": h, "k": k[h], "mlb": mlb.get(h, 0)} | ({"ipucu": 1} if k[h] == ["S1"] else {}) for h in sira[:EN_COK]]


def ipucu_mu(x: dict) -> bool:
    """S-STRATEJI (13.11): S1 tek başına tetiklediyse aday değil, ipucu (eski arşiv satırında alan yoksa k'den)."""
    return bool(x.get("ipucu")) or list(x.get("k") or []) == ["S1"]


def _devreden(anl: list[dict]) -> list[dict]:
    """Gün sonu "Yarına devreden" ile aynı: 1. alıcı, net TL'ye göre ilk 3; maliyet = net TL / net lot."""
    d = sorted([r for r in anl if r.get("taraf") == "alici" and r.get("sira") == 1 and r.get("net_lot")],
               key=lambda r: -r["net_tl"])[:3]
    return [{"h": r["hisse"], "k": r["kurum"], "tl": r["net_tl"], "m": round(r["net_tl"] / r["net_lot"], 4)} for r in d]


def liste(an: str, gun: str | None = None) -> dict | None:
    """17:55 ve sonrası her turda; 18:10'dan sonraki ilk güncelleme kapanış (dondurulur). Arşivi yazar, kaydı döner."""
    gun = gun or dt.date.today().isoformat()
    yol = ARSIV / f"{gun}.json"
    k = _oku(yol) or {"gun": gun, "surum": 1}
    if an < LISTE_AN:
        return k
    if k.get("kapanis"):
        # C: kapanışı S6/S7'den önce dondurulmuş gün → anlık hâlâ o günse yalnız S6/S7 eklenir (S1-S3 dokunulmaz)
        if k.get("tetik") and "S7" not in k["tetik"]:
            anl, oz = _oku(PANO / "anlik.json") or [], _oku(PANO / "anlik_ozet.json") or []
            if oz and all(r.get("gun") == gun for r in oz):
                kt, kel, kd = kontra_tetik(anl, oz, yuz=False)
                k["tetik"].update(kt)
                k.update(elenen=(k.get("elenen") or []) + kel, liste_k=liste_k(kt), kontra_durum=kd, tamam=False)
                _yaz(yol, k)
        return k
    anl, oz = _oku(PANO / "anlik.json") or [], _oku(PANO / "anlik_ozet.json") or []
    if not oz or not any(r.get("gun") == gun for r in oz):
        return None
    t, el = tetikler(anl, oz)
    kt, kel, kd = kontra_tetik(anl, oz, yuz=False)
    t.update(kt)
    k.update(an=an, tetik=t, elenen=el + kel, liste=liste_sec(t, oz), liste_k=liste_k(kt), kontra_durum=kd,
             devreden=_devreden(anl))
    if an >= KAPANIS_AN:
        k["kapanis"] = True
    _yaz(yol, k)
    return k


# ---------------------------------------------------------------- sonuçlar (ertesi gün(ler) döngü içinde)
def _sonraki(gunler: list[str], g: str, n: int) -> list[str]:
    return [x for x in gunler if x > g][:n]


def _tamam_mi(gun: str, bugun: str, an: str) -> bool:
    return gun < bugun or an >= KAPANIS_AN


def _ilk_dokunus(seriler: list[list[tuple[str, float]]], giris: float) -> str | None:
    for s in seriler:
        for _, p in s:
            if p >= giris * (1 + ESIK / 100):
                return "yukari"
            if p <= giris * (1 - ESIK / 100):
                return "asagi"
    return None


def _giris(k: dict, x: dict, bugun: str) -> float:
    if k.get("kapanis"):
        return float(x["g"])
    s = _seri(_fiyat(k["gun"], bugun), x["h"])   # kapanış dondurulamadıysa (döngü erken durdu) günün son 1 dk fiyatı
    return s[-1][1] if s and s[-1][0] >= "18:00" else float(x["g"])


def _olcekli(sr: list[tuple[str, float]], h: str, a: str, d: str) -> list[tuple[str, float]]:
    """24.12: d gününün serisi a gününün (giriş) fiyat ölçeğinde; arada temettü ya da bölünme varsa sahte düşüş sonuç sayılmaz."""
    k = hak.fiyat_kat(h, a, d) if sr else 1.0
    return sr if k == 1 else [(t, round(p / k, 4)) for t, p in sr]


def _r(v: float) -> float:
    return round(v, 3)


def _doldur_gun(k: dict, gunler: list[str], bugun: str, an: str) -> bool:
    """Bir arşiv gününün S1/S2/S3 sonuçlarını doldurur. Döner: değişti mi."""
    t, s = k.get("tetik") or {}, k.setdefault("sonuc", {})
    once = json.dumps(s, sort_keys=True)
    sonra = _sonraki(gunler, k["gun"], S2_GUN)
    if sonra and (dt.date.fromisoformat(sonra[0]) - dt.date.fromisoformat(k["gun"])).days > 4:
        sonra = []   # ertesi işlem günü verisi yok (döngü çalışmadı): sonuç "yok", sonraki güne kaydırılmaz
        for r in SONUC_KURAL:
            for x in t.get(r, []):
                s.setdefault(r, {}).setdefault(x["h"], {"yok": 1})
    if sonra:
        d1 = sonra[0]
        f1 = _fiyat(d1, bugun)
        bitti1 = _tamam_mi(d1, bugun, an)
        for kid in ("S1", "S7"):   # S7 ölçüsü S1 ile aynı (yan yana karşılaştırma)
            for x in t.get(kid, []):
                if x["h"] in s.setdefault(kid, {}):
                    continue
                sr = _olcekli(_seri(f1, x["h"]), x["h"], k["gun"], d1)
                if sr:
                    g = _giris(k, x, bugun)
                    s[kid][x["h"]] = {"gun": d1, "c": sr[0][1], "an": sr[0][0], "r": _r((sr[0][1] / g - 1) * 100)}
                elif bitti1:
                    s[kid][x["h"]] = {"gun": d1, "yok": 1}
        for x in t.get("S6", []):   # ertesi seans açılış → kapanış (seans bitince) + açılış boşluğu
            if x["h"] in s.setdefault("S6", {}) or not bitti1:
                continue
            sr = _olcekli(_seri(f1, x["h"]), x["h"], k["gun"], d1)
            if not sr:
                s["S6"][x["h"]] = {"gun": d1, "yok": 1}
                continue
            g, ac, kp = _giris(k, x, bugun), sr[0][1], sr[-1][1]
            s["S6"][x["h"]] = {"gun": d1, "o": ac, "c": kp, "r": _r((kp / ac - 1) * 100), "gap": _r((ac / g - 1) * 100)}
        for x in t.get("S3", []):
            if x["h"] in s.setdefault("S3", {}):
                continue
            sr, g = _olcekli(_seri(f1, x["h"]), x["h"], k["gun"], d1), _giris(k, x, bugun)
            y = _ilk_dokunus([sr], g)
            if y or (bitti1 and sr):
                s["S3"][x["h"]] = {"gun": d1, "y": y or "yok", "r": _r((sr[-1][1] / g - 1) * 100)}
            elif bitti1:
                s["S3"][x["h"]] = {"gun": d1, "yok": 1}
        d3 = sonra[S8_GUN - 1] if len(sonra) >= S8_GUN else None
        if d3 and _tamam_mi(d3, bugun, an):   # S8: 3. iş günü kapanışı + 3 gün içinde ilk ±%1 (S2 ölçüsü)
            for x in t.get("S8", []):
                if x["h"] in s.setdefault("S8", {}):
                    continue
                g = _giris(k, x, bugun)
                ser = [_olcekli(_seri(_fiyat(d, bugun), x["h"]), x["h"], k["gun"], d) for d in sonra[:S8_GUN]]
                if not ser[-1]:
                    s["S8"][x["h"]] = {"gun": d3, "yok": 1}
                    continue
                s["S8"][x["h"]] = {"gun": d3, "y": _ilk_dokunus(ser, g) or "yok",
                                   "r": _r((ser[-1][-1][1] / g - 1) * 100), "eksik": sum(1 for sr in ser if not sr)}
        son = sonra[-1] if len(sonra) == S2_GUN else None
        if son and _tamam_mi(son, bugun, an):
            for x in t.get("S2", []):
                if x["h"] in s.setdefault("S2", {}):
                    continue
                g = _giris(k, x, bugun)
                ser = [_olcekli(_seri(_fiyat(d, bugun), x["h"]), x["h"], k["gun"], d) for d in sonra]
                if not ser[-1]:
                    s["S2"][x["h"]] = {"gun": son, "yok": 1}
                    continue
                stop = any(p <= g * (1 - ESIK / 100) for sr in ser for _, p in sr)
                s["S2"][x["h"]] = {"gun": son, "y": _ilk_dokunus(ser, g) or "yok", "stop": int(stop),
                                   "r": _r((ser[-1][-1][1] / g - 1) * 100), "eksik": sum(1 for sr in ser if not sr)}
    k["tamam"] = all(len(s.get(r, {})) >= len(t.get(r) or []) for r in SONUC_KURAL)
    return json.dumps(s, sort_keys=True) != once


def hak_duzelt(yaz: bool = False) -> list[str]:
    """24.12'den önce ham fiyatla yazılmış sonuçlar: girişle sonuç arasında temettü/bölünme olan satır yeniden hesaplanır.
    Eski değer satırda `eski` alanında kalır (geri alma: onu geri koy). Yeni kodla yazılmış satır aynı çıkar, dokunulmaz."""
    gunler, bugun, an = _islem_gunleri(), dt.date.today().isoformat(), dt.datetime.now().strftime("%H:%M")
    cik = []
    for y in sorted(ARSIV.glob("*.json")):
        k = _oku(y) or {}
        s, eski = k.get("sonuc") or {}, {}
        for r in SONUC_KURAL:
            for h, v in list((s.get(r) or {}).items()):
                if "r" in v and "eski" not in v and v.get("gun") and hak.fiyat_kat(h, k["gun"], v["gun"]) != 1:
                    eski[r, h] = s[r].pop(h)
        if not eski:
            continue
        tamam = k.get("tamam")
        _doldur_gun(k, gunler, bugun, an)
        n = 0
        for (r, h), v in eski.items():
            yeni = s[r].get(h) or {}
            if "r" not in yeni or yeni == v:
                s[r][h] = v                      # hesaplanamadı ya da zaten doğru
                continue
            yeni["eski"] = {a: b for a, b in v.items() if yeni.get(a) != b}
            n += 1
            cik.append(f"{k['gun']} {r} {h}: r {v['r']:+.3f} → {yeni['r']:+.3f}" + (f" · y {v['y']} → {yeni['y']}" if v.get("y") != yeni.get("y") else ""))
        k["tamam"] = tamam
        if n and yaz:
            _yaz(y, k)
    return cik


def _s5_bugun(gun: str, an: str, bugun: str, dun: dict | None) -> list[dict]:
    """Dünden devreden 3 maliyet; bugün ilk %0,3 yakınlaşma ve 60 dk sonra üstünde mi."""
    dev, gd = (dun or {}).get("devreden"), (dun or {}).get("gun")
    if not dev:   # ilk gün / arşiv yok: akd.json son günü (gun_sonu ile aynı tanım)
        a = _oku(PANO / "akd.json") or []
        gg = gd = max((r["gun"] for r in a if r.get("gun", "") < gun), default=None)
        dev = _devreden([r for r in a if r.get("gun") == gg]) if gg else []
    f = _fiyat(gun, bugun)
    out = []
    for d in dev:
        sr = _seri(f, d["h"])
        m = float(d["m"]) * (hak.olcek(d["h"], gd, gun) if gd else 1)      # 24.12: bölünme günü dünkü maliyet yeni ölçekte
        hit = next(((a, p) for a, p in sr if abs(p / m - 1) * 100 <= S5_YAKIN), None)
        r = {"h": d["h"], "k": d["k"], "m": round(m, 2)}
        if hit:
            r.update(an=hit[0], p=hit[1])
            hedef = _dk(hit[0]) + S5_DK
            p60 = next((p for a, p in reversed(sr) if hedef - 3 <= _dk(a) <= hedef), None)
            son = sr[-1][0]
            if p60 is not None:
                r.update(ust=int(p60 > m), r=_r((p60 / m - 1) * 100))
            elif _dk(son) >= hedef or _tamam_mi(gun, bugun, an):
                p_ = next((p for a, p in reversed(sr) if _dk(a) <= hedef), None)   # seans bitti / boşluk: son bilinen
                if p_ is not None:
                    r.update(ust=int(p_ > m), r=_r((p_ / m - 1) * 100))
        out.append(r)
    return out


def _s4_gun(gun: str) -> dict | None:
    k = _oku(KARNE_ARSIV / f"{gun}.json") if gun else None
    if not k:
        p = _oku(PANO / "alarm_karne.json") or {}
        if p.get("gun") != gun:
            return None
        tr = ((p.get("gun_ozet") or {}).get("30") or {}).get("trend") or {}
    else:
        tr = ((k.get("ozet") or {}).get("30") or {}).get("trend") or {}
    return {t: [o.get("isabet", 0), o.get("n_puan", o.get("n", 0))] for t, o in tr.items() if o}


def sonuclari_doldur(an: str, gun: str | None = None) -> str:
    """Açılışta ve 5 dk'da bir: geçmiş günlerin S1/S2/S3 sonuçları + bugünün S4/S5'i. Hafif (geçmiş fiyat dosyaları önbellekte)."""
    bugun = gun or dt.date.today().isoformat()
    ARSIV.mkdir(parents=True, exist_ok=True)
    gunler = _islem_gunleri()
    dosyalar = sorted(ARSIV.glob("*.json"))[-GERI_GUN:]
    n = 0
    dun = None
    for y in dosyalar:
        if y.stem >= bugun:
            continue
        k = _oku(y)
        if not k:
            continue
        dun = k
        if not k.get("tamam") and _doldur_gun(k, gunler, bugun, an):
            _yaz(y, k)
            n += 1
    yol = ARSIV / f"{bugun}.json"
    k = _oku(yol) or {"gun": bugun, "surum": 1}
    k["s5"] = _s5_bugun(bugun, an, bugun, dun)
    k["s4"] = _s4_gun(bugun)
    _yaz(yol, k)
    return f"{n} gün dolduruldu"


# ---------------------------------------------------------------- karne + portal görünümü
def _xu_r(k: dict, kid: str, v: dict, bugun: str) -> float | None:
    """13.11: aynı pencerede XU030 getirisi (%) → karnede 'fz' = ort − XU030 (yükselen piyasada ham ort şişer)."""
    try:
        g, d = _xu_seri(k["gun"], bugun), _xu_seri(v["gun"], bugun)
        if not g or not d:
            return None
        giris = [p for t, p in g if t <= "18:10"][-1]
        if kid in ("S1", "S7"):
            cik = next((p for t, p in d if t >= v.get("an", "")), None)
        elif kid == "S6":
            giris, cik = d[0][1], d[-1][1]
        else:
            cik = d[-1][1]
        return None if cik is None else (cik / giris - 1) * 100
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None


def _ozet(liste_: list[tuple[bool | None, float | None]], kume: int, bek: int, fz: list[float] | None = None) -> dict:
    p = [i for i, _ in liste_ if i is not None]
    r = [x for _, x in liste_ if x is not None]
    o = {"n": len(liste_), "a": sum(p), "b": len(p), "kume": kume, "bek": bek}
    if r:
        o["ort"] = round(sum(r) / len(r), 2)
    if fz:
        o["fz"] = round(sum(fz) / len(fz), 2)   # XU030'a göre fazla (puan), n_fz kadar sonuçta
        o["n_fz"] = len(fz)
    if o["n"] < MIN_N:
        o["ipucu"] = 1
    elif o["b"]:
        o["pct"] = round(100 * o["a"] / o["b"], 1)
    return o


def karne(bugun: str | None = None) -> dict:
    bugun = bugun or dt.date.today().isoformat()
    tum = [k for k in (_oku(y) for y in sorted(ARSIV.glob("*.json"))) if k]
    sonuc = {r: [] for r in ("S1", "S2", "S3", "S5", "S6", "S7")}
    kume = {r: 0 for r in sonuc}
    bek = {r: 0 for r in sonuc}
    gap, veri_yok6 = [0, 0], 0
    fz: dict = {r: [] for r in sonuc}
    for k in tum:
        t, s = k.get("tetik") or {}, k.get("sonuc") or {}
        if "S6" in t and (k.get("kontra_durum") or {}).get("S6"):
            veri_yok6 += 1
        for r in (r for r in SONUC_KURAL if r in sonuc):   # S8 karne()/portal yükünde yok (yalnız arşiv + s8_ozet)
            if t.get(r):
                kume[r] += 1
            for x in t.get(r) or []:
                v = (s.get(r) or {}).get(x["h"])
                if not v:
                    bek[r] += 1
                    continue
                if v.get("yok"):
                    continue
                if v.get("r") is not None and (xr := _xu_r(k, r, v, bugun)) is not None:
                    fz[r].append(v["r"] - xr)
                if r in ("S1", "S7"):
                    sonuc[r].append((None if v["r"] == 0 else v["r"] > 0, v["r"]))
                elif r == "S6":   # beklenti aşağı: açılış → kapanış düşüş isabet; ort = ham r
                    sonuc[r].append((None if v["r"] == 0 else v["r"] < 0, v["r"]))
                    gap[0] += int(v["gap"] > 0)
                    gap[1] += 1
                else:
                    sonuc[r].append((None if v["y"] == "yok" else v["y"] == "yukari", v["r"]))
        s5 = [x for x in k.get("s5") or [] if x.get("an")]
        if s5:
            kume["S5"] += 1
        for x in s5:
            if "ust" in x:
                sonuc["S5"].append((bool(x["ust"]), x.get("r")))
            else:
                bek["S5"] += 1
    out = {r: _ozet(sonuc[r], kume[r], bek[r], fz[r]) for r in sonuc}
    out["S6"]["gap"] = gap        # açılış > D kapanış a/b
    if veri_yok6:
        out["S6"]["veri_yok"] = veri_yok6   # profil olmadan geçen gün sayısı
    y, t_ = [0, 0], [0, 0]
    gunler4 = 0
    for p in sorted(KARNE_ARSIV.glob("*.json")) if KARNE_ARSIV.exists() else []:
        s4 = _s4_gun(p.stem) or {}
        if s4:
            gunler4 += 1
        for hedef, ad in ((y, "yonunde"), (t_, "ters")):
            hedef[0] += (s4.get(ad) or [0, 0])[0]
            hedef[1] += (s4.get(ad) or [0, 0])[1]
    out["S4"] = {"y": y, "t": t_, "gun": gunler4, "ipucu": int(y[1] + t_[1] < MIN_N)}
    out["kayit_gun"] = sum(1 for k in tum if k.get("tetik"))
    return out


def s8_ozet() -> dict:
    """S8 (BIL-M1) kâğıt defter özeti arşivden. Portal'a gitmez."""
    o = {"gun": 0, "tetik": 0, "bitti": 0, "yukari": 0, "asagi": 0, "yok": 0, "veri_yok": 0}
    rs = []
    for y in sorted(ARSIV.glob("*.json")):
        k = _oku(y)
        if not k or not k.get("tetik"):
            continue
        o["gun"] += 1
        o["veri_yok"] += int(bool((k.get("kontra_durum") or {}).get("S8")))
        for x in (k["tetik"].get("S8") or []):
            o["tetik"] += 1
            v = (k.get("sonuc", {}).get("S8") or {}).get(x["h"])
            if not v or v.get("yok"):
                continue
            o["bitti"] += 1
            o[v["y"]] += 1
            rs.append(v["r"])
    o["ort_r"] = round(sum(rs) / len(rs), 3) if rs else None
    return o


def gorunum(an: str, gun: str | None = None) -> dict:
    """Portal `strateji` anahtarı (≤ 6 KB): bugünün tetikleri (17:55 sonrası), liste, S4/S5, birikimli karne."""
    gun = gun or dt.date.today().isoformat()
    k = _oku(ARSIV / f"{gun}.json") or {}
    kr = karne(gun)
    t = k.get("tetik") if an >= LISTE_AN else None
    v = {"gun": gun, "an": an, "durum": "kapanis" if k.get("kapanis") else ("liste" if t else "once"),
         "liste": [{"h": x["h"], "k": x["k"]} | ({"ipucu": 1} if ipucu_mu(x) else {}) for x in (k.get("liste") or [])] if t else [],
         "bugun": {r: [x["h"] for x in t.get(r, [])] for r in ("S1", "S2", "S3")} if t else None,
         "elenen": [x["h"] for x in k.get("elenen") or []] if t else [],
         "s4": k.get("s4"), "s5": k.get("s5") or [], "karne": kr, "hedef": HEDEF_GUN}
    # 17.11 TUZAK düzeltmesi: koşul eskiden yalnız `"S7" in t` idi -> S6/S7 gölgeye alınınca S8'in
    # "veri yok" satırı da kaybolurdu. Artık S6/S7/S8'den biri ya da kontra_durum varsa blok çizilir.
    if t and (any(r in t for r in ("S6", "S7", "S8")) or k.get("kontra_durum")):   # C: kontrarian alt liste (ana listeye girmez)
        gor = k_gorunur(k.get("liste_k") or liste_k(t))
        kd = {r: x for r, x in (k.get("kontra_durum") or {}).items() if r not in GOLGE_K}
        if gor or kd:
            v["kontra"] = gor | ({"durum": kd} if kd else {})
    if t:
        e: dict = {}
        for r in ("S1", "S2", "S3"):
            for x in t.get(r, []):
                e.setdefault(x["h"], []).append(r)
        v["etiket"] = {h: "·".join(r) for h, r in e.items()}
    return v


# ---------------------------------------------------------------- Telegram (günde 1, 17:55) + gün sonu satırı
def _etiket(x: dict) -> str:
    return f"{x['h']} ({'·'.join(x['k'])})"


def tg_metin(k: dict) -> str:
    t = k.get("tetik") or {}
    hepsi = k.get("liste") or []
    li = [x for x in hepsi if not ipucu_mu(x)]   # 13.11: S1 yalnız satırlar aday değil, sonda ayrı "ipucu"
    ip = [x for x in hepsi if ipucu_mu(x)]
    el = k.get("elenen") or []
    return "\n".join([
        f"Strateji 17:55 listesi: {', '.join(_etiket(x) for x in li) or ('aday yok' if ip else 'tetik yok')}",
        f"Tetik: S1 {len(t.get('S1', []))} · S2 {len(t.get('S2', []))} · S3 {len(t.get('S3', []))}"
        + (f" (elenen: {', '.join(x['h'] for x in el)} tavan)" if el else "") + " · hepsi tek küme, en çok 3 hisse",
        "Kâğıt üstü kayıt: giriş kapanış; S1 çıkış yarın açılış, S2 5 iş günü, S3 yarın ±%1."]
        + [x for x in [kontra_satiri(k)] if x]
        + ([f"İpucu (yalnız S1, aday değil): {', '.join(x['h'] for x in ip)}"] if ip else []) + [NOT])


def kontra_satiri(k: dict) -> str:
    """17:55 Telegram'daki kontrarian satırı. 17.11: S6 (n=3) ve S7 (n15, fz −0,37) GÖLGEDE -> bu satıra girmez;
    üretim/arşiv/karne aynen sürer (GOLGE_K). Geriye kalan S8 satırı — "veri yok" dahil — korunur.
    Gösterilecek bir şey yoksa boş döner (çağıran boş satır eklemez)."""
    lk = k_gorunur(k.get("liste_k"))
    d = {r: x for r, x in (k.get("kontra_durum") or {}).items() if r not in GOLGE_K}
    if "S8" not in lk and not d.get("S8"):
        return ""
    s8 = "veri yok" if d.get("S8") else (", ".join(x["h"] for x in lk.get("S8", [])) or "yok")
    return f"Kontrarian (ayrı, kâğıt): S8 BIL-M1 MLB alıp yükseltiyor (kısa tutuş) {s8} → 3 iş günü sonra yön?"


def _tg(k: dict) -> str:
    bayrak = ARSIV / f"{k['gun']}.tg"
    if bayrak.exists():
        return "tg -"
    try:
        import akd30_portal
        if akd30_portal._env("AKD30_TELEGRAM", "1") == "0":
            return "tg kapalı"
    except Exception:  # noqa: BLE001
        return "tg -"
    metin = tg_metin(k)
    bayrak.write_text(dt.datetime.now().isoformat(timespec="seconds") + " gönderiliyor", encoding="utf-8")

    def gonder():   # arka planda: döngü beklemesin
        try:
            sys.path.insert(0, str(KOK))
            from takas_radar.telegram import mesaj
            mesaj(metin)
            bayrak.write_text(dt.datetime.now().isoformat(timespec="seconds") + " ✓", encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            bayrak.write_text(f"hata {type(e).__name__}: {str(e)[:100]}", encoding="utf-8")
    threading.Thread(target=gonder, daemon=True).start()
    return "tg ✓"


def gunsonu_satiri(gun: str | None = None) -> str | None:
    """akd30_gunsonu: en çok 1 satır."""
    gun = gun or dt.date.today().isoformat()
    k = _oku(ARSIV / f"{gun}.json")
    if not k or not k.get("tetik"):
        return None
    t, li = k["tetik"], k.get("liste") or []
    s = (f"Strateji: liste {', '.join(x['h'] for x in li) or 'yok'} · S1 {len(t.get('S1', []))} · S2 {len(t.get('S2', []))} · "
         f"S3 {len(t.get('S3', []))} · kayıt gün {karne(gun).get('kayit_gun', 1)}/{HEDEF_GUN}")
    dun = [y for y in sorted(ARSIV.glob("*.json")) if y.stem < gun][-1:]
    if dun:
        r = [v["r"] for v in ((_oku(dun[0]) or {}).get("sonuc") or {}).get("S1", {}).values() if "r" in v]
        if r:
            s += f" · dünkü S1 açılış ort {'+' if sum(r) >= 0 else '−'}{abs(sum(r) / len(r)):.2f} puan ({sum(1 for x in r if x > 0)}/{len(r)})".replace(".", ",")
    return s


# ---------------------------------------------------------------- döngü girişi
def tur(an: str, gun: str | None = None) -> str:
    """akd30_canli her turda çağırır. 17:55-18:10 arası her tur liste; ilk tur + 5 dk'da bir sonuç doldurma. Hata fırlatmaz."""
    t0 = time.perf_counter()
    gun = gun or dt.date.today().isoformat()
    parca = []
    try:
        yaz_gor = False
        if not _DURUM["son_dolum"] or int(an[3:5]) % 5 == 0 or an >= LISTE_AN:
            if _DURUM["son_dolum"] != an:
                _DURUM["son_dolum"] = an
                sonuclari_doldur(an, gun)
                yaz_gor = True
        if LISTE_AN <= an:
            k = liste(an, gun)
            if k and k.get("tetik"):
                yaz_gor = True
                if an < TG_SON:
                    tg = _tg(k)
                    if tg != "tg -":
                        parca.append(tg)
        if yaz_gor or not (PANO / "strateji.json").exists():
            b = _yaz(PANO / "strateji.json", gorunum(an, gun))
            parca.append(f"{b // 1024 if b >= 1024 else b}{' KB' if b >= 1024 else ' B'}")
    except Exception as e:  # noqa: BLE001
        return f"strateji {type(e).__name__}: {str(e)[:80]}"
    return f"strateji {(time.perf_counter() - t0) * 1000:.0f} ms" + (" " + " ".join(parca) if parca else "")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    arg = sys.argv[1:]
    gun = arg[arg.index("--gun") + 1] if "--gun" in arg else dt.date.today().isoformat()
    an = arg[arg.index("--an") + 1] if "--an" in arg else dt.datetime.now().strftime("%H:%M")
    if "--yaz" in arg:
        print(tur(an, gun))
        print(json.dumps(gorunum(an, gun), ensure_ascii=False)[:3000])
    else:
        anl, oz = _oku(PANO / "anlik.json") or [], _oku(PANO / "anlik_ozet.json") or []
        t, el = tetikler(anl, oz)
        print({r: [x["h"] for x in v] for r, v in t.items()}, "elenen", el)
        print("liste", liste_sec(t, oz))
