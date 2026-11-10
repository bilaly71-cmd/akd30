import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import firsat_kap as fk  # noqa: E402


def test_siniflandir_turler():
    assert fk.siniflandir("Pay Geri Alım İşlemleri", "") == "geri_alim"
    assert fk.siniflandir("Yeni İş İlişkisi", "sözleşme imzalandı") == "sozlesme_is"
    assert fk.siniflandir("Bedelsiz Sermaye Artırımı", "") == "sermaye"
    assert fk.siniflandir("Kar Payı Dağıtım", "") == "temettu"
    assert fk.siniflandir("Dava Hakkında", "") == "hukuk"
    assert fk.siniflandir("Genel Kurul", "gündem") is None


def test_ham_yoksa_bos(tmp_path, monkeypatch):
    monkeypatch.setattr(fk, "HAM", tmp_path / "yok.jsonl")
    monkeypatch.setattr(fk, "CIKTI", tmp_path / "c.json")
    assert fk.main([]) == 0
