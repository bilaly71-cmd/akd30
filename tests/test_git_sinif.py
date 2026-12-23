"""23.12 C11: veri/ dosyalarının git sınıfı.

KAYIT (ileri kayıt, elle girilmiş ya da dışarıdan bir kez çekilmiş: kaybolursa geri gelmez) .gitignore'a düşmemeli; ÇIKTI (komutla yeniden
üretilir, her akşam değişir) yok sayılmalı. Tuzak: `veri/*.jsonl` gibi geniş bir desen ileri kayıtları sessizce git dışına atar."""
import shutil
import subprocess
from pathlib import Path

import pytest

AKD = Path(__file__).resolve().parents[1]
KAYIT = {"araclar/akd30_fiyat.json", "veri/aciga_gunluk.csv", "veri/akd_geri_2511.csv", "veri/alarm_rsi.json", "veri/birlesik_kayit.jsonl",
         "veri/d18t_liste.jsonl", "veri/dakika2212/kap_olay.json", "veri/gunici_kayit.jsonl", "veri/ileri_perakende.jsonl",
         "veri/gunici_defter_gecmis.json",   # önbellek gibi durur; 23.12 sınamasında 29 günün biri (13.11) aynı çıkmadı
         "veri/izleme_karne.jsonl", "veri/olcum_ilk30_son30.jsonl", "veri/olcum_viop_sapma.jsonl", "veri/ps_kayit.jsonl",
         "veri/saglik_tur.jsonl", "veri/sinyal_kayit.jsonl", "veri/b18_anlik/fark.jsonl", "veri/b18_anlik/ozet.jsonl",
         "veri/b18_anlik/hata.jsonl", "veri/b18_anlik/anlik/20261217_082939.json.gz",
         "veri/hisse_bant_model.json", "veri/ilk_saat_model.json", "veri/sinyal_f3_model.json"}
CIKTI = {"veri/alarm_teknik.jsonl", "veri/cfar_esik.json", "veri/ps_golge.json", "veri/firsat_dakika.json", "veri/firsat_gunluk.json",
         "veri/hisse_bant.json", "veri/sinyal_durum.json", "veri/b18_anlik/durum.json", "veri/duman_gecti.txt"}


def _yok_sayilan(yollar):
    if not shutil.which("git") or not (AKD / ".git").exists():
        pytest.skip("git yok")
    r = subprocess.run(["git", "-C", str(AKD), "check-ignore", "--no-index", *sorted(yollar)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode in (0, 1), r.stderr
    return set(r.stdout.split())


def test_ileri_kayit_yok_sayilmaz():
    assert _yok_sayilan(KAYIT) == set()


def test_uretilen_cikti_yok_sayilir():
    assert _yok_sayilan(CIKTI) == CIKTI
