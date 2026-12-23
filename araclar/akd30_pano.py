"""BIST30 AKD panosu veri üretici: son N işlem günü, hisse başına günlük ilk 5 alıcı/satıcı (TL).

Kaynak: data/raw/akd/<KOD>_akd_*.json (akşam çekimi; aynı gün için en çok satırlı dosya alınır),
eksik günler C:/dev/akd-backtest/veri/akd_tum.csv'den (14 hisse, 2024-10 → 2026-10-28) doldurulur.
Net TL = net lot × kurumun o günkü ortalama işlem fiyatı (işlem TL / işlem lot); işlem yoksa maliyet.
Fiyat: C:/dev/akd30/araclar/akd30_fiyat.json (Fintables MCP günlük kapanış; Claude oturumu yazar).
Çıktı: data/raw/akd30_pano/*.json (pano veri setleri).

Kullanım: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_pano.py [GUN_SAYISI=10]
"""
from __future__ import annotations

import csv
import glob
import json
import sys
from collections import defaultdict
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
sys.path.insert(0, str(KOK))
from takas_radar.kurum_adi import kisa_ad, kisa_ad30  # noqa: E402

try:
    import evren  # noqa: E402  A20: BIST30 tek kaynak (araclar/evren.py)
except ModuleNotFoundError:   # dosya yoluyla yüklenince araclar/ sys.path'te olmayabilir
    sys.path.insert(0, str(Path(__file__).resolve().parent)); import evren  # noqa: E402,E702
import hak_orani as hak  # noqa: E402

BIST30 = list(evren.BIST30)
AKD_TUM = Path("C:/dev/akd-backtest/veri/akd_tum.csv")
CIKTI = KOK / "data/raw/akd30_pano"
ANA = ["MLB", "GRM", "YKR", "IYM", "ZRY", "AKM"]   # backtestte sınanan kurumlar


def ad(kod: str) -> str:
    return kisa_ad30(kod)


def yukle() -> dict[str, dict[str, list]]:
    """hisse -> gün -> satırlar [kurum, net_lot, maliyet, islem_lot, islem_tl]."""
    veri: dict[str, dict[str, list]] = defaultdict(dict)
    for k in BIST30:
        for f in sorted(glob.glob(str(KOK / f"data/raw/akd/{k}_akd_*.json"))):
            for gun, satir in json.load(open(f, encoding="utf-8"))["gunler"].items():
                if len(satir) > len(veri[k].get(gun, [])):
                    veri[k][gun] = satir
    tum: dict[tuple, list] = defaultdict(list)
    with open(AKD_TUM, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["hisse"] in BIST30 and r["tarih"] >= "2026-09-01":
                tum[(r["hisse"], r["tarih"])].append(
                    [r["kurum"], float(r["net_lot"]), float(r["maliyet"] or 0) or None, float(r["islem_lot"]), float(r["islem_tl"])])
    for (k, gun), satir in tum.items():
        if gun not in veri[k]:
            veri[k][gun] = satir
    for k in BIST30:   # tur6 (05.11): akşam çekimi eksikse canlı döngünün gün sonu kaydı (04.11'de 3 hissede birebir aynı)
        for gun, satir in canli_gun_sonu(k).items():
            if gun not in veri[k]:
                veri[k][gun] = satir
    return veri


def canli_gun_sonu(k: str, kok: Path | None = None) -> dict[str, list]:
    """anlik/<gun>/hisse_<k>.json (akd30_canli, 18:10 sonrası okuma) -> {gun: [kurum, net_lot, maliyet, islem_lot, islem_tl]}."""
    out: dict[str, list] = {}
    for f in sorted(glob.glob(str((kok or KOK) / f"data/raw/anlik/*/hisse_{k}.json"))):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        gun, okuma = d.get("veri_gunu"), str(d.get("okuma") or "")
        if not gun or okuma[:10] != gun or okuma[11:16] < "18:10" or not d.get("satirlar"):
            continue
        out[gun] = [[r["kurum"], r["net_lot"], r.get("net_mal"), (r["hacim"] / r["mal"]) if r.get("mal") else 0, r.get("hacim") or 0]
                    for r in d["satirlar"]]
    return out


def bugunku_olcek(veri: dict, fiyat: dict, kodlar, gunler: list[str]) -> dict[tuple, float | None]:
    """24.12.2026: eski günlerin lotu ve kapanışı son günün pay adedine çevrilir (bedelsiz; yerinde). Döner: {(hisse, gün): günlük değişim %};
    taban kaynağın düzeltilmiş önceki kapanışıdır, temettü ve bölünme günü sahte düşüş yazmaz (TCELL 09.12: −6,56 yerine −1,74)."""
    son, deg = gunler[-1], {}
    for k in kodlar:
        fk = fiyat.get(k) or {}
        for a, g in zip(gunler, gunler[1:]):
            deg[(k, g)] = round((fk[g] / (fk[a] * hak.oran(k, g)) - 1) * 100, 2) if fk.get(a) and fk.get(g) else None
        for g in gunler:
            lk, fo = hak.lot_kat(k, g, son), hak.olcek(k, g, son)
            if lk != 1 and veri.get(k, {}).get(g):
                veri[k][g] = [hak.akd_satir(s, lk) for s in veri[k][g]]
            if fo != 1 and fk.get(g):
                fk[g] = round(fk[g] * fo, 4)
    return deg


def net_tl(s) -> float:
    kurum, net, mal, ilot, itl = s
    fiyat = itl / ilot if ilot else (mal or 0)
    return net * fiyat


def _yuvarla(m: float) -> float:
    return round(m, 2) if abs(m) >= 10 else round(m, 3)


def maliyet_hesap(gunluk: dict[str, list], gunler: list[str], fiyat_k: dict, n: int = 3, kapi: float = 0.2) -> list[dict]:
    """tur6 (05.11) kurum maliyet çizgisi: pencerede kümülatif net TL / net lot = kurumun ortalama alış (net alıcı) ya da satış (net satıcı).

    gunluk: gün -> ham AKD satırları [kurum, net_lot, maliyet, islem_lot, islem_tl]. 10 günlük net TL'ye göre ilk n alıcı + ilk n satıcı.
    Kapı: |Σ net lot| < kapi × Σ |günlük net lot| (alıp satmış, yön tutarsız) ya da maliyet pencerenin kapanış bandı dışında
    (0,95 × en düşük … 1,05 × en yüksek; kârlı alım-satım netleşince "maliyet" anlamsızlaşır, örn. 05.11 PGSUS BofA 108 < dip 115) → maliyet null + karisik.
    seri yalnız her tarafın 1. kurumuna (sayfa grafiği onu çizer; dosya boyutu): [[gun, o güne kadarki kümülatif maliyet | null], ...].
    """
    lot: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    tlg: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for g in gunler:
        for s in gunluk.get(g) or []:
            lot[s[0]][g] += float(s[1])
            tlg[s[0]][g] += net_tl(s)
    kap = [float(fiyat_k[g]) for g in gunler if fiyat_k.get(g)]
    son_kap = next((float(fiyat_k[g]) for g in reversed(gunler) if fiyat_k.get(g)), None)
    lo, hi = (min(kap) * 0.95, max(kap) * 1.05) if kap else (0.0, float("inf"))

    def gecerli(L: float, T: float, A: float, yon: float) -> float | None:
        if not L or (L > 0) != (yon > 0) or abs(L) < kapi * A:
            return None
        m = T / L
        return m if lo <= m <= hi else None

    top = {k: sum(v.values()) for k, v in tlg.items()}
    alici = sorted([k for k, v in top.items() if v > 0], key=lambda k: -top[k])[:n]
    satici = sorted([k for k, v in top.items() if v < 0], key=lambda k: top[k])[:n]
    out = []
    for taraf, liste in (("alici", alici), ("satici", satici)):
        for i, k in enumerate(liste, 1):
            L, T, A = sum(lot[k].values()), top[k], sum(abs(v) for v in lot[k].values())
            m = gecerli(L, T, A, L)
            r = {"taraf": taraf, "sira": i, "kurum": k, "net_lot": round(L), "net_tl": round(T),
                 "maliyet": _yuvarla(m) if m is not None else None, "son_kapanis": son_kap,
                 "uzaklik_pct": round((son_kap / m - 1) * 100, 2) if m and son_kap else None}
            if m is None:
                r["karisik"] = True
            elif i == 1:
                seri, cl, ct, ca = [], 0.0, 0.0, 0.0
                for g in gunler:
                    cl += lot[k].get(g, 0.0); ct += tlg[k].get(g, 0.0); ca += abs(lot[k].get(g, 0.0))
                    mg = gecerli(cl, ct, ca, L)
                    seri.append([g, _yuvarla(mg) if mg is not None else None])
                r["seri"] = seri
            out.append(r)
    return out


def main(n_gun: int = 10) -> None:
    veri = yukle()
    fiyat = json.load(open(AKD / "araclar/akd30_fiyat.json", encoding="utf-8"))
    tum_gunler = sorted({g for k in BIST30 for g in veri[k]} & set(fiyat["XU030"]))
    gunler = tum_gunler[-n_gun:]
    onceki = {g: tum_gunler[tum_gunler.index(g) - 1] for g in gunler}
    degisim = bugunku_olcek(veri, fiyat, BIST30, sorted({onceki[gunler[0]], *gunler}))

    akd, ozet, donem, sinyal = [], [], [], []
    kurum_top: dict[str, float] = defaultdict(float)
    kurum_gun: dict[tuple, float] = defaultdict(float)
    for k in BIST30:
        dsum: dict[str, float] = defaultdict(float)
        for g in gunler:
            f1, deg = fiyat[k].get(g), degisim.get((k, g))
            satir = veri[k].get(g)
            if not satir:
                ozet.append({"hisse": k, "gun": g, "kapanis": f1, "degisim": deg, "hacim_tl": None, "veri": "yok"})
                continue
            tl = [(s[0], net_tl(s), s) for s in satir]
            hacim = sum(s[4] for s in satir) / 2
            ozet.append({"hisse": k, "gun": g, "kapanis": f1, "degisim": deg, "hacim_tl": round(hacim), "veri": "var"})
            for kod, v, _ in tl:
                dsum[kod] += v
                kurum_top[kod] += v
                kurum_gun[(kod, g)] += v
            alici = sorted([t for t in tl if t[1] > 0], key=lambda t: -t[1])[:5]
            satici = sorted([t for t in tl if t[1] < 0], key=lambda t: t[1])[:5]
            for taraf, liste in (("alici", alici), ("satici", satici)):
                for i, (kod, v, s) in enumerate(liste, 1):
                    akd.append({"hisse": k, "gun": g, "taraf": taraf, "sira": i, "kurum": kod, "kurum_adi": ad(kod),
                                "net_tl": round(v), "net_lot": round(s[1]), "pay": round(abs(v) / hacim * 100, 1) if hacim else None})
            # Backtest desenleri (tanımlar akd-backtest RAPOR/RAPOR_TUR2; burada yaklaşık, canlı işaret)
            net = {kod: v for kod, v, _ in tl}
            sat_sira = [t[0] for t in satici]
            al_sira = [t[0] for t in alici]
            if "MLB" in al_sira[:3] and "GRM" in sat_sira[:3]:
                sinyal.append({"hisse": k, "gun": g, "sinyal": "BofA ilk 3 alıcıda + Garanti ilk 3 satıcıda", "duzey": "B",
                               "aciklama": "Tur 2'nin tek EVET'i olan rol skorunun (BF-01L) yönü; skorun kendisi 60 günlük z ile hesaplanır, bu işaret onun kaba hali."})
            if sat_sira[:2].count("GRM") and abs(net["GRM"]) / hacim >= 0.05:
                sinyal.append({"hisse": k, "gun": g, "sinyal": "Garanti olağandışı büyük satıcı", "duzey": "B",
                               "aciklama": "Tur 1 adayı (GRM satıcı D5): ertesi seans önce +%1 olasılığı 0,61 / baz 0,50. Satış sonrası toparlanma yönü, kanıt değil."})
            if al_sira[:2].count("GRM") and abs(net["GRM"]) / hacim >= 0.05:
                sinyal.append({"hisse": k, "gun": g, "sinyal": "Garanti olağandışı büyük alıcı", "duzey": "C",
                               "aciklama": "Tur 1 aynası (GRM alıcı D5): keşifte ertesi seans aşağı eğilim, kilitte sınanmadı. Ters gösterge fikri kısa vadede tutarlı ama güçsüz."})
            if net.get("MLB", 0) > 0 and al_sira[:1] == ["MLB"] and deg is not None and deg > 0:
                sinyal.append({"hisse": k, "gun": g, "sinyal": "Yükselen günde BofA en büyük alıcı", "duzey": "bilgi",
                               "aciklama": "Tur 3 R3: ertesi açılış ortalama +0,43 puan ama AKD kapanıştan sonra yayınlandığı için işlem yapılamaz; ertesi gün avantajı yok."})
        for taraf, srt in (("alici", lambda t: -t[1]), ("satici", lambda t: t[1])):
            liste = sorted([t for t in dsum.items() if (t[1] > 0) == (taraf == "alici") and t[1] != 0], key=srt)[:5]
            for i, (kod, v) in enumerate(liste, 1):
                donem.append({"hisse": k, "taraf": taraf, "sira": i, "kurum": kod, "kurum_adi": ad(kod), "net_tl": round(v)})

    kurum_rows = []
    for kod, v in sorted(kurum_top.items(), key=lambda t: t[1]):
        kurum_rows.append({"kurum": kod, "kurum_adi": ad(kod), "net_tl": round(v)})
    kurum_rows = kurum_rows[:8] + kurum_rows[-8:]
    ana_gun = [{"kurum": kod, "kurum_adi": ad(kod), "gun": g, "net_tl": round(kurum_gun[(kod, g)])} for kod in ANA for g in gunler]
    xu = [{"gun": g, "kapanis": fiyat["XU030"][g], "degisim": round((fiyat["XU030"][g] / fiyat["XU030"][onceki[g]] - 1) * 100, 2)} for g in gunler]
    # tur6: sayfa gün başlığındaki "XU030 %" bunu gun_ozet'teki XU030 satırlarından okur (akd30.js xuGun); önce elle ekleniyordu
    ozet += [{"hisse": "XU030", "gun": r["gun"], "kapanis": r["kapanis"], "degisim": r["degisim"], "hacim_tl": None, "veri": "endeks"} for r in xu]

    # tur6: kurum maliyet çizgisi. taraf/sira dosyaya yazılmaz (boyut ≤ 40 KB): sıra dizideki sıra, taraf net_lot işareti
    maliyet = [{"hisse": k, "kurum_adi": ad(r["kurum"]), **{a: b for a, b in r.items() if a not in ("taraf", "sira") and not (a == "uzaklik_pct" and b is None)}}
               for k in BIST30 for r in maliyet_hesap(veri[k], gunler, fiyat.get(k, {}))]

    CIKTI.mkdir(parents=True, exist_ok=True)
    for ad_, rows in (("akd", akd), ("gun_ozet", ozet), ("donem", donem), ("kurum_bist30", kurum_rows),
                      ("ana_kurum_gun", ana_gun), ("sinyal", sinyal), ("xu030", xu), ("maliyet", maliyet)):
        (CIKTI / f"{ad_}.json").write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(ad_, len(rows))
    # 17.12 (Bilal: "B16 ve B06 rozetini yalnız olgu yap"): yeni oyuncu + takas teyidi OLGU satırları, sinyal değil
    # (akd30_olgu.py; sinyal.json'a girmez). Hata pano'yu durdurmaz; eski olgu.json yerinde kalır.
    try:
        import akd30_olgu
        olgu = akd30_olgu.uret(gunler, BIST30, sorted(fiyat["XU030"]))
        (CIKTI / "olgu.json").write_text(json.dumps(olgu, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print("olgu", len(olgu))
    except Exception as e:  # noqa: BLE001
        print("olgu HATA", type(e).__name__, str(e)[:200])
    # 23.12 (4x15 B1-B4): hisse panelinin üç satırı (Akış · Teknik · Piyasa) + izlenen birleşimlerin ileri kaydı. Hata panoyu durdurmaz.
    try:
        import subprocess   # ayrı süreç: sorgu yapan modül canlı döngünün bağımlılık zincirine girmesin
        c = subprocess.run([sys.executable, str(AKD / "araclar/akd30_birlesik.py"), gunler[-1], "--yaz"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        print((c.stdout.strip() or "birlesik HATA " + c.stderr.strip()[-200:]))
    except Exception as e:  # noqa: BLE001
        print("birlesik HATA", type(e).__name__, str(e)[:200])
    eksik =[(r["hisse"], r["gun"]) for r in ozet if r["veri"] == "yok"]
    print("gunler", gunler[0], "->", gunler[-1], "| eksik hisse-gun", len(eksik), eksik)
    print("sinyal ozet", [(s["hisse"], s["gun"], s["sinyal"]) for s in sinyal if s["gun"] == gunler[-1]])


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 10)
