"""İzleme (ipucu) göstergeleri, akşam: kapanış itişi, endeks 3 gün (alış tarafı), açığa satış × ilk 5 (13.11.2026, U4).

Üç gösterge de KANITSIZ (n<20 gün): sayfada "İzleme (ipucu)" olarak küçük gösterilir; hüküm ~04.12 (≥20 işlem günü),
ölçü XU030'a göre fazla getiri, gün-kümeli t (her günün ortalaması bir gözlem).

1) kapanis: 17:58 → 18:10 fiyat itişi (bp). En çok itilen 5 + en çok çekilen 5 hisse. Beklenti (C_dunya, 8 gün r −0,18):
   ertesi sabah ters yön. Sonuç = ertesi gün 10:00 ilk dakika / bugün 18:10 − 1; işaretli = −yön × sonuç (artı = beklenti tuttu).
2) endeks3: akd30_endeks.py ayrışma kuralının ALIŞ tarafı (endeks düştü, BofA |pay| ≥ %0,5 aldı; A_kanit 5c).
   Sonuç: XU030 ertesi açılış (10:00) → ertesi kapanış (1 gün) ve → 3. gün kapanış (3 gün). Endeksin kendisi; fazla yok.
3) aciga: açığa satış oranı z (hissenin önceki 10 gününe göre, en az 5 gün) > 1 olanlar × ilk 5 alıcı+satıcı net yönü
   (akd.json). Beklenti (D_fintables): ilk 5 net SATICI → ertesi gün +, net ALICI → −. Sonuç: kapanış → ertesi kapanış
   (akd30_fiyat.json), işaretli = (satici:+1, alici:−1) × sonuç.
   Veri: veri/aciga_gunluk.csv (tarih,kod,oran) — Fintables MCP yalnız Claude oturumundan çağrılır; MCP'siz HTTP ucu
   bulunamadı (13.11). Dosyada gün yoksa blok null.

Look-ahead yok: her günün listesi yalnız o güne kadarki veriden kurulur ve karneye bir kez yazılır; sonraki koşular
yalnız boş sonuçları doldurur (açığa listesi, CSV sonradan dolarsa bir kez kurulur).

Kullanım:  <py> akd30_izleme.py [--yaz] [--gun YYYY-MM-DD]
  --yaz: karne (veri/izleme_karne.jsonl) + izleme.json (takas-analiz/data/raw/akd30_pano) yazılır; yoksa yalnız özet basar.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_endeks as E  # noqa: E402  (ayrışma kuralı ve XU030 seans fiyatı buradan; dosya değiştirilmez)

ARAC = Path(__file__).resolve().parent
VERI = ARAC.parent / "veri"
KARNE = VERI / "izleme_karne.jsonl"
ACIGA = VERI / "aciga_gunluk.csv"
FIYAT_G = ARAC / "akd30_fiyat.json"
ANLIK, CIKTI = E.ANLIK, E.CIKTI

N_LISTE = 5
KAP_ONCE, KAP_SON, ACILIS = "17:58", "18:10", "10:00"
Z_ESIK, AC_PENCERE, AC_MIN = 1.0, 10, 5
KIYAS = "XU030"
HUKUM = "04.12"
ACIGA_HUKUM = "RED 16.12"  # D18 ön kayıtlı geçmiş testi (C-AKD30-D18-ACIGA-1612, akd30 7d7baee)


# ------------------------------------------------------------------ yardımcılar
def _oku(yol: Path):
    try:
        return json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def son_le(seri: dict, hhmm: str):
    k = [x for x in (seri or {}) if x <= hhmm]
    return seri[max(k)] if k else None


def ilk_ge(seri: dict, hhmm: str):
    k = [x for x in (seri or {}) if x >= hhmm]
    return seri[min(k)] if k else None


def bp(x):
    return None if x is None else round(x * 1e4, 1)


def gun_t(degerler: list[float]):
    """Gün ortalamalarının t'si (k<2 ya da sd 0 → None)."""
    if len(degerler) < 2:
        return None
    s = st.stdev(degerler)
    return round(st.mean(degerler) / (s / math.sqrt(len(degerler))), 2) if s else None


def anlik_gunler(kok: Path = None) -> list[str]:
    kok = kok or ANLIK
    if not kok.exists():
        return []
    return sorted(p.name for p in kok.iterdir() if p.is_dir() and len(p.name) == 10 and (p / "fiyat_1dk.json").exists())


def bist30(gun_dir: Path) -> list[str]:
    s = sorted((gun_dir / "seri").glob("*.json")) if (gun_dir / "seri").exists() else []
    for p in reversed(s):
        j = _oku(p)
        if j and len(j) >= 20:
            return sorted(j)
    return []


# ------------------------------------------------------------------ 1) kapanış itişi
def kapanis_liste(f: dict, hisseler: list[str], n: int = N_LISTE) -> list[dict]:
    """f = fiyat_1dk['f']. → en çok itilen n (artı) + en çok çekilen n (eksi) [{h, itis_bp}]."""
    it = []
    for h in hisseler:
        a, b = son_le(f.get(h), KAP_ONCE), son_le(f.get(h), KAP_SON)
        if a and b:
            it.append((h, b / a - 1))
    arti = sorted((x for x in it if x[1] > 0), key=lambda x: -x[1])[:n]
    eksi = sorted((x for x in it if x[1] < 0), key=lambda x: x[1])[:n]
    return [{"h": h, "itis_bp": bp(v)} for h, v in arti + eksi]


def kapanis_sonuc(liste: list[dict], f0: dict, f1: dict) -> bool:
    """Listeye ertesi sabah sonucu yazar: gece_bp (ham), fz_bp (XU030 farkı), isaretli = −yön × fz. Yazdıysa True."""
    x0, x1 = son_le(f0.get(KIYAS), KAP_SON), ilk_ge(f1.get(KIYAS), ACILIS)
    if not (x0 and x1):
        return False
    xg = x1 / x0 - 1
    ok = False
    for r in liste:
        p0, p1 = son_le(f0.get(r["h"]), KAP_SON), ilk_ge(f1.get(r["h"]), ACILIS)
        if not (p0 and p1):
            continue
        g = p1 / p0 - 1
        y = 1 if r["itis_bp"] > 0 else -1
        r["gece_bp"], r["fz_bp"] = bp(-y * g), bp(-y * (g - xg))   # işaretli: artı = beklenen ters dönüş
        ok = True
    return ok


def kapanis_karne(satirlar: list[dict]) -> dict:
    gunluk, gham, n = [], [], 0
    for s in satirlar:
        k = s.get("kapanis") or {}
        v = [r for r in k.get("liste") or [] if r.get("fz_bp") is not None]
        if not v:
            continue
        n += len(v)
        gunluk.append(st.mean(r["fz_bp"] for r in v))
        gham.append(st.mean(r["gece_bp"] for r in v))
    if not gunluk:
        return {"gun": 0, "n": 0, "ort_bp": None, "fazla_bp": None, "t_gun": None, "ayni_yon": "0/0"}
    return {"gun": len(gunluk), "n": n, "ort_bp": round(st.mean(gham), 1), "fazla_bp": round(st.mean(gunluk), 1),
            "t_gun": gun_t(gunluk), "ayni_yon": f"{sum(1 for x in gunluk if x > 0)}/{len(gunluk)}"}


# ------------------------------------------------------------------ 2) endeks 3 gün (alış tarafı)
def endeks_gun(gun_dir: Path) -> dict | None:
    e = E.hesapla(gun_dir, an="18:15")
    if not e or e.get("xu_deg") is None:
        return None
    tetik = int(e["durum"] == "ayrisma" and e["xu_deg"] < 0 and e["pay"] > 0)
    return {"tetik": tetik, "pay": e["pay"], "xu": e["xu_deg"], "o1_bp": None, "o3_bp": None}


def endeks_sonuc(kayit: dict, f_sonraki: list[dict]) -> None:
    """f_sonraki: ertesi günlerin fiyat_1dk'ları (sırayla). o1 = açılış1→kapanış1, o3 = açılış1→kapanış3 (bp, XU030)."""
    if not f_sonraki:
        return
    ac1, kp1 = E.seans(f_sonraki[0])
    if kayit.get("o1_bp") is None and ac1 and kp1:
        kayit["o1_bp"] = bp(kp1 / ac1 - 1)
    if kayit.get("o3_bp") is None and ac1 and len(f_sonraki) >= 3:
        _, kp3 = E.seans(f_sonraki[2])
        if kp3:
            kayit["o3_bp"] = bp(kp3 / ac1 - 1)


def endeks_karne(satirlar: list[dict]) -> dict:
    e = [s["endeks3"] for s in satirlar if s.get("endeks3")]
    t1 = [x["o1_bp"] for x in e if x["tetik"] and x.get("o1_bp") is not None]
    t3 = [x["o3_bp"] for x in e if x["tetik"] and x.get("o3_bp") is not None]
    taban3 = [x["o3_bp"] for x in e if x.get("o3_bp") is not None]
    return {"gun": len(e), "tetik": sum(1 for x in e if x["tetik"]), "n": len(t1), "n3": len(t3),
            "ort1_bp": round(st.mean(t1), 1) if t1 else None, "ort3_bp": round(st.mean(t3), 1) if t3 else None,
            "t3": gun_t(t3), "taban3_bp": round(st.mean(taban3), 1) if taban3 else None}


# ------------------------------------------------------------------ 3) açığa satış × ilk 5
def aciga_oku(yol: Path = None) -> dict:
    """veri/aciga_gunluk.csv (tarih,kod,oran) → {kod: {tarih: oran}}."""
    yol = yol or ACIGA
    out: dict = {}
    try:
        satir = yol.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for s in satir[1:]:
        p = s.strip().split(",")
        if len(p) == 3 and not s.startswith("#"):
            try:
                out.setdefault(p[1], {})[p[0]] = float(p[2])
            except ValueError:
                pass
    return out


def ilk5_yon(akd: list, gun: str) -> dict:
    """akd.json satırları → {hisse: 'satici'|'alici'} (o günün ilk 5 alıcı + ilk 5 satıcı net TL toplamı)."""
    t: dict = {}
    for r in akd or []:
        if r.get("gun") == gun:
            t[r["hisse"]] = t.get(r["hisse"], 0) + (r.get("net_tl") or 0)
    return {h: ("satici" if v < 0 else "alici") for h, v in t.items() if v}


def ilk5_yon_arsiv(gun_klasor: Path) -> dict:
    """akd.json kayan 10 günlük pencerenin dışındaki günler için aynı tanım, günlük arşivden:
    anlik/<gün>/hisse_<KOD>.json satirlar → ilk 5 alıcı + ilk 5 satıcı net TL toplamı.
    Örtüşmede (02-15.12) akd.json yönüyle 299/300 aynı (W4/O4 15.12)."""
    t: dict = {}
    for p in sorted(Path(gun_klasor).glob("hisse_*.json")):
        try:
            s = [r for r in (_oku(p) or {}).get("satirlar") or [] if r.get("net_tl") is not None]
        except AttributeError:
            continue
        al = sorted((r for r in s if r["net_tl"] > 0), key=lambda r: -r["net_tl"])[:5]
        sa = sorted((r for r in s if r["net_tl"] < 0), key=lambda r: r["net_tl"])[:5]
        v = sum(r["net_tl"] for r in al + sa)
        if v:
            t[p.stem[len("hisse_"):]] = "satici" if v < 0 else "alici"
    return t


def aciga_liste(ac: dict, gun: str, yon: dict) -> list[dict] | None:
    """O günün z>1 hisseleri (yalnız ≤gun verisi). Gün için açığa verisi ya da ilk-5 yönü yoksa None
    (boş liste karnede kalıcı "z>1 yok" damgası olur, var olan gün değişmez; 15.12: 13 gün bu yüzden boş kalacaktı)."""
    if not yon or not any(gun in s for s in ac.values()):
        return None
    out = []
    for h, s in ac.items():
        if gun not in s or h not in yon:
            continue
        once = [s[g] for g in sorted(g for g in s if g < gun)][-AC_PENCERE:]
        if len(once) < AC_MIN:
            continue
        sd = st.stdev(once)
        if not sd:
            continue
        z = (s[gun] - st.mean(once)) / sd
        if z > Z_ESIK:
            out.append({"h": h, "z": round(z, 2), "oran": round(s[gun] * 100, 2), "ilk5": yon[h]})
    return sorted(out, key=lambda r: -r["z"])


def aciga_sonuc(liste: list[dict], gun: str, gun1: str, fg: dict) -> bool:
    x = fg.get(KIYAS) or {}
    if gun not in x or gun1 not in x:
        return False
    xr, ok = x[gun1] / x[gun] - 1, False
    for r in liste:
        p = fg.get(r["h"]) or {}
        if gun in p and gun1 in p:
            y = 1 if r["ilk5"] == "satici" else -1
            g = p[gun1] / p[gun] - 1
            r["ham_bp"], r["fz_bp"] = bp(y * g), bp(y * (g - xr))
            ok = True
    return ok


def aciga_karne(satirlar: list[dict]) -> dict:
    gunluk, gham, n = [], [], 0
    for s in satirlar:
        v = [r for r in ((s.get("aciga") or {}).get("liste") or []) if r.get("fz_bp") is not None]
        if not v:
            continue
        n += len(v)
        gunluk.append(st.mean(r["fz_bp"] for r in v))
        gham.append(st.mean(r["ham_bp"] for r in v))
    if not gunluk:
        return {"gun": 0, "n": 0, "ort_bp": None, "fazla_bp": None, "t_gun": None, "ayni_yon": "0/0"}
    return {"gun": len(gunluk), "n": n, "ort_bp": round(st.mean(gham), 1), "fazla_bp": round(st.mean(gunluk), 1),
            "t_gun": gun_t(gunluk), "ayni_yon": f"{sum(1 for x in gunluk if x > 0)}/{len(gunluk)}"}


# ------------------------------------------------------------------ karne (birikimli, look-ahead yok)
def karne_oku(yol: Path = None) -> list[dict]:
    yol = yol or KARNE
    try:
        return [json.loads(s) for s in yol.read_text(encoding="utf-8").splitlines() if s.strip()]
    except OSError:
        return []


def guncelle(satirlar: list[dict], hedef: str, anlik: Path = None, fg: dict = None, akd: list = None,
             ac: dict = None) -> list[dict]:
    """Eksik günleri (≤hedef) ekler, boş sonuçları doldurur. Var olan günün listesi DEĞİŞMEZ."""
    anlik = anlik or ANLIK
    fg = fg if fg is not None else (_oku(FIYAT_G) or {})
    akd = akd if akd is not None else (_oku(CIKTI / "akd.json") or [])
    ac = ac if ac is not None else aciga_oku()
    gunler = anlik_gunler(anlik)
    tum = [g for g in gunler if g <= hedef]
    S = {s["gun"]: s for s in satirlar}
    fcache: dict = {}

    def F(g):
        if g not in fcache:
            fcache[g] = _oku(anlik / g / "fiyat_1dk.json") or {}
        return fcache[g]

    for g in tum:
        s = S.get(g)
        if s is None:
            s = S[g] = {"gun": g, "kapanis": None, "endeks3": None, "aciga": None}
            try:
                li = kapanis_liste(F(g).get("f") or {}, bist30(anlik / g))
                s["kapanis"] = {"liste": li, "sonuc_gun": None} if li else None
            except Exception as h:  # noqa: BLE001
                print("izleme kapanis", g, str(h)[:80])
            try:
                s["endeks3"] = endeks_gun(anlik / g)
            except Exception as h:  # noqa: BLE001
                print("izleme endeks3", g, str(h)[:80])
        if s.get("aciga") is None:
            try:
                li = aciga_liste(ac, g, ilk5_yon(akd, g) or ilk5_yon_arsiv(anlik / g))
                if li is not None:
                    s["aciga"] = {"liste": li, "sonuc_gun": None}
            except Exception as h:  # noqa: BLE001
                print("izleme aciga", g, str(h)[:80])
    # sonuçlar: yalnız hedefe kadarki veri
    xg = sorted(set(g for g in (fg.get(KIYAS) or {}) if g <= hedef) | set(tum))
    for g, s in S.items():
        if g not in tum:
            continue
        sonra = [x for x in tum if x > g]
        k = s.get("kapanis")
        if k and k.get("sonuc_gun") is None and sonra and kapanis_sonuc(k["liste"], F(g).get("f") or {}, F(sonra[0]).get("f") or {}):
            k["sonuc_gun"] = sonra[0]
        if s.get("endeks3"):
            endeks_sonuc(s["endeks3"], [F(x) for x in sonra[:3]])
        a = s.get("aciga")
        nx = [x for x in xg if x > g]
        if a and a.get("sonuc_gun") is None and nx and aciga_sonuc(a["liste"], g, nx[0], fg):
            a["sonuc_gun"] = nx[0]
    return [S[g] for g in sorted(S)]


# ------------------------------------------------------------------ izleme.json (S-IZLEME)
def izleme(satirlar: list[dict], gun: str) -> dict:
    s = next((x for x in satirlar if x["gun"] == gun), None) or {}
    kap = s.get("kapanis")
    e3 = s.get("endeks3")
    ac = s.get("aciga")
    kk, ek, ak = kapanis_karne(satirlar), endeks_karne(satirlar), aciga_karne(satirlar)
    ipucu = f"İpucu: {{}} günlük kayıt, karar {HUKUM} (20 işlem günü)."
    out = {"gun": gun, "uretim": dt.datetime.now().strftime("%H:%M"),
           "kapanis": None, "endeks3": None, "aciga": None}
    if kap:
        out["kapanis"] = {"liste": [{"h": r["h"], "itis_bp": r["itis_bp"]} for r in kap["liste"]], "karne": kk,
                          "not": "Kapanış seansında (17:58→18:10) en çok yukarı/aşağı itilen hisseler. Beklenti: ertesi sabah "
                                 "ters yöne geri verme. Karne: ertesi 10:00 fiyatı, XU030'a göre, beklenen yönde artı. "
                                 + ipucu.format(kk["gun"])}
    if e3:
        out["endeks3"] = {"bugun": {"tetik": e3["tetik"], "pay": e3["pay"], "xu": e3["xu"]},
                          "karne": {k: ek[k] for k in ("n", "ort1_bp", "ort3_bp", "t3", "n3", "tetik", "gun", "taban3_bp")},
                          "not": ("Bugün tetik var: endeks düştü, BofA aldı (işlemin %0,5'inden fazla). " if e3["tetik"] else
                                  "Bugün tetik yok. ")
                                 + "Tetik günlerinde XU030 ertesi açılıştan 1 ve 3 gün sonrası izleniyor (taban3 = tüm günler). "
                                 + ipucu.format(ek["gun"])}
    if ac:
        out["aciga"] = {"liste": ac["liste"], "karne": ak, "hukum": ACIGA_HUKUM,
                        "not": "Açığa satış oranı kendi 10 gününe göre yüksek (z>1) hisseler. Hüküm 16.12: RED. "
                               "2025-01→2026-11 geçmişinde (225 gün, 1.381 olay) beklenen yön tutmadı (ort −10,8 bp): "
                               "ilk 5 kurum net satıcıyken ertesi gün toparlanma yerine zayıflık sürdü. Liste yalnız bilgi; "
                               "karne eski tanımla (net satıcı → toparlanma artı) sürer."}
    else:
        out["notlar"] = {"aciga": "Açığa satış verisi yalnız Claude oturumunda (Fintables MCP) geliyor; bugün için henüz yok."}
    return out


def main(argv: list[str]) -> str:
    yaz = "--yaz" in argv
    gun = argv[argv.index("--gun") + 1] if "--gun" in argv else None
    g = anlik_gunler()
    if not g:
        return "akd30_izleme: anlık gün yok"
    gun = gun or dt.date.today().isoformat()
    hedef = max(x for x in g if x <= gun) if any(x <= gun for x in g) else None
    if not hedef:
        return "akd30_izleme: hedef gün yok"
    satir = guncelle(karne_oku(), hedef)
    iz = izleme(satir, hedef)
    if yaz:
        VERI.mkdir(parents=True, exist_ok=True)
        KARNE.write_text("".join(json.dumps(s, ensure_ascii=False, separators=(",", ":")) + "\n" for s in satir), encoding="utf-8")
        (CIKTI / "izleme.json").write_text(json.dumps(iz, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    kk, ek, ak = kapanis_karne(satir), endeks_karne(satir), aciga_karne(satir)
    return (f"akd30_izleme {hedef}: kapanis {kk['gun']}g n{kk['n']} fz {kk['fazla_bp']} t {kk['t_gun']} {kk['ayni_yon']} | "
            f"endeks3 tetik {ek['tetik']} n {ek['n']} ort1 {ek['ort1_bp']} ort3 {ek['ort3_bp']} | "
            f"aciga {ak['gun']}g n{ak['n']} fz {ak['fazla_bp']} t {ak['t_gun']} {ak['ayni_yon']}" + (" (yazildi)" if yaz else ""))


if __name__ == "__main__":
    try:
        print(main(sys.argv[1:]))
    except Exception as h:  # noqa: BLE001  akşam zinciri durmasın
        print("akd30_izleme HATA", str(h)[:120])
