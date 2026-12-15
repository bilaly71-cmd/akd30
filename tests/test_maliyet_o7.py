"""16.12 O7 (DEVAM madde 5): elle kalan 20 bp → maliyet sözleşmesi.

akd30_ps.MALIYET_BP (20.0) ve firsat_gunici.MALIYET (0,002) artık veri/islem_maliyet.json `stres_bp` en büyüğünden;
dosya okunamazsa eski 20 bp. Değer bugün birebir aynı (davranış değişmez); kalıp akd30_kanit/kurum/olay ile aynı.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_ps as PS  # noqa: E402
import firsat_gunici as GI  # noqa: E402
import karne_olcu as KO  # noqa: E402

MODULLER = (PS, GI)


def test_degerler_sozlesmeden_ve_birebir_ayni():
    assert max(KO.sozlesme()["stres_bp"]) == 20
    assert PS.MALIYET_BP == 20.0
    assert GI.MALIYET == 0.002
    for m in MODULLER:
        assert m._sozlesme_bp() == 20.0, m.__name__


@pytest.mark.parametrize("icerik", [None, "{bozuk", json.dumps({"stres_bp": []}), json.dumps({"x": 1}),
                                    json.dumps({"stres_bp": [0]}), json.dumps({"stres_bp": ["a"]})])
def test_okunamazsa_20(tmp_path, monkeypatch, icerik):
    if icerik is not None:
        (tmp_path / "veri").mkdir()
        (tmp_path / "veri/islem_maliyet.json").write_text(icerik, encoding="utf-8")
    for m in MODULLER:
        monkeypatch.setattr(m, "AKD", tmp_path)
        assert m._sozlesme_bp() == 20.0, m.__name__


def test_kaynak_gercekten_dosya(tmp_path, monkeypatch):
    (tmp_path / "veri").mkdir()
    (tmp_path / "veri/islem_maliyet.json").write_text(json.dumps({"stres_bp": [0, 5, 25]}), encoding="utf-8")
    for m in MODULLER:
        monkeypatch.setattr(m, "AKD", tmp_path)
        assert m._sozlesme_bp() == 25.0, m.__name__


def test_varsayilanlar_maliyete_bagli():
    """Fonksiyon varsayılanları modül sabitini taşır (tanım anında bağlanır): karne/calistir 20 bp ile koşar."""
    import inspect
    assert inspect.signature(PS.karne).parameters["maliyet_bp"].default == 20.0
    assert inspect.signature(PS.calistir).parameters["maliyet_bp"].default == 20.0
