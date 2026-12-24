"""Net kart seviye ölçüsü (24.12.2026, C-AKD30-KART-SEVIYE-2412). Soru: "BofA yoğun aldı" kuralına (E01-BOFA8-LIMIT) hangi stop ve hedef
yazılırsa kartın kendi sonucu bozulmaz? Kuralın kendisi değişmez, mühürlü ileri kart (stopsuz) aynen sürer.
Seçenekler koşudan önce sabit: stop {yok, 0,5 / 0,75 / 1 ATR, yapı} × hedef {yok, 1 ATR, 1,5R, yakın direnç}. Seçim yalnız keşifte, doğrulama Sınama-1'de.
Giriş D+1 açılış (dünkü kapanıştan pahalıysa işlem yok), çıkış stop / hedef / D+1 kapanış. Aynı gün ikisi de değmişse STOP sayılır (kötümser). Maliyet 10 bp.
Kullanım: python olcu_kart_seviye.py [--yaz]     Canlı zincir bunu import etmez."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import akd30_seviye as SV
import birlesik_sinama as B
import fikir_sina as F

FIKIR = "AKD30-E01-BOFA8-LIMIT-2312"
STOP = ("yok", "0.5", "0.75", "1", "yapi")
HEDEF = ("yok", "1atr", "1.5R", "direnc")
MAL = 10.0
CIKTI = Path("C:/dev/_notlar/akd30/net_sinyal_2412/SEVIYE.json")


def atr(v, n: int = 14) -> np.ndarray:
    o = pd.DataFrame(v.c).shift(1).values
    tr = np.nanmax(np.stack([v.h - v.l, np.abs(v.h - o), np.abs(v.l - o)]), 0)
    return pd.DataFrame(tr).rolling(n, min_periods=n).mean().values


def seviye(v, A, d: int, j: int, giris: float, st: str, he: str) -> tuple[float | None, float | None]:
    """(stop, hedef) fiyatı; yalnız D kapanışında bilinenle."""
    a = A[d, j]
    if st == "yok":
        s = None
    elif st == "yapi":      # son 2 günün dibi − 0,1 ATR, girişe uzaklığı 0,5–1,5 ATR arasında
        u = giris - (np.nanmin(v.l[d - 1:d + 1, j]) - 0.1 * a)
        s = giris - min(max(u, 0.5 * a), 1.5 * a)
    else:
        s = giris - float(st) * a
    if he == "yok":
        return s, None
    if he == "1atr":
        return s, giris + a
    r = giris - s if s is not None else 0.75 * a
    if he == "1.5R":
        return s, giris + 1.5 * r
    b = pd.DataFrame({"yuksek": v.h[max(0, d - 59):d + 1, j], "dusuk": v.l[max(0, d - 59):d + 1, j]}).dropna()
    ust = [x for x in SV.seviyeler(b)["d"] if x >= giris + r]
    return s, (min(ust) if ust else giris + 1.5 * r)


def olaylar(v, f) -> np.ndarray:
    _, W, _ = F.tasima(F.tablo(f, v), f["yon"], f["N"])
    return W != 0


def olc(v, E, A, d0: int, d1: int, st: str, he: str) -> dict:
    x, g, nd = [], [], {"stop": 0, "hedef": 0, "kapanis": 0}
    for d, j in zip(*np.where(E)):
        if not d0 <= d < d1 or not np.isfinite(A[d, j]):
            continue
        o, h, l, c = (q[d + 1, j] for q in (v.o, v.h, v.l, v.c))
        if not all(np.isfinite((o, h, l, c))) or o <= 0:
            continue
        s, t = seviye(v, A, d, j, o, st, he)
        n, q = ("stop", s) if s is not None and l <= s else ("hedef", t) if t is not None and h >= t else ("kapanis", c)
        nd[n] += 1; x.append(1e4 * (q / o - 1) - MAL); g.append(d)
    x = np.array(x); gp = pd.Series(x).groupby(np.array(g)).mean()
    return {"n": len(x), "net": round(float(x.mean()), 1), "kazanan": round(100 * float((x > 0).mean()), 1), "enkotu5": round(float(np.percentile(x, 5))),
            "t": round(float(gp.mean() / (gp.std(ddof=1) / np.sqrt(len(gp)))), 2), "pay": {k: round(100 * q / len(x)) for k, q in nd.items()}}


def main(yaz: bool) -> None:
    v = F.Veri(F.paket("ana")); f = F.fikir_yukle(FIKIR); E, A = olaylar(v, f), atr(v); r = {}
    for ad in ("kesif", "sinama1"):
        _, bas, son = F.DONEM[ad]; d0, d1 = F.donem_sinir(v.D, bas, son, 1)
        for st in STOP:
            for he in HEDEF:
                r[f"{ad}|{st}|{he}"] = z = olc(v, E, A, d0, d1, st, he)
                print(f"{ad:<8} stop {st:<5} hedef {he:<7} n {z['n']:<4} net {z['net']:+6.1f} kazanan %{z['kazanan']:<5} t {z['t']:+.2f} en kötü %5 {z['enkotu5']:+} {z['pay']}")
    if yaz:
        CIKTI.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main("--yaz" in sys.argv)
