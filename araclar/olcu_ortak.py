"""Ön kayıt puanlayıcılarının ortak parçası (16.12.2026, O20: olcu_b04 + olcu_b15). SALT OKUR, hiçbir dosya yazmaz.

Bakış kuralı (kartların 'bakislar' alanı): getiri YALNIZ olaylı gün sayısı bir bakış gününe (20/40/60/80) ulaşınca ve
yalnız ilk b olaylı günle hesaplanır. Öncesi SAYIM (olay, eleme, olaylı gün); fiyat yolu ve getiri okunmaz.
İstatistik birimi karne_olcu ile aynı: gün portföyü (gün başı eşit ağırlık), tG, NW5; deflated Sharpe onkayit.dsr.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import karne_olcu as KO  # noqa: E402
import onkayit as OK  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
HAK_TAKVIM = AKD / "veri/d18_hak.json"      # {cekildi, satir: [{k, t, tur: temettu|sermaye}]} (Fintables MCP)
KAP = KO.KAP                                 # 1090 = 18:10


def an(m: int | None) -> str | None:
    return None if m is None else f"{m // 60:02d}:{m % 60:02d}"


def ham(d: dict | None, son: int = KAP) -> list[tuple[int, float]]:
    """Ham (doldurulmamış) 1 dk kapanışlar [(dakika, fiyat)], dakika ≤ son, artan; boş/0 fiyat yok sayılır."""
    return sorted((KO._dk(k), float(x)) for k, x in (d or {}).items() if x and KO._dk(k) <= son)


def hak_takvim(yol: Path | str = HAK_TAKVIM) -> tuple[str | None, dict[str, list[str]]]:
    """(çekilme zamanı, {hisse: [hak kullanım günleri]}) nakit temettü + sermaye artırımı. Dosya yoksa (None, {})."""
    try:
        d = json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, {}
    out: dict[str, list[str]] = {}
    for s in d.get("satir") or []:
        if s.get("tur") in ("temettu", "sermaye") and s.get("k") and s.get("t"):
            out.setdefault(s["k"], []).append(str(s["t"])[:10])
    return d.get("cekildi"), {k: sorted(set(v)) for k, v in out.items()}


def takvim_aralik(tak: dict, hs: str, a: str, b: str) -> bool:
    """(a, b] aralığında hak kullanım günü var mı."""
    return any(a < t <= b for t in tak.get(hs) or [])


def bakis_sec(n_gun: int, bakislar) -> int | None:
    """Ulaşılmış en büyük bakış günü; hiçbiri yoksa None (yalnız sayım)."""
    b = [int(x) for x in bakislar or [] if int(x) <= n_gun]
    return max(b) if b else None


def olayli_gunler(olay: list[dict]) -> list[str]:
    return sorted({o["gun"] for o in olay})


def ilk_gunler(olay: list[dict], n: int) -> list[dict]:
    """Yalnız ilk n olaylı günün olayları (bakış sonrası günler bakışa sızmaz)."""
    g = set(olayli_gunler(olay)[:n])
    return [o for o in olay if o["gun"] in g]


def ozet(olay: list[dict], alan: str, n_deneme: int | None = None) -> dict:
    """Gün portföyü özeti: olay, gün, ort, sdG, tG, NW5, pozitif gün oranı, MDE, dsr (n_deneme verilirse)."""
    gp = KO.gun_portfoyu(olay, alan)
    v = np.array(list(gp.values()), dtype=float)
    n = len(v)
    ort = float(v.mean()) if n else None
    sd = float(v.std(ddof=1)) if n >= 2 else None
    out = {"olay": sum(1 for o in olay if o.get(alan) is not None), "gun": n, "ort": ort, "sdG": sd,
           "tG": KO.t_ort(v) if n >= 2 else None, "nw5": KO.nw_t(v, 5), "poz_gun": float((v > 0).mean()) if n else None,
           "mde": OK.mde(sd, n) if sd and n >= 2 else None, "dsr": None}
    if n_deneme and sd and n >= 3:
        out["dsr"] = OK.dsr(ort / sd, n, int(n_deneme))["dsr"]
    return out


def ols_kume(X, y, kume) -> dict | None:
    """y = a + X b, gün kümeli (CR1) standart hata. {'b': [a, b1..], 't': [...]} ya da yetersiz veride None."""
    y = np.asarray(y, dtype=float)
    X = np.column_stack([np.ones(len(y)), np.asarray(X, dtype=float).reshape(len(y), -1)])
    n, k = X.shape
    G = len(set(kume))
    if n <= k or G < 2 or not np.isfinite(X).all() or not np.isfinite(y).all():
        return None
    XtXi = np.linalg.pinv(X.T @ X)
    b = XtXi @ X.T @ y
    u = y - X @ b
    et = {}
    for i, g in enumerate(kume):
        et[g] = et.get(g, 0.0) + X[i] * u[i]
    meat = sum(np.outer(s, s) for s in et.values())
    V = XtXi @ meat @ XtXi * (G / (G - 1)) * ((n - 1) / (n - k))
    se = np.sqrt(np.clip(np.diag(V), 0, None))
    return {"b": [float(x) for x in b], "t": [float(bi / si) if si > 0 else None for bi, si in zip(b, se)], "n": n, "kume": G}


def yuzde(x: float | None, n: int = 1) -> str:
    return "-" if x is None else f"%{100 * x:.{n}f}"


def f(x, n: int = 1, isaret: bool = True) -> str:
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "-"
    return f"{x:+.{n}f}" if isaret else f"{x:.{n}f}"


def ozet_satir(ad: str, z: dict) -> str:
    return (f"{ad:<26} olay {z['olay']:4d} · gün {z['gun']:3d} · ort {f(z['ort'])} bp · sdG {f(z['sdG'], 1, False)} · "
            f"tG {f(z['tG'], 2)} · NW5 {f(z['nw5'], 2)} · poz gün {yuzde(z['poz_gun'])}")
