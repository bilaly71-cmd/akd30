"""AKD30 alarmına teknik seviye eki: "· yakın direnç 263,2 (+%0,8) · destek 257,2 (-%1,4)".

Saf fonksiyonlar (df_hisse: tarih, acilis, yuksek, dusuk, kapanis kolonlu, tarih artan):
  seviyeler(df) -> {"d": [direnç adayları], "s": [destek adayları]}   (son 60 gün fraktal pivot ±3 + 20g/60g tepe-dip, %0,5 kümeli)
  saglik(df)    -> bool   (sahte sabit seri / bölünme süzgeci)
  yakin(ref, sev) -> metin | ""   (yalnız |mesafe| <= %2; ref seviyeyi aşmışsa o taraf sessiz)
Önbellekli giriş: ek(hisse, ref, bugun=None). Her hata sessiz "" döner (alarmı asla bozmaz). Tur başına pandas okuması yok:
csv mtime değişmedikçe bellekteki sözlük kullanılır.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

CSV = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "data" / "store" / "evren_ohlcv.csv"
ESIK = 0.015       # azami mesafe (04.11 replay: %2 iken 03.11 alarmların %41'inde ek çıktı → %1,5)
PENCERE = 60       # pivot penceresi (işlem günü)
K = 3              # fraktal yarı genişlik
KUME = 0.005       # yakın seviyeleri birleştir
BAYAT_GUN = 4      # csv son tarihi bugünden bu kadar takvim günü eskiyse ekleme


def _kume(vals: list[float]) -> list[float]:
    out: list[list[float]] = []
    for v in sorted(vals):
        if out and v / (sum(out[-1]) / len(out[-1])) - 1 <= KUME:
            out[-1].append(v)
        else:
            out.append([v])
    return [round(sum(g) / len(g), 4) for g in out]


def seviyeler(df) -> dict:
    d = df.tail(PENCERE)
    hi, lo = [float(x) for x in d["yuksek"]], [float(x) for x in d["dusuk"]]
    n = len(d)
    ph, pl = [], []
    for i in range(K, n - K):
        if hi[i] == max(hi[i - K:i + K + 1]):
            ph.append(hi[i])
        if lo[i] == min(lo[i - K:i + K + 1]):
            pl.append(lo[i])
    if n:
        for w in (20, PENCERE):
            ph.append(max(hi[-w:]))
            pl.append(min(lo[-w:]))
    return {"d": _kume(ph), "s": _kume(pl)}


def saglik(df) -> bool:
    if len(df) < 25:
        return False
    s = df.tail(20)
    if s["kapanis"].nunique() < 5 or int((s["yuksek"] > s["dusuk"]).sum()) < 15:
        return False
    k = df.tail(PENCERE + 1)["kapanis"].astype(float)
    ch = (k / k.shift(1) - 1).abs().dropna()
    return not bool((ch > 0.15).any())


def _f(x: float) -> str:
    return f"{x:.1f}".replace(".", ",") if x >= 100 else f"{x:.2f}".replace(".", ",")


def _p(x: float) -> str:
    return f"{abs(x):.1f}".replace(".", ",")


def yakin(ref, sev) -> str:
    if not ref or not sev or ref <= 0:
        return ""
    ust = [v for v in sev.get("d", []) if v > ref and v / ref - 1 <= ESIK]
    alt = [v for v in sev.get("s", []) if v < ref and 1 - v / ref <= ESIK]
    parca = []
    if ust:
        v = min(ust)
        parca.append(f"yakın direnç {_f(v)} (+%{_p((v / ref - 1) * 100)})")
    if alt:
        v = max(alt)
        parca.append(f"destek {_f(v)} (-%{_p((1 - v / ref) * 100)})")
    return "".join(f" · {p}" for p in parca)


# ---- önbellekli yükleme (pandas yalnız burada) ----
_onbellek: dict = {"mtime": None, "son": None, "sev": {}}


def yukle(yol: Path | None = None, kuvvet: bool = False) -> dict:
    yol = yol or CSV
    mt = yol.stat().st_mtime
    if not kuvvet and _onbellek["mtime"] == mt and _onbellek["sev"] is not None and _onbellek.get("yol") == str(yol):
        return _onbellek
    import pandas as pd
    df = pd.read_csv(yol, usecols=["tarih", "hisse", "yuksek", "dusuk", "kapanis"]).sort_values(["hisse", "tarih"])
    sev, son = {}, str(df["tarih"].max())
    for h, g in df.groupby("hisse"):
        g = g.tail(PENCERE + 1)
        if saglik(g):
            sev[h] = seviyeler(g)
    _onbellek.update(mtime=mt, son=son, sev=sev, yol=str(yol))
    return _onbellek


def ek(hisse: str, ref, bugun: str | None = None) -> str:
    try:
        o = yukle()
        b = dt.date.fromisoformat(bugun) if bugun else dt.date.today()
        if (b - dt.date.fromisoformat(o["son"])).days > BAYAT_GUN:
            return ""
        import hak_orani
        sev, k = o["sev"].get(hisse), hak_orani.fiyat_kat(hisse, o["son"], b.isoformat())
        if sev and k != 1:       # 24.12: dosya her akşam düzeltilmiş gelir; hak günü seansında seviyeler dünkü ölçekte kalıyordu
            sev = {t: [round(v * k, 4) for v in l] for t, l in sev.items()}
        return yakin(float(ref), sev)
    except Exception:  # noqa: BLE001
        return ""
