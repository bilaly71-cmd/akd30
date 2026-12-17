"""Seans doğrulama canlı bağı (17.12.2026): araclar/seans_dogrula.tur + akd30_canli.dogrula_tur.
Ölçülen: (1) sabah koşusu SABAH'tan sonra bir kez, kapanıştan sonra yine bir kez; gün değişince sıfırlanır; (2) ✗ günde bir
kez uyarılır, gitmeyen uyarı sonraki koşuda yeniden denenir; (3) kontrol çökerse hata kaydedilir, aynı gün her turda yeniden
denenmez; (4) karne kontrolünde kapanış kademesinin (>=18:10, arsi) yavaşlığı ✗ değil, seans içi yavaşlık ✗; (5) izleme
kontrolü bugünün açığa verisi yoksa önceki günü dener, beklenen hüküm modülün ACIGA_HUKUM'u; (6) canlı döngüde akşam koşusu
arsi turundan SONRAKİ turda (aynı turda iki ağır adım yok). Gerçek canlı dosyaya dokunulmaz (tmp_path).
"""
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import seans_dogrula as sd  # noqa: E402

G = "2026-12-16"


def _k(ad, durum, kanit="k"):
    return {"ad": ad, "durum": durum, "kanit": kanit}


@pytest.fixture
def sahte(monkeypatch, tmp_path):
    durum = tmp_path / "seans_dogrula.json"
    st = {"n": 0, "K": [_k("a", "✓"), _k("b", "✗", "kanıt b"), _k("c", "?")], "hata": None}

    def kontrol(gun=None):
        st["n"] += 1
        if st["hata"]:
            raise st["hata"]
        return {"gun": gun, "kontroller": st["K"]}

    monkeypatch.setattr(sd, "kontrol", kontrol)
    return st, durum


def test_sabah_bir_kez_aksam_bir_kez(sahte):
    st, durum = sahte
    assert sd.tur("10:19", gun=G, durum=durum) == ""            # SABAH öncesi koşu yok
    assert st["n"] == 0 and not durum.exists()
    m = sd.tur("10:20", gun=G, durum=durum)
    assert m == "doğrula sabah ✓1 ✗1 ?1 (b)" and st["n"] == 1
    assert sd.tur("10:21", gun=G, durum=durum) == "" and st["n"] == 1
    assert sd.tur("18:11", gun=G, durum=durum) == "" and st["n"] == 1   # kapanış bitmedi
    assert sd.tur("18:13", kapanis_bitti=True, gun=G, durum=durum).startswith("doğrula aksam")
    assert sd.tur("18:14", kapanis_bitti=True, gun=G, durum=durum) == "" and st["n"] == 2
    d = json.loads(durum.read_text(encoding="utf-8"))
    assert d["gun"] == G and d["sabah"]["say"] == {"✓": 1, "✗": 1, "?": 1} and d["aksam"]["an"] == "18:13"


def test_sabah_penceresi_kapanista_kapali(sahte):
    st, durum = sahte
    assert sd.tur("18:10", gun=G, durum=durum) == ""            # >= KAPANIS: sabah koşusu yok, yalnız akşam
    assert st["n"] == 0


def test_gun_degisince_sifirlanir(sahte):
    st, durum = sahte
    sd.tur("10:20", gun=G, durum=durum)
    assert sd.tur("10:20", gun="2026-12-17", durum=durum).startswith("doğrula sabah")
    assert st["n"] == 2 and json.loads(durum.read_text(encoding="utf-8"))["gun"] == "2026-12-17"


def test_uyari_gunde_bir_gitmezse_tekrar(sahte):
    st, durum = sahte
    giden = []
    sd.tur("10:20", gun=G, durum=durum, uyar=lambda m: False)  # Telegram gitmedi
    sd.tur("18:13", kapanis_bitti=True, gun=G, durum=durum, uyar=lambda m: giden.append(m))   # None = gitti
    assert len(giden) == 1 and "aksam 18:13" in giden[0] and "b: kanıt b" in giden[0]
    assert json.loads(durum.read_text(encoding="utf-8"))["uyarildi"] == ["b"]


def test_ayni_bozuk_aksamda_tekrar_uyarilmaz_yenisi_uyarilir(sahte):
    st, durum = sahte
    giden = []
    sd.tur("10:20", gun=G, durum=durum, uyar=giden.append)
    st["K"] = st["K"] + [_k("d", "✗", "yeni")]
    sd.tur("18:13", kapanis_bitti=True, gun=G, durum=durum, uyar=giden.append)
    assert len(giden) == 2 and "b:" not in giden[1] and "d: yeni" in giden[1]


def test_kontrol_hatasi_kaydedilir_tekrar_denenmez(sahte):
    st, durum = sahte
    st["hata"] = RuntimeError("bozuk")
    assert sd.tur("10:20", gun=G, durum=durum) == "doğrula sabah RuntimeError"
    assert sd.tur("10:21", gun=G, durum=durum) == "" and st["n"] == 1
    assert "RuntimeError" in json.loads(durum.read_text(encoding="utf-8"))["sabah"]["hata"]


def test_aksam_olcum_yazilir_sabah_yazilmaz(sahte, monkeypatch, tmp_path):
    st, durum = sahte
    tur = tmp_path / "tur.jsonl"
    tur.write_text("".join(json.dumps({"t": f"{G}T{h}:00", "sn": s, "portal": True}, separators=(",", ":")) + "\n"
                           for h, s in (("09:55", 30.0), ("09:56", 9.0), ("09:57", 10.0))) + '{"t":"2026-12-15T10:00:00","sn":5}\n',
                   encoding="utf-8")
    ta = tmp_path / "ta.log"
    ta.write_text(f"gün {G} üretim 1\nTHYAO 1H [yahoo] bölge x\n", encoding="utf-8")
    monkeypatch.setattr(sd, "TUR", tur)
    monkeypatch.setattr(sd, "TA_LOG", ta)
    sd.tur("10:20", gun=G, durum=durum)
    m = sd.tur("18:13", kapanis_bitti=True, gun=G, durum=durum)
    assert "tur 3 p50" in m and "portal %100" in m
    d = json.loads(durum.read_text(encoding="utf-8"))
    assert "olcum" not in d["sabah"] and d["aksam"]["olcum"]["tur"]["tur"] == 3
    assert d["aksam"]["olcum"]["ta"]["kosu"] == 1 and d["aksam"]["olcum"]["ta"]["yahoo_satir"] == 1


def test_aksam_olcum_hatasi_dogrulamayi_bozmaz(sahte, monkeypatch):
    st, durum = sahte

    def patla(gun):
        raise OSError("yok")
    monkeypatch.setattr(sd, "gun_olcum", patla)
    assert sd.tur("18:13", kapanis_bitti=True, gun=G, durum=durum) == "doğrula aksam ✓1 ✗1 ?1 (b)"
    assert "OSError" in json.loads(durum.read_text(encoding="utf-8"))["aksam"]["olcum"]["hata"]


# ---- kontrol(): karne kapanış kademesi + izleme önceki gün (geçici log/defter) ----

@pytest.fixture
def dunya(monkeypatch, tmp_path):
    pano = tmp_path / "pano"; pano.mkdir()
    (pano / "kitap.json").write_text(json.dumps({"gun": G, "saat": "18:12", "kurallar": [{"karne": {"guc": 1, "bos": 1}}]}),
                                     encoding="utf-8")
    yol = {"LOG": tmp_path / "canli.log", "TA_LOG": tmp_path / "ta.log", "TUR": tmp_path / "tur.jsonl",
           "NABIZ": tmp_path / "nabiz.json", "PORTAL_SON": tmp_path / "ps.json", "PANO": pano}
    for k, v in yol.items():
        monkeypatch.setattr(sd, k, v)
    yol["NABIZ"].write_text(json.dumps({"gun": G, "an": "18:13", "sorun": []}), encoding="utf-8")
    yol["TA_LOG"].write_text(f"gün {G} üretim\n[fintables] XU030\n", encoding="utf-8")
    aciga = {}
    monkeypatch.setattr(sd, "_izleme_mod", lambda: types.SimpleNamespace(
        ACIGA_HUKUM="RED X", karne_oku=lambda: [], guncelle=lambda s, g: g,
        izleme=lambda g, gun: {"aciga": aciga.get(gun)}))

    def kur(karne_1200=2.0):
        yol["LOG"].write_text("\n".join([
            "[=== 2026-12-15 ===]", "[18:00] 30/30 hisse, 9.0 sn",
            f"[=== {G} ===]",
            "[09:55] 30/30 hisse, 31.0 sn | kurum_profil: 2026-12-15 vurguncu 16 çift",
            "[09:56] 30/30 hisse, 9.0 sn | 100✓",
            "[12:00] 30/30 hisse, 9.0 sn",
            "[18:12] 30/30 hisse, 141.0 sn | arsi: 2040 alarm"]) + "\n", encoding="utf-8")
        sat = [(f"{G}T09:55:00", 2.0), (f"{G}T09:56:00", 2.0), (f"{G}T12:00:00", karne_1200), (f"{G}T18:12:00", 128.5)]
        yol["TUR"].write_text("".join(json.dumps({"t": t, "sn": 9, "portal": True, "adim": {"karne": k}},
                                                 separators=(",", ":")) + "\n" for t, k in sat), encoding="utf-8")
        return {r["ad"]: r for r in sd.kontrol(G)["kontroller"]}
    return kur, aciga


def test_karne_kapanis_kademesi_bozuk_sayilmaz(dunya):
    kur, _ = dunya
    r = kur()
    assert r["karne() ~10 sn"]["durum"] == "✓" and "kapanış kademesi" in r["karne() ~10 sn"]["kanit"]
    r = kur(karne_1200=45.0)
    assert r["karne() ~10 sn"]["durum"] == "✗" and "12:00" in r["karne() ~10 sn"]["kanit"]


def test_izleme_bugun_yoksa_onceki_gun(dunya):
    kur, aciga = dunya
    assert kur()["izleme aciga.hukum"]["durum"] == "?"                       # hiçbir günde açığa verisi yok
    aciga["2026-12-15"] = {"hukum": "RED X", "liste": [1, 2]}
    r = kur()["izleme aciga.hukum"]
    assert r["durum"] == "✓" and "2026-12-15" in r["kanit"]                   # bugün yok -> önceki gün
    aciga[G] = {"liste": [1]}                                                 # veri var, hüküm bağlanmamış
    assert kur()["izleme aciga.hukum"]["durum"] == "✗"
    aciga[G] = {"hukum": "RED X", "liste": [1]}
    assert kur()["izleme aciga.hukum"]["durum"] == "✓"


# ---- akd30_canli.dogrula_tur: kapanış sırası ----

def test_canli_aksam_kosusu_arsi_turundan_sonra(monkeypatch):
    import akd30_canli as c
    cagri = []
    monkeypatch.setitem(sys.modules, "seans_dogrula", types.SimpleNamespace(
        tur=lambda an, kapanis_bitti=False, uyar=None: cagri.append((an, kapanis_bitti)) or ""))
    for ad, fn, don in (("akd30_karne", "guncelle", "karne ok"), ("akd30_gunsonu", "tur", "gün sonu ok"),
                        ("akd30_rsi_alarm", "gunluk", "arsi ok")):
        monkeypatch.setitem(sys.modules, ad, types.SimpleNamespace(**{fn: lambda d=don: d}))
    monkeypatch.setattr(c, "_karne", {"ilk": False, "kapanis": False, "bekleyen": []})
    for an in ("18:09", "18:10", "18:11", "18:12", "18:13"):
        c.dogrula_tur(an)   # canlı turdaki sıra: doğrula, sonra karne
        c.karne_tur(an)
    assert cagri == [("18:09", False), ("18:10", False), ("18:11", False), ("18:12", False), ("18:13", True)]


def test_canli_dogrula_hatasi_donguyu_durdurmaz(monkeypatch):
    import akd30_canli as c

    def patla(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setitem(sys.modules, "seans_dogrula", types.SimpleNamespace(tur=patla))
    assert c.dogrula_tur("10:20") == " | doğrula RuntimeError"
