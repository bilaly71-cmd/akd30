"""K1 AKD kümesi üreticisi: tamamlanmış gün filtresi, kapanış net, 30 dk profil SIZINTI testi, tür, biçim."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_k1 as k  # noqa: E402


def _gun(tmp: Path, gun: str, son: int, bitir: bool = True):
    g = tmp / "data/raw/anlik" / gun
    (g / "seri").mkdir(parents=True)
    (g / "seri_hacim").mkdir()
    (g / "seri" / "0753.json").write_text(json.dumps({"AAA": [["ZZZ", 1, 9e12]]}))   # seans öncesi bayat kayıt: kullanılmamalı
    for m in range(9 * 60 + 55, son + 1):
        i = m - 595
        (g / "seri" / f"{m // 60:02d}{m % 60:02d}.json").write_text(json.dumps({"AAA": [["MLB", 0, 1e6 * i], ["HSY", 0, -2e6 * i], ["XXX", 0, 1e5]], "BBB": [["MLB", 0, 5e5]]}))
        (g / "seri_hacim" / f"{m // 60:02d}{m % 60:02d}.json").write_text(json.dumps({"AAA": 1e9, "BBB": 2e9}))


def test_yalniz_tamamlanmis_gun_ve_kapanis_net(tmp_path):
    _gun(tmp_path, "2026-01-05", 18 * 60 + 14)
    _gun(tmp_path, "2026-01-06", 13 * 60)            # yarım gün: dışarıda
    d = k.kur(tmp_path)
    assert d["gunler"] == ["2026-01-05"] and d["son"] == "2026-01-05"
    hi, ki = d["h"].index("AAA"), d["k"].index("MLB")
    net = {(a, b): v for a, b, v in d["net"]}
    i = 18 * 60 + 14 - 595
    assert net[(hi, ki)] == [round(1e6 * i / 1e6, 1)]
    assert d["hacim"][d["h"].index("BBB")] == [2000]


def test_profil_sizinti_yok_ve_saatler(tmp_path):
    _gun(tmp_path, "2026-01-05", 18 * 60 + 14)
    d = k.kur(tmp_path)
    assert d["prof"]["saatler"][0] == "10:00" and d["prof"]["saatler"][-1] == "18:00" and len(d["prof"]["saatler"]) == 17
    hi, ki = d["h"].index("AAA"), d["k"].index("MLB")
    pr = {(a, b): v for a, b, v in d["prof"]["c"]}[(hi, ki)][0]
    for s, v in zip(d["prof"]["saatler"], pr):
        m = k.dk(s)
        assert v == round(1e6 * (m - 595) / 1e6, 1), (s, v)      # saat t değeri t'deki kümülatif; t sonrası kayıt karışmaz


def test_tur_siniflari(tmp_path):
    _gun(tmp_path, "2026-01-05", 18 * 60 + 14)
    d = k.kur(tmp_path)
    t = dict(zip(d["k"], d["kt"]))
    assert t["MLB"] == 1 and t["HSY"] == 2 and t["XXX"] == 0


def test_kucuk_cift_net_tablosunda_yok(tmp_path):
    _gun(tmp_path, "2026-01-05", 18 * 60 + 14)
    d = k.kur(tmp_path)
    ki = d["k"].index("XXX")
    assert all(b != ki for _a, b, _v in d["net"])                  # 0,1 mn net < 1 mn eşik


def test_yaz_dosya(tmp_path):
    _gun(tmp_path, "2026-01-05", 18 * 60 + 14)
    c = tmp_path / "cikti" / "k1.json"
    k.yaz(c, tmp_path)
    assert json.loads(c.read_text(encoding="utf-8"))["v"] == 1
