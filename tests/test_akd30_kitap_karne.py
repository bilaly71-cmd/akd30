"""15.12.2026 (GELISIM_4x20 D01/D02/A15, hakem O3): kitap karnesi hükmü.
D02: asimetrik kapı — net ≤ 0 → "tutmuyor"; "tutuyor" yalnız keşif sonrası ≥20 gün, net > 0, gün-t ≥ KAPI_T; arası "belirsiz".
D01: keşif günleri (kesif_bitis ve öncesi) hükme girmez; tüm dönem üst alanlarda, keşif sonrası `oos` alt sözlüğünde yan yana.
A15: XU030 değeri an/açılış → etiket "açılıştan" (kitap.json rejim.metin + PORTAL akd30-kitap.js).
Hepsi sentetik arşivle (tmp); canlı ARSIV'e dokunmaz."""
from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_eylem as ae  # noqa: E402
import akd30_kitap as ak  # noqa: E402

JS = Path("C:/dev/PORTAL/public/akd30-kitap.js")


def _s(gun, fz, t, n=None):
    return {"n": n or gun * 10, "gun": gun, "isabet": 0.5, "fz_bp": fz, "t": t}


# ---------------------------------------------------------------- D02: kapı sınırları
def test_kapi_tek_sabit():
    assert ak.KAPI_T == 3.5 and ak.GUN_MIN == 20
    assert ak.KO.KAPI_T == ak.KAPI_T          # gereken gün hesabı aynı kapıyla


def test_gun_t_gun_ortalamasi_uzerinden():
    # gün ortalamaları 2, 4, 6 → ort 4, sd 2, t = 4 / (2/√3) = 3,46; olay sayısı ağırlık değil
    assert ak._gun_t({"a": [1, 3], "b": [4], "c": [6, 6, 6, 6]}) == 3.46
    assert ak._gun_t({"a": [5]}) is None              # tek gün: t yok
    assert ak._gun_t({"a": [5], "b": [5]}) is None    # sd 0: t yok


def test_bag_duzeltmesi_yalniz_kucultur():
    gun = [f"2026-12-{i + 1:02d}" for i in range(20)]
    bagli = {g: [10 + (8 if i % 10 < 5 else -8)] for i, g in enumerate(gun)}       # beşer günlük seriler: r yüksek
    ters = {g: [10 + (8 if i % 2 else -8)] for i, g in enumerate(gun)}             # her gün yön değiştirir: r < 0
    assert ak._gun_t(bagli) == ak._gun_t(ters) == ak._gun_tb(ters)                  # ters bağ t'yi büyütmez
    assert ak._gun_tb(bagli) < 0.7 * ak._gun_t(bagli)
    assert ak._gun_tb(dict(reversed(bagli.items()))) == ak._gun_tb(bagli)          # sıra tarihten gelir
    assert ak._gun_tb({"a": [5]}) is None and ak._gun_tb({"a": [5], "b": [5]}) is None


@pytest.mark.parametrize("tum,oos,beklenen", [
    (_s(19, 50, 9), _s(19, 50, 9), "izleme"),            # < 20 gün
    (_s(20, -1, -0.1), _s(20, 5, 4.0), "tutmuyor"),      # tüm dönem net ≤ 0 → t'ye bakmadan tutmuyor
    (_s(20, 0, 0.0), _s(20, 0, 0.0), "tutmuyor"),        # net 0 da tutmuyor (eski davranış)
    (_s(31, 10, 2.35), _s(20, -1, -0.2), "tutmuyor"),    # keşif sonrası ≥20 günde net ≤ 0
    (_s(31, 10, 2.35), _s(20, 6, 3.5), "tutuyor"),       # tam kapı
    (_s(31, 10, 2.35), _s(20, 6, 3.49), "belirsiz"),     # kapının hemen altı
    (_s(31, 10, 2.35), _s(20, 6, 5.0) | {"tb": 3.1}, "belirsiz"),   # ham t geçiyor ama ardışık günler bağlı
    (_s(31, 10, 2.35), _s(21, 6, 1.01), "belirsiz"),     # G1 bugünkü şekli (≥16.11 +5,8 t 1,01)
    (_s(31, 10, 5.0), _s(19, 6, 5.0), "belirsiz"),       # keşif sonrası < 20 gün: tutuyor olamaz
    (_s(31, 4, 1.46), _s(18, 3, 0.2), "belirsiz"),       # G2/L2 şekli
    (_s(29, -12, -0.51), _s(18, -38, -1.71), "tutmuyor"),  # L1 bugünkü şekli: tutmuyor KALIR (BofA notu kapalı)
])
def test_hukum_sinirlari(tum, oos, beklenen):
    assert ak.hukum(tum, oos) == beklenen


# ---------------------------------------------------------------- D01: keşif ayrımı (sentetik arşiv)
def _gunler(bas: str, bit: str) -> list[str]:
    g, son, out = dt.date.fromisoformat(bas), dt.date.fromisoformat(bit), []
    while g <= son:
        if g.weekday() < 5 and g.isoformat() not in ak.HARIC_GUN:
            out.append(g.isoformat())
        g += dt.timedelta(days=1)
    return out


@pytest.fixture
def arsiv(tmp_path, monkeypatch):
    for ad in ("KOK", "ANLIK", "PANO", "ARSIV"):
        monkeypatch.setattr(ak, ad, tmp_path / ad.lower())
    ak.ARSIV.mkdir(parents=True)

    def yaz(g1_kesif, g1_oos, l1):
        kesif, oos = _gunler("2026-11-02", "2026-11-13"), _gunler("2026-11-16", "2026-12-15")
        for i, g in enumerate(kesif + oos + ["2026-11-17"]):          # 17.11 hariç gün: karneye girmemeli
            f = g1_kesif(i) if g <= "2026-11-13" else g1_oos(i)
            a = {"gun": g, "gunici": [{"k": "G1", "hs": "AAA", "an": "11:00", "fz_bp": f},
                                      {"k": "G1", "hs": "BBB", "an": "12:00", "fz_bp": f}],
                 "liste": {"L1": [{"hs": "CCC", "fz_bp": l1(i)}]}}
            (ak.ARSIV / f"{g}.json").write_text(json.dumps(a), encoding="utf-8")
        return len(kesif), len(oos)
    return yaz


def test_kesif_gunleri_hukme_girmez_g1_belirsiz(arsiv):
    # keşifte +50 bp (şişirilmiş), sonrasında +20/−10 dönüşümlü (+5 ort, t < 3): tüm dönem parlak, hüküm belirsiz
    nk, no = arsiv(lambda i: 50, lambda i: 20 if i % 2 else -10, lambda i: 5)
    g1 = ak.karne()["G1"]
    assert g1["kesif_bitis"] == "2026-11-13"
    assert g1["gun"] == nk + no and g1["oos"]["gun"] == no            # 17.11 sayılmadı
    assert g1["oos"]["n"] == 2 * no and g1["n"] == 2 * (nk + no)
    assert g1["fz_bp"] > g1["oos"]["fz_bp"] > 0                        # keşif tüm dönemi şişirir
    assert g1["oos"]["t"] < ak.KAPI_T
    assert g1["durum"] == "belirsiz"                                   # eski kural "tutuyor" derdi (fz > 0)


def test_bag_alani_sayfaya_inmez_hukum_onu_okur(arsiv):
    arsiv(lambda i: 50, lambda i: 10 + (i % 3), lambda i: 5)
    g1 = ak.karne()["G1"]
    assert g1["oos"]["tb"] is not None and g1["oos"]["tb"] <= g1["oos"]["t"]
    assert {"tb", "tb_kn"} == set(ak.BAG_DETAY)                       # kitap.json'a inmez


def test_kesif_sonrasi_guclu_ise_tutuyor(arsiv):
    arsiv(lambda i: 50, lambda i: 10 + (i % 3), lambda i: 5)
    g1 = ak.karne()["G1"]
    assert g1["oos"]["t"] >= ak.KAPI_T and g1["durum"] == "tutuyor"


def test_l1_kesif_bitisi_18_11_ve_tutmuyor_bofa_notu_kapali(arsiv, monkeypatch):
    # L1 tüm dönem negatif → tutmuyor; eylem.py:151 (== "tutmuyor") BofA "yarın listede" notunu basmaz
    arsiv(lambda i: 5, lambda i: 5, lambda i: -12 if i % 3 else 6)
    kr = ak.karne()
    assert kr["L1"]["kesif_bitis"] == "2026-11-18"
    assert all(x["oos"]["gun"] < x["gun"] for x in (kr["L1"], kr["G1"]))
    assert kr["L1"]["durum"] == "tutmuyor"
    monkeypatch.setattr(ae, "_KARNE_KAPI", {})
    assert ae.mlb_karne_tutmuyor() is True


def test_l1_belirsizde_bofa_notu_kapisi_eski_davranis(arsiv, monkeypatch):
    # hakem O3: eylem.py:151 `== "tutmuyor"` kalır; yalnız tutmuyor notu kapatır (belirsiz kapatmaz)
    arsiv(lambda i: 5, lambda i: 5, lambda i: 30 if i % 2 else -10)
    assert ak.karne()["L1"]["durum"] == "belirsiz"
    monkeypatch.setattr(ae, "_KARNE_KAPI", {})
    assert ae.mlb_karne_tutmuyor() is False


def test_g1_kar_al_kapisi_yalniz_tutuyorda_acik(arsiv, monkeypatch):
    # 16.12 Bilal: "G1 notu belirsizde sussun" → eylem.py g1_karne_tutuyor() yalnız 'tutuyor'da True
    arsiv(lambda i: 50, lambda i: 20 if i % 2 else -10, lambda i: 5)
    assert ak.karne()["G1"]["durum"] == "belirsiz"
    monkeypatch.setattr(ae, "_KARNE_KAPI", {})
    assert ae.g1_karne_tutuyor() is False
    for p in ak.ARSIV.glob("*.json"):
        p.unlink()
    arsiv(lambda i: 50, lambda i: 10 + (i % 3), lambda i: 5)
    assert ak.karne()["G1"]["durum"] == "tutuyor"
    monkeypatch.setattr(ae, "_KARNE_KAPI", {})
    assert ae.g1_karne_tutuyor() is True
    monkeypatch.setattr(ak, "karne", lambda: 1 / 0)                  # karne okunamazsa not susar
    monkeypatch.setattr(ae, "_KARNE_KAPI", {})
    assert ae.g1_karne_tutuyor() is False and ae.mlb_karne_tutmuyor() is False


def test_gorunum_tutmaz_eylem_yalniz_tutmuyorda(arsiv):
    arsiv(lambda i: 50, lambda i: 20 if i % 2 else -10, lambda i: -12)
    d = ak.gorunum("2026-12-15", "12:00", {"xu030_gun_bp": 32, "gunici": [], "liste": None})
    ey = {r["k"]: r for r in d["kurallar"]}
    assert ey["L1"]["karne"]["durum"] == "tutmuyor" and ey["L1"]["eylem"] == ak.TUTMAZ_EYLEM
    assert ey["G1"]["karne"]["durum"] == "belirsiz" and ey["G1"]["eylem"] == "Koşmuş: uzundaysan kâr al (60 dk)"


# ---------------------------------------------------------------- A15: etiket
def test_rejim_metni_acilistan(arsiv):
    a = {"xu030_gun_bp": 32, "gunici": [], "liste": None}
    assert ak.gorunum("2026-12-15", "12:00", a)["rejim"]["metin"] == "XU030 açılıştan +0,32% · yarın liste eşit boy"
    assert ak.gorunum("2026-12-15", "18:15", a)["rejim"]["metin"].startswith("XU030 açılıştan kapanışa +0,32%")


def test_portal_kitap_js_etiketleri():
    if not JS.exists():
        pytest.skip("PORTAL yok")
    s = JS.read_text(encoding="utf-8")
    assert "'açılıştan'" in s and "? 'bugün' : gunAd(K.gun)" not in s           # A15
    assert "c.durum === 'belirsiz'" in s                                          # D02: belirsiz kendi etiketi
    assert "c.durum === 'tutmuyor') return '✕ tutmadı" in s and "kural(k)?.karne?.durum === 'tutmuyor'" in s  # soluk ✕ yalnız tutmuyor (değişmedi)
    node = shutil.which("node")
    if node:
        r = subprocess.run([node, "--check", str(JS)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
