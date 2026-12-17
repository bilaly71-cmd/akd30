"""17.12.2026: B07 puanlayıcı (araclar/olcu_b07.py) kart AKD30-B07-GERIALIM-1712 v3 birebir; YALNIZ sentetik veri
(gerçek AKD / KAP ile G koşulmaz, isabet / D hesaplanmaz)."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import kap_geri_alim as kg  # noqa: E402
import olcu_b06 as O6  # noqa: E402
import olcu_b07 as B7  # noqa: E402

KART = json.load(open(B7.KART, encoding="utf-8"))
EV = ("AEFES", "AKBNK", "ASELS", "ASTOR", "BIMAS")
BAZ = [("K1", 500.0, None), ("K2", 400.0, None), ("K3", 300.0, None), ("K4", 200.0, None), ("K5", 100.0, None),
       ("S", -1500.0, None)]
Q = 10_000.0
P1, P2 = [40, 41, 42, 43], [160, 161, 162, 163]


def takvim(n=320, bas=date(2025, 1, 6)):
    out, d = [], bas
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def zaman(d, saat="18:30:00"):
    return f"{d[8:]}.{d[5:7]}.{d[:4]} {saat}"


def senaryo(programlar, n=320, ev=EV):
    """programlar: [(h, karar, [CAL indeksleri], [isabet 0/1])]. İsabet günü 'GA' net Q alır; plasebo günlerinde ilk-5 net
    100-500 (Q bandına düşmez). Program başına bir kümülatif bildirim (son Y günü 18:30)."""
    cal = takvim(n)
    akd = {(d, h): list(BAZ) for d in cal for h in ev}
    det = []
    for i, (h, karar, ix, hit) in enumerate(programlar):
        gun = [cal[j] for j in ix]
        for d, e in zip(gun, hit):
            if e:
                akd[(d, h)] = akd[(d, h)] + [("GA", Q, None)]
        det.append({"no": 1000 + i, "zaman": zaman(gun[-1]), "kodlar": [h], "konu": kg.KONU,
                    "detay": {"ok": True, "karar_tarihi": karar,
                              "satirlar": [{"pay": h, "tarih": d, "nominal": Q, "fiyat": None} for d in gun]}})
    meta = {"segmentler": [{"bas": cal[0], "bit": cal[-1], "son_tamam": cal[-1], "durdu": None, "kesik_gun": []}]}
    return {"akd": akd, "detaylar": det, "bild": det, "kapsam_meta": meta, "evren": ev}, cal


def iki_program(hit1, hit2):
    return [(h, f"2025-0{1 + k}-01", ix, (hit1 if k == 0 else hit2)(h)) for h in EV for k, ix in enumerate((P1, P2))]


# ---------------------------------------------------------------- uçtan uca (sahte AKD + sahte detay)
def test_uctan_uca_KABUL_plasebo_ayni_Q_ve_etiket():
    kacir = {("AEFES", 0): 3, ("AKBNK", 0): 2, ("ASELS", 1): 0, ("ASTOR", 1): 1}
    pr = [(h, f"2025-0{1 + k}-01", ix, [0 if kacir.get((h, k)) == j else 1 for j in range(4)])
          for h in EV for k, ix in enumerate((P1, P2))]
    V, cal = senaryo(pr)
    V["akd"][(cal[50], "AEFES")] = V["akd"][(cal[50], "AEFES")] + [("PX", 9_000.0, None)]   # plasebo şans eşleşmesi (0,9·Q)
    r = B7.hesapla(V)
    b = r["birincil"]
    assert (b["n"], b["k"], b["K"], b["hukum"], b["neden"]) == (40, 36, 10, "KABUL", [])
    assert r["G_etiket"] == kg.nihai_etiket("KABUL", None) == "acik_teyit_bekliyor"
    assert b["wilson"][0] >= 0.5 and b["p_kume"] < 0.01 and b["boot_alt"] >= 0.5 and b["hisse_ge3"] == 5
    aef = [g for g in r["y_gunleri"] if g["h"] == "AEFES" and g["T"] in [cal[i] for i in P1]]
    assert all(g["w"] == 30 and g["plasebo_isabet"] == [[cal[50], "PX"]] for g in aef)
    assert all(abs(g["P"] - 1 / g["n_plasebo"]) < 1e-12 for g in aef)
    assert all(g["b"] == "GA" and g["b_sira"] == 1 for g in r["y_gunleri"] if g["H"])
    assert r["otopsi"]["plasebo_kurum"]["PX"]["isabet"] == 4 and r["Y_G"]["uygun"] == 40
    assert r["ikincil"]["1_kurum_tutarliligi"]["AEFES"]["mod"] == "GA"
    assert r["ikincil"]["5_nokta_zaman"] == {"durum": "surum yok: hesaplanmadı"}
    assert r["ikincil"]["3_B06_kirlenme"]["okunan_anahtar"] == list(B7.B06_ANAHTAR)
    json.dumps(r, ensure_ascii=False)                                    # default=str'siz: sonuç saf JSON
    assert len(B7.metin(r).splitlines()) <= 30


def test_b06_kirlenme_yalniz_h_T_kurum_sira():
    Y = {("AEFES", "2025-03-03"): Q, ("AKBNK", "2025-03-04"): Q}
    ol = [{"h": "AEFES", "T": "2025-03-03", "yeni": [{"kurum": "GA", "sira": 2}, {"kurum": "ZZ", "sira": 4}]},
          {"h": "AKBNK", "T": "2025-03-05", "yeni": [{"kurum": "GA", "sira": 1}]}]
    kay = [{"h": "AEFES", "T": "2025-03-03", "b": "GA"}]
    r = B7.b06_kirlenme(ol, Y, kay)
    assert (r["olay"], r["Y_gunu"], r["uygun_Y"], r["b_sapka_yeni_oyuncu"], r["pay"]) == (2, 1, 1, 1, 0.5)


def test_uctan_uca_RED():
    V, _ = senaryo(iki_program(lambda h: [0] * 4, lambda h: [0] * 4))
    r = B7.hesapla(V)
    assert (r["birincil"]["hukum"], r["birincil"]["neden"], r["G_etiket"]) == ("RED", ["wilson_ust<0,30", "D<0,10"], "acilmaz")


def test_uctan_uca_BELIRSIZ():
    V, _ = senaryo(iki_program(lambda h: [1, 0, 1, 0], lambda h: [1, 0, 1, 0]))
    b = B7.hesapla(V)["birincil"]
    assert (b["n"], b["k"], b["hukum"], b["neden"]) == (40, 20, "BELIRSIZ", [])


def test_n_30_alti_BELIRSIZ():
    V, _ = senaryo([(h, "2025-01-01", P1, [1] * 4) for h in EV])
    b = B7.hesapla(V)["birincil"]
    assert (b["n"], b["hukum"], b["neden"]) == (20, "BELIRSIZ", ["n<30"])


# ---------------------------------------------------------------- sağlamlık maddeleri: her biri KABUL → BELİRSİZ
def kume_kay(spec):
    """spec: [(h, [H, …])], her öğe ayrı karar tarihli bir küme; P = 0."""
    kay, karar, j = [], {}, 0
    for i, (h, hs) in enumerate(spec):
        kt = (date(2024, 1, 1) + timedelta(days=i)).isoformat()
        for x in hs:
            T = (date(2025, 1, 6) + timedelta(days=j)).isoformat()
            j += 1
            kay.append({"h": h, "T": T, "H": x, "P": 0.0, "w": 30})
            karar[(h, T)] = kt
    return kay, karar


def hukum(spec):
    b = B7.birincil(*kume_kay(spec))
    return b["hukum"], b["neden"]


def test_saglamlik_her_madde_KABUL_u_BELIRSIZ_e_cevirir():
    assert hukum([(h, [1] * 4) for h in EV for _ in range(2)]) == ("KABUL", [])
    boot = [(h, [1] * 4) for h in EV for _ in range(2)]
    for i in (1, 3, 5):                                              # AEFES/AKBNK/ASELS 2. kümesi tümden isabetsiz
        boot[i] = (boot[i][0], [0] * 4)
    assert hukum(boot) == ("BELIRSIZ", ["boot_alt<0,50"])
    assert hukum([("AEFES", [1] * 5), ("AKBNK", [1] * 5), ("ASELS", [1] * 5), ("ASTOR", [1] * 5), ("BIMAS", [1] * 4),
                  ("AEFES", [1] * 4), ("AKBNK", [1] * 4)]) == ("BELIRSIZ", ["K<8"])
    assert hukum([(h, [1] * 4) for h in EV[:3] for _ in range(4)]) == ("BELIRSIZ", ["hisse<4"])
    he = [(h, [1] * 5) for h in ("AEFES", "AKBNK") for _ in range(4)] + [(f"L{i}", [1, 0, 0]) for i in range(7)]
    assert hukum(he) == ("BELIRSIZ", ["hisse_esit<0,50"])
    hr = ([("AEFES", [1] * 5)] * 12 + [("AKBNK", [1] * 3), ("ASTOR", [1] * 3)]
          + [(h, [1, 0, 0, 0, 0]) for h in ("ASELS", "BIMAS") for _ in range(4)])
    assert hukum(hr) == ("BELIRSIZ", ["haric<0,50"])


# ---------------------------------------------------------------- plasebo ≥ 10, uyarlanan pencere, bilinen gün
def test_plasebo_en_az_10_uyarlanan_pencere_ve_duser():
    ix = [100, 101, 102, 103]
    V, cal = senaryo([(h, "2025-03-01", ix, [1] * 4) for h in ("AEFES", "AKBNK", "ASELS")])
    tut = {"AEFES": set(ix) | set(range(140, 152)), "AKBNK": set(ix) | set(range(110, 119))}   # 12 gün ±60'ta / 9 gün
    for h, keep in tut.items():
        for j, d in enumerate(cal):
            if j not in keep:
                V["akd"].pop((d, h))
    r = B7.hesapla(V)
    w = {(g["h"], g["w"], g["n_plasebo"]) for g in r["y_gunleri"]}
    assert ("AEFES", 60, 12) in w and all(g["w"] == 30 for g in r["y_gunleri"] if g["h"] == "ASELS")
    assert [k["neden"] for k in r["kacan_liste"] if k["h"] == "AKBNK"] == ["plasebo_az"] * 4
    assert r["otopsi"]["kacan"]["hisse"] == {"AKBNK": {"plasebo_az": 4}}


def test_bilinen_gun_kapsam_kesik_ve_program_araligi():
    cal = takvim(20)
    ara, kes, _ = B7.kapsam_araliklari({"segmentler": [{"bas": cal[0], "bit": cal[19], "son_tamam": cal[5], "durdu": "429",
                                                        "kesik_gun": [cal[2]]}]})
    assert ara == [(cal[0], cal[5])] and kes == {cal[2]}
    assert B7.bilinen_gunleri(cal, ara, kes, [(cal[10], cal[12])]) == {cal[i] for i in (0, 1, 3, 4, 5, 10, 11, 12)}
    assert B7.kapsam_araliklari({"segmentler": [{"bas": cal[0], "bit": cal[9], "son_tamam": None, "durdu": "429"}]})[0] == []


# ---------------------------------------------------------------- nokta-zaman (ikincil 5)
def test_nokta_zaman_T_dosyasi_yoksa_duser_sonraki_dosyadan_alinmaz():
    cal = takvim(80)
    h, T1, T2 = "AEFES", cal[40], cal[60]
    Ya = O6.akd_yapisi({(d, h): list(BAZ) for d in cal}, (h,))
    sur = {(d, h): [(d, list(BAZ))] for d in cal}
    sur[(T1, h)] = [(cal[41], list(BAZ) + [("GA", Q, None)])]                       # T1 yalnız sonraki dosyada
    sur[(T2, h)] = [(T2, list(BAZ) + [("GA", Q, None)]), (cal[61], list(BAZ))]       # T2 aynı gün dosyası (isabetli)
    r = B7.nokta_zaman([(h, T1, Q), (h, T2, Q)], sur, Ya, {h: [T1, T2]}, {h: set(cal)}, frozenset(), (h,))
    assert (r["n"], r["k"], r["dusen"], r["p_P"]) == (1, 1, {"T_dosyasi_yok": 1}, 0.0)
    assert r["gunler"][0][:3] == [h, T2, 1]


# ---------------------------------------------------------------- lot birimi (b): şüpheli hisse birincilden çıkar
def test_birim_b_supheli_hisse_G_den_cikar():
    V, cal = senaryo(iki_program(lambda h: [1] * 4, lambda h: [1] * 4))
    d = cal[P1[0]]
    V["akd"][(d, "ASELS")] = [(k, n, 100.0) for k, n, _ in V["akd"][(d, "ASELS")]]           # Σ işlem/2 = 350 < Q
    V["akd"][(d, "ASTOR")] = [(k, n, 3 * Q) for k, n, _ in V["akd"][(d, "ASTOR")]]           # tutar
    r = B7.hesapla(V)
    lb = r["ikincil"]["6_lot_birimi"]
    assert lb["b_supheli_G_disi"] == ["ASELS"] and lb["b"]["ASTOR"] == {"gun": 1, "ihlal": []}
    assert r["otopsi"]["kacan"]["hisse"] == {"ASELS": {"birim_supheli": 8}} and r["birincil"]["n"] == 32
    assert lb["birim_teyitsiz_hisse"] == ["AEFES", "AKBNK", "ASTOR", "BIMAS"]                 # ek metni yok → teyitsiz


# ---------------------------------------------------------------- ön kapı: her neden ayrı çıkış 3, sonuç hesaplanmaz
AM = {k: KART["veri_muhru"][k] for k in ("akd_geri_2511.csv", "akd_json_manifest")}


def kur(tmp, dogrula_bozuk=False, detay_durdu=False, cozulemedi=False, ek_eksik=False):
    temiz = {"yalniz_gun_gun": [], "yalniz_haftalik": [], "kesik": None, "durdu": None}
    dy = {}
    for ay in kg.DOGRULA_AYLAR:
        p = tmp / f"dogrula_{ay}.json"
        p.write_text(json.dumps({**temiz, "yalniz_gun_gun": [123] if dogrula_bozuk and ay == "2025-03" else []}))
        dy[ay] = p
    bild = [{"no": 1, "zaman": "03.03.2025 18:30:00", "kodlar": ["AEFES"],
             "detay": {"ok": True, "karar_tarihi": None,
                       "satirlar": [{"pay": "AEFES", "tarih": "2025-03-03", "nominal": 100.0, "fiyat": None}]}}]
    if cozulemedi:
        bild.append({"no": 2, "zaman": "04.03.2025 18:30:00", "kodlar": ["AEFES"], "detay": {"ok": False, "neden": "HTTPError"}})
    dp = tmp / "detay.json"
    dp.write_text(json.dumps({"meta": {"hedef": len(bild), "cekilen": len(bild), "durdu": "429" if detay_durdu else None},
                              "bildirimler": bild}), encoding="utf-8")
    yollar = [dp] + list(dy.values())
    m = tmp / "muhur.txt"
    m.write_text("\n".join(f"2026-12-17 10:00:00 +0300 | {p.as_posix()} | {kg.sha256(p)} | {kg.VERI_EKI}"
                           for p in (yollar[1:] if ek_eksik else yollar)), encoding="utf-8")
    return {"dogrula_yollari": dy, "detay_yol": dp, "veri_eki_yollari": yollar, "muhur": m, "akd_muhru": AM}


def test_on_kapi_temiz_0_ve_her_neden_ayri_cikis_3(tmp_path):
    assert B7.on_kapi(KART, **kur(tmp_path))["kod"] == 0
    for i, (ayar, bek) in enumerate((({"dogrula_bozuk": True}, "butunluk_2025-03: fark=1 eksik=False"),
                                     ({"detay_durdu": True}, "detay_G_eksik"), ({"cozulemedi": True}, "cozulemedi>0"),
                                     ({"ek_eksik": True}, "veri_eki"))):
        t = tmp_path / str(i)
        t.mkdir()
        K = B7.on_kapi(KART, **kur(t, **ayar))
        assert (K["kod"], K["neden"]) == (3, [bek])
    t = tmp_path / "akd"
    t.mkdir()
    K = B7.on_kapi(KART, **{**kur(t), "akd_muhru": {**AM, "akd_geri_2511.csv": "0" * 64}})
    assert K["kod"] == 3 and len(K["neden"]) == 1 and K["neden"][0].startswith("akd_muhru")
    sahte = tmp_path / "sahte_kg.py"
    sahte.write_text("x = 1\n")
    K = B7.on_kapi(KART, **kur(t), kod_yol=sahte)
    assert K["kod"] == 3 and len(K["neden"]) == 1 and K["neden"][0].startswith("kod_sha")


def test_main_on_kapi_3_ise_hicbir_sonuc_hesaplamaz_ve_yazmaz(tmp_path, monkeypatch):
    def patla(*a, **k):
        raise AssertionError("ön kapı 3 iken sonuç hesaplandı")
    K = {"kod": 3, "neden": ["veri_eki"], "dogrula": {}, "detay_meta": None, "veri_eki": {"ok": False},
         "akd_muhru_fark": [], "kod_sha": "0" * 64}
    monkeypatch.setattr(B7, "on_kapi", lambda kart: K)
    monkeypatch.setattr(B7, "yukle_hepsi", patla)
    monkeypatch.setattr(B7, "hesapla", patla)
    monkeypatch.setattr(B7, "SONUC", tmp_path / "b07_G.json")
    assert B7.main(["g"]) == 3 and not (tmp_path / "b07_G.json").exists()
    monkeypatch.setattr(B7, "on_kapi", lambda kart: {**K, "kod": 0, "neden": []})
    (tmp_path / "b07_G.json").write_text("{}")
    assert B7.main(["g"]) == 4                                       # G zaten koştu: --duzeltme olmadan yeniden koşu yok


# ---------------------------------------------------------------- kart sabitleri birebir
def test_kart_sabitleri_birebir():
    assert f"[{B7.G_BAS}, {B7.G_BIT}]" in KART["olay_tanimi"]["pencere"]
    assert B7.HARIC_T == O6.HARIC_T == frozenset({"2026-11-17"}) and KART["haric"][0].startswith("2026-11-17")
    assert kg.PLASEBO_PENCERELER == (30, 60, 90) and kg.PLASEBO_MIN == 10 and kg.PLASEBO_TAMPON == 2
    assert (kg.ESLES_ALT, kg.ESLES_UST, kg.PERM_N, kg.PERM_TOHUM, kg.BOOT_Q) == (0.8, 2.0, 10_000, 1712, 0.025)
    assert kg.G_Y_KESIM == "2026-12-16 23:59:59" and kg.G_Y_KESIM[:10] in KART["metrik"]["Y"]
    grp = {}
    for h, k in B7.V1_GRUP.items():
        grp.setdefault(k, []).append(h)
    assert all(f"{'/'.join(v)}→{k}" in KART["v1_ozet"] for k, v in grp.items())
    assert O6.DONDUR == "20261216" and "DONDUR = 20261216" in KART["olay_tanimi"]["akd"]
