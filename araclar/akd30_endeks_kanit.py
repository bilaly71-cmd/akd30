"""F_XU030 için spot AKD'den endeks akışı sınaması (05.11.2026).

Fikir: endeks vadelisinde kurum görünmez, ama vadeli ile spot arbitrajla bağlıdır. Vadeliye gelen büyük talep
(veya endeks/ETF/program işi) spotta 30 hisseye birden "sepet" olarak yansır. Spot AKD'de bir kurumun
hisselere dağılımı sepet biçimindeyse o akış endeks akışıdır; tek hisse seçimi değildir.

ÖN KAYIT (sonuç görülmeden, 05.11 14:xx):
  H1  YS_t  = yabancı_global kurumların (kurumlar.yaml) 13 hissedeki net TL toplamı / 13 hissenin işlem TL'si.
      → XU030 ertesi gün: kapanış-kapanış (cc), gece boşluğu (gap = açılış_t+1/kapanış_t), gün içi (oc).
  H1b yalnız MLB (BofA).
  H2  SEPET_t = "sepet kurumları"nın (≥%80 hissede aynı yön VE |Σnet|/Σ|net| ≥ 0,6) imzalı net TL toplamı / işlem TL.
  H3  çağdaş: corr(YS_t, r_t): spot yabancı akış aynı gün endeksi ne kadar açıklıyor (gün içi canlı okuma için).
  H4  ayrışma: r_t > 0 ve YS_t < 0 (ya da tersi) olan günlerde ertesi gün getirisi.
İstatistik: Spearman + OLS eğimi Newey-West (gecikme 2); YS üçte birlik dilimlerinde ortalama getiri.
Sonuç ipucudur; 520 gün ≈ 2 yıl, tek rejim riski var.

Kullanım: <takas venv python> C:/dev/akd30/araclar/akd30_endeks_kanit.py [xu030_gunluk.csv]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
import math

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_kanit as K  # noqa: E402


class stats:  # scipy yok: Spearman + iki yönlü p (t yaklaşımı, normal)
    @staticmethod
    def spearmanr(a, b):
        a, b = pd.Series(np.asarray(a, float)), pd.Series(np.asarray(b, float))
        r = a.rank().corr(b.rank())
        n = len(a)
        t = r * math.sqrt((n - 2) / max(1e-12, 1 - r * r))
        return r, math.erfc(abs(t) / math.sqrt(2))

HISSE13 = ["ASELS", "ASTOR", "BIMAS", "EREGL", "KCHOL", "SAHOL", "SASA", "TCELL", "THYAO", "TOASO", "TRALT", "TUPRS", "YKBNK"]


def yabanci_kodlar() -> list[str]:
    y = yaml.safe_load((K.KOK / "config/kurumlar.yaml").read_text(encoding="utf-8"))
    kur = y.get("kurumlar", y)
    return sorted(k for k, v in kur.items() if isinstance(v, dict) and v.get("grup") == "yabanci_global")


def sepet_gunluk(a: pd.DataFrame, yab: list[str], hisseler=HISSE13, min_ayni=0.8, min_net=0.6) -> pd.DataFrame:
    """Günlük: YS (yabancı), MLB, SEPET; hepsi / günün toplam işlem TL'si (hisse hv toplamı)."""
    a = a[a.hisse.isin(hisseler)]
    tam = a.groupby("tarih").hisse.nunique()
    a = a[a.tarih.isin(tam[tam == len(hisseler)].index)]
    hv = a.groupby(["tarih", "hisse"]).hv.first().groupby("tarih").sum()
    ys = a[a.kurum.isin(yab)].groupby("tarih").net_tl.sum()
    mlb = a[a.kurum == "MLB"].groupby("tarih").net_tl.sum()
    m = a.pivot_table(index=["tarih", "kurum"], columns="hisse", values="net_tl", aggfunc="sum").fillna(0)
    n = len(hisseler)
    pos, neg = (m > 0).sum(axis=1), (m < 0).sum(axis=1)
    top, mut = m.sum(axis=1), m.abs().sum(axis=1)
    sep_mask = ((pos >= min_ayni * n) | (neg >= min_ayni * n)) & (top.abs() >= min_net * mut)
    sepet = top[sep_mask].groupby(level=0).sum()
    d = pd.DataFrame({"hv": hv, "YS": ys / hv, "MLB": mlb / hv, "SEPET": (sepet / hv)}).fillna({"SEPET": 0, "MLB": 0})
    d["sepet_kurum"] = sep_mask.groupby(level=0).sum()
    return d


def xu030_yukle(yol: Path) -> pd.DataFrame:
    x = pd.read_csv(yol, index_col=0, parse_dates=True)
    x = x[x.index < pd.Timestamp.today().normalize()]       # bugünün yarım mumu dışarıda
    x["cc"] = x.Close.pct_change()
    x["oc"] = x.Close / x.Open - 1
    x["gap"] = x.Open / x.Close.shift(1) - 1
    return x


def nw_egim(x: np.ndarray, y: np.ndarray, lag=2) -> tuple[float, float]:
    x = (x - x.mean()) / x.std()
    X = np.column_stack([np.ones_like(x), x])
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ b
    n = len(y)
    S = (X * e[:, None]).T @ (X * e[:, None])
    for L in range(1, lag + 1):
        w = 1 - L / (lag + 1)
        G = (X[L:] * e[L:, None]).T @ (X[:-L] * e[:-L, None])
        S += w * (G + G.T)
    XtX = np.linalg.inv(X.T @ X)
    V = XtX @ S @ XtX
    return b[1], b[1] / np.sqrt(V[1, 1])


def sina(d: pd.DataFrame, x: pd.DataFrame) -> dict:
    df = d.join(x[["cc", "oc", "gap"]], how="inner")
    ileri = x[["cc", "oc", "gap"]].shift(-1).add_suffix("_1")
    df = df.join(ileri, how="left").dropna(subset=["cc_1"])
    out = {"n_gun": int(len(df)), "ilk": str(df.index.min().date()), "son": str(df.index.max().date())}
    for s in ["YS", "MLB", "SEPET"]:
        for h in ["cc", "cc_1", "gap_1", "oc_1"]:
            rho, p = stats.spearmanr(df[s], df[h])
            b, t = nw_egim(df[s].values, df[h].values)
            q = pd.qcut(df[s].rank(method="first"), 3, labels=["alt", "orta", "ust"])
            ort = (df.groupby(q, observed=True)[h].mean() * 100).round(3).to_dict()
            out[f"{s}->{h}"] = {"rho": round(rho, 3), "p": round(p, 4), "egim_bp_1sd": round(b * 1e4, 1), "t_nw": round(t, 2),
                                "dilim_ort_%": ort}
    # H4 ayrışma
    ayr = np.sign(df.cc) != np.sign(df.YS)
    for h in ["cc_1", "gap_1"]:
        a_ = df.loc[ayr, h] * np.sign(df.loc[ayr, "YS"])     # akış yönünde ertesi getiri
        u_ = df.loc[~ayr, h] * np.sign(df.loc[~ayr, "YS"])
        out[f"H4_{h}"] = {"ayrisma_n": int(ayr.sum()), "akis_yonunde_ort_%": round(a_.mean() * 100, 3),
                          "isabet_%": round((a_ > 0).mean() * 100, 1), "uyum_n": int((~ayr).sum()),
                          "uyum_akis_yonunde_ort_%": round(u_.mean() * 100, 3), "uyum_isabet_%": round((u_ > 0).mean() * 100, 1)}
    # yarı yarıya kararlılık (ilk/son yarı)
    yar = len(df) // 2
    for s in ["YS", "SEPET"]:
        out[f"kararlilik_{s}->cc_1"] = [round(stats.spearmanr(p_[s], p_["cc_1"])[0], 3) for p_ in (df.iloc[:yar], df.iloc[yar:])]
        out[f"kararlilik_{s}->cc"] = [round(stats.spearmanr(p_[s], p_["cc"])[0], 3) for p_ in (df.iloc[:yar], df.iloc[yar:])]
    out["sepet_kurum_gun_ort"] = round(df.sepet_kurum.mean(), 2)
    out["ayrisma_esikli"] = ayrisma_tablo(df)
    return out


def ayrisma_tablo(df: pd.DataFrame, esikler=(0, 0.25, 0.5, 1.0)) -> dict:
    """Ölü bölgeli ayrışma (|BofA payı| ≥ eşik %) → ertesi seans (oc_1) kol kol. Eşik taraması keşif; canlıda 0,5 kullanılır."""
    out, yar = {}, len(df) // 2
    for e in esikler:
        m = (np.sign(df.cc) != np.sign(df.YS)) & (df.YS.abs() * 100 >= e)
        r = df.oc_1[m] * np.sign(df.YS[m])
        a1, a2 = m & (df.cc > 0), m & (df.cc < 0)
        out[str(e)] = {"n": int(m.sum()), "isabet": round((r > 0).mean() * 100, 1), "ort": round(r.mean() * 100, 3),
                       "yari1": round((r[r.index < df.index[yar]] > 0).mean() * 100, 1),
                       "yari2": round((r[r.index >= df.index[yar]] > 0).mean() * 100, 1),
                       "arti_eksi": {"n": int(a1.sum()), "asagi": round((df.oc_1[a1] < 0).mean() * 100, 1), "ort": round(df.oc_1[a1].mean() * 100, 3)},
                       "eksi_arti": {"n": int(a2.sum()), "yukari": round((df.oc_1[a2] > 0).mean() * 100, 1), "ort": round(df.oc_1[a2].mean() * 100, 3)}}
    out["taban"] = {"oc_yukari": round((df.oc_1 > 0).mean() * 100, 1), "oc_ort": round(df.oc_1.mean() * 100, 3)}
    return out


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    xyol = Path(argv[0]) if argv else Path(__file__).resolve().parents[1] / "veri/xu030_gunluk.csv"
    yab = yabanci_kodlar()
    a = K.akd_yukle()
    d = sepet_gunluk(a, yab)
    x = xu030_yukle(xyol)
    out = {"yabanci": yab, **sina(d, x)}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
