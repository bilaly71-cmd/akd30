"""A10b altın dosya testi: bt1511_dakika_veri (16.12.2026).
Sabitlenen: yogun: seyrek anlık görüntü -> dakika ızgarası, tolerans 3/7 dk (akd30_sinyal panel kurulumu).
Girdi küçük sabit fikstür (tests/fikstur/altin_panel.npz = 15.12 panelinden 2 hisse, ya da elle yazılmış küçük girdi);
canlı veriye bağlı değil, ağ yok, canlı dosyaya yazmaz. Davranış BİLEREK değiştiyse: python tests/fikstur/uret_altin.py --yaz
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "fikstur"))
import uret_altin as U  # noqa: E402


def test_altin_bt1511_dakika_veri():
    beklenen = U.beklenen()["bt1511_dakika_veri"]
    simdi = U.hesap_bt1511_dakika_veri()
    assert simdi == beklenen, "bt1511_dakika_veri çıktısı altın dosyadan saptı (bilerek ise --yaz ile yeniden üret)"
