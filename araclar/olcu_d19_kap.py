"""D19 ölçüsü (16.12.2026, GELISIM_4x20 D19): G1 (kitap) ve F1T (sinyal) olaylarını KAP haberli / habersiz / hak kullanım
günü kovalarına ayırır, kova başına gün portföyü brüt bp ve tG basar, "yalnız habersiz" karnenin tüm karneden farkını ölçer.
EK ölçü: canlıya bağlı değil, hiçbir dosya yazmaz; karne_olcu.py'yi import eder (salt okur).

Tanımlar
- Sinyal anı t = gün + m dakika (olayın "an" dakikasının BAŞI, İstanbul saati). Giriş m+1'de (karne_olcu._yol_gunici).
- Haberli (ana tanım): aynı hisse, KAP sınıfı ODA (özel durum açıklaması), tek sembollü (kodlar = [hisse]),
  yayın zamanı t − 24 saat ≤ zaman < t (KESİN küçük: sinyal dakikası içinde yayınlanan "sonra" sayılır, K2 sızıntısı yok).
  Çok sembollü bildirimler (endeks, borsa geneli, toplu) ve DKB (devre kesici, borsa duyurusu) haber sayılmaz.
  Duyarlılık: içerik = ODA eksi rutin konular (RUTIN: geri alım, borçlanma aracı, kurumsal yönetim formları...);
  dar = yalnız "Özel Durum Açıklaması (Genel)"; geniş = ODA + FR (finansal rapor).
- Hak kullanım günü: (hisse, gün) nakit temettü ya da sermaye artırımı (bedelsiz/bedelli) hak kullanım günü. Önceliklidir.
- Kapsam yok: 24 saatlik pencerenin değdiği bir takvim gününün KAP dosyası yoksa (haberli/habersiz denemez, karşılaştırma dışı).
  Kısmi: pencere, son kaydı 21:00'den önce biten bir önceki İŞ GÜNÜNE uzanıyorsa (etiketlenir, ayrıca sayılır;
  hafta sonu dosyaları tam kabul edilir).

Kaynaklar: takas-analiz/data/raw/kap/<gün>.json (akşam 20:30 çekimi; zaman İstanbul saati), PORTAL takvim/temettu.json
(yalnız okunur) + HAK_MCP (Fintables MCP veri_sorgula, 16.12.2026). Olaylar: karne_olcu.kitap_olaylari / sinyal_olaylari.

Komut: python araclar/olcu_d19_kap.py
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import karne_olcu as ko  # noqa: E402

KAP_DIR = ko.RAW / "kap"
PORTAL_TEMETTU = Path("C:/dev/PORTAL/public/arsiv/takvim/temettu.json")
PENCERE = dt.timedelta(hours=24)
SEANS_AC, SEANS_KAP = dt.time(10, 0), dt.time(18, 10)
TAM_KAPSAM_SAATI = dt.time(21, 0)
KUCUK_N = 10  # kova < 10 olay: hüküm yok, yalnız sayı

# Fintables MCP veri_sorgula, 16.12.2026: hisse_senedi_temettuler + hisse_senedi_sermaye_artirimlari,
# tarih_europe_istanbul 30.10-16.12.2026 arası, 31 satır (LIMIT altında, tam liste).
HAK_MCP = {
    ("DESA", "2026-10-30"): "temettü", ("MERCN", "2026-11-02"): "bedelsiz", ("LIDER", "2026-11-06"): "temettü",
    ("GOKNR", "2026-11-09"): "temettü", ("KBORU", "2026-11-10"): "temettü", ("FLAP", "2026-11-11"): "temettü",
    ("MGROS", "2026-11-11"): "temettü", ("ETILR", "2026-11-13"): "temettü", ("GIPTA", "2026-11-17"): "temettü",
    ("DURKN", "2026-11-18"): "temettü", ("FLAP", "2026-11-23"): "bedelsiz", ("ASELS", "2026-11-24"): "temettü",
    ("ELITE", "2026-11-25"): "temettü", ("GLYHO", "2026-11-25"): "temettü", ("OFSYM", "2026-11-25"): "temettü",
    ("SDTTR", "2026-11-25"): "temettü", ("FROTO", "2026-11-26"): "temettü", ("PKART", "2026-11-27"): "bedelsiz",
    ("DESA", "2026-11-30"): "temettü", ("OYAKC", "2026-12-07"): "temettü", ("SUMAS", "2026-12-07"): "temettü",
    ("TCELL", "2026-12-09"): "temettü", ("BUCIM", "2026-12-10"): "bedelsiz+bedelli", ("ONCSM", "2026-12-10"): "bedelsiz",
    ("PSDTC", "2026-12-10"): "bedelsiz", ("HLGYO", "2026-12-11"): "bedelsiz", ("BVSAN", "2026-12-15"): "temettü",
    ("EBEBK", "2026-12-15"): "temettü", ("YIGIT", "2026-12-15"): "temettü", ("BIMAS", "2026-12-16"): "temettü",
    ("NTHOL", "2026-12-16"): "temettü",
}

# ODA sınıfında rutin (fiyat haberi taşımayan, takvimli/biçimsel) konular: "içerik" tanımı bunları dışlar.
RUTIN = {
    "Payların Geri Alınmasına İlişkin Bildirim", "Pay Dışında Sermaye Piyasası Aracı İşlemlerine İlişkin Bildirim (Faiz İçeren)",
    "Pay Dışında Sermaye Piyasası Aracı İşlemlerine İlişkin Bildirim (Faizsiz)", "Yönetim Kurulu Komiteleri",
    "Kurumsal Yönetim İlkelerine Uyum Derecelendirmesi", "Piyasa Yapıcılığı Kapsamında Gerçekleştirilen İşlemler Bildirimi",
    "Likidite Sağlayıcılık Kapsamındaki İşlemler", "İhraç Tavanına İlişkin Bildirim", "Şirket Genel Bilgi Formu",
    "Borçlanma Araçları, Yatırım Fonları ve Varant İtfa/Kupon/Getiri/ Nakdi Uzlaşı Ödeme İşlemleri",
}

TANIM = {
    "ana": lambda r: len(r["kodlar"]) == 1 and r.get("sinif") == "ODA",
    "icerik": lambda r: len(r["kodlar"]) == 1 and r.get("sinif") == "ODA" and r.get("konu") not in RUTIN
    and not str(r.get("konu", "")).startswith("Kurumsal Yönetim Bilgi Formu"),
    "dar": lambda r: len(r["kodlar"]) == 1 and r.get("konu") == "Özel Durum Açıklaması (Genel)",
    "genis": lambda r: len(r["kodlar"]) == 1 and r.get("sinif") in ("ODA", "FR"),
}


# ---------------------------------------------------------------- veri
def kap_yukle() -> tuple[list[dict], dict[str, dt.datetime | None]]:
    """Tekil bildirimler (no ile) + {gün: o günün dosyasındaki son kayıt zamanı}."""
    tek: dict = {}
    kapsam: dict[str, dt.datetime | None] = {}
    for p in sorted(KAP_DIR.glob("20*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        zs = []
        for x in d if isinstance(d, list) else []:
            try:
                t = dt.datetime.strptime(x["zaman"], "%d.%m.%Y %H:%M:%S")
            except (KeyError, ValueError):
                continue
            zs.append(t)
            tek.setdefault(x.get("no") or (x["zaman"], tuple(x.get("kodlar") or []), x.get("konu")),
                           {**x, "kodlar": list(x.get("kodlar") or []), "t": t})
        kapsam[p.stem] = max(zs) if zs else None
    return list(tek.values()), kapsam


def hak_yukle() -> dict[tuple[str, str], str]:
    h = dict(HAK_MCP)
    try:
        for r in json.loads(PORTAL_TEMETTU.read_text(encoding="utf-8")).get("temettu") or []:
            h.setdefault((r["k"], r["t"]), "temettü (PORTAL)")
    except (OSError, ValueError, KeyError):
        pass
    return h


# ---------------------------------------------------------------- etiket
def _an(o: dict) -> dt.datetime:
    return dt.datetime.fromisoformat(o["gun"]) + dt.timedelta(minutes=int(o["m"]))


def kapsam_durumu(t: dt.datetime, kapsam: dict) -> str:
    durum, d = "tam", (t - PENCERE).date()
    while d <= t.date():
        son = kapsam.get(d.isoformat())
        if son is None:
            return "yok"
        if d < t.date() and d.weekday() < 5 and son.time() < TAM_KAPSAM_SAATI:  # iş günü akşamı 20:30 çekimiyle kesik
            durum = "kismi"
        d += dt.timedelta(days=1)
    return durum


def kategori(r_t: dt.datetime, t: dt.datetime) -> str:
    if r_t.date() == t.date() and SEANS_AC <= r_t.time() < SEANS_KAP:
        return "aynı gün seans içi (sinyalden önce)"
    if SEANS_AC <= r_t.time() < SEANS_KAP:
        return "önceki gün seans içi"
    return "seans dışı (akşam/gece/sabah)"


def etiketle(olay: list[dict], idx: dict, kapsam: dict, hak: dict) -> None:
    for o in olay:
        t = _an(o)
        o["_t"], o["_kapsam"] = t, kapsam_durumu(t, kapsam)
        o["_hak"] = hak.get((o["hs"], o["gun"]))
        aday = idx.get(o["hs"], [])
        for ad, f in TANIM.items():
            o[f"_once_{ad}"] = [r for r in aday if t - PENCERE <= r["t"] < t and f(r)]
            o[f"_sonra_{ad}"] = [r for r in aday if r["t"] >= t and r["t"].date() == t.date() and f(r)]
            if o["_hak"]:
                o[f"_kova_{ad}"] = "hak"
            elif o["_kapsam"] == "yok":
                o[f"_kova_{ad}"] = "kapsam_yok"
            else:
                o[f"_kova_{ad}"] = "haberli" if o[f"_once_{ad}"] else "habersiz"


# ---------------------------------------------------------------- ölçü
def ozet(olay: list[dict]) -> dict:
    gp, gh = ko.gun_portfoyu(olay, "fz"), ko.gun_portfoyu(olay, "ham")
    x, xh = list(gp.values()), list(gh.values())
    return {"n": len(olay), "gun": len(gp), "brut": float(np.mean(x)) if x else None, "tG": ko.t_ort(x),
            "olay": float(np.mean([o["fz"] for o in olay])) if olay else None,
            "ham": float(np.mean(xh)) if xh else None, "tGham": ko.t_ort(xh)}


def _f(v, n=1) -> str:
    return "—" if v is None else f"{v:+.{n}f}"


def satir(ad: str, s: dict) -> str:
    not_ = "küçük n, hüküm yok" if s["n"] < KUCUK_N else ""
    return (f"| {ad} | {s['n']} | {s['gun']} | {_f(s['brut'])} | {_f(s['tG'], 2)} | {_f(s['olay'])} | "
            f"{_f(s['ham'])} | {_f(s['tGham'], 2)} | {not_} |")


BASLIK = ("| kova | n | gün | brüt bp (gün port., XU030 fazlası) | tG | olay ort. | ham bp | tG ham | not |\n"
          "|---|---|---|---|---|---|---|---|---|")


def main() -> int:
    S, sab = ko.sozlesme(), ko.kitap_sabitleri()
    kap, kapsam = kap_yukle()
    hak = hak_yukle()
    idx: dict[str, list] = {}
    for r in kap:
        for k in r["kodlar"]:
            idx.setdefault(k, []).append(r)

    K = ko.kitap_olaylari(sab, S)
    kartlar = {"G1 tüm": K["G1"], "G1 >18.11": [o for o in K["G1"] if o["gun"] > "2026-11-18"]}
    rep = ko.sinyal_olaylari(ko.REPLAY, "replay", sab, S).get("F1T replay", [])
    can = ko.sinyal_olaylari(ko.KAYIT, "canlı", sab, S).get("F1T canlı", [])
    kartlar |= {"F1T replay": rep, "F1T canlı": can, "F1T birleşik": rep + can}
    hepsi = {id(o): o for r in kartlar.values() for o in r}
    etiketle(list(hepsi.values()), idx, kapsam, hak)

    # ---- kapsam
    gunler = sorted(kapsam)
    tum_g = [o["gun"] for o in hepsi.values()]
    olay_hs = {o["hs"] for o in hepsi.values()}
    pen0, pen1 = min(tum_g), max(tum_g)
    eksik = [d.isoformat() for d in (dt.date.fromisoformat(gunler[0]) + dt.timedelta(n)
             for n in range((dt.date.fromisoformat(gunler[-1]) - dt.date.fromisoformat(gunler[0])).days + 1))
             if d.isoformat() not in kapsam and d.weekday() < 5]
    erken = [g for g in gunler if kapsam[g] and kapsam[g].time() < TAM_KAPSAM_SAATI and dt.date.fromisoformat(g).weekday() < 5]
    ici = [r for r in kap if pen0 <= r["t"].date().isoformat() <= pen1 or r["t"].date().isoformat() == "2026-11-01"]
    print("## Kapsam")
    print(f"- KAP dosyası: {len(gunler)} gün, {gunler[0]} → {gunler[-1]}; tekil bildirim {len(kap)}; "
          f"sınıf {dict(Counter(r.get('sinif') for r in kap).most_common())}")
    print(f"- Eksik iş günü dosyası: {eksik or 'yok'}; son kaydı 21:00 öncesi iş günleri: "
          f"{[(g, kapsam[g].strftime('%H:%M')) for g in erken]}")
    a = TANIM["ana"]
    print(f"- Olay aralığı {pen0} → {pen1}, {len(olay_hs)} hisse. Bu hisselerde aralıkta (±1 gün) bildirim: "
          f"{sum(1 for r in ici if set(r['kodlar']) & olay_hs)}; tek sembollü ODA: "
          f"{sum(1 for r in ici if a(r) and r['kodlar'][0] in olay_hs)}; çok sembollü (sayılmaz): "
          f"{sum(1 for r in ici if len(r['kodlar']) > 1 and set(r['kodlar']) & olay_hs)}")
    print(f"- Hak kullanım listesi: {len(hak)} (hisse, gün); olay hisselerinde: "
          f"{sorted((k, g, v) for (k, g), v in hak.items() if k in olay_hs and pen0 <= g <= pen1)}")

    # ---- kova tabloları
    for ad, olay in kartlar.items():
        print(f"\n## {ad} (ana tanım)\n{BASLIK}")
        kov = {k: [o for o in olay if o["_kova_ana"] == k] for k in ("haberli", "habersiz", "hak", "kapsam_yok")}
        print(satir("tüm", ozet(olay)))
        for k, r in kov.items():
            print(satir(k, ozet(r)))
        kismi = [o for o in olay if o["_kapsam"] == "kismi"]
        print(satir("(kısmi kapsam, yukarıdakilerin içinde)", ozet(kismi)))
        # karne farkı
        t_, h_, nh = ozet(olay), ozet(kov["habersiz"]), ozet([o for o in olay if not o["_hak"]])
        hh = ozet([o for o in olay if o["_kova_ana"] not in ("haberli", "hak")])
        fark = lambda a, b, n=1: _f(a - b if a is not None and b is not None else None, n)  # noqa: E731
        print(f"- Karne farkı: haberli+hak hariç − tüm = brüt {fark(hh['brut'], t_['brut'])} bp, tG {fark(hh['tG'], t_['tG'], 2)} "
              f"(n {hh['n']}); yalnız habersiz − tüm = {fark(h_['brut'], t_['brut'])} bp, tG {fark(h_['tG'], t_['tG'], 2)}; "
              f"hak hariç − tüm = {fark(nh['brut'], t_['brut'])} bp")
        ga = ko.gun_portfoyu(kov["habersiz"], "fz")
        gb = ko.gun_portfoyu(kov["haberli"], "fz")
        ort = [ga[g] - gb[g] for g in ga if g in gb]
        print(f"- Eşli gün farkı (habersiz − haberli, iki kovanın da olduğu {len(ort)} gün): "
              f"{_f(float(np.mean(ort)) if ort else None)} bp, t {_f(ko.t_ort(ort), 2)}")
        dv = []
        for tn in ("icerik", "dar", "genis"):
            hb = ozet([o for o in olay if o[f"_kova_{tn}"] == "haberli"])
            hs_ = ozet([o for o in olay if o[f"_kova_{tn}"] == "habersiz"])
            dv.append(f"{tn}: haberli n={hb['n']} brüt {_f(hb['brut'])} tG {_f(hb['tG'], 2)} · habersiz n={hs_['n']} "
                      f"brüt {_f(hs_['brut'])} tG {_f(hs_['tG'], 2)}")
        print("- Duyarlılık: " + " | ".join(dv))

    # ---- sızıntı kontrolü (birleşik olay kümesi)
    print("\n## Sızıntı kontrolü (tüm G1 + F1T olayları, ana tanım)")
    tum = list(hepsi.values())
    eslesme = [(o, r) for o in tum for r in o["_once_ana"]]
    ihlal = [(o, r) for o, r in eslesme if not r["t"] < o["_t"]]
    once_dk = [(o["_t"] - r["t"]).total_seconds() / 60 for o, r in eslesme]
    print(f"- Haberli eşleşme {len(eslesme)} (olay {sum(1 for o in tum if o['_once_ana'])}); yayın ≥ sinyal anı ihlali: {len(ihlal)}; "
          f"yayın→sinyal en kısa {min(once_dk):.1f} dk, medyan {np.median(once_dk):.0f} dk" if eslesme else "- Haberli eşleşme yok")
    print(f"- Eşleşme kategorisi: {dict(Counter(kategori(r['t'], o['_t']) for o, r in eslesme))}")
    print(f"- Eşleşen konu: {dict(Counter(r['konu'] for _, r in eslesme).most_common(8))}")
    yanlis = [o for o in tum if not o["_once_ana"] and o["_sonra_ana"] and not o["_hak"] and o["_kapsam"] != "yok"]
    print(f"- Gün düzeyi eşleşme olsaydı yanlış 'haberli' sayılacak (aynı gün, sinyal anında/sonra yayın): {len(yanlis)} olay; "
          f"bunların brüt ortalaması {_f(float(np.mean([o['fz'] for o in yanlis])) if yanlis else None)} bp")
    for o, r in sorted(eslesme, key=lambda x: (x[0]["_t"] - x[1]["t"]))[:8]:
        print(f"  {o['kart']:<12} {o['gun']} {o['hs']:<6} sinyal {o['_t']:%H:%M} | KAP {r['t']:%d.%m %H:%M:%S} {r['konu'][:48]} | fz {o['fz']:+.1f}")
    for o in sorted([o for o in tum if o["_hak"]], key=lambda o: o["_t"]):
        print(f"  HAK {o['kart']:<12} {o['gun']} {o['hs']:<6} {o['_hak']} sinyal {o['_t']:%H:%M} fz {o['fz']:+.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
