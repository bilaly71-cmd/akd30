"""A10b altın dosya testi: sinyal_f2 (16.12.2026).
Sabitlenen: canli_tespit: F2 metaemir başlangıcı, her karar dakikası 600-1090 (akd30_sinyal f2_aday girdisi; orada hata except ile yutulur).
Girdi küçük sabit fikstür (tests/fikstur/altin_panel.npz = 15.12 panelinden 2 hisse, ya da elle yazılmış küçük girdi);
canlı veriye bağlı değil, ağ yok, canlı dosyaya yazmaz. Davranış BİLEREK değiştiyse: python tests/fikstur/uret_altin.py --yaz
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "fikstur"))
import uret_altin as U  # noqa: E402


def test_altin_sinyal_f2():
    beklenen = U.beklenen()["sinyal_f2"]
    simdi = U.hesap_sinyal_f2(U.panel_oku())
    assert simdi == beklenen, "sinyal_f2 çıktısı altın dosyadan saptı (bilerek ise --yaz ile yeniden üret)"
