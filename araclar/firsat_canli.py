"""FIRSAT canli anlik goruntu (10.11.2026): her 2 dk'da bir bugunun dakika serisinden 30 hisse icin akis payi, fiyat-akis ayrismasi, ALGO imzasi,
hisse profili (gunluk calisma) ve KANIT ozeti -> data/raw/akd30_pano/firsat.json (~8 KB) ; akd30_portal ayni POST'ta 'firsat' diye yollar.
Dil: gozlem, emir degil. Kanit cumlesi veri/firsat_dakika.json'dan kurulur (aksam tazelenir; etki ~2 bp << maliyet 20 bp) kart 'ipucu' der; Telegram/alarm yok.
Hesap firsat_dakika ile ayni (ozellik, kons, algo). python firsat_canli.py  (elle calistirir, JSON'u yazar ve ozet basar)
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evren  # noqa: E402
import firsat_dakika as fd  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
CIKTI = KOK / "data/raw/akd30_pano/firsat.json"
SEZON = Path(os.environ.get("ROBOT_KOK", "C:/dev/robot")) / "kayit/sezon/sonuc.json"   # robot sezon defteri: gerçekleşen - beklenti
IYI_SAPMA, IYI_GUN = 20.0, 30   # beklentiyi en az %20 aşan ve son 30 günde açıklanan
_son = {"t": 0.0}
ARALIK = 110  # sn


def _oku(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def kanit_metin(ay: dict, sn: dict, al: dict, r3_p, maliyet: float = 20) -> str:
    """Kanıt cümlesi ölçümden kurulur (23.12: "7/7 günde" elle yazılıydı, 37 gün birikince 27/37 oldu)."""
    son = "Yani: okuma aracı, al-sat kuralı değil."
    if ay.get("ort") is None:
        return "Dakika kanıtı henüz hesaplanmadı. " + son
    bp = ay["ort"] * 1e4
    ayr = "rastgele kaydırmadan ayrışıyor" if (ay.get("perm_p") if ay.get("perm_p") is not None else 1) < 0.05 else "rastgele kaydırmadan ayrışmıyor"
    c = [f"Fiyat-akış ayrışması {ay.get('gun_pozitif')} günde aynı yönde ve {ayr}; ortalama etkisi {bp:.0f} baz puan, gidiş-dönüş maliyet ~{maliyet:.0f}."]
    zayif = [ad for ad, d in (("tek başına akış", sn), ("algo imzası", al)) if d.get("ort") is not None and abs(d["ort"]) * 1e4 < maliyet]
    if zayif:
        c.append(f"{' ve '.join(zayif)} için de sonraki 30 dakikanın ortalaması maliyetin altında.".capitalize())
    if r3_p is not None and r3_p >= 0.05:
        c.append("Günlük AKD sonraki 3 gün için öngörü vermiyor.")
    return " ".join(c + [son])


def kanit_ozet() -> dict:
    d = _oku(AKD / "veri/firsat_dakika.json") or {}
    g = _oku(AKD / "veri/firsat_gunluk.json") or {}
    ay = (d.get("ayrisma") or {}).get("W15_30") or {}
    sn = (d.get("sinama") or {}).get("W15_30") or {}
    al = (d.get("algo") or {}).get("30") or {}
    gs = (g.get("sinama") or {}).get("r3") or {}
    return {
        "gun_dakika": len(d.get("gun") or []),
        "ayrisma": {"n": ay.get("n"), "bp": None if ay.get("ort") is None else round(ay["ort"] * 1e4, 1), "isabet": ay.get("isabet"),
                    "gun": ay.get("gun_pozitif"), "perm_p": ay.get("perm_p")},
        "akis_tek": {"bp": None if sn.get("ort") is None else round(sn["ort"] * 1e4, 1), "perm_p": sn.get("perm_p")},
        "algo": {"n": al.get("n"), "isabet": al.get("isabet")},
        "gunluk_r3_ust_alt_fark_bp": None if gs.get("ust_alt_fark") is None else round(gs["ust_alt_fark"] * 1e4, 0),
        "gunluk_perm_p": gs.get("ust_alt_fark_perm_p"),
        "maliyet_bp": 20,
        "hukum": "ipucu",
        "metin": kanit_metin(ay, sn, al, gs.get("ust_alt_fark_perm_p")),
    }


def profil_ozet() -> dict:
    g = _oku(AKD / "veri/firsat_gunluk.json") or {}
    pr, bi = g.get("profil") or {}, (g.get("bilanco") or {}).get("hisse") or {}
    out = {}
    for h, p in pr.items():
        o = {"vol": p.get("vol_gun"), "aralik": p.get("aralik_ort"), "gap": p.get("gap_ort"), "kalicilik": p.get("akis_kalicilik")}
        b = bi.get(h)
        if b:
            o["bil"] = {"n": b["n"], "mutlak": b["tepki_mutlak"], "yukari": b["yukari_orani"], "son": b.get("son")}
        out[h] = o
    return out


def bugun_bilanco(gun: str) -> set:
    """Tepki gunu = bugun olan BIST30 hisseleri (bilanco_tarih.txt; kapanis sonrasi yayin ertesi gun sayilir)."""
    import pandas as pd
    try:
        import firsat_gunluk as fg
        g = pd.Timestamp(gun)
        tak = fg.seans_takvimi(g - pd.Timedelta(days=10), g + pd.Timedelta(days=10))
        uye = evren.liste(gun)                    # kural BIST30 için donduruldu: takvimde duran eski üye çağrı üretmesin
        return {h for h, _, z in fg.bilanco_olaylar() if h in uye and fg.tepki_gunu(z, tak) == g}
    except Exception:
        return set()


# 17.11 T2_C #17 / ŞEF: canlı gün içi fırsat kuralı GÖLGEYE alındı. Sim +19,4 bp (örnek içi) ama canlı
# defter XU030'a göre −2,8 bp (n72, 4 gün) ve bağımsız backtest −2,5 bp -> iki örnek-dışı sayı da eksi.
# Eşik sertleştirme REDDEDİLDİ (aynı 9 güne daha çok uydurmak olurdu). Üretim + kayıt (firsat_gunici.kaydet)
# 20 güne kadar aynen sürer; yalnız aday kartları ve defter çağrısı susar.
# Yeniden açma kapısı: n_gün >= 20 VE canlı defter ozet.endeks.fazla_bp > +20 bp VE alıcı grubundan ters kurumlar çıkarılmış.
GUNICI_ACIK = False
GUNICI_NEDEN = ("gölge 17.11; HÜKÜM RED 17.12: canlı kayıt 24 gün n386 XU030 fazlası brüt +0,7 bp (tG 0,3), "
                "kayma-net −8,2 bp (tG −3,3); replay −10,8 (olcu_v2v4_canli.py). Kayıt sürer (BLOK/D15 verisi)")


def gunici_oneri(T, D, gun: str) -> dict:
    """Gun ici %0,6 long/short adaylari (donmus kural veri/firsat_gunici_kural.json); oneriler kayda yazilir, OOS karne."""
    try:
        import firsat_gunici as gi
        kural = json.loads(gi.KURAL.read_text(encoding="utf-8"))
        c = gi.canli(T, D, kural)
        gi.kaydet(gun, c, T, D, kural)
        k = _oku(gi.KARNE) or {}
        try:
            c["defter"] = gi.defter(T, D, gun, kural)
            acik = {(x["h"], x["yon"]): x for x in c["defter"]["satir"] if x["gun"] == gun and x["durum"] == "acik"}   # canli listedeki aday zaten acik pozisyonsa etiketle
            for r in c.get("uzun", []) + c.get("kisa", []):
                x = acik.get((r["h"], r["yon"]))
                if x:
                    r["poz"] = {"saat": x["saat"], "no": x.get("no", 1), "yeni": x["saat"] == c.get("saat")}
        except Exception as e:  # noqa: BLE001 - defter hatasi oneri akisini dusurmesin
            c["defter"] = {"hata": str(e)[:80], "ozet": {}, "satir": []}
        c["acik"] = GUNICI_ACIK   # 17.11 T2_C #17: gün içi fırsat kuralı GÖLGE — ekran/Telegram susar, kayıt sürer
        c["neden"] = GUNICI_NEDEN
        c["kanit"] = {"hedef": kural["hedef"], "stop": kural["stop"], "ufuk_dk": kural["ufuk_dk"], "merdiven": kural.get("merdiven"), "surum": kural.get("surum"), "hedef_esnek": kural.get("hedef_esnek"), "kisa_kapali": kural.get("kisa_kapali"), "kurumlar": list(kural.get("kurumlar", {}).values()), "karne": k.get("durum")}
        return c
    except Exception as e:  # noqa: BLE001 - canli akis hicbir kosulda dusmesin
        return {"hata": str(e)[:80], "uzun": [], "kisa": [], "acik": GUNICI_ACIK, "neden": GUNICI_NEDEN}


def iyi_bilanco(gun: str, yol: Path | None = None) -> list[str]:
    """BIST30'da son 30 günde açıklanan, beklentiyi ≥ %20 aşan bilançolar (sapma büyükten). 23.12: liste 10.11'de elle yazılmış
    dosyadan geliyordu, altı hafta sonra hâlâ taze gibi duruyordu. Sezon dışında boş döner, satır çizilmez."""
    import datetime as dt
    b = _oku(yol or SEZON) or {}
    uye, son = evren.liste(gun), dt.date.fromisoformat(gun)
    ls = []
    for h, x in b.items():
        sp, t = (x.get("sapma_yuzde"), x.get("acik_tarih")) if isinstance(x, dict) else (None, None)
        if h not in uye or sp is None or sp < IYI_SAPMA or not t:
            continue
        try:
            yas = (son - dt.date.fromisoformat(str(t)[:10])).days
        except ValueError:
            continue
        if 0 <= yas <= IYI_GUN:
            ls.append((sp, h))
    return [f"{h} +%{sp:.0f}" for sp, h in sorted(ls, reverse=True)]


def izleme(gun: str) -> dict:
    """Cok iyi bilanco izleme listesi + KAP tur calismasi ozeti (yon cagrisi degil)."""
    out: dict = {"iyi": iyi_bilanco(gun)}
    try:
        k = json.loads((AKD / "veri/firsat_kap.json").read_text(encoding="utf-8"))
        out["kap"] = {"olay": k.get("olay"), "cagri": [g for g, v in k.get("gruplar", {}).items() if any(w.get("hukum") == "CAGRI ADAYI" for w in v.get("pencere", {}).values())]}
    except (OSError, ValueError):
        pass
    return out


def yon_cagri(liste: list, gun: str) -> dict:
    """UC DURUM: UZUN / KISA / POZISYONSUZ. Varsayilan POZISYONSUZ; yalniz donmus kuralin tetigi (bilanco tepki gunu -> KISA egilim) bu durumu degistirir.
    Dakika ayrisma/algo maliyeti asmadigi icin tek basina yon vermez (kanit: veri/firsat_yon.json)."""
    kural = _oku(AKD / "veri/firsat_kural.json") or {}
    yon = _oku(AKD / "veri/firsat_yon.json") or {}
    bil = bugun_bilanco(gun)
    pen = ((yon.get("takvim") or {}).get("pencere") or {}).get("ic") or {}
    k = next((x for x in kural.get("kurallar", []) if x.get("id") == "K_BILANCO_IC_KISA"), {})
    cagri = []
    for h in sorted(bil):
        cagri.append({"h": h, "durum": "KISA", "kural": "K_BILANCO_IC_KISA", "guven": "orta-yuksek",
                      "c": (f"Bilanço tepki günü: 216 olayda açılıştan kapanışa ortalama {(pen.get('ort') or 0) * 100:+.2f}% (sepete göre), 9/9 çeyrekte negatif. "
                            f"Eğilim kısa; ortalama net ~%{(((yon.get('takvim') or {}).get('bacak') or {}).get('tepki_ic_kisa_net') or 0) * 100:.2f} (maliyet düşülmüş). "
                            "Hisseye sahipsen: satış/kal-flat için argüman; açığa satış kuralları (BIST) ve izin sende.")})
    dk = yon.get("dakika") or {}
    return {"varsayilan": "POZISYONSUZ", "cagri": cagri, "kural_dondurma": kural.get("dondurma"), "kural_durum": k.get("durum"),
            "dakika": {"uzun_net_bp": None if dk.get("uzun_net") is None else round(dk["uzun_net"] * 1e4, 1),
                       "kisa_net_bp": None if dk.get("kisa_net") is None else round(dk["kisa_net"] * 1e4, 1)},
            "metin": ("Çoğu zaman en doğru durum POZISYONSUZ: dakika akış/ayrışma sinyalleri maliyeti (~20 bp) aşmıyor. "
                      "Yön yalnız önkayıtlı bilanço-tepki kuralı tetiklenince gelir; sonuçlar çeyrek dışı (OOS) karnede puanlanır.")}


def tur(zorla: bool = False) -> str:
    if not zorla and time.time() - _son["t"] < ARALIK:
        return "firsat -"
    t0 = time.time()
    gun = max(fd.gunler(), default=None)
    if not gun:
        return "firsat gun yok"
    T, D = fd.gun_yukle(gun)
    if len(D) < 10:
        return "firsat veri az"
    i = len(T) - 1
    satir = {}
    for h, v in D.items():
        o15, o30 = fd.ozellik(v["net"], v["hacim"], i, 15), fd.ozellik(v["net"], v["hacim"], i, 30)
        if o15 is None:
            continue
        fa = v["fiyat"]
        gp = fa[i] / fa[i - 15] - 1 if not np.isnan(fa[i - 15]) and not np.isnan(fa[i]) else np.nan
        satir[h] = {"k15": o15[0], "k30": None if o30 is None else o30[0], "gp": gp, "algo": o15[1], "fiyat": float(fa[i])}
    if not satir:
        return "firsat satir yok"
    k = np.array([s["k15"] for s in satir.values()]); g = np.array([s["gp"] if np.isfinite(s["gp"]) else 0.0 for s in satir.values()])
    z = lambda a: (a - a.mean()) / (a.std() or 1)
    ayr = z(k) - z(g)
    pr = profil_ozet()
    saat = f"{int(T[i]) // 60:02d}:{int(T[i]) % 60:02d}"
    liste = []
    for (h, s), a in zip(satir.items(), ayr):
        r = {"h": h, "k15": round(float(s["k15"]), 3), "k30": None if s["k30"] is None else round(float(s["k30"]), 3),
             "gp": None if not np.isfinite(s["gp"]) else round(float(s["gp"]) * 100, 2), "ayr": round(float(a), 2), "f": s["fiyat"]}
        if s["algo"]:
            kur, oran, pay, yon = s["algo"]
            r["algo"] = {"k": kur, "yon": int(yon), "pay": round(float(pay), 3), "oran": round(float(oran), 2)}
        if h in pr:
            r["p"] = pr[h]
        liste.append(r)
    liste.sort(key=lambda r: -abs(r["ayr"]))
    # okuma cumleleri (gozlem dili): ayrisma |z|>=1.5 ya da algo; en cok 8
    notlar = []
    for r in liste:
        c = []
        if abs(r["ayr"]) >= 1.5:
            if r["ayr"] > 0:
                c.append(f"son 15 dk net akış hacme oranla {r['k15'] * 100:+.0f}% (alım), fiyat {r['gp']:+.2f}%: alıcı fiyatı henüz taşımadı (emilim / ayrışma)" if r["gp"] is not None else "akış alım yönünde, fiyat geride")
            else:
                c.append(f"son 15 dk net akış hacme oranla {r['k15'] * 100:+.0f}%, fiyat {r['gp']:+.2f}%: fiyat akıştan fazla gitti (öne geçmiş / dağıtım şüphesi)" if r["gp"] is not None else "fiyat akıştan önde")
        if r.get("algo"):
            a = r["algo"]
            c.append(f"{a['k']} son 15 dk'dır düzenli {'alıyor' if a['yon'] > 0 else 'satıyor'} (dakikaların %{a['oran'] * 100:.0f}'inde aynı yön, hacmin %{a['pay'] * 100:.0f}'i) - algo imzası")
        if c:
            notlar.append({"h": r["h"], "ayr": r["ayr"], "c": " · ".join(c)})
    veri = {"gun": gun, "saat": saat, "n": len(liste), "kanit": kanit_ozet(), "yon": yon_cagri(liste, gun), "izleme": izleme(gun), "gunici": gunici_oneri(T, D, gun), "liste": liste, "notlar": notlar[:8],
            "sozluk": {"k15": "son 15 dk: (ilk 5 alıcı net TL − ilk 5 satıcı net TL) / hisse işlem TL", "ayr": "akış z − fiyat z (30 hisse kesiti); + = akış fiyattan güçlü",
                       "algo": "tek kurumun 15 dk'da ≥%70 dakikada aynı yönde, ≥%8 hacim payıyla birikmesi"}}
    CIKTI.parent.mkdir(parents=True, exist_ok=True)
    CIKTI.write_text(json.dumps(veri, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    _son["t"] = time.time()
    return f"firsat {saat} not={len(notlar)} {time.time() - t0:.1f}sn"


if __name__ == "__main__":
    print(tur(True))
    d = _oku(CIKTI) or {}
    for n in d.get("notlar", []):
        print(n["h"], n["ayr"], n["c"])
    print(CIKTI.stat().st_size, "bayt")
