"""B07 kap_geri_alim: yalnız sentetik testler (ağ yok, AKD yok)."""
import sys
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import kap_geri_alim as kg  # noqa: E402

# Cuma 2025-03-07, Pzt 2025-03-10 ... ; 2025-03-12 tatil varsayımı (takvimde yok); 2025-03-13 arife (yarım gün)
TAK = ["2025-03-06", "2025-03-07", "2025-03-10", "2025-03-11", "2025-03-13", "2025-03-14"]
YARIM = frozenset({"2025-03-13"})


def test_aksam_yayimi_ayni_gun():
    assert kg.T_esle("10.03.2025 18:26:30", TAK) == ("2025-03-10", "aksam")
    assert kg.T_esle("2025.03.10 17:00:00", TAK) == ("2025-03-10", "aksam")       # eşik dahil, ikinci biçim


def test_sabah_yayimi_onceki_islem_gunu_hafta_sonu_atlar():
    assert kg.T_esle("10.03.2025 08:45:00", TAK) == ("2025-03-07", "sabah")         # Pzt sabah → Cuma
    assert kg.T_esle("11.03.2025 09:59:59", TAK) == ("2025-03-10", "sabah")


def test_seans_ici_belirsiz():
    assert kg.T_esle("10.03.2025 12:10:39", TAK) == (None, "seans_ici")
    assert kg.T_esle("10.03.2025 16:59:59", TAK) == (None, "seans_ici")


def test_tatil_ve_hafta_sonu_yayimi():
    assert kg.T_esle("08.03.2025 11:00:00", TAK) == ("2025-03-07", "tatil_yayim")   # Cumartesi
    assert kg.T_esle("12.03.2025 09:00:00", TAK) == ("2025-03-11", "tatil_yayim")   # hafta içi tatil


def test_arife_yarim_gun_esigi():
    assert kg.T_esle("13.03.2025 14:00:00", TAK, yarim=YARIM) == ("2025-03-13", "aksam")
    assert kg.T_esle("13.03.2025 12:00:00", TAK, yarim=YARIM) == (None, "seans_ici")
    assert kg.T_esle("14.03.2025 14:00:00", TAK, yarim=YARIM) == (None, "seans_ici")   # tam gün: 14:00 seans içi


def test_konu_suzgeci_tam_eslesme():
    assert kg.geri_alim_mi({"konu": "Payların Geri Alınmasına İlişkin Bildirim "})
    assert not kg.geri_alim_mi({"konu": "Geri Alınan Payların Elden Çıkarılması"})
    assert not kg.geri_alim_mi({"konu": "Özel Durum Açıklaması (Genel)"})
    assert not kg.geri_alim_mi({"konu": None})


def _html(satirlar):
    hucre = "".join(f"<td><div>{p}</div></td><td><div>{t}</div></td><td><div>{n}</div></td><td><div>0,1</div></td>"
                    f"<td><div>10,5</div></td><td><div></div></td><td><div></div></td>" for p, t, n in satirlar)
    return ("<div>Geri Alım İşlemini Gerçekleştiren Ortaklık</div><div>ABC HOLDİNG A.Ş.</div>"
            "<div>Geri Alım İşlemine Konu Ortaklık</div><div>XYZ A.Ş.</div>"
            "<div>Yönetim Kurulu Karar Tarihi</div><div>01.01.2025</div>"
            f"<div>Geri Alım İşlemlerinin Detayları</div><table><tr>{BASLIK_SATIR}</tr><tr>{hucre}</tr></table>"
            "<div>Ek Açıklamalar</div><div>not</div>")


BASLIK_SATIR = "".join(f"<th><div>{x}</div></th>" for x in ("Pay Grubu", "İşlem Tarihi", "Nominal Tutar (TL)",
                                                           "Sermayeye Oranı (%)", "İşlem Fiyatı (TL/Adet)", "Açıklama", "Not"))


def test_cok_gunlu_bildirim_ve_uyum():
    h = _html([("A Grubu, XYZ", "20.02.2025", "1.000"), ("A Grubu, XYZ", "06.03.2025", "2.500"),
               ("A Grubu, XYZ", "07.03.2025", "3.000,5")])
    d = kg.detay_ayikla(h)
    assert d["ok"] and d["gerceklestiren"] == "ABC HOLDİNG A.Ş." and d["konu_ortaklik"] == "XYZ A.Ş."
    assert [r["tarih"] for r in d["satirlar"]] == ["2025-02-20", "2025-03-06", "2025-03-07"]
    i = kg.detay_islem(d, "07.03.2025 19:00:00", onceki="2025-02-20")      # kümülatif tablo: önceki bildirimden sonrası yeni
    assert i["yeni"] == ["2025-03-06", "2025-03-07"] and i["son"] == "2025-03-07" and i["cok_gun"]
    assert i["lot"]["2025-03-07"] == 3000.5
    assert kg.detay_islem(d, "07.03.2025 19:00:00")["yeni"] == ["2025-03-07"]   # önceki bilinmiyorsa yalnız son tarih
    assert kg.detay_islem(d, "25.03.2025 19:00:00")["yeni"] == []               # son tarih pencere (10 gün) dışında
    assert kg.detay_islem({"ok": False}, "07.03.2025 19:00:00")["yeni"] == []   # tablosuz (program açılışı) → Y yok
    assert kg.uyum("2025-03-07", i["yeni"]) == "icinde_cok_gun"
    assert kg.uyum("2025-03-07", ["2025-03-07"]) == "tam"
    assert kg.uyum("2025-03-10", ["2025-03-07"]) == "uyumsuz"
    assert kg.uyum(None, ["2025-03-07"]) == "kural_belirsiz"


def test_Y_kur_detay_cok_gun_ve_kural():
    b = [{"no": 1, "zaman": "07.03.2025 19:00:00", "kodlar": ["KRDMA", "KRDMB", "KRDMD"], "konu": kg.KONU},
         {"no": 2, "zaman": "11.03.2025 08:30:00", "kodlar": ["GARAN"], "konu": kg.KONU},
         {"no": 3, "zaman": "11.03.2025 12:00:00", "kodlar": ["GARAN"], "konu": kg.KONU},
         {"no": 4, "zaman": "11.03.2025 19:00:00", "kodlar": ["XXXXX"], "konu": kg.KONU},
         {"no": 5, "zaman": "11.03.2025 19:00:00", "kodlar": ["GARAN"], "konu": "Geri Alınan Payların Elden Çıkarılması"}]
    det = {1: {"yeni": ["2025-03-06", "2025-03-07", "2025-03-08"]}}                     # 08.03 Cumartesi → atılır
    Y, es = kg.Y_kur(b, TAK, detay=det)
    assert Y == {"KRDMD": {"2025-03-06": [1], "2025-03-07": [1]}, "GARAN": {"2025-03-10": [2]}}
    assert [e["no"] for e in es] == [3]
    m = kg.marjinal(Y, {"G": ("2025-03-01", "2025-03-31"), "erken": ("2025-03-01", "2025-03-06")}, haric={"2025-03-10"})
    assert m["G"]["hisse"]["KRDMD"] == 2 and m["G"]["hisse"]["GARAN"] == 0 and m["erken"]["toplam"] == 1


def test_cek_tavan_gune_boler_ve_hata_durur():
    def sahte(a, b, sinif):
        if a != b:                                     # haftalık parça tavanda
            return [{}] * kg.TAVAN
        return [{"disclosureIndex": int(a[-2:]), "publishDate": f"{a[8:]}.03.2025 19:00:00", "stockCodes": "GARAN",
                 "subject": kg.KONU}]
    kay, meta = kg.cek("2025-03-03", "2025-03-09", adim=7, istek_f=sahte, uyku=lambda s: None, log=lambda *a: None)
    assert len(kay) == 7 and meta["gune_bolunen"] == ["2025-03-03"] and meta["istek"] == 8 and meta["durdu"] is None

    def bozuk(a, b, sinif):
        raise urllib.error.HTTPError("u", 429, "x", {}, None)
    kay, meta = kg.cek("2025-03-03", "2025-03-16", adim=7, istek_f=bozuk, uyku=lambda s: None, log=lambda *a: None)
    assert kay == [] and meta["durdu"] and meta["son_tamam"] is None


def test_evren_olcu_b06_ile_ayni_ve_ornekle_deterministik():
    src = (Path(__file__).resolve().parents[1] / "araclar" / "olcu_b16.py").read_text(encoding="utf-8")
    assert all(f'"{h}"' in src for h in kg.EVREN) and len(set(kg.EVREN)) == 30
    b = [{"no": i, "zaman": f"{10 + i % 9:02d}.03.2025 19:00:00", "kodlar": [h], "konu": kg.KONU}
         for i, h in enumerate(["GARAN"] * 20 + ["TCELL"] * 3 + ["SAHOL"])]
    s1, s2 = kg.ornekle(b, 10), kg.ornekle(b, 10)
    assert [x["no"] for x in s1] == [x["no"] for x in s2] and len(s1) == 10
    assert sum(1 for x in s1 if x["kodlar"] == ["TCELL"]) == 3 and sum(1 for x in s1 if x["kodlar"] == ["SAHOL"]) == 1


# ---------------------------------------------------------------- B07 v2 saf işlevler (YALNIZ SENTETİK veri; gerçek AKD/KAP yok)
def _bild(no, zaman, kodlar, satirlar, ok=True, neden=None, karar=None):
    det = {"ok": ok, "satirlar": satirlar, "karar_tarihi": karar}
    if neden:
        det["neden"] = neden
    return {"no": no, "zaman": zaman, "kodlar": kodlar, "detay": det}


def test_isabet_pencere_sinirlari_dahil():
    assert (kg.ESLES_ALT, kg.ESLES_UST, kg.ISABET_ILK, kg.PERM_N) == (0.8, 2.0, 5, 10_000)
    assert kg.isabet([("AAA", 800)], 1000) == (True, "AAA")      # 0,8·Q dahil
    assert kg.isabet([("AAA", 2000)], 1000) == (True, "AAA")     # 2,0·Q dahil
    assert kg.isabet([("AAA", 799)], 1000) == (False, None)
    assert kg.isabet([("AAA", 2001)], 1000) == (False, None)
    assert kg.isabet([("AAA", 4)], 5)[0] and kg.isabet([("AAA", 6)], 3)[0]      # kayan nokta sınırları
    assert not kg.isabet([("AAA", 2)], 3)[0]
    assert kg.isabet([("AAA", 1000)], 0) == (False, None) and kg.isabet([("AAA", 1000)], None) == (False, None)


def test_isabet_iki_eslesmede_en_yakin_ve_yalniz_ilk5():
    assert kg.isabet([("AAA", 1900), ("BBB", 1150), ("CCC", 950)], 1000) == (True, "CCC")
    assert kg.isabet([("ZZZ", 1100), ("BBB", 900)], 1000) == (True, "BBB")      # eşit uzaklık → kod alfabetik
    alti = [("A1", 5000), ("A2", 4500), ("A3", 4000), ("A4", 3500), ("A5", 3000), ("A6", 1000)]
    assert kg.isabet(alti, 1000) == (False, None)                                # 6. sıra eşleşmesi sayılmaz


def test_plasebo_pencere_tampon_bilinen_haric():
    import datetime as dt
    tk = [(dt.date(2026, 1, 1) + dt.timedelta(days=i)).isoformat() for i in range(100)]   # sentetik takvim
    akd = [d for j, d in enumerate(tk) if j % 10 != 7]                                     # her 10 günde bir AKD'siz
    T, y2 = tk[50], tk[60]
    idx = {tk.index(d) for d in kg.plasebo_gunleri(akd, [T, y2], T, pencere=30, tampon=2, takvim=tk)}
    tampon = {48, 49, 50, 51, 52, 58, 59, 60, 61, 62}
    assert idx == {j for j in range(20, 81) if j % 10 != 7} - tampon and len(idx) == 45
    idx2 = {tk.index(d) for d in kg.plasebo_gunleri(akd, [T, tk[67]], T, takvim=tk)}         # AKD'siz Y günü de tamponlanır
    assert not idx2 & {65, 66, 68, 69} and 64 in idx2 and 70 in idx2
    p3 = kg.plasebo_gunleri(akd, [T], T, takvim=tk, bilinen=set(tk[40:]), haric={tk[45]})
    assert min(tk.index(d) for d in p3) == 40 and tk[45] not in p3
    assert kg.plasebo_gunleri(akd, [], "2030-01-01", takvim=tk) == []


def test_tablo_y_kumulatif_en_son_kazanir_ve_fark():
    s1 = [{"pay": "XGUB, TRAX1", "tarih": "2026-11-02", "nominal": 100.0},
          {"pay": "XGUB, TRAX1", "tarih": "2026-11-03", "nominal": 200.0}]
    s2 = s1[:1] + [{"pay": "XGUB, TRAX1", "tarih": "2026-11-03", "nominal": 250.0},
                   {"pay": "XGUB, TRAX1", "tarih": "2026-11-04", "nominal": 300.0},
                   {"pay": "XGUB, TRAX1", "tarih": "2026-11-09", "nominal": 999.0}]       # yayımdan sonra → ileri
    acilis = _bild(3, "20.10.2026 19:00:00", ["XGUB"], [], ok=False, neden="tablo_yok")  # program açılışı: tablosuz
    b1 = _bild(1, "03.11.2026 19:05:00", ["XGUB"], s1)
    b2 = _bild(2, "04.11.2026 19:10:00", ["XGUB"], s2)
    Y, r = kg.tablo_y([b2, acilis, b1], evren=("XGUB",))                                  # karışık sıra verilir
    assert Y == {("XGUB", "2026-11-02"): 100.0, ("XGUB", "2026-11-03"): 250.0, ("XGUB", "2026-11-04"): 300.0}
    assert r["fark"] == 1 and r["fark_liste"][0]["eski"] == 200.0 and r["kaynak"][("XGUB", "2026-11-03")] == 2
    assert r["tablosuz"] == 1 and r["ileri"] == 1 and r["bildirim"] == 3


def test_tablo_y_cok_kodlu_pay_grubu_ve_kodsuz_satir():
    s = [{"pay": "A Grubu, XKRA, TRAX2", "tarih": "2026-11-02", "nominal": 50.0},
         {"pay": "D Grubu, XKRD, TRAX3", "tarih": "2026-11-02", "nominal": 70.0},
         {"pay": "D Grubu, XKRD, TRAX3", "tarih": "2026-11-02", "nominal": 5.0}]           # aynı gün ikinci satır → toplam
    Y, r = kg.tablo_y([_bild(5, "02.11.2026 19:00:00", ["XKRA", "XKRB", "XKRD"], s)], evren=("XKRD",))
    assert Y == {("XKRD", "2026-11-02"): 75.0} and r["kodsuz"] == 0
    s2 = [{"pay": "TRAX9", "tarih": "2026-11-02", "nominal": 40.0}]                        # pay alanında kod yok
    Y2, r2 = kg.tablo_y([_bild(6, "02.11.2026 19:00:00", ["XTEK"], s2)], evren=("XTEK",))
    assert Y2 == {("XTEK", "2026-11-02"): 40.0} and r2["kodsuz"] == 1


def test_wilson_bilinen_degerler():
    a, u = kg.wilson(8, 10)
    assert abs(a - 0.4902) < 5e-4 and abs(u - 0.9433) < 5e-4
    a, u = kg.wilson(15, 30)
    assert abs(a - 0.3315) < 1e-3 and abs(u - 0.6685) < 1e-3
    assert kg.wilson(0, 0) == (0.0, 1.0) and kg.wilson(0, 30)[0] < 1e-12


def test_isaret_permutasyon_tohum_tekrarlanir():
    d = [0.9, -0.1, 0.85, -0.05, 0.8, 0.95, -0.1, 0.9, -0.2, 0.7] * 3
    p1 = kg.isaret_permutasyon(d, n=2000, tohum=7)
    assert p1 == kg.isaret_permutasyon(d, n=2000, tohum=7) and p1 < 0.01
    assert kg.isaret_permutasyon([1.0] * 10, n=5000, tohum=1) < 0.01
    assert kg.isaret_permutasyon([0.5, -0.5] * 15, n=2000, tohum=3) > 0.3
    assert kg.isaret_permutasyon([], n=10) == 1.0


# ---------------------------------------------------------------- B07 v3 (hakem REVISE R1-R11): sentetik + bir yerel KAP-içi fikstür
import pytest  # noqa: E402

ORNEK = Path("C:/dev/_notlar/akd30/uygulama_O28/b07/detay_ornek.json")   # KAP-içi (AKD'siz) yerel fikstür, yalnız ek ↔ tablo


def test_detay_ayikla_tekillestirme_yok_fiyat_karar_ve_Q():                 # R3 + R1 (karar tarihi)
    h = _html([("B Grubu, XGUB, TRAX1", "26.10.2026", "5.000"), ("B Grubu, XGUB, TRAX1", "26.10.2026", "5.000"),
               ("B Grubu, XGUB, TRAX1", "26.10.2026", "1.761")])
    d = kg.detay_ayikla(h)
    assert d["ok"] and d["karar_tarihi"] == "2025-01-01" and d["fiyat_ofset"] == 3 and d["esit_satir"] == 1
    assert [r["nominal"] for r in d["satirlar"]] == [5000.0, 5000.0, 1761.0] and all(r["fiyat"] == 10.5 for r in d["satirlar"])
    Y, r = kg.tablo_y([{"no": 1, "zaman": "26.10.2026 19:00:00", "kodlar": ["XGUB"], "detay": d}], evren=("XGUB",))
    assert Y == {("XGUB", "2026-10-26"): 11761.0} and r["karar"][("XGUB", "2026-10-26")] == "2025-01-01"   # Q = 2 × 5.000 + 1.761
    d2 = kg.detay_ayikla(h + h)                                                 # sayfada ikinci kopya: yalnız ilk bölüm okunur
    assert len(d2["satirlar"]) == 3 and d2["baslik_sayisi"] == 2 and d2["kopya_ayni"] is True


def test_detay_ayikla_tablo_sonu_yok_bos_tablo_tablo_yok():                  # R3 + R6
    h = _html([("XGUB", "26.10.2026", "5.000")]).replace("Ek Açıklamalar", "Başka")
    assert kg.detay_ayikla(h) == {"ok": False, "neden": "tablo_sonu_yok", "karar_tarihi": "2025-01-01"}
    b = kg.detay_ayikla(_html([]))
    assert b["ok"] and b["bos_tablo"] and b["satirlar"] == []
    y = kg.detay_ayikla("<div>Yönetim Kurulu Karar Tarihi</div><div>05.05.2025</div><div>Ek Açıklamalar</div>")
    assert y == {"ok": False, "neden": "tablo_yok", "karar_tarihi": "2025-05-05"}


@pytest.mark.skipif(not ORNEK.exists(), reason="yerel fikstür yok")
def test_ek_adet_tablo_toplami_detay_ornek_10_10():                         # R3 / R11 (a): KAP-içi, AKD yok
    import json
    D = json.load(open(ORNEK, encoding="utf-8"))
    adet = [o for o in D if (o.get("detay") or {}).get("ok") and o["detay"].get("satirlar")
            and "adet" in (o["detay"].get("ek") or "").lower()]
    sonuc = [kg.birim_denetim(o["detay"], o["zaman"])["adet_esit"] for o in adet]
    assert len(adet) == 10 and sonuc == [True] * 10


def test_birim_denetim_tl_teyidi_tcell():                                   # R11 (c)
    ek = ("23 Ekim 2026 tarihinde toplam 3.201.696 adet hisse alım işlemi yapılmış olup, işlemler ortalama 86,75 TL fiyat "
          "seviyesinde gerçekleşmiştir. İşlemin toplam tutarı 277.731.356 TL'dir.")
    det = {"satirlar": [{"pay": "TCELL", "tarih": "2025-11-12", "nominal": 2093944.0, "fiyat": 90.0},
                        {"pay": "TCELL", "tarih": "2026-10-23", "nominal": 3201696.0, "fiyat": 86.75}], "ek": ek}
    r = kg.birim_denetim(det, "23.10.2026 20:45:22")
    assert r["gun"] == "2026-10-23" and r["adet_esit"] and abs(r["oran"] - 0.99994) < 1e-4 and r["tl_teyit"]
    r2 = kg.birim_denetim({**det, "satirlar": [{**det["satirlar"][1], "nominal": 32016.96}]}, "23.10.2026 20:45:22")
    assert r2["tl_teyit"] is False and r2["adet_esit"] is False                # itibari 0,01 TL olsaydı oran ≈ 100
    assert kg.birim_denetim({**det, "satirlar": [{**det["satirlar"][1], "fiyat": None}]}, "23.10.2026 20:45:22")["oran"] is None


def test_tablo_y_kesim_int_sira_tablosuz_cozulemedi():                       # R12 + R6
    b9 = _bild(9, "16.12.2026 19:00:00", ["XGUB"], [{"pay": "XGUB", "tarih": "2026-12-16", "nominal": 10.0}], karar="2026-01-05")
    b10 = _bild(10, "16.12.2026 19:00:00", ["XGUB"], [{"pay": "XGUB", "tarih": "2026-12-16", "nominal": 12.0}], karar="2026-01-05")
    gec = _bild(11, "17.12.2026 08:00:00", ["XGUB"], [{"pay": "XGUB", "tarih": "2026-12-16", "nominal": 99.0}], karar="2026-01-05")
    Y, r = kg.tablo_y([b10, gec, b9], evren=("XGUB",), kesim=kg.G_Y_KESIM)
    assert Y == {("XGUB", "2026-12-16"): 12.0} and r["kaynak"][("XGUB", "2026-12-16")] == 10    # int sıra: 9 < 10
    assert r["kesim_sonrasi"] == 1 and r["fark"] == 1 and kg.G_Y_KESIM == "2026-12-16 23:59:59"
    ac = _bild(1, "05.01.2026 19:00:00", ["XGUB"], [], ok=False, neden="tablo_yok", karar="2026-01-05")
    bos_ilk = _bild(2, "05.03.2025 19:00:00", ["XSAS"], [], karar="2025-03-05")     # boş tablo, programın ilk bildirimi
    bos_ara = _bild(3, "10.01.2026 19:00:00", ["XGUB"], [], karar="2026-01-05")     # boş tablo, aynı programın 2. bildirimi
    hata = _bild(4, "11.01.2026 19:00:00", ["XGUB"], [], ok=False, neden="HTTPError: 404")
    disari = _bild(5, "11.01.2026 19:00:00", ["XXXX"], [], ok=False)
    Y, r = kg.tablo_y([ac, bos_ilk, bos_ara, hata, disari], evren=("XGUB", "XSAS"))
    assert Y == {} and r["tablosuz"] == 2 and r["cozulemedi"] == 2 and r["evren_disi"] == 1
    assert [x["no"] for x in r["tablosuz_liste"]] == [2, 1] and [x["no"] for x in r["cozulemedi_liste"]] == [3, 4]
    assert r["tablosuz_liste"][1]["program_ilk"] and not r["cozulemedi_liste"][0]["program_ilk"]


def test_kume_ata_karar_ve_bosluk():                                         # R1
    yg = [("A", "2026-01-05"), ("A", "2026-02-01"), ("A", "2026-05-01"), ("A", "2026-05-20"), ("B", "2026-01-05")]
    k = kg.kume_ata(yg)
    assert k[("A", "2026-01-05")] == k[("A", "2026-02-01")] == ("A", "B2026-01-05")
    assert k[("A", "2026-05-01")] == k[("A", "2026-05-20")] == ("A", "B2026-05-01") and k[("B", "2026-01-05")] == ("B", "B2026-01-05")
    k2 = kg.kume_ata(yg, karar={("A", "2026-05-01"): "2025-03-25", ("A", "2026-02-01"): "2025-03-25"})
    assert k2[("A", "2026-02-01")] == k2[("A", "2026-05-01")] == ("A", "K2025-03-25")
    assert k2[("A", "2026-01-05")] == ("A", "B2026-01-05") and k2[("A", "2026-05-20")] == ("A", "B2026-05-20")


def test_kume_permutasyon_ve_bootstrap():                                    # R1
    d, kume = [0.9] * 20, [("A", "K1")] * 10 + [("B", "K2")] * 10
    assert kg.isaret_permutasyon(d, n=2000, tohum=1712) < 0.01                  # gün düzeyi: 20 bağımsız sayılır
    assert 0.15 < kg.kume_permutasyon(d, kume, n=2000, tohum=1712) < 0.40       # küme düzeyi: 2 küme → p ≈ 1/4
    H = [1] * 10 + [0] * 2 + [1] * 3 + [0] * 5                                    # küme A 10/12, küme B 3/8
    kume = [("A", "K1")] * 12 + [("B", "K2")] * 8
    alt, K = kg.kume_bootstrap_alt(H, kume, n=2000, tohum=1712)
    assert K == 2 and abs(alt - 3 / 8) < 1e-12                                   # %2,5 yüzdelik = yalnız B çekilen örnek (1/4)
    assert kg.kume_bootstrap_alt(H, kume, n=2000, tohum=1712) == (alt, K) and kg.kume_bootstrap_alt([], []) == (0.0, 0)
    assert (kg.KUME_BOSLUK, kg.KUME_MIN, kg.BOOT_Q) == (60, 8, 0.025)


def test_plasebo_uyarlanan_pencere():                                        # R2 (i)
    import datetime as dt
    tk = [(dt.date(2026, 1, 1) + dt.timedelta(days=i)).isoformat() for i in range(300)]
    akd, T = tk[::8], tk[152]
    assert len(kg.plasebo_gunleri(akd, [T], T, pencere=30, takvim=tk)) == 6
    p, w = kg.plasebo_uyarlanan(akd, [T], T, takvim=tk)
    assert w == 60 and len(p) == 14
    p, w = kg.plasebo_uyarlanan(akd, [T], T, takvim=tk, bilinen=set(tk[140:]))
    assert w == 90 and len(p) == 12
    p, w = kg.plasebo_uyarlanan(akd, [T], T, takvim=tk, bilinen=set(tk[150:160]))
    assert w is None and len(p) < 10 and kg.PLASEBO_PENCERELER == (30, 60, 90)


def test_plasebo_dis_gunleri_tum_bildirimler():                              # R9
    b = [{"zaman": "10.03.2025 18:30:00"}, {"zaman": "11.03.2025 12:00:00"}, {"zaman": "08.03.2025 11:00:00"}]
    assert kg.plasebo_dis_gunleri(["2025-03-14"], b, TAK) == ["2025-03-07", "2025-03-10", "2025-03-11", "2025-03-14"]


def test_hacim_esli():                                                       # R10
    h = {"T": 100.0, "a": 50.0, "b": 200.0, "c": 49.9, "d": 201.0}
    assert kg.hacim_esli(["a", "b", "c", "d", "e"], h, "T") == ["a", "b"] and kg.hacim_esli(["a"], {"a": 1.0}, "T") == []


def test_hisse_esit_ve_en_buyuk_haric():                                     # R8
    H, hs, P = [1, 1, 1, 0, 1, 0, 0, 1, 1, 0], ["A"] * 4 + ["B"] * 3 + ["C"] * 2 + ["D"], [0.1] * 10
    assert kg.hisse_esit(H, hs) == ((0.75 + 1 / 3) / 2, 2)                      # C (2) ve D (1) < 3 Y günü → kapı dışı
    e = kg.en_buyuk_haric(H, P, hs)
    assert e["h"] == "A" and e["n"] == 6 and e["k"] == 3 and abs(e["p_Y"] - 0.5) < 1e-12 and abs(e["D"] - 0.4) < 1e-12
    assert kg.en_buyuk_haric([1, 0], [0, 0], ["Z", "Y"])["h"] == "Y"           # eşitlikte alfabetik


def test_kapi_hukum_kollari():                                               # R1 + R8 kapı
    ok = dict(n=60, k=45, D=0.6, p_kume=0.001, boot_alt=0.6, K=12, he_p=0.7, he_sayi=5, haric_pY=0.7)
    assert kg.kapi_hukum(**ok) == ("KABUL", [])
    assert kg.kapi_hukum(**{**ok, "n": 29, "k": 25}) == ("BELIRSIZ", ["n<30"])
    assert kg.kapi_hukum(**{**ok, "boot_alt": 0.49, "K": 7}) == ("BELIRSIZ", ["boot_alt<0,50", "K<8"])
    assert kg.kapi_hukum(**{**ok, "he_sayi": 3, "haric_pY": 0.49})[1] == ["hisse<4", "haric<0,50"]
    assert kg.kapi_hukum(**{**ok, "he_p": None})[1] == ["hisse_esit<0,50"]
    assert kg.kapi_hukum(**{**ok, "p_kume": 0.02}) == ("BELIRSIZ", [])
    assert kg.kapi_hukum(**{**ok, "k": 5, "D": 0.05}) == ("RED", ["wilson_ust<0,30", "D<0,10"])
    assert kg.kapi_hukum(**{**ok, "k": 30, "D": 0.05})[0] == "RED"


def test_nihai_etiket_matrisi():                                             # R7
    m = {(g, i): kg.nihai_etiket(g, i) for g in ("KABUL", "BELIRSIZ", "RED") for i in ("KABUL", "BELIRSIZ", "RED", None)}
    assert m[("KABUL", "KABUL")] == "acik" and m[("KABUL", "BELIRSIZ")] == m[("KABUL", None)] == "acik_teyit_bekliyor"
    assert m[("KABUL", "RED")] == "kapali" and m[("BELIRSIZ", "KABUL")] == m[("RED", "KABUL")] == "acilmaz_yeni_onkayit_adayi"
    assert {m[(g, i)] for g in ("BELIRSIZ", "RED") for i in ("BELIRSIZ", "RED", None)} == {"acilmaz"}


def test_butunluk_ve_g_on_kapi():                                            # R5 + R6 + R4
    temiz = {"yalniz_gun_gun": [], "yalniz_haftalik": [], "kesik": None, "durdu": None}
    assert kg.butunluk_karari(temiz) == {"fark": 0, "eksik": False, "gecer": True}
    assert kg.butunluk_karari({**temiz, "yalniz_gun_gun": [7, 8], "yalniz_haftalik": [9]})["fark"] == 3
    assert not kg.butunluk_karari({**temiz, "kesik": ["2025-03-03"]})["gecer"] and not kg.butunluk_karari(None)["gecer"]
    dg = {ay: temiz for ay in kg.DOGRULA_AYLAR}
    m, t, v = {"hedef": 5, "cekilen": 5, "durdu": None}, {"cozulemedi": 0}, {"ok": True}
    assert kg.g_on_kapi(dg, m, t, v) == (0, []) and kg.DOGRULA_AYLAR == ("2025-03", "2026-08")
    kod, ned = kg.g_on_kapi({"2025-03": temiz}, {**m, "cekilen": 4}, {"cozulemedi": 1}, {"ok": False})
    assert kod == 3 and ned == ["butunluk_2026-08: fark=None eksik=True", "detay_G_eksik", "cozulemedi>0", "veri_eki"]


def test_veri_eki_dogrula(tmp_path):                                         # R4
    a, b = tmp_path / "x.json", tmp_path / "y.json"
    a.write_text('{"n": 1}', encoding="utf-8")
    b.write_text('{"n": 2}', encoding="utf-8")
    muhur = tmp_path / "MUHUR.txt"
    muhur.write_text(f"# yorum\n2026-12-17 00:00:00 +0300 | C:/x/kart.json | {'0' * 64}\n"
                     f"2026-12-18 00:00:00 +0300 | {a.as_posix()} | {'f' * 64} | {kg.VERI_EKI}\n"
                     f"2026-12-18 00:01:00 +0300 | {a.as_posix()} | {kg.sha256(a)} | {kg.VERI_EKI}\n", encoding="utf-8")
    assert kg.veri_eki_dogrula([a], muhur) == {"ok": True, "eksik": [], "farkli": []}       # aynı yol: SON satır geçerli
    r = kg.veri_eki_dogrula([a, b], muhur)
    assert not r["ok"] and r["eksik"] == [str(b)]
    a.write_text('{"n": 3}', encoding="utf-8")
    assert kg.veri_eki_dogrula([a], muhur)["farkli"] == [str(a)]
    assert [p.name for p in kg.veri_eki_dosyalari()] == ["b07_kap_geri_alim.json", "b07_detay_G.json",
                                                          "b07_dogrula_2025-03.json", "b07_dogrula_2026-08.json"]


def test_detay_G_cek_sahte_devam_ve_ikinci_429_durur():                      # R6 (ağ yok: sahte sayfa işlevi)
    bild = [{"no": n, "zaman": "26.10.2026 19:00:00", "kodlar": [k], "konu": kg.KONU}
            for n, k in ((3, "GARAN"), (1, "GUBRF"), (2, "XXXX"), (4, "TCELL"))]
    html = _html([("B Grubu, GUBRF, TRAX", "26.10.2026", "5.000")])

    def sahte(no):
        if no == 4:
            raise urllib.error.HTTPError("u", 429, "x", {}, None)
        if no == 3:
            raise ValueError("bozuk sayfa")
        return html
    sus = dict(uyku=lambda s: None, log=lambda *a: None)
    out, m = kg.detay_G_cek(bild, html_f=sahte, **sus)
    assert [o["no"] for o in out] == [1, 3] and m["hedef"] == 3 and m["cekilen"] == 2 and m["istek"] == 2 and m["durdu"]
    assert out[0]["detay"]["ok"] and out[1]["detay"]["ok"] is False
    out2, m2 = kg.detay_G_cek(bild, html_f=lambda no: html, eski=out, **sus)
    assert m2 == {"hedef": 3, "cekilen": 3, "istek": 2, "yeniden_kullanilan": 1, "durdu": None}
    assert kg.g_on_kapi(None, m, None, None)[0] == 3
