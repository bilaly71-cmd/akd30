"""A10b altın dosya testi: bt1511_sinyal (16.12.2026).
Sabitlenen: gun_sinyal: PS/PD/ED kuralları (akd30_kitap G1 PS tanımı bunu aynen kullanır).
Girdi küçük sabit fikstür (tests/fikstur/altin_panel.npz = 15.12 panelinden 2 hisse, ya da elle yazılmış küçük girdi);
canlı veriye bağlı değil, ağ yok, canlı dosyaya yazmaz. Davranış BİLEREK değiştiyse: python tests/fikstur/uret_altin.py --yaz
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "fikstur"))
import uret_altin as U  # noqa: E402


def test_altin_bt1511_sinyal():
    beklenen = U.beklenen()["bt1511_sinyal"]
    simdi = U.hesap_bt1511_sinyal(U.panel_oku())
    assert simdi == beklenen, "bt1511_sinyal çıktısı altın dosyadan saptı (bilerek ise --yaz ile yeniden üret)"
