import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_yorum as y  # noqa: E402


def _veri():
    go = [{"hisse": "AKBNK", "gun": "2026-11-03", "degisim": 2.0, "veri": "var"},
          {"hisse": "AKBNK", "gun": "2026-11-04", "degisim": 5.0, "veri": "var"},
          {"hisse": "THYAO", "gun": "2026-11-03", "degisim": -1.0, "veri": "yok"},
          {"hisse": "THYAO", "gun": "2026-11-04", "degisim": -2.0, "veri": "var"},
          {"hisse": "XU030", "gun": "2026-11-04", "degisim": 4.0, "veri": "endeks"}]
    donem = [{"hisse": "AKBNK", "kurum": "MLB", "net_tl": 2.5e9}, {"hisse": "THYAO", "kurum": "MLB", "net_tl": -4e8}]
    kb = [{"kurum": "MLB", "kurum_adi": "BofA", "net_tl": 2.1e9}, {"kurum": "FNY", "kurum_adi": "QNB", "net_tl": -1e9}]
    sinyal = [{"hisse": "AKBNK", "gun": "2026-11-04", "sinyal": y.ROL}]
    xu = [{"gun": "2026-11-03", "degisim": 1.0}, {"gun": "2026-11-04", "degisim": 4.0}]
    eski = [{"bolum": "ozet", "sira": 0, "baslik": "Kısaca", "metin": "16–30 Ekim eski"},
            {"bolum": "yorum", "sira": 6, "baslik": "Nasıl kullanmalı", "metin": "sabit"},
            {"bolum": "yorum", "sira": 3, "baslik": "Garanti eski", "metin": "eski"},
            {"bolum": "bulgu", "sira": 10, "baslik": "B", "metin": "kalır"}]
    return go, donem, kb, sinyal, xu, eski


def test_donem_metni_yeni_pencereyi_anlatir_ve_sabitler_korunur():
    out = y.uret(*_veri())
    oz = out[0]["metin"]
    assert oz.startswith("3–4 Kasım'da XU030 +%5,0 yükseldi; 30 hissede 1 artı, 1 eksi kapanış")
    assert "BofA (+2,10 mr TL)" in oz and "QNB (−1,00 mr TL)" in oz
    basliklar = [r["baslik"] for r in out]
    assert "Nasıl kullanmalı" in basliklar and "B" in basliklar and "Garanti eski" not in basliklar
    assert "4 Kas: AKBNK" in next(r["metin"] for r in out if r["baslik"].startswith("Rol"))
    assert "Eksik 1 hisse-gün: 3 Kas 1 hisse" in out[-1]["metin"]


def test_bicimler():
    assert y.tl(-858_100_000) == "−858 mn TL"
    assert y.donem_ad("2026-10-21", "2026-11-04") == "21 Eki–4 Kas"
    assert y.donem_ad_de("2026-10-21", "2026-11-04") == "21 Ekim–4 Kasım'da"
    assert y.donem_ad_de("2026-09-01", "2026-09-12") == "1–12 Eylül'de"
