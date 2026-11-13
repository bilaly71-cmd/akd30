"""13.11.2026: Defter durustluk satirlari - endekse gore fazla (XU030 ayni pencere) ve sim-canli farki."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import firsat_gunici as gi  # noqa: E402
import gunici_ogren as go  # noqa: E402


def _xu_gun(kok: Path, gun: str, f: dict) -> None:
    (kok / gun).mkdir(parents=True, exist_ok=True)
    (kok / gun / "fiyat_1dk.json").write_text(json.dumps({"f": {"XU030": f}}), encoding="utf-8")


def test_endeks_ekle_pencere_ve_dokunmazlik():
    xs = {gi.fd.dk("10:29"): 100.0, gi.fd.dk("11:00"): 100.2}
    rows = [{"gun": "g", "saat": "10:30", "cikis_saat": "11:05", "yon": 1, "durum": "kapandi", "getiri_bp": 50.0},   # 10:30 -> ileri doldurma 10:29
            {"gun": "g", "saat": "10:30", "cikis_saat": "11:05", "yon": 1, "durum": "kapandi", "getiri_bp": 10.0, "xu_bp": 7.0, "fazla_bp": 3.0},
            {"gun": "g", "saat": "10:30", "yon": 1, "durum": "acik", "getiri_bp": 5.0},
            {"gun": "g", "saat": "09:00", "cikis_saat": "11:05", "yon": 1, "durum": "kapandi", "getiri_bp": 1.0}]   # giriste XU030 yok
    assert gi.endeks_ekle(rows, xs)
    assert rows[0]["xu_bp"] == 20.0 and rows[0]["fazla_bp"] == 30.0
    assert rows[1]["xu_bp"] == 7.0 and rows[1]["fazla_bp"] == 3.0          # var olan alan degismez
    assert "xu_bp" not in rows[2] and "xu_bp" not in rows[3]
    assert not gi.endeks_ekle(rows, xs)                                   # ikinci kez: degisiklik yok
    e = gi.endeks_ozet([r for r in rows if r["durum"] == "kapandi"])
    assert e["n"] == 2 and e["fazla_bp"] == 16.5 and e["arti"] == 2


def test_defter_gecmis_bir_kez_tamamlanir(tmp_path, monkeypatch):
    kok = tmp_path / "anlik"; _xu_gun(kok, "2026-11-11", {"10:30": 100.0, "11:00": 99.9})
    monkeypatch.setattr(gi.fd, "KOK", kok)
    monkeypatch.setattr(gi, "KAYIT", tmp_path / "kayit.jsonl")
    (tmp_path / "kayit.jsonl").write_text(json.dumps({"gun": "2026-11-11", "t": 630, "h": "X", "yon": 1}) + "\n", encoding="utf-8")
    gp = tmp_path / "gecmis.json"; monkeypatch.setattr(gi, "DEFTER_GECMIS", gp)
    satir = {"gun": "2026-11-11", "saat": "10:30", "h": "X", "yon": 1, "giris": 10.0, "durum": "kapandi", "tur": "sinyal", "cikis_saat": "11:00", "getiri_bp": 20.0, "adim": 0}
    gp.write_text(json.dumps({"2026-11-11": [satir]}), encoding="utf-8")
    kar = tmp_path / "karne.jsonl"; monkeypatch.setattr(gi, "OGREN_KARNE", kar)
    kar.write_text("\n".join(json.dumps(x) for x in [
        {"gun": "2026-11-10", "sim_bugun": {"n": 3}},
        {"tarih": "2026-11-11 22:41", "rsi_motor": {}},
        {"gun": "2026-11-11", "sim_canli": {"sim_bp": 10.0, "canli_bp": 4.0, "fark_bp": -6.0}},
        {"gun": "2026-11-12", "sim_canli": {"sim_bp": 9.8, "canli_bp": 11.8, "fark_bp": 2.0}}]) + "\n", encoding="utf-8")
    r = gi.defter(np.array([600]), {}, "2026-11-13", {"dondurma": "2026-11-10"})
    s = json.loads(gp.read_text(encoding="utf-8"))["2026-11-11"][0]
    assert s["xu_bp"] == -10.0 and s["fazla_bp"] == 30.0 and s["getiri_bp"] == 20.0   # eksik alan eklendi, eski alan ayni
    o = r["ozet"]
    assert o["endeks"]["n"] == 1 and o["endeks"]["fazla_bp"] == 30.0
    sc = o["sim_canli"]
    assert sc["k"] == 2 and sc["son"]["gun"] == "2026-11-12" and sc["ort_bp"] == -2.0
    m = gp.stat().st_mtime_ns
    gi.defter(np.array([600]), {}, "2026-11-13", {"dondurma": "2026-11-10"})
    assert gp.stat().st_mtime_ns == m                                            # ikinci turda yeniden yazilmaz


def test_sim_canli_ve_karne_tamamla(monkeypatch):
    rows = [{"gun": "g", "durum": "kapandi", "getiri_bp": 10.0, "fazla_bp": 4.0, "xu_bp": 6.0},
            {"gun": "g", "durum": "kapandi", "getiri_bp": -2.0, "fazla_bp": -1.0, "xu_bp": -1.0},
            {"gun": "g", "durum": "acik", "getiri_bp": 50.0}]
    monkeypatch.setattr(go.gi, "canli_satirlar", lambda g, T, D, k: rows)
    r = go.sim_canli("g", None, None, {}, {"n": 5, "ort_bp": 9.0})
    assert r == {"sim_bp": 9.0, "sim_n": 5, "canli_bp": 4.0, "canli_n": 2, "canli_fazla_bp": 1.5, "fark_bp": -5.0}
    assert go.sim_canli("g", None, None, {}, {"n": 0}) is None
    s = json.dumps({"gun": "g", "sim_bugun": {"n": 5}})
    yeni = json.loads(go.karne_tamamla(s, {"g": r}))
    assert yeni["sim_canli"]["fark_bp"] == -5.0 and yeni["sim_bugun"] == {"n": 5}
    var = json.dumps({"gun": "g", "sim_canli": {"fark_bp": 1.0}})
    assert go.karne_tamamla(var, {"g": r}) == var                                 # var olan alan degismez
