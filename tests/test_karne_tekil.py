"""19.11 (tur 7, A4): karne tekilleme anahtarı aynı dakikadaki iki TA kuralını (K1 + K4/K8) tek alarm sayıp birini atıyordu
(19.11'de 3 K1 düştü). Düzeltme: kural anahtarda; kural taşımayan log satırı kuralsız eşleşir (ikiz sayım yok)."""
from __future__ import annotations

import json
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_karne as K  # noqa: E402

GUN = "2026-11-19"


def _ta(kural: str, **ek) -> dict:
    return {"an": "12:30", "tip": "ta_akd", "hisse": "THYAO", "kurum": "MLB", "onem": "orta",
            "id": f"{GUN}-ta-{kural}-THYAO-1230", "mesaj": "THYAO bölgede", "ta": {"kural": kural, "yon": "long"}, **ek}


def _kur(tmp_path: Path, monkeypatch, durum: list | None, log: list[str], olay: list[dict]) -> None:
    monkeypatch.setattr(K, "PANO", tmp_path)
    monkeypatch.setattr(K, "LOG", tmp_path / "a.log")
    if durum is not None:
        (tmp_path / "alarm_durum.json").write_text(json.dumps({"gun": GUN, "alarmlar": durum}), encoding="utf-8")
    (tmp_path / "a.log").write_text("".join(s + "\n" for s in log), encoding="utf-8")
    (tmp_path / f"ta_olay_{GUN}.jsonl").write_text(
        "".join(json.dumps(dict(a, kayit="alarm"), ensure_ascii=False) + "\n" for a in olay), encoding="utf-8")
    # durum yoksa replay koşar: testte boş replay (gerçek motor veri ister)
    monkeypatch.setitem(sys.modules, "akd30_alarm", types.SimpleNamespace(replay=lambda g: types.SimpleNamespace(alarmlar=[])))


def test_ayni_dakikada_iki_kural_ikisi_de_sayilir(tmp_path, monkeypatch):
    log = [f"{GUN} 12:30 [orta] ta_akd THYAO MLB | THYAO bölgede"]
    _kur(tmp_path, monkeypatch, [_ta("K1"), _ta("K4")], log, [_ta("K1"), _ta("K8")])
    al, _ = K.alarmlari_oku(GUN)
    kurallar = sorted(K._kural(a) for a in al)
    assert kurallar == ["K1", "K4", "K8"]          # eskiden yalnız ["K4"] kalıyordu
    assert [a["kyn"] for a in al if K._kural(a) == "K8"] == ["olay"]
    assert not [a for a in al if a["kyn"] == "log"]   # kuralsız log satırı aynı dakikadaki kuralların eşi: ikiz yok


def test_kuralsiz_log_olay_eslerine_devredilir(tmp_path, monkeypatch):
    log = [f"{GUN} 12:30 [orta] ta_akd THYAO MLB | THYAO bölgede"]
    _kur(tmp_path, monkeypatch, None, log, [_ta("K1"), _ta("K4")])
    al, _ = K.alarmlari_oku(GUN)
    assert sorted((a["kyn"], K._kural(a)) for a in al) == [("log", ""), ("olay", "K1"), ("olay", "K4")]
    # üretilen nüfus (ozet ile aynı süzgeç): kuralsız log satırı olay eşlerine devredilir → 2 alarm, ikiz yok
    _ak = lambda r: (r.get("an"), r.get("tip"), r.get("hisse"), r.get("kurum") or "")  # noqa: E731
    olay_ak = {_ak(r) for r in al if r.get("kyn") == K.KYN_OLAY}
    uretilen = [r for r in al if r.get("kyn") == K.KYN_OLAY or K._kural(r) or _ak(r) not in olay_ak]
    assert sorted(K._kural(r) for r in uretilen) == ["K1", "K4"]
