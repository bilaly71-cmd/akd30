"""oyun3_oos.py: OYUN-SIM-0711 yalnız-fiyat kurallarının GÜN-DIŞI testi (07.11.2026, LLM'siz).
oyun3_sim.py DEĞİŞMEZ: fonksiyonları import edilir; simule() AKD'siz koşar (O.kur yerine 21-30.10 gün listesi, akış z'leri NaN,
yalnız tetik 'a'). Eşikler ön kayıttaki gibi. Rastgele kontrol oyun3_analiz.rastgele_ekle (aynı hisse-gün, 100 giriş).
Kullanım: python oyun3_oos.py        -> sim + özet (veri/oyun3_tv/oyun3_oos_df.pkl, oyun3_oos_rnd.npy)
          python oyun3_oos.py ozet   -> yalnız özet (önbellekten)"""
from __future__ import annotations
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oyun3_sim as S
import oyun3_analiz as A

OOS = ["2026-10-21", "2026-10-22", "2026-10-23", "2026-10-26", "2026-10-27", "2026-10-28", "2026-10-30"]
F_DF, F_RND = S.TV / "oyun3_oos_df.pkl", S.TV / "oyun3_oos_rnd.npy"


class _NanZ(dict):
    """her (hs,gun) için NaN akış z dizileri: robot tetikleri hiç ateşlemez."""
    def __contains__(self, k): return True
    def __missing__(self, k):
        nan = np.full(S.N, np.nan); return {"b": nan, "c1": nan, "c2": nan, "d": nan}


def kos():
    S.O.kur = lambda: {"gunler": OOS}
    S.akis_z = lambda D: _NanZ()
    S.TETIK = ["a"]
    df = pd.DataFrame(S.simule())
    df = S.tek_pozisyon(df).reset_index(drop=True)
    rnd = A.rastgele_ekle(df, S.hazirla())
    df.to_pickle(F_DF); np.save(F_RND, rnd)
    return df, rnd


def satir(ad, d, rnd):
    o = A.ozet(d, rnd)
    if o["n"] == 0: return f"{ad:<34} n=0"
    return f"{ad:<34} n={o['n']:>4} isabet %{o['isabet']:>3} ortR {o['ortR']:+.2f} z {o['z']:+.2f} gün+ {o['gun_pos']}"


def secimler(d):
    a = d[(d.tetik == "a") & (d.hedef == "yapi")]
    ka = a[~a.kapi]
    return [
        ("(1) Z3 short a yapi kapı", ka[(ka.bolge == "Z3") & (ka.yon == -1)]),
        ("(1-) Z3 short kapısız", a[(a.bolge == "Z3") & (a.yon == -1)]),
        ("(2) U long a yapi kapı gunR<=-0,5", ka[(ka.yon == 1) & (ka.gunR <= -0.5)]),
        ("(2-) U long kapısız", a[(a.yon == 1) & (a.gunR <= -0.5)]),
        ("(3) U short a yapi kapı gunR<=-0,5", ka[(ka.yon == -1) & (ka.gunR <= -0.5)]),
        ("(4L) tüm long a yapi kapı", ka[ka.yon == 1]),
        ("(4S) tüm short a yapi kapı", ka[ka.yon == -1]),
        ("(4L-) tüm long kapısız", a[a.yon == 1]),
        ("(4S-) tüm short kapısız", a[a.yon == -1]),
    ]


def rapor(df, rnd, baslik):
    print(f"==== {baslik} | n_tüm={len(df)} günler={sorted(df.gun.unique())}")
    for ad, d in secimler(df): print(satir(ad, d, rnd))
    a = df[(df.tetik == "a") & (df.hedef == "yapi") & (~df.kapi) & (df.yon == 1) & (df.gunR <= -0.5)]
    print("-- U long (kapı) bölge kırılımı")
    for b in S.BOLGE: print(satir(f"   {b}", a[a.bolge == b], rnd))


def gunluk(df, rnd):
    print("-- gün gün (ortR / z / n)")
    X = S.hazirla()["XU030"]["m1"]
    for g in OOS:
        xo, xh, xl, xc, _ = X[g]
        ac = xo[595] if np.isfinite(xo[595]) else xo[600]; k = xc[np.isfinite(xc)][-1]
        parca = []
        for ad, d in secimler(df):
            if "-)" in ad: continue
            dd = d[d.gun == g]; o = A.ozet(dd, rnd)
            parca.append(f"{ad.split(')')[0]+')'} {o['n']}/{o.get('ortR', float('nan')):+.2f}/{o.get('z', float('nan')):+.1f}" if o["n"] else f"{ad.split(')')[0]+')'} 0")
        print(f"{g} XU030 {(k/ac-1)*100:+.2f}% | " + " | ".join(parca))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "is":  # kalibrasyon: 02-06.11 tanımları tutuyor mu
        df = pd.read_pickle(S.TV / "oyun3_df.pkl"); rnd = np.load(S.TV / "oyun3_rnd.npy"); rapor(df, rnd, "IS 02-06.11"); sys.exit()
    if len(sys.argv) > 1 and sys.argv[1] == "ozet": df = pd.read_pickle(F_DF); rnd = np.load(F_RND)
    else: df, rnd = kos()
    rapor(df, rnd, "OOS 21-30.10"); gunluk(df, rnd)
