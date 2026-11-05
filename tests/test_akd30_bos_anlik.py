"""Boş anlık görüntü (çekim hatası) sahte 'ani' alarmı üretmemeli (03.11 17:42 olayı)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_alarm  # noqa: E402


def test_bos_anlik_ani_alarm_uretmez():
    m = akd30_alarm.Motor("2026-11-03")
    seri_dolu = {"AKBNK": [["MLB", 1_000_000, -443_000_000]]}
    m.adim("17:39", "30", seri_dolu, {"AKBNK": 10e9})
    assert m.adim("17:41", "30", {}, {"AKBNK": 10e9}) == []
    sonra = m.adim("17:42", "30", seri_dolu, {"AKBNK": 10e9})
    assert not [a for a in sonra if a["tip"].startswith("ani_")]
