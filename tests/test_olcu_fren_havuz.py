"""olcu_fren_havuz: sayım getiri okumaz, F_T takvim portföyüyle aynı, plan dışı bakış hüküm basmaz, geç kayıt ve eski gün sayılmaz."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar")); sys.path.insert(0, str(Path(__file__).resolve().parent))
import birlesik_sinama as B  # noqa: E402
import olcu_fren_havuz as H  # noqa: E402
from test_birlesik_sinama import sahte  # noqa: E402


def dunya(monkeypatch, bas=200):
    p = sahte(); g = [str(d)[:10] for d in p["D"]]; monkeypatch.setattr(H, "ILK_SINYAL", g[bas])
    kay = [{"gun": g[i], "olay": {"K12": [[p["S"][i % 9], 1]], "K02": [[p["S"][(i + 3) % 9], 0]]}} for i in range(bas - 5, 260)]
    return p, g, kay


def test_olay_tablosu(monkeypatch):
    p, g, kay = dunya(monkeypatch); E = H.olay_tablosu(p, kay)
    assert not E[:200].any() and E[200].sum() == 2
    for j in range(E.shape[1]):
        i = np.where(E[:, j])[0]; assert (np.diff(i) >= H.N).all()
    assert not H.olay_tablosu(p, [dict(k, gec=1) for k in kay]).any()


def test_gun_degeri_takvimle_ayni(monkeypatch):
    p, g, kay = dunya(monkeypatch); E = H.olay_tablosu(p, kay); x = H.gun_degeri(p, E); G = B.getiri(p, B.akis(p)["var"])
    ort, t, n, _ = B.takvim(E.sum(1).astype(float), -E.astype(float), G, H.N, 0, len(g))
    assert n == len(x) == len(H.olayli_gunler(p, E)) and abs(x.mean() - (ort + B.MAL / H.N * 1e4)) < 1e-6 and H.olayli_gunler(p, E)[0] == 201


def test_sayim_getiri_okumaz_bakista_okur(monkeypatch, capsys):
    p, g, kay = dunya(monkeypatch); p["xu_tam"] = p["xu"]; okundu = []
    monkeypatch.setattr(H.AB, "kayit_oku", lambda: kay); monkeypatch.setattr(H.AB, "ANLIK", Path(__file__).parent); monkeypatch.setattr(Path, "glob", lambda s, d: [Path("2030-01-01")])
    monkeypatch.setattr(sys, "argv", ["x"]); gercek = B.getiri; monkeypatch.setattr(B, "getiri", lambda *a: okundu.append(1) or gercek(*a))
    kes = lambda n: dict(p, D=p["D"][:n], top=p["top"].iloc[:n], xu=p["xu"].iloc[:n], **{k: p[k].iloc[:n] for k in "ohlc"})
    monkeypatch.setattr(B, "paket", lambda *a, **k: kes(230)); H.main(); c = capsys.readouterr().out
    assert not okundu and "bakış 40 (" not in c and "sıradaki bakış 40" in c
    import onkayit as O
    monkeypatch.setattr(O, "kart_oku", lambda k: {}); monkeypatch.setattr(O, "bakis_esigi", lambda k, b: {"t": 4.9})
    monkeypatch.setattr(B, "paket", lambda *a, **k: kes(255)); H.main(); c = capsys.readouterr().out
    assert okundu and f"bakış 40 (kesim {g[240]})" in c


def test_hukum():
    z = {"olay": 60, "ort": 5.0, "karar_t": 3.2, "yari": [4, 6]}
    assert H.hukum(z, 160, 3.1) == "KABUL" and H.hukum(dict(z, yari=[-1, 9]), 160, 3.1) == "BELİRSİZ" and H.hukum(dict(z, olay=20), 160, 3.1) == "BELİRSİZ"
    k = dict(z, ort=-1.0, karar_t=-.2); assert H.hukum(k, 40, 4.9) == "BELİRSİZ" and H.hukum(k, 80, 4.3) == "RED"
