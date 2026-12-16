"""A20 (16.12.2026): BIST30 tek kaynak araclar/evren.py. Kopyaların hepsi ondan gelir; dönem sonu uyarısı nabızda."""
import datetime as dt
import sys
from pathlib import Path

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import evren  # noqa: E402


def test_evren_otuz_tekil_ve_degismez():
    assert len(evren.BIST30) == 30 and len(set(evren.BIST30)) == 30
    assert isinstance(evren.BIST30, tuple)
    assert all(k.isalnum() and k.isupper() for k in evren.BIST30)
    dt.date.fromisoformat(evren.DOGRULANDI); dt.date.fromisoformat(evren.DONEM_SON)
    assert evren.DOGRULANDI <= evren.DONEM_SON


def test_dort_modul_ayni_liste_ve_kopya():
    import akd30_anlik, akd30_pano, akd30_ta_bolge, bofa_davranis  # noqa: E401
    for m in (akd30_anlik, akd30_pano, akd30_ta_bolge, bofa_davranis):
        assert list(m.BIST30) == list(evren.BIST30), m.__name__
        assert isinstance(m.BIST30, list) and m.BIST30 is not evren.BIST30, m.__name__
    assert akd30_ta_bolge.SEMBOLLER == list(evren.BIST30) + ["XU030"]


def test_kaynakta_sabit_kopya_kalmadi():
    # 30'luk sabit liste yalnız evren.py'de (olcu_b17 ölçtüğü evreni belgeleyen donmuş kopyayı bilerek tutar)
    for ad in ("akd30_anlik.py", "akd30_pano.py", "akd30_ta_bolge.py", "bofa_davranis.py"):
        metin = (ARACLAR / ad).read_text(encoding="utf-8-sig")
        assert "AEFES AKBNK" not in metin and '"AEFES", "AKBNK"' not in metin, ad


def test_donem_gecti():
    son = dt.date.fromisoformat(evren.DONEM_SON)
    assert not evren.donem_gecti(son)
    assert evren.donem_gecti(son + dt.timedelta(days=1))
    assert evren.donem_gecti(dt.datetime.combine(son + dt.timedelta(days=2), dt.time(10, 30)))
    assert not evren.donem_gecti(evren.DOGRULANDI)


def test_nabiz_donem_uyarisi(tmp_path):
    import akd30_nabiz as N
    son = dt.date.fromisoformat(evren.DONEM_SON)
    kodlar = lambda g: {s["kod"] for s in N.kontrol(dt.datetime.combine(g, dt.time(21, 0)), pano=tmp_path)}  # noqa: E731
    assert "evren_donem" not in kodlar(son)
    assert "evren_donem" in kodlar(son + dt.timedelta(days=2))
