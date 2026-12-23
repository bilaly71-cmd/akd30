"""AKD30 kanıt laboratuvarı (A2, 03.11.2026): üç sınama + kurum karnesi.

1. karne : kurum×gün olayı (|net TL| ≥ hisse işleminin %Z'si) → sonraki 1/5/20 gün XU100'e göre fazla getiri.
           Giriş = AKD günü T'den sonraki işlem günü (T+1) KAPANIŞI (AKD T akşamı bilinir; look-ahead yok).
           Getiri yön işaretli (alım +r, satım −r), gidiş-dönüş %0,2 maliyet düşülür. Örtüşme: olaylar gün
           bazında ortalanır, günlük seri üzerinde Newey-West (gecikme h−1). BH-FDR. `agirlik` = ampirik bayes
           büzülmesi (1 = nötr, 0-2). `stil` = alım ÖNCESİ 5 gün fazla getiriye göre (momentum: yükselene alır,
           kontrarian: düşene alır; T günü dışarıda, çünkü T günü fiyat etkisi mekanik). Eğitim/sınama: ilk %60 gün
           ağırlık (arınmış: ileri penceresi sınamaya taşan olay eğitimden çıkar), son %40'ta düz vs ağırlıklı Top-5
           skorun sonraki 1/5 gün getiriyle günlük kesit Spearman IC'si.
2. fon   : takas.csv saklama tarafı fon kodları (YATFON, EMKFON, YATORT = config 'yerli_kurumsal_fon'). AKD'de fon
           kodu yok (fonlar aracı kurum üzerinden işlem yapar). Fon payı (fon lotu / toplam saklama) → (a) 5 takas
           günü art arda artış, (b) 20 günlük pay artışı kesitte üst %10 → 20/40/60 gün fazla getiri.
3. ucgen : haftalık takas üçlüsü: bireysel vekili pay ↓ + yabancı/fon pay ↑ + AKD haftalık Top-5 skor > 0.
           Bireysel gerçek ölçü (ozet.csv) yalnız ~11 gün → vekil = 'perakende_aday' + kamu bankası aracıları
           (kurum_adi.rol). Takas tarihi S, son işlem günü takas_radar.takvim.son_islem(S) (T+2; arifede takas
           yok); bilgi S akşamı → giriş S+1 kapanışı.

Kıyas XU100 (fiyatlar/xu100.csv). |günlük getiri| > %25 olan hisse-günü (sermaye işlemi olasılığı) ileri
penceresine düşen olay dışlanır. Sonuçlar ipucudur; "kesin" dil yok.

Kullanım: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_kanit.py [karne|fon|ucgen|hepsi] [--haftalik]
--haftalik: karnenin son AKD günü 7 günden yeniyse hiçbir şey yapmadan çıkar (aksam.cmd her akşam çağırır).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
sys.path.insert(0, str(KOK))

def _sozlesme_bp(yedek: float = 20.0) -> float:
    """16.12 (W5 bağlama 7): gidiş-dönüş maliyet tabanı = veri/islem_maliyet.json `stres_bp` en büyüğü (bugün 20 bp,
    sözleşmenin stres satırı). Yeni anahtar yok; dosya yok/bozuk/boş liste → eski elle sabit 20 bp."""
    try:
        v = float(max(json.loads((AKD / "veri/islem_maliyet.json").read_text(encoding="utf-8"))["stres_bp"]))
        return v if 0 < v < 1e4 else yedek
    except Exception:  # noqa: BLE001
        return yedek


MALIYET = _sozlesme_bp() / 1e4   # gidiş-dönüş %0,2 (20 bp, sözleşmeden; okunamazsa 20)
SERMAYE_ESIK = 0.25        # |günlük| > %25 → hisse-günü dışla
UFUK = [1, 5, 20]
FON_UFUK = [20, 40, 60]
Z_ADAY = [0.01, 0.02, 0.03, 0.05, 0.10]
EGITIM_ORAN = 0.60
MIN_KH = 30                # kurum_hisse için en az olay
MIN_GUN_TEST = 20          # bir grubun test/ağırlığa girmesi için en az olaylı gün
FON_KOD = ["YATFON", "EMKFON", "YATORT"]
try:
    sys.path.insert(0, str(AKD / "araclar")); from akd30_pano import BIST30   # tek kaynak (salt okunur içe aktarım)
except Exception:  # noqa: BLE001
    BIST30 = []
AKD_TUM = Path("C:/dev/akd-backtest/veri/akd_tum.csv")   # salt okunur
CIKTI = KOK / "data/raw/akd30_pano/kurum_karne.json"
RAPOR = KOK / "data/raw/akd30_kanit/rapor.json"   # tüm sayılar (ayrıntı; panoya girmez)


# ----------------------------------------------------------------- istatistik
def bh(p) -> np.ndarray:
    """Benjamini-Hochberg q değerleri (NaN korunur)."""
    p = np.asarray(p, dtype=float)
    q = np.full(p.shape, np.nan)
    m = ~np.isnan(p)
    n = int(m.sum())
    if not n:
        return q
    pv = p[m]
    o = np.argsort(pv)
    r = pv[o] * n / np.arange(1, n + 1)
    r = np.minimum.accumulate(r[::-1])[::-1]
    out = np.empty(n)
    out[o] = np.clip(r, 0, 1)
    q[m] = out
    return q


def _norm_p(t: float) -> float:
    return float(math.erfc(abs(t) / math.sqrt(2))) if np.isfinite(t) else float("nan")


def nw(x, lag: int) -> dict:
    """Ortalama, Newey-West standart hata, t, iki yanlı p (normal yaklaşım), %95 GA."""
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    n = len(x)
    if n < 3:
        return {"n": n, "ort": float(np.mean(x)) if n else float("nan"), "se": float("nan"), "t": float("nan"),
                "p": float("nan"), "ga": [float("nan"), float("nan")]}
    m = x.mean()
    e = x - m
    s = (e @ e) / n
    for k in range(1, min(lag, n - 1) + 1):
        w = 1 - k / (lag + 1)
        s += 2 * w * (e[k:] @ e[:-k]) / n
    se = math.sqrt(max(s, 0) / n)
    t = m / se if se > 0 else float("nan")
    return {"n": n, "ort": float(m), "se": se, "t": t, "p": _norm_p(t), "ga": [m - 1.96 * se, m + 1.96 * se]}


def buzulme(m: np.ndarray, se: np.ndarray, gecerli: np.ndarray) -> tuple[np.ndarray, float]:
    """Ampirik bayes: gerçek ortalamalar N(0, τ²); gözlem m ~ N(μ, se²). Sonsal = m·τ²/(τ²+se²).
    τ² = max(0, var(m) − ort(se²)) yalnız geçerli gruplardan. Döner: (sonsal, τ)."""
    g = gecerli & np.isfinite(m) & np.isfinite(se) & (se > 0)
    post = np.zeros_like(m, dtype=float)
    if g.sum() < 3:
        return post, 0.0
    tau2 = max(0.0, float(np.var(m[g], ddof=1) - np.mean(se[g] ** 2)))
    if tau2 <= 0:
        return post, 0.0
    post[g] = m[g] * tau2 / (tau2 + se[g] ** 2)
    return post, math.sqrt(tau2)


def agirlik_hesap(post: np.ndarray, tau: float) -> np.ndarray:
    """1 + sonsal/(2τ), 0-2 aralığına kırpılır; τ=0 → hepsi 1 (nötr)."""
    if tau <= 0:
        return np.ones_like(post)
    return np.clip(1 + post / (2 * tau), 0, 2)


# ----------------------------------------------------------------- veri
def fiyat_yukle(hisseler=None) -> pd.DataFrame:
    e = pd.read_csv(KOK / "data/store/evren_ohlcv.csv", usecols=["tarih", "hisse", "kapanis"])
    if hisseler is not None:
        e = e[e.hisse.isin(set(hisseler))]
    P = e.pivot_table(index="tarih", columns="hisse", values="kapanis", aggfunc="last")
    P.index = pd.to_datetime(P.index)
    return P.sort_index()


def kiyas_yukle(index: pd.DatetimeIndex, P: pd.DataFrame | None = None) -> tuple[pd.Series, str]:
    yol = KOK / "fiyatlar/xu100.csv"
    if yol.exists():
        x = pd.read_csv(yol)
        s = pd.Series(x.kapanis.values, index=pd.to_datetime(x.tarih)).sort_index()
        s = s[~s.index.duplicated()].reindex(index).ffill()
        if s.notna().mean() > 0.9:
            return s, "XU100"
    r = P.pct_change(fill_method=None).where(lambda d: d.abs() <= SERMAYE_ESIK).mean(axis=1).fillna(0)
    return (1 + r).cumprod(), "eşit ağırlık"


def ileri_getiri(P: pd.DataFrame, B: pd.Series, h: int, gecikme: int = 1, maliyet: float = MALIYET) -> pd.DataFrame:
    """Sinyal günü t için: giriş t+gecikme kapanışı, çıkış t+gecikme+h kapanışı; hisse − kıyas − maliyet.
    Pencerede (giriş sonrası) |günlük| > %25 varsa NaN."""
    ri = P.pct_change(fill_method=None)
    kotu = (ri.abs() > SERMAYE_ESIK).astype(float)
    giris, cikis = P.shift(-gecikme), P.shift(-(gecikme + h))
    bg, bc = B.shift(-gecikme), B.shift(-(gecikme + h))
    g = cikis / giris - 1
    b = bc / bg - 1
    F = g.sub(b, axis=0) - maliyet
    pencere_kotu = kotu.rolling(h, min_periods=1).max().shift(-(gecikme + h))
    return F.where(pencere_kotu < 0.5)


def gecmis_getiri(P: pd.DataFrame, B: pd.Series, h: int = 5) -> pd.DataFrame:
    """t için t−1−h → t−1 kapanış fazla getirisi (T günü hariç)."""
    g = P.shift(1) / P.shift(1 + h) - 1
    b = B.shift(1) / B.shift(1 + h) - 1
    return g.sub(b, axis=0)


def akd_yukle(birlesik: bool = True) -> pd.DataFrame:
    """data/store/akd.csv; birlesik=True ise C:/dev/akd-backtest/veri/akd_tum.csv (14 hisse, 2024-10 →) ile
    birleştirilir (çakışan satırda akd.csv; 03.11 kontrolü: 58.598 ortak satırda fark 0)."""
    a = pd.read_csv(KOK / "data/store/akd.csv")
    if birlesik and AKD_TUM.exists():
        b = pd.read_csv(AKD_TUM, usecols=list(a.columns))
        a = pd.concat([a, b]).drop_duplicates(["tarih", "hisse", "kurum"], keep="first").reset_index(drop=True)
    return akd_hazirla(a)


def akd_hazirla(a: pd.DataFrame) -> pd.DataFrame:
    """Ham AKD satırları → net_tl (net lot × kurumun ort. işlem fiyatı; yoksa maliyet), hv (Σişlem TL / 2), oran."""
    a = a.copy()
    a["tarih"] = pd.to_datetime(a.tarih)
    ort = np.where(a.islem_lot > 0, a.islem_tl / a.islem_lot.where(a.islem_lot > 0), a.maliyet)
    ort = np.where(np.isfinite(ort) & (ort > 0), ort, a.maliyet)
    a["net_tl"] = a.net_lot * ort
    a["net_tl"] = a.net_tl.fillna(0)
    hv = a.groupby(["tarih", "hisse"]).islem_tl.sum() / 2
    a = a.join(hv.rename("hv"), on=["tarih", "hisse"])
    a["oran"] = np.where(a.hv > 0, a.net_tl / a.hv, np.nan)
    return a


def stack(F: pd.DataFrame, ad: str) -> pd.Series:
    s = F.stack()
    s.index.names = ["tarih", "hisse"]
    return s.rename(ad)


# ----------------------------------------------------------------- 1) karne
def olaylar(a: pd.DataFrame, Z: float) -> pd.DataFrame:
    ev = a[a.oran.abs() >= Z][["tarih", "hisse", "kurum", "net_tl", "oran"]].copy()
    ev["yon"] = np.sign(ev.net_tl)
    return ev


def grup_ozet(ev: pd.DataFrame, anahtar, ufuk=UFUK) -> pd.DataFrame:
    """ev: olaylar + r{h} (yön işaretli, maliyetli) + onc (önceki 5g × yön). anahtar: grup sütunları."""
    satir = []
    for k, g in ev.groupby(anahtar):
        d = {"anahtar": k if isinstance(k, str) else "|".join(k)}
        for h in ufuk:
            c = f"r{h}"
            x = g[[c, "tarih"]].dropna()
            gun = x.groupby("tarih")[c].mean().sort_index()
            s = nw(gun.values, max(h - 1, 0))
            if s["n"] < MIN_GUN_TEST:      # az günlü grup çoklu teste girmez (p yok, ağırlık 1)
                s["p"] = float("nan")
            d[f"n_{h}"] = len(x)
            d[f"gun_{h}"] = s["n"]
            d[f"isabet_{h}"] = float((x[c] > 0).mean()) if len(x) else np.nan
            d[f"ort_{h}"] = s["ort"]
            d[f"se_{h}"] = s["se"]
            d[f"p_{h}"] = s["p"]
            if h == 5:
                al = g[g.yon > 0][c].dropna()
                d["ort_5_alim"] = float(al.mean()) if len(al) else np.nan
                d["n_5_alim"] = len(al)
        o = g[["onc", "tarih"]].dropna()
        so = nw(o.groupby("tarih").onc.mean().sort_index().values, 4)
        d["onc_ort"], d["onc_p"] = so["ort"], (so["p"] if so["n"] >= MIN_GUN_TEST else float("nan"))
        d["n"] = len(g)
        satir.append(d)
    df = pd.DataFrame(satir).set_index("anahtar")
    for h in ufuk:
        df[f"q_{h}"] = bh(df[f"p_{h}"].values)
    df["onc_q"] = bh(df["onc_p"].values)
    post, tau = buzulme(df["ort_5"].values, df["se_5"].values, (df["gun_5"] >= MIN_GUN_TEST).values)
    df["sonsal_5"] = post
    df["agirlik"] = agirlik_hesap(post, tau)
    df.attrs["tau"] = tau
    df["stil"] = np.where((df.onc_q < 0.10) & (df.onc_ort > 0), "momentum",
                          np.where((df.onc_q < 0.10) & (df.onc_ort < 0), "kontrarian", "notr"))
    return df


def olay_getirileri(ev: pd.DataFrame, P, B) -> pd.DataFrame:
    ev = ev.copy()
    idx = pd.MultiIndex.from_frame(ev[["tarih", "hisse"]])
    for h in UFUK:
        s = stack(ileri_getiri(P, B, h, maliyet=0.0), "x")
        ev[f"r{h}"] = s.reindex(idx).values * ev.yon.values - MALIYET   # maliyet yön işaretinden SONRA düşülür
    s = stack(gecmis_getiri(P, B, 5), "x")
    ev["onc"] = s.reindex(idx).values * ev.yon.values
    return ev


def skorlar(a: pd.DataFrame, w: dict | None = None, n: int = 5) -> pd.DataFrame:
    """Hisse-gün Top-N skoru (akd30_alarm.skor ile aynı): (ilk n alıcı net TL + ilk n satıcı net TL) / hv × 100.
    w verilirse üyelik aynı (ham nete göre), her kurum neti ağırlığıyla çarpılır."""
    b = a[["tarih", "hisse", "kurum", "net_tl", "hv"]].copy()
    b = b[b.hv > 0]
    b["ra"] = b[b.net_tl > 0].groupby(["tarih", "hisse"]).net_tl.rank(ascending=False, method="first")
    b["rs"] = b[b.net_tl < 0].groupby(["tarih", "hisse"]).net_tl.rank(ascending=True, method="first")
    b = b[(b.ra <= n) | (b.rs <= n)]
    b["w"] = b.kurum.map(w).fillna(1.0) if w else 1.0
    b["wn"] = b.net_tl * b.w
    g = b.groupby(["tarih", "hisse"]).agg(duz=("net_tl", "sum"), agr=("wn", "sum"), hv=("hv", "first"))
    g["duz"] = g.duz / g.hv * 100
    g["agr"] = g.agr / g.hv * 100
    return g[["duz", "agr"]]


def ic_seri(df: pd.DataFrame, x: str, y: str, min_n: int = 8) -> pd.Series:
    out = {}
    for t, g in df.groupby(level=0):
        g = g[[x, y]].dropna()
        if len(g) >= min_n and g[x].nunique() > 1:
            out[t] = g[x].rank().corr(g[y].rank())
    return pd.Series(out).sort_index()


def karne(yaz: bool = True, a: pd.DataFrame | None = None, P=None, B=None, kiyas_ad="XU100",
          birlesik: bool = True) -> dict:
    a = akd_yukle(birlesik) if a is None else a
    if P is None:
        P = fiyat_yukle(a.hisse.unique())
        P = P[P.index >= a.tarih.min() - pd.Timedelta(days=20)]
        B, kiyas_ad = kiyas_yukle(P.index, P)
    gunler = sorted(a.tarih.unique())
    kes = gunler[int(len(gunler) * EGITIM_ORAN) - 1]
    # sınama başlangıcından geriye 1+5 işlem günü: bu günlerin 5g penceresi sınamaya taşar → eğitimden çıkar (arınma)
    pi = list(P.index)
    kes_i = pi.index(pd.Timestamp(kes)) if pd.Timestamp(kes) in pi else int(np.searchsorted(P.index, kes))
    egitim_son = P.index[max(kes_i - (1 + 5), 0)]

    # Z kalibrasyonu (yalnız eğitim): kurumların en az yarısı ≥30 olay olan en büyük eşik
    kal = []
    egt = a[a.tarih <= egitim_son]
    for Z in Z_ADAY:
        e = egt[egt.oran.abs() >= Z]
        c = e.groupby("kurum").size()
        kal.append({"Z": Z, "olay": int(len(e)), "kurum_n30": int((c >= 30).sum()), "kurum": int(c.size)})
    uygun = [k for k in kal if k["kurum_n30"] >= 0.5 * max(1, egt.kurum.nunique())]
    Z = max(k["Z"] for k in uygun) if uygun else min(Z_ADAY)

    ev_tum = olay_getirileri(olaylar(a, Z), P, B)
    # --- eğitim ağırlıkları
    ev_e = ev_tum[ev_tum.tarih <= egitim_son]
    ke = grup_ozet(ev_e, "kurum")
    w_e = ke["agirlik"].to_dict()
    # kararlılık: eğitim ve sınama dönemlerinde kurum 5g ortalamaları aynı sırada mı? (ağırlık kalıcı mı)
    ks = grup_ozet(ev_tum[ev_tum.tarih > kes], "kurum")
    ortak = ke.join(ks, lsuffix="_e", rsuffix="_s", how="inner")
    ortak = ortak[(ortak.gun_5_e >= MIN_GUN_TEST) & (ortak.gun_5_s >= MIN_GUN_TEST)]
    kararlilik = {"kurum": int(len(ortak)),
                  "spearman_ort5": float(ortak.ort_5_e.rank().corr(ortak.ort_5_s.rank())) if len(ortak) > 3 else None,
                  "isaret_uyumu": float((np.sign(ortak.ort_5_e) == np.sign(ortak.ort_5_s)).mean()) if len(ortak) else None}
    # --- sınama: düz vs ağırlıklı
    sk = skorlar(a[a.tarih > kes], w_e)
    idx = sk.index
    sonuc_ic = {}
    for h in (1, 5):
        y = stack(ileri_getiri(P, B, h, maliyet=0.0), "y").reindex(idx)
        d = sk.join(y)
        ic_d, ic_a = ic_seri(d, "duz", "y"), ic_seri(d, "agr", "y")
        fark = (ic_a - ic_d).dropna()
        sd, sa, sf = nw(ic_d.values, h - 1), nw(ic_a.values, h - 1), nw(fark.values, h - 1)
        # kademe: skor ≥ +5 (toplama) vs ≤ −5 (dağıtım) sonraki fazla getiri farkı (maliyetsiz, bilgi amaçlı)
        kad = {}
        for c in ("duz", "agr"):
            ust = d[d[c] >= 5].groupby(level=0).y.mean()
            alt = d[d[c] <= -5].groupby(level=0).y.mean()
            ff = (ust - alt).dropna()
            s = nw(ff.values, h - 1)
            kad[c] = {"gun": s["n"], "ort": s["ort"], "p": s["p"], "ga": s["ga"]}
        b30 = d[d.index.get_level_values(1).isin(BIST30)]
        i30d, i30a = ic_seri(b30, "duz", "y"), ic_seri(b30, "agr", "y")
        sonuc_ic[f"{h}g"] = {"ic_duz": sd, "ic_agirlikli": sa, "fark": sf, "kademe_ust_eksi_alt": kad,
                             "hisse_gun": int(d.y.notna().sum()),
                             "bist30": {"ic_duz": nw(i30d.values, h - 1), "ic_agirlikli": nw(i30a.values, h - 1),
                                        "fark": nw((i30a - i30d).dropna().values, h - 1)}}
    # --- tüm dönem (canlı için) karne
    kt = grup_ozet(ev_tum, "kurum")
    kh_say = ev_tum.groupby(["hisse", "kurum"]).size()
    kh_ok = kh_say[kh_say >= MIN_KH].index
    ev_kh = ev_tum.set_index(["hisse", "kurum"]).loc[kh_ok].reset_index()
    kh = grup_ozet(ev_kh, ["hisse", "kurum"]) if len(ev_kh) else pd.DataFrame()

    def kayit(r) -> dict:
        return {"n": int(r.n), "isabet_5g": _r(r.isabet_5, 3), "ort_5g": _r(r.ort_5 * 100, 3),
                "q_fdr": _r(r.q_5, 3), "agirlik": _r(r.agirlik, 3), "stil": r.stil,
                "isabet_1g": _r(r.isabet_1, 3), "ort_1g": _r(r.ort_1 * 100, 3), "q_1g": _r(r.q_1, 3),
                "isabet_20g": _r(r.isabet_20, 3), "ort_20g": _r(r.ort_20 * 100, 3), "q_20g": _r(r.q_20, 3),
                "ort_5g_alim": _r(r.ort_5_alim * 100, 3), "n_5g_alim": int(r.n_5_alim),
                "onceki_5g": _r(r.onc_ort * 100, 3), "stil_q": _r(r.onc_q, 3)}

    from takas_radar.kurum_adi import kisa_ad30
    kurum = {}
    for k, r in kt.iterrows():
        d = kayit(r)
        d["ad"] = kisa_ad30(k)
        kurum[k] = d
    kurum_hisse = {k: kayit(r) for k, r in kh.iterrows()} if len(kh) else {}
    out = {"tarih": str(pd.Timestamp(gunler[-1]).date()), "uretim": dt.datetime.now().isoformat(timespec="seconds"),
           "ufuk": UFUK,
           "yontem": {"olay": f"|kurum net TL| ≥ hisse işlem TL'sinin %{Z * 100:g}'i (eğitimde kalibre)",
                      "veri": ("akd.csv + akd-backtest akd_tum.csv (14 hisse 2024-10 →)" if birlesik else "akd.csv")
                      + f"; {a.tarih.min().date()} → {a.tarih.max().date()}, {a.hisse.nunique()} hisse (dengesiz panel)",
                      "giris": "AKD günü T → T+1 kapanışı", "kiyas": kiyas_ad, "maliyet": "gidiş-dönüş %0,2",
                      "yon": "alım +r, satım −r", "ortusme": "gün ortalaması + Newey-West (gecikme h−1)",
                      "agirlik": "ampirik bayes büzülme 5g, 1+sonsal/(2τ), 0-2; az örnek → 1",
                      "stil": "olay öncesi 5g fazla getiri × yön; q<0,10 (BH)", "ort_birim": "% (puan)",
                      "tau_5g": _r(kt.attrs.get("tau", 0) * 100, 4)},
           "kurum": kurum, "kurum_hisse": kurum_hisse}
    rapor = {"Z": Z, "kalibrasyon": kal, "egitim_son": str(pd.Timestamp(egitim_son).date()),
             "sinama_bas": str(pd.Timestamp(gunler[int(len(gunler) * EGITIM_ORAN)]).date()),
             "olay": int(len(ev_tum)), "kurum_sayisi": int(len(kt)), "kurum_hisse": int(len(kurum_hisse)),
             "tau_egitim_5g": ke.attrs.get("tau", 0), "tau_tum_5g": kt.attrs.get("tau", 0),
             "egitim_agirlik": {k: _r(v, 3) for k, v in w_e.items() if abs(v - 1) > 1e-9},
             "sinama": sonuc_ic, "kararlilik": kararlilik,
             "q_lt_010": {f"{h}g": int((kt[f"q_{h}"] < 0.10).sum()) for h in UFUK},
             "q_lt_010_kh": {f"{h}g": int((kh[f"q_{h}"] < 0.10).sum()) for h in UFUK} if len(kh) else {},
             "stil_say": kt.stil.value_counts().to_dict()}
    out["ozet"] = rapor
    if yaz:
        CIKTI.parent.mkdir(parents=True, exist_ok=True)
        CIKTI.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=_js), encoding="utf-8")
    return out


def _r(x, n):
    try:
        return None if x is None or not np.isfinite(x) else round(float(x), n)
    except TypeError:
        return None


def _js(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if not np.isfinite(o) else float(o)
    return str(o)


# ----------------------------------------------------------------- takas ortak
def takas_pay(kodlar: list[str], t: pd.DataFrame | None = None) -> pd.DataFrame:
    """Takas tarihi × hisse: kod grubunun toplam saklamaya oranı (%). Gruptaki kodların varlık kümesi önceki
    günden farklıysa o günün değişimi güvenilmez → 'kume' sütunu (kod kümesi imzası) ile döner."""
    if t is None:
        t = pd.read_csv(KOK / "data/store/takas.csv", usecols=["tarih", "hisse", "kurum", "lot"])
        t["tarih"] = pd.to_datetime(t.tarih)
    top = t.groupby(["tarih", "hisse"]).lot.sum()
    g = t[t.kurum.isin(set(kodlar))]
    gl = g.groupby(["tarih", "hisse"]).lot.sum().reindex(top.index).fillna(0)
    kume = g.groupby(["tarih", "hisse"]).kurum.agg(lambda s: ",".join(sorted(s))).reindex(top.index).fillna("")
    return pd.DataFrame({"pay": gl / top * 100, "kume": kume, "toplam": top})


def pay_degisim(df: pd.DataFrame, n: int) -> pd.Series:
    """n takas günü pay değişimi (puan); kod kümesi değiştiyse ya da toplam saklama %5'ten fazla oynadıysa NaN."""
    p = df.pay.unstack()
    k = df.kume.unstack()
    tp = df.toplam.unstack()
    d = p - p.shift(n)
    ayni = (k == k.shift(1))
    for i in range(1, n):
        ayni &= (k.shift(i) == k.shift(i + 1))
    oyn = (tp / tp.shift(1) - 1).abs().rolling(n, min_periods=n).max() <= 0.05
    return d.where(ayni & oyn)


def takas_giris_ileri(P, B, takas_tarihleri: pd.DatetimeIndex, h: int) -> pd.DataFrame:
    """Takas tarihi S'de bilinen bilgi → giriş S+1 kapanışı (fiyat takvimi üzerinden), h gün fazla getiri."""
    F = ileri_getiri(P, B, h, gecikme=1)
    return F.reindex(takas_tarihleri)


# ----------------------------------------------------------------- 2) fon
def fon(t=None, P=None, B=None) -> dict:
    if t is None:
        t = pd.read_csv(KOK / "data/store/takas.csv", usecols=["tarih", "hisse", "kurum", "lot"])
        t["tarih"] = pd.to_datetime(t.tarih)
    kodlar = [k for k in FON_KOD if k in set(t.kurum)]
    df = takas_pay(kodlar, t)
    if P is None:
        P = fiyat_yukle(t.hisse.unique())
        P = P[P.index >= t.tarih.min() - pd.Timedelta(days=20)]
        B, _ = kiyas_yukle(P.index, P)
    d1 = pay_degisim(df, 1)
    d20 = pay_degisim(df, 20)
    pay = df.pay.unstack()
    # sinyaller (takas tarihinde bilinir)
    art5 = (d1 > 0).rolling(5, min_periods=5).sum() == 5
    azal5 = (d1 < 0).rolling(5, min_periods=5).sum() == 5
    q90 = d20.rank(axis=1, pct=True)
    ust = (q90 >= 0.9) & (d20 > 0)
    alt = (q90 <= 0.1) & (d20 < 0)
    gecerli = pay.notna() & (pay > 0)
    sinyal = {"art_arda_5_alim": art5 & d1.notna(), "art_arda_5_satim": azal5 & d1.notna(),
              "kum20_ust10": ust, "kum20_alt10": alt}
    sonuc, pler = {}, []
    T = pay.index
    for h in FON_UFUK:
        F = takas_giris_ileri(P, B, T, h).reindex(columns=pay.columns)
        tum = F.where(gecerli & d20.notna())
        for ad, s in sinyal.items():
            s = s.reindex(index=T, columns=pay.columns).fillna(False).astype(bool)
            x = F.where(s)
            gun_s = x.mean(axis=1)
            gun_t = tum.mean(axis=1)
            fark = (gun_s - gun_t).dropna()
            st = nw(fark.values, h - 1)
            ham = nw(gun_s.dropna().values, h - 1)
            # bağımsız örnek sayısı (yaklaşık): gün sayısı / h
            r = {"olay": int(x.notna().sum().sum()), "gun": st["n"], "bagimsiz_yakl": round(st["n"] / h, 1),
                 "fark_ort": st["ort"], "fark_ga": st["ga"], "p": st["p"], "sinyal_ort": ham["ort"],
                 "isabet": float((x.stack().dropna() > 0).mean()) if x.notna().any().any() else None}
            sonuc[f"{ad}|{h}g"] = r
            pler.append(r["p"])
    q = bh(pler)
    for (k, r), qq in zip(sonuc.items(), q):
        r["q"] = qq
    return {"kodlar": kodlar, "takas_gun": int(len(T)), "hisse": int(pay.shape[1]),
            "fon_pay_medyan": float(np.nanmedian(pay.iloc[-1].values)),
            "not": "fark = sinyal hisselerinin günlük ort. fazla getirisi − aynı gün tüm geçerli hisseler; maliyet %0,2 dahil; "
                   "giriş takas tarihi S+1 kapanışı", "sonuc": sonuc}


# ----------------------------------------------------------------- 3) üçlü
def bireysel_vekil_kodlar() -> list[str]:
    import yaml
    from takas_radar.kurum_adi import _ROL
    y = yaml.safe_load((KOK / "config/kurumlar.yaml").read_text(encoding="utf-8"))
    ks = y.get("kurumlar") or {}
    it = ks.items() if isinstance(ks, dict) else [(x.get("kod"), x) for x in ks]
    per = [k for k, v in it if (v or {}).get("grup") == "perakende_aday"]
    return sorted(set(per) | set(_ROL["kamu bankası aracısı"]))


def yabanci_fon_kodlar() -> list[str]:
    import yaml
    y = yaml.safe_load((KOK / "config/kurumlar.yaml").read_text(encoding="utf-8"))
    ks = y.get("kurumlar") or {}
    it = ks.items() if isinstance(ks, dict) else [(x.get("kod"), x) for x in ks]
    return sorted(k for k, v in it if (v or {}).get("grup") in ("yabanci_global", "yerli_kurumsal_fon"))


def haftalik_akd_skor(a: pd.DataFrame, islem_gunleri: list, n: int = 5) -> pd.Series:
    """Verilen işlem günlerinde kurum netleri toplanır → Top-5 skor (hacme oran, %), hisse bazında."""
    b = a[a.tarih.isin(set(islem_gunleri))]
    if b.empty:
        return pd.Series(dtype=float)
    tam = b.groupby("hisse").tarih.nunique()
    b = b[b.hisse.isin(tam[tam == len(set(islem_gunleri))].index)]   # haftanın tüm günleri olan hisseler
    k = b.groupby(["hisse", "kurum"]).net_tl.sum()
    hv = b.groupby(["hisse", "tarih"]).hv.first().groupby("hisse").sum()
    out = {}
    for h, g in k.groupby(level=0):
        v = g.values
        al = np.sort(v[v > 0])[::-1][:n].sum()
        sa = np.sort(v[v < 0])[:n].sum()
        if hv.get(h, 0) > 0:
            out[h] = (al + sa) / hv[h] * 100
    return pd.Series(out)


def pencere_islem_gunleri(tk, pi: pd.DatetimeIndex, s0, s1) -> list:
    """(s0, s1] takas değişiminin içerdiği işlem günleri: s0 tablosunun son işlem gününden sonraki günden s1 tablosununkine kadar."""
    return list(pi[(pi > tk.son_islem(s0)) & (pi <= tk.son_islem(s1))])


def ucgen(t=None, a=None, P=None, B=None) -> dict:
    if t is None:
        t = pd.read_csv(KOK / "data/store/takas.csv", usecols=["tarih", "hisse", "kurum", "lot"])
        t["tarih"] = pd.to_datetime(t.tarih)
    a = akd_yukle() if a is None else a
    if P is None:
        P = fiyat_yukle(set(t.hisse) | set(a.hisse))
        P = P[P.index >= t.tarih.min() - pd.Timedelta(days=20)]
        B, _ = kiyas_yukle(P.index, P)
    bir = takas_pay(bireysel_vekil_kodlar(), t)
    yf = takas_pay(yabanci_fon_kodlar(), t)
    gunler = sorted(t.tarih.unique())
    # her ISO haftanın son takas günü = S
    tg = pd.Series(pd.DatetimeIndex(gunler))
    S = tg.groupby(tg.dt.strftime("%G-%V")).max().sort_values().values
    S = pd.DatetimeIndex(S)
    pi = P.index
    from takas_radar.takvim import Takvim
    tkv = Takvim(pi)
    satir = []
    for i in range(1, len(S)):
        s0, s1 = S[i - 1], S[i]
        aks = haftalik_akd_skor(a, pencere_islem_gunleri(tkv, pi, s0, s1))
        db = (bir.pay.xs(s1, level=0) - bir.pay.xs(s0, level=0))
        dy = (yf.pay.xs(s1, level=0) - yf.pay.xs(s0, level=0))
        df = pd.DataFrame({"d_bir": db, "d_yf": dy, "akd": aks})
        df["S"] = s1
        satir.append(df)
    W = pd.concat(satir).reset_index().rename(columns={"index": "hisse"})
    if "hisse" not in W.columns:
        W = W.rename(columns={W.columns[0]: "hisse"})
    for h in (5, 20):
        F = takas_giris_ileri(P, B, pd.DatetimeIndex(sorted(W.S.unique())), h)
        s = stack(F, "x")
        W[f"r{h}"] = s.reindex(pd.MultiIndex.from_frame(W[["S", "hisse"]])).values
    W = W.dropna(subset=["d_bir", "d_yf", "akd"])
    tanim = {"bireysel_azalis": W.d_bir < 0, "yabanci_fon_artis": W.d_yf > 0, "akd_net_alici": W.akd > 0,
             "uclu": (W.d_bir < 0) & (W.d_yf > 0) & (W.akd > 0),
             "uclu_ters": (W.d_bir > 0) & (W.d_yf < 0) & (W.akd < 0)}
    sonuc, pler = {}, []
    for h in (5, 20):
        c = f"r{h}"
        tum = W.groupby("S")[c].mean()
        for ad, m in tanim.items():
            x = W[m].groupby("S")[c].mean()
            fark = (x - tum).dropna()
            lag = max(h // 5 - 1, 0)
            st = nw(fark.values, lag)
            v = W[m][c].dropna()
            r = {"hisse_hafta": int(len(v)), "hafta": st["n"], "fark_ort": st["ort"], "fark_ga": st["ga"],
                 "p": st["p"], "sinyal_ort": float(v.mean()) if len(v) else None,
                 "isabet": float((v > 0).mean()) if len(v) else None}
            sonuc[f"{ad}|{h // 5}h"] = r
            pler.append(r["p"])
    for (k, r), qq in zip(sonuc.items(), bh(pler)):
        r["q"] = qq
    return {"hafta": int(W.S.nunique()), "hisse_hafta": int(len(W)),
            "bireysel_vekil": bireysel_vekil_kodlar(), "yabanci_fon": yabanci_fon_kodlar(),
            "not": "S = haftanın son takas günü; takas Δ (S_önceki, S]; AKD = aynı takas değişiminin işlem günleri (T+2, arife hesaplı); "
                   "giriş S+1 kapanışı; fark = sinyal − aynı hafta tüm hisseler; maliyet %0,2", "sonuc": sonuc}


# ----------------------------------------------------------------- CLI
def _yuzde(x):
    return "–" if x is None or not np.isfinite(x) else f"{x * 100:+.2f}"


def karne_taze(bugun: dt.date | None = None, gun: int = 7) -> str | None:
    """Karnenin içindeki son AKD günü `gun` günden yeniyse o tarih, değilse None. Dosya saatine bakmaz: klasörü geri
    yazan bir eşitleme eski karneyi yeni gösterebilir (kurum_profil'de öyle olmuştu)."""
    try:
        son = json.loads(CIKTI.read_text(encoding="utf-8"))["tarih"]
        return son if ((bugun or dt.date.today()) - dt.date.fromisoformat(son)).days < gun else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def main(argv=None) -> int:
    argv = list(argv or sys.argv[1:])
    birlesik = "--yalniz-akd" not in argv
    haftalik = "--haftalik" in argv
    argv = [x for x in argv if not x.startswith("--")]
    is_ = (argv[0] if argv else "hepsi").lower()
    if haftalik and (son := karne_taze()):
        print(f"kurum_karne: taze ({son})")
        return 0
    rapor = json.loads(RAPOR.read_text(encoding="utf-8")) if RAPOR.exists() else {}
    if is_ in ("karne", "hepsi"):
        o = karne(yaz=birlesik, birlesik=birlesik)   # JSON yalnız varsayılan (birleşik) koşuda yazılır
        rapor["karne" if birlesik else "karne_yalniz_akd"] = o["ozet"]
        z = o["ozet"]
        print(f"karne: Z=%{z['Z'] * 100:g} olay={z['olay']} kurum={z['kurum_sayisi']} kh={z['kurum_hisse']} "
              f"q<0.10 {z['q_lt_010']} stil {z['stil_say']}")
        for h, s in z["sinama"].items():
            b = s["bist30"]
            print(f"  BIST30 {h}: IC düz {b['ic_duz']['ort']:+.4f} ağırlıklı {b['ic_agirlikli']['ort']:+.4f} "
                  f"fark {b['fark']['ort']:+.4f} (p {b['fark']['p']:.3f}) gün={b['fark']['n']}")
            print(f"  sınama {h}: IC düz {s['ic_duz']['ort']:+.4f} (p {s['ic_duz']['p']:.3f}) | ağırlıklı "
                  f"{s['ic_agirlikli']['ort']:+.4f} (p {s['ic_agirlikli']['p']:.3f}) | fark {s['fark']['ort']:+.4f} "
                  f"(p {s['fark']['p']:.3f}) gün={s['fark']['n']}")
    if is_ in ("fon", "hepsi"):
        f = fon()
        rapor["fon"] = f
        for k, r in f["sonuc"].items():
            print(f"fon {k}: olay={r['olay']} gün={r['gun']} fark={_yuzde(r['fark_ort'])}% q={r['q']:.3f}")
    if is_ in ("ucgen", "hepsi"):
        u = ucgen(a=akd_yukle(birlesik))
        rapor["ucgen"] = u
        for k, r in u["sonuc"].items():
            print(f"üçlü {k}: n={r['hisse_hafta']} hafta={r['hafta']} fark={_yuzde(r['fark_ort'])}% q={r['q']:.3f}")
    rapor["uretim"] = dt.datetime.now().isoformat(timespec="seconds")
    RAPOR.parent.mkdir(parents=True, exist_ok=True)
    RAPOR.write_text(json.dumps(rapor, ensure_ascii=False, indent=1, default=_js), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
