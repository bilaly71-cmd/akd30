"""A10b altın dosya testi: holding_analiz (16.12.2026).
Sabitlenen: dk / dakika_vektor (3 dk taşıma) / ffill_tam / idx_onceki (akd30_sinyal, akd30_ps, bt1511_dakika_veri).
Girdi küçük sabit fikstür (tests/fikstur/altin_panel.npz = 15.12 panelinden 2 hisse, ya da elle yazılmış küçük girdi);
canlı veriye bağlı değil, ağ yok, canlı dosyaya yazmaz. Davranış BİLEREK değiştiyse: python tests/fikstur/uret_altin.py --yaz
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "fikstur"))
import uret_altin as U  # noqa: E402


def test_altin_holding_analiz():
    beklenen = U.beklenen()["holding_analiz"]
    simdi = U.hesap_holding_analiz()
    assert simdi == beklenen, "holding_analiz çıktısı altın dosyadan saptı (bilerek ise --yaz ile yeniden üret)"
