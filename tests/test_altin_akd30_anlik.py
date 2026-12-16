"""A10b altın dosya testi: akd30_anlik (16.12.2026).
Sabitlenen: main: hisse_<KOD>.json -> anlik.json + anlik_ozet.json (canlı turun çekirdek yazıcısı; eski gün sayılmaz, eksik hisse 'yok'); geçici klasörde.
Girdi küçük sabit fikstür (tests/fikstur/altin_panel.npz = 15.12 panelinden 2 hisse, ya da elle yazılmış küçük girdi);
canlı veriye bağlı değil, ağ yok, canlı dosyaya yazmaz. Davranış BİLEREK değiştiyse: python tests/fikstur/uret_altin.py --yaz
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "fikstur"))
import uret_altin as U  # noqa: E402


def test_altin_akd30_anlik():
    beklenen = U.beklenen()["akd30_anlik"]
    simdi = U.hesap_akd30_anlik()
    assert simdi == beklenen, "akd30_anlik çıktısı altın dosyadan saptı (bilerek ise --yaz ile yeniden üret)"
