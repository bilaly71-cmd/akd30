"""16.11 (S6): hafif gövde 40 KB gzip bütçesi — bol() kesintileri ve kesilenin ağırda durması; gün sonu W2 #7/#8 cümleleri."""
import copy
import gzip
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_gunsonu as gs  # noqa: E402
import akd30_portal as ap  # noqa: E402


def _govde(n_alarm=60, n_satir=72):
    return {"gun": "2026-11-16", "saat": "12:00", "anlik": [], "anlik_ozet": [{"gun": "2026-11-16"}],
            "alarmlar": [{"id": f"a{i}", "an": "10:%02d" % (i % 60), "mesaj": "uzun mesaj " * 8} for i in range(n_alarm)],
            "firsat": {"gunici": {"defter": {"ozet": {"toplam": n_satir}, "satir": [{"i": i, "neden": "x" * 60} for i in range(n_satir)]}}},
            "pencere": {"an": "12:00", "etki": {"THYAO": {"MLB": ["10:00", None, "11:00", None, "a"]}},
                        "devir": {"gun": "2026-11-13", "h": {}}, "mg": {"bas": "11:00", "h": {}},
                        "p": {"5": {"bas": "11:55", "bit": "12:00", "kart": {}}}, "skor": {"g": {}, "5": {}}}}


def test_alarm_ve_defter_kesintisi_agirda_durur():
    d = _govde()
    once = copy.deepcopy(d)
    h, a = ap.bol(d)
    assert d == once, "girdi değişmemeli"
    assert len(h["alarmlar"]) <= ap.HAFIF_ALARM
    assert len(h["alarmlar"]) + len(a["alarmlar_eski"]) == 60, "hiçbir alarm kaybolmamalı"
    assert [r["id"] for r in a["alarmlar_eski"]] + [r["id"] for r in h["alarmlar"]] == [r["id"] for r in d["alarmlar"]]
    df = h["firsat"]["gunici"]["defter"]
    assert len(df["satir"]) == ap.HAFIF_DEFTER_SATIR and df["ozet"]["toplam"] == 72, "özet kalır, son satırlar görünür"
    assert a["defter_satir"] == d["firsat"]["gunici"]["defter"]["satir"], "tüm satırlar ağırda"
    assert "etki" not in h["pencere"] and a["etki"] == d["pencere"]["etki"]


def test_az_satirda_kirpma_yok():
    d = _govde(n_alarm=5, n_satir=2)
    h, a = ap.bol(d)
    assert len(h["alarmlar"]) == 5 and a["alarmlar_eski"] is None
    # 18.11 (şef): HAFIF_DEFTER_SATIR 3'e geri alındı (AG.lazim defter sekmesini saymıyor, boş defter yanlış
    # cümle gösteriyordu). Sınırın altında kırpma olmaz: satırlar hafifte kalır, ağıra kopya düşmez.
    assert h["firsat"]["gunici"]["defter"]["satir"] == d["firsat"]["gunici"]["defter"]["satir"]
    assert a["defter_satir"] is None, "sınırın altında ağıra kopya gitmez"
    h2, a2 = ap.bol(_govde(n_alarm=5, n_satir=0))
    assert a2["defter_satir"] is None and h2["firsat"]["gunici"]["defter"]["satir"] == []


def test_butce_asilirsa_kademeli_iner():
    d = _govde(n_alarm=400)
    d["anlik"] = [{"hisse": "H%03d" % i, "kurum": "K%02d" % (i % 40), "net_tl": i * 1000, "not": "dolgu " * 20} for i in range(900)]
    h, a = ap.bol(d)
    assert len(h["alarmlar"]) < 400, "bütçe aşımında alarm kırpılır"
    assert len(h["alarmlar"]) + len(a["alarmlar_eski"]) == 400
    assert len(gzip.compress(ap._js(h), 6)) <= ap.HAFIF_BUTCE, "kırpma sonrası bütçeye inmeli"
    if "devir" not in h["pencere"]:
        assert a["devir"] == d["pencere"]["devir"], "alarm yetmezse devir ağıra geçer, kaybolmaz"
    assert set(d) - {"yakin"} <= set(h), "bütçe aşsa da üst düzey anahtar silinmez"
    assert len(gzip.compress(ap._js(a), 6)) > 0


def test_ust_duzey_anahtar_silinmez():
    d = _govde()
    h, _ = ap.bol(d)
    assert set(d) - {"yakin"} <= set(h)


def test_alarm_satiri_yon_iddiasi_icermez():
    s = gs._alarm_satiri(82, [True] * 22 + [False] * 16, 3)
    assert "22/38" in s and "yazı-tura" not in s and "ipucu" in s
    assert gs._alarm_satiri(82, [True] * 5 + [False] * 5, 0).count("yazı-tura") == 1
    assert "henüz yok" in gs._alarm_satiri(4, [], 0)
    for s2 in (s, gs._alarm_satiri(4, [], 0)):
        assert "en iyi" not in s2 and "yükselir" not in s2 and "Bak" not in s2
        assert s2.endswith("alarm tek başına karar tetiği değil.")


def test_strateji_satiri_veri_yoksa_none():
    assert gs._strateji_satiri("1999-01-01") is None


def test_hafifte_kalan_alarmlar_en_yenileridir():
    """alarmlar.json yeniden eskiye gelir (akd30_alarm.py: reverse=True). 23.12'de telefonda 18:06 yerine 11:03-11:20 alarmları duruyordu."""
    al = [{"id": f"a{i}", "an": f"{17 - i // 6:02d}:{(59 - i * 10) % 60:02d}", "mesaj": "m"} for i in range(45)]
    al = sorted(al, key=lambda a: a["an"], reverse=True)
    for girdi in (al, al[::-1]):
        d = _govde(); d["alarmlar"] = girdi; h, a = ap.bol(d)
        assert {x["id"] for x in h["alarmlar"]} == {x["id"] for x in al[:len(h["alarmlar"])]} and h["alarmlar"][-1]["an"] == al[0]["an"]
        tum = [x["an"] for x in a["alarmlar_eski"] + h["alarmlar"]]
        assert tum == sorted(tum) and len(tum) == 45        # site eskiler + hafif diye ekler: birleşik liste zaman sırasında
