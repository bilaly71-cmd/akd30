import datetime as dt, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "araclar"))
import akd30_nabiz as N

BUGUN = dt.datetime(2026, 12, 15, 13, 40)   # Salı seans içi


def _kur(tmp, son_m, uretim="2026-12-15T09:00:00"):
    v, p = tmp / "veri", tmp / "pano"; v.mkdir(); p.mkdir()
    (v / "sinyal_durum.json").write_text(json.dumps({"gun": "2026-12-15", "son_m": son_m}))
    (p / "kurum_profil.json").write_text(json.dumps({"uretim": uretim}))
    return v, p


def test_03_12_hatasi_yakalanir(tmp_path):   # ileri atlamış durum (son_m 18:00) seans içinde
    v, p = _kur(tmp_path, 1080)
    assert [s["kod"] for s in N.kontrol(BUGUN, p, v)] == ["sinyal_ileri"]


def test_saglikli_bos(tmp_path):
    v, p = _kur(tmp_path, 13 * 60 + 39)
    assert N.kontrol(BUGUN, p, v) == []


def test_durmus_motor(tmp_path):
    v, p = _kur(tmp_path, 12 * 60)
    assert N.kontrol(BUGUN, p, v)[0]["kod"] == "sinyal_geri"


def test_seans_disi_ve_hafta_sonu_sessiz(tmp_path):
    v, p = _kur(tmp_path, 1080)
    assert N.kontrol(dt.datetime(2026, 12, 15, 19, 0), p, v) == []
    assert N.kontrol(dt.datetime(2026, 12, 19, 13, 0), p, v) == []


def test_profil_bayat_ve_log_imzasi(tmp_path):
    v, p = _kur(tmp_path, 13 * 60 + 39, uretim="2026-12-02T09:00:00")
    k = {s["kod"] for s in N.kontrol(BUGUN, p, v, log_son=["[13:35] x | kurum_profil: HATA OverflowError"])}
    assert k == {"profil_bayat", "log_kurum_profil: HATA"}


def test_tur_gunde_bir_kez_uyarir(tmp_path):
    v, p = _kur(tmp_path, 1080)
    msgs, c = [], tmp_path / "nabiz.json"
    for _ in range(3):
        N.tur("13:40", uyar=msgs.append, simdi=BUGUN, cikti=c, pano=p, veri=v)
    assert len(msgs) == 1 and json.loads(c.read_text())["sorun"]


def test_eski_log_satiri_uyari_vermez(tmp_path):
    v, p = _kur(tmp_path, 13 * 60 + 39)
    assert N.kontrol(BUGUN, p, v, log_son=["[11:00] x | kurum_profil: HATA OverflowError"]) == []
