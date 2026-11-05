import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_pano as pano  # noqa: E402


def _yaz(kok: Path, gun: str, okuma: str, satirlar):
    d = kok / "data/raw/anlik" / gun
    d.mkdir(parents=True)
    (d / "hisse_THYAO.json").write_text(json.dumps({"okuma": okuma, "veri_gunu": gun, "satirlar": satirlar}), encoding="utf-8")


def test_gun_sonu_kaydi_ham_akd_bicimine_cevrilir(tmp_path):
    _yaz(tmp_path, "2026-11-02", "2026-11-02T18:14:05",
         [{"kurum": "MLB", "net_lot": 100, "net_mal": 250.0, "hacim": 5000.0, "mal": 250.0}])
    out = pano.canli_gun_sonu("THYAO", tmp_path)
    assert out == {"2026-11-02": [["MLB", 100, 250.0, 20.0, 5000.0]]}
    assert pano.net_tl(out["2026-11-02"][0]) == 25000.0


def test_seans_ici_okuma_alinmaz(tmp_path):
    _yaz(tmp_path, "2026-11-03", "2026-11-03T15:30:00", [{"kurum": "MLB", "net_lot": 1, "hacim": 1, "mal": 1}])
    assert pano.canli_gun_sonu("THYAO", tmp_path) == {}
