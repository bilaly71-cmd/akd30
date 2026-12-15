"""A03 (16.12): dosya bayatlık eşiği 25 → 8 dk + kurum profilinde veri günü (tarih) denetimi.
A05 (16.12): nabız zinciri halka testi (PC gövdesi → worker beyaz listesi → sayfa çipi); kopya #41 dersi: bir halka eksikse çip
"yapıldı" görünür ama canlıda yoktur."""
import datetime as dt
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_nabiz as N  # noqa: E402

SALI = dt.datetime(2026, 12, 15, 13, 40)


def _kur(tmp, profil: dict, son_m=13 * 60 + 39):
    v, p = tmp / "veri", tmp / "pano"
    v.mkdir(); p.mkdir()
    (v / "sinyal_durum.json").write_text(json.dumps({"gun": "2026-12-15", "son_m": son_m}))
    (p / "kurum_profil.json").write_text(json.dumps(profil))
    return v, p


def _kodlar(simdi, p, v):
    return [s["kod"] for s in N.kontrol(simdi, p, v)]


# ── A03 eşik ──
def test_esik_8_dk():
    assert N.DOSYA_GEC_DK == 8 and N.PROFIL_VERI_IS_GUNU == 1


@pytest.mark.parametrize("dk,beklenen", [(7, []), (9, ["bayat_smot.json"])])
def test_dosya_8_dk_sinirinda(tmp_path, dk, beklenen):
    v, p = _kur(tmp_path, {"uretim": "2026-12-15T09:56:00", "tarih": "2026-12-14"})
    f = p / "smot.json"
    f.write_text("{}")
    t = (SALI - dt.timedelta(minutes=dk)).timestamp()
    os.utime(f, (t, t))
    assert _kodlar(SALI, p, v) == beklenen


# ── A03 profil veri günü ──
def test_is_gunu_fark_hafta_sonu_ve_tatil():
    assert N.is_gunu_fark(dt.date(2026, 12, 11), dt.date(2026, 12, 14), set()) == 1      # Cuma → Pazartesi
    assert N.is_gunu_fark(dt.date(2026, 12, 14), dt.date(2026, 12, 15), set()) == 1      # Pazartesi → Salı
    assert N.is_gunu_fark(dt.date(2026, 10, 27), dt.date(2026, 10, 30), {dt.date(2026, 10, 29)}) == 2   # 29 Ekim sayılmaz
    assert dt.date(2026, 10, 29) in N._tatil()                                             # akd30_viop.TATIL okunuyor


def test_profil_veri_gunu_dun_saglikli(tmp_path):     # seans içinde tarih = D-1 normal (akd.csv akşam 20:30)
    v, p = _kur(tmp_path, {"uretim": "2026-12-15T09:56:00", "tarih": "2026-12-14"})
    assert _kodlar(SALI, p, v) == []


def test_profil_veri_gunu_bir_gun_kacinca_yakalanir(tmp_path):   # akşam çekimi düştü: Salı'da tarih Cuma
    v, p = _kur(tmp_path, {"uretim": "2026-12-15T09:56:00", "tarih": "2026-12-11"})
    s = N.kontrol(SALI, p, v)
    assert [x["kod"] for x in s] == ["profil_veri_bayat"] and "2 işlem günü" in s[0]["ayrinti"]


def test_profil_veri_gunu_seans_oncesi_bakilmaz(tmp_path):   # 09:56 ilk tur: arka plan yeniden üretimi henüz bitmemiş olabilir
    v, p = _kur(tmp_path, {"uretim": "2026-12-12T09:56:00", "tarih": "2026-12-11"})
    assert _kodlar(dt.datetime(2026, 12, 15, 9, 56), p, v) == []


def test_02_14_12_dersi_geriye(tmp_path):
    """02-14.12: akd.csv değişmedi, profil 'güncel' deyip döndü (uretim ve tarih donar). Son sağlıklı üretim 02.12 sabahı
    (tarih 01.12) varsayımıyla: eski kural (uretim > 4 takvim günü) ilk kez 07.12 Pazartesi; yeni kural 03.12 Perşembe yakalar
    (2 işlem günü erken; girdi durduktan sonraki ilk işlem günü)."""
    v, p = _kur(tmp_path, {"uretim": "2026-12-02T09:56:00", "tarih": "2026-12-01"})
    ilk_eski = ilk_yeni = None
    g = dt.date(2026, 12, 2)
    while g <= dt.date(2026, 12, 14):
        if g.weekday() < 5:
            k = _kodlar(dt.datetime.combine(g, dt.time(10, 30)), p, v)
            ilk_eski = ilk_eski or ("profil_bayat" in k and g)
            ilk_yeni = ilk_yeni or ("profil_veri_bayat" in k and g)
        g += dt.timedelta(days=1)
    assert ilk_yeni == dt.date(2026, 12, 3) and ilk_eski == dt.date(2026, 12, 7)


# ── A05 zincir halkaları (kod değişikliği yok; kilit) ──
PORTAL = Path(os.environ.get("PORTAL_KOK", "C:/dev/PORTAL"))


@pytest.mark.skipif(not (PORTAL / "src" / "akd30.js").exists(), reason="PORTAL deposu yok")
def test_nabiz_zinciri_halkalari():
    py = (Path(N.__file__).parent / "akd30_portal.py").read_text(encoding="utf-8")
    assert '"nabiz.json"' in py and 'ek["nabiz"]' in py                               # 1: PC gövdesi
    assert "nabiz: nesne(g.nabiz)" in (PORTAL / "src" / "akd30.js").read_text(encoding="utf-8")   # 2: worker beyaz listesi
    assert "ham.canli.nabiz" in (PORTAL / "public" / "akd30-nabiz.js").read_text(encoding="utf-8")   # 3: çip
    assert "ham: V" in (PORTAL / "public" / "akd30.js").read_text(encoding="utf-8")  # ham.canli = API nesnesi (boolean veri.canli değil)
    for sayfa in ("akd30.html", "akd30-klasik.html"):                                  # 4: script satırı
        assert "/akd30-nabiz.js" in (PORTAL / "public" / sayfa).read_text(encoding="utf-8"), sayfa
