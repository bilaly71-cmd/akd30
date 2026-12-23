"""FIRSAT motoru, gunluk katman (10.11.2026, Bilal: "her hissenin kendi dinamigi", "bilanco oncesi/sonrasi", "sglam backtest").
LLM yok, ~20 sn. Uc is: (1) AKD -> sonraki getiri sinamasi (genel + hisse bazli, yuruyen/walk-forward), (2) HISSE PROFILI
(kim isini biliyor, akis kalici mi, momentum mu kontrarian mi, bilanco tepkisi), (3) BILANCO olay calismasi (AKD onceki/sonraki).

Veri: TAKAS_KOK/data/store/akd.csv (273 gun, 91 hisse) + akd-backtest/akd_tum.csv (14 hisse, 2024-10 ->) ; fiyatlar/ohlcv.csv (Yahoo, gunluk).
Zaman kurali: AKD T gunu AKSAM bilinir -> giris T+1 ACILIS (gercekci), cikis T+1 kapanis / T+3 / T+5 kapanis. Getiri XU100'e gore FAZLA (abn),
gidis-donus maliyet %0,2 ayri gosterilir (net = ham - maliyet). Sermaye islemi suphesi (|gunluk| > %25) dislanir.
Istatistik durustlugu: gun-blok bootstrap CI (hisse ayni gun korele), BH-FDR, rastgele kaydirma (permutation) kontrolu; hisse bazli sonuc YALNIZ
egitim yariminda secilip test yariminda sinanir (ileriye bakis yok). n kucukse etiket "ipucu".
Cikti: akd30/veri/firsat_gunluk.json (tum sayilar) + takas-analiz/data/raw/akd30_pano/firsat_profil.json (site, kucuk).
Kullanim: python firsat_gunluk.py [--yaz] [--haftalik]   (--yaz yoksa yalniz ozet basar; --haftalik: kayit 7 gunden tazeyse cikar, aksam zinciri)
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

AKD = Path(__file__).resolve().parents[1]
KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
sys.path.insert(0, str(AKD / "araclar"))
sys.path.insert(0, str(KOK))
from akd30_pano import BIST30  # noqa: E402
import akd30_kanit as kanit  # noqa: E402
from akd30_viop import kapanis_dk  # noqa: E402

MALIYET = 0.002
SERMAYE_ESIK = 0.25
UFUK = {"ic1": 1, "r3": 3, "r5": 5}
BIL_TARIH = AKD / "veri/bilanco_tarih.txt"
CIKTI_AYRINTI = AKD / "veri/firsat_gunluk.json"
CIKTI_SITE = KOK / "data/raw/akd30_pano/firsat_profil.json"
Z_KURUM = 0.03          # kurum olayi: |net TL| >= hisse hacminin %3'u
MIN_OLAY_KURUM = 12     # (hisse,kurum) icin egitim yariminda en az olay
RNG = np.random.default_rng(30)


# ------------------------------------------------------------------ yardimcilar
def _r(x, n=4):
    try:
        return None if x is None or not np.isfinite(x) else round(float(x), n)
    except Exception:  # noqa: BLE001
        return None


def t_stat(x: np.ndarray) -> float:
    x = x[np.isfinite(x)]
    if len(x) < 3 or x.std(ddof=1) == 0:
        return float("nan")
    return float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x))))


def gun_bootstrap(df: pd.DataFrame, deger: str, b: int = 1000) -> tuple[float, float, float]:
    """Gun-blok bootstrap: ayni gunun satirlari birlikte cekilir. (ort, alt %2.5, ust %97.5)"""
    g = df.groupby("tarih")[deger].agg(["sum", "count"])
    if len(g) < 5:
        return float("nan"), float("nan"), float("nan")
    s, c = g["sum"].to_numpy(), g["count"].to_numpy()
    n = len(g)
    idx = RNG.integers(0, n, size=(b, n))
    m = s[idx].sum(1) / c[idx].sum(1)
    return float(s.sum() / c.sum()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def bh(p: np.ndarray) -> np.ndarray:
    p = np.asarray(p, float)
    n = len(p)
    o = np.argsort(p)
    q = np.empty(n)
    q[o] = np.minimum.accumulate((p[o] * n / np.arange(1, n + 1))[::-1])[::-1]
    return np.minimum(q, 1)


def p_t(t: float) -> float:   # normal yakin (n>30 icin yeterli; kucuk n'de muhafazakar degil -> etiket 'ipucu')
    return math.erfc(abs(t) / math.sqrt(2)) if np.isfinite(t) else 1.0


# ------------------------------------------------------------------ veri
def fiyat_yukle() -> dict[str, pd.DataFrame]:
    f = pd.read_csv(KOK / "fiyatlar/ohlcv.csv", usecols=["tarih", "hisse", "acilis", "kapanis"])
    f["tarih"] = pd.to_datetime(f["tarih"])
    return {k: f.pivot(index="tarih", columns="hisse", values=k).sort_index() for k in ("acilis", "kapanis")}


def hedefler(P: dict[str, pd.DataFrame], hisseler: list[str]) -> pd.DataFrame:
    """Uzun tablo (tarih,hisse): gun (T acilis->kapanis), gap1 (T kapanis->T+1 acilis), ic1/r3/r5 (T+1 acilis -> T+1/T+3/T+5 kapanis); hepsi XU100'e gore fazla."""
    O, C = P["acilis"], P["kapanis"]
    B_O, B_C = O["XU100"], C["XU100"]
    cols = {}
    gun = C / O - 1
    cols["gun"] = gun.sub(B_C / B_O - 1, axis=0)
    cols["gap1"] = (O.shift(-1) / C - 1).sub(B_O.shift(-1) / B_C - 1, axis=0)
    for ad, h in UFUK.items():
        cols[ad] = (C.shift(-h) / O.shift(-1) - 1).sub(B_C.shift(-h) / B_O.shift(-1) - 1, axis=0)
    gh = (C / C.shift(1) - 1).abs() > SERMAYE_ESIK
    out = []
    for ad, df in cols.items():
        s = df[hisseler].where(~gh[hisseler]).stack(future_stack=True)
        s.index.names = ["tarih", "hisse"]
        out.append(s.rename(ad))
    return pd.concat(out, axis=1)


def ozellikler(a: pd.DataFrame, hisseler: list[str]) -> pd.DataFrame:
    """(tarih,hisse) basina AKD ozellikleri: kons (ilk5 alici - ilk5 satici baskisi / hacim), lider (en buyuk |net| kurum isaretli pay),
    hhi (alici yogunlasmasi), acan (ilk alicinin payi)."""
    a = a[a.hisse.isin(hisseler)].copy()
    a = a[a.hv > 0]
    rows = []
    for (t, h), g in a.groupby(["tarih", "hisse"], sort=False):
        n = g.net_tl.to_numpy()
        hv = g.hv.iloc[0]
        pos = np.sort(n[n > 0])[::-1]
        neg = np.sort(-n[n < 0])[::-1]
        kons = (pos[:5].sum() - neg[:5].sum()) / hv
        i = np.argmax(np.abs(n))
        lider = n[i] / hv
        hhi = float(((pos / pos.sum()) ** 2).sum()) if pos.sum() > 0 else np.nan
        rows.append((t, h, kons, lider, hhi, hv, g.kurum.iloc[i]))
    z = pd.DataFrame(rows, columns=["tarih", "hisse", "kons", "lider", "hhi", "hv", "lider_kurum"]).set_index(["tarih", "hisse"])
    return z


# ------------------------------------------------------------------ 1) genel sinama
def sinama(F: pd.DataFrame) -> dict:
    """F: ozellik + hedef. Her ufuk icin (a) gun-kesit Spearman IC (kons), (b) yuruyen ilk-60 egitim esikleriyle test yarisinda ust/alt %20 ortalamasi."""
    F = F.dropna(subset=["kons"]).copy()
    out = {}
    gunler = np.sort(F.index.get_level_values("tarih").unique())
    kes = gunler[int(len(gunler) * 0.6)]
    F["tarih_"] = F.index.get_level_values("tarih")
    for hd in ("gun", "gap1", "ic1", "r3", "r5"):
        d = F.dropna(subset=[hd])
        ic = d.groupby("tarih_").apply(lambda g: g["kons"].rank().corr(g[hd].rank()) if len(g) >= 10 else np.nan).dropna()
        ic_test = ic[ic.index >= kes]
        # esik: egitimde kons ust/alt %20; test: o esikten gecenlerin ort. hedefi
        tr = d[d.tarih_ < kes]
        te = d[d.tarih_ >= kes]
        hi, lo = tr["kons"].quantile(0.8), tr["kons"].quantile(0.2)
        ust, alt = te[te.kons >= hi], te[te.kons <= lo]
        # rastgele kontrol: test yarisinda kons'u hisse icinde gunlerde karistir
        sp = []
        for _ in range(300):
            kar = te.copy()
            kar["kons"] = kar.groupby(level="hisse")["kons"].transform(lambda s: RNG.permutation(s.to_numpy()))
            sp.append(kar[kar.kons >= hi][hd].mean() - kar[kar.kons <= lo][hd].mean())
        fark = ust[hd].mean() - alt[hd].mean()
        pm = float((np.abs(np.array(sp)) >= abs(fark)).mean()) if np.isfinite(fark) else float("nan")
        out[hd] = {
            "ic_ort": _r(ic.mean()), "ic_t": _r(t_stat(ic.to_numpy()), 2), "ic_gun": int(len(ic)),
            "ic_test_ort": _r(ic_test.mean()), "ic_test_t": _r(t_stat(ic_test.to_numpy()), 2),
            "ust_n": int(len(ust)), "alt_n": int(len(alt)),
            "ust_ort": _r(ust[hd].mean()), "alt_ort": _r(alt[hd].mean()), "ust_alt_fark": _r(fark),
            "ust_alt_fark_perm_p": _r(pm, 3),
        }
    return out


# ------------------------------------------------------------------ 2) hisse profili
def hisse_profil(F: pd.DataFrame, A: pd.DataFrame, P: dict, hisseler: list[str]) -> dict:
    gunler = np.sort(F.index.get_level_values("tarih").unique())
    kes = gunler[int(len(gunler) * 0.6)]
    O, C = P["acilis"], P["kapanis"]
    prof = {}
    for h in hisseler:
        if h not in C.columns:
            continue
        d = F.xs(h, level="hisse").sort_index()
        c, o = C[h].dropna(), O[h].dropna()
        gr = c.pct_change().dropna()
        gr = gr[gr.abs() < SERMAYE_ESIK]
        p = {
            "gun_n": int(len(d)),
            "vol_gun": _r(gr[-120:].std(), 4),
            "aralik_ort": _r(((C[h] / O[h] - 1).abs()).dropna()[-120:].mean(), 4),
            "gap_ort": _r(((O[h] / C[h].shift(1) - 1).abs()).dropna()[-120:].mean(), 4),
            "yukari_gun_oran": _r((gr[-120:] > 0).mean(), 3),
        }
        dd = d.dropna(subset=["kons"])
        # akis kaliciligi: kons_T ile kons_T+1 korelasyonu; ayni yonde ardisik gun orani
        if len(dd) >= 30:
            k = dd["kons"]
            p["akis_kalicilik"] = _r(k.corr(k.shift(-1)), 3)
            p["akis_ayni_yon_oran"] = _r((np.sign(k) == np.sign(k.shift(-1))).mean(), 3)
        # tepki: ayni gun getiri ile kons (akis fiyati mi izliyor?) ve ileri getiri egimleri; egitim/test isaret tutarliligi
        for hd in ("gun", "ic1", "r3", "r5"):
            x = dd.dropna(subset=[hd])
            if len(x) < 40:
                continue
            tr, te = x[x.index < kes], x[x.index >= kes]
            def egim(z):
                if len(z) < 15 or z["kons"].std() == 0:
                    return float("nan")
                return float(z["kons"].rank().corr(z[hd].rank()))
            e_tr, e_te = egim(tr), egim(te)
            p[f"ic_{hd}"] = {"tum": _r(egim(x), 3), "egitim": _r(e_tr, 3), "test": _r(e_te, 3),
                              "isaret_tuttu": bool(np.isfinite(e_tr) and np.isfinite(e_te) and np.sign(e_tr) == np.sign(e_te) and abs(e_tr) > 0.1)}
        # ruh hali: ileri getirilerde egitim egimine gore 'takipci' (akis sonrasi ayni yon) / 'tersine' (akis sonrasi donus)
        e = p.get("ic_r3", {})
        if e.get("tum") is not None:
            p["karakter"] = "takip" if e["tum"] > 0.08 else ("tersine" if e["tum"] < -0.08 else "belirsiz")
        prof[h] = p
    return prof


def kurum_bilgi(A: pd.DataFrame, T: pd.DataFrame, hisseler: list[str]) -> dict:
    """(hisse,kurum): kurum olayi (|net|>=%3 hacim) sonrasi yon-isaretli r3 (T+1 acilis -> T+3 kapanis). Secim egitim %60'ta, test %40'ta; yalnizca testte tutan 'isini bilen' listelenir."""
    gun = np.sort(T.index.get_level_values("tarih").unique())
    kes = gun[int(len(gun) * 0.6)]
    ev = A[A.hisse.isin(hisseler) & (A.oran.abs() >= Z_KURUM)][["tarih", "hisse", "kurum", "oran"]].copy()
    ev = ev.join(T[["r3", "ic1"]], on=["tarih", "hisse"]).dropna(subset=["r3"])
    ev["yon"] = np.sign(ev.oran)
    ev["g"] = ev.yon * ev.r3 - MALIYET
    ev["g1"] = ev.yon * ev.ic1 - MALIYET
    sonuc: dict[str, list] = {h: [] for h in hisseler}
    ham = []
    for (h, k), g in ev.groupby(["hisse", "kurum"]):
        tr, te = g[g.tarih < kes], g[g.tarih >= kes]
        if len(tr) < MIN_OLAY_KURUM or len(te) < 5:
            continue
        ham.append((h, k, len(tr), len(te), tr.g.mean(), t_stat(tr.g.to_numpy()), te.g.mean(), t_stat(te.g.to_numpy()), (te.g > 0).mean(), g.yon.mean()))
    if not ham:
        return {}
    df = pd.DataFrame(ham, columns=["hisse", "kurum", "n_tr", "n_te", "m_tr", "t_tr", "m_te", "t_te", "hit_te", "yon_ort"])
    df["q_tr"] = bh(np.array([p_t(t) for t in df.t_tr.fillna(0)]))
    sec = df[(df.t_tr >= 1.5) & (df.m_tr > 0)]
    tut = sec[sec.m_te > 0]
    for _, r in sec.iterrows():
        sonuc[r.hisse].append({"kurum": r.kurum, "n_egitim": int(r.n_tr), "n_test": int(r.n_te), "ort_egitim": _r(r.m_tr), "ort_test": _r(r.m_te),
                                "isabet_test": _r(r.hit_te, 2), "t_egitim": _r(r.t_tr, 2), "tuttu": bool(r.m_te > 0)})
    ozet = {"aday_cift": int(len(df)), "secilen_egitimde": int(len(sec)), "testte_tutan": int(len(tut)),
            "testte_tutan_orani": _r(len(tut) / len(sec), 2) if len(sec) else None,
            "test_ort_getiri_secilenler": _r(sec.m_te.mean()), "test_ort_getiri_tum_cift": _r(df.m_te.mean()),
            "yorum": "Egitimde t>=1.5 secilen (hisse,kurum)'lerin test yarisinda ortalamasi ile TUM ciftlerin ortalamasi karsilastirilir; fark yoksa 'kim isini biliyor' bilgisi yoktur."}
    for h in sonuc:
        sonuc[h].sort(key=lambda z: -(z["ort_test"] or 0))
    return {"ozet": ozet, "hisse": {h: v[:4] for h, v in sonuc.items() if v}}


# ------------------------------------------------------------------ 3) bilanco
def bilanco_olaylar() -> list[tuple[str, str, pd.Timestamp]]:
    """(kod, çeyrek, İstanbul yayın anı). Çeyrekler dosyanın başlığından (23.12: burada 2026Q3'te sabitti, 4Ç26 kesilirdi)."""
    import bilanco_takvim as bt
    ceyrek, tablo = bt.oku(BIL_TARIH)
    return [(h, q, pd.Timestamp(t) + pd.Timedelta(hours=3)) for h, x in tablo.items() for q, t in zip(ceyrek, x) if t]   # UTC -> Istanbul


def seans_takvimi(bas, bit) -> pd.DatetimeIndex:
    """Seans günleri [bas, bit]: hafta içi, resmî tatil değil (tek kaynak akd30_viop.TATIL). bdate_range tatili seans sayıyordu."""
    from akd30_viop import seans_gunu
    return pd.DatetimeIndex([g for g in pd.bdate_range(bas, bit) if seans_gunu(g.date())])


def tepki_gunu(zaman: pd.Timestamp, takvim: pd.DatetimeIndex) -> pd.Timestamp | None:
    """Seans oncesi ve ici: ayni gun; kapanistan (tam gun 18:00, yarim gun 12:30) sonra: sonraki islem gunu."""
    gun = zaman.normalize()
    kapali_sonrasi = zaman.hour * 60 + zaman.minute >= kapanis_dk(gun)     # 23.12: yarim gun de 18:00 sayiliyordu
    ix = takvim.searchsorted(gun)
    if ix >= len(takvim):
        return None
    if takvim[ix] == gun and not kapali_sonrasi:
        return takvim[ix]
    if takvim[ix] == gun:
        return takvim[ix + 1] if ix + 1 < len(takvim) else None
    return takvim[ix]


def bilanco(P: dict, A: pd.DataFrame, T: pd.DataFrame) -> dict:
    C, O = P["kapanis"], P["acilis"]
    B = C["XU100"]
    takvim = C.index
    ol = []
    kons = T["kons"].unstack("hisse") if "kons" in T else None
    for h, q, z in bilanco_olaylar():
        if h not in C.columns:
            continue
        r = tepki_gunu(z, takvim)
        if r is None or r not in takvim:
            continue
        i = takvim.get_loc(r)
        if i < 8 or i + 6 >= len(takvim):
            continue
        c = C[h]

        def abn(i0, i1):
            return float((c.iloc[i1] / c.iloc[i0] - 1) - (B.iloc[i1] / B.iloc[i0] - 1))
        e = {"hisse": h, "ceyrek": q, "tepki_gun": str(r.date()), "saat": z.strftime("%H:%M"),
             "oncesi_6g": abn(i - 6, i - 1), "tepki": abn(i - 1, i), "sonrasi_5g": abn(i, i + 5),
             "gap": float((O[h].iloc[i] / c.iloc[i - 1] - 1) - (B.iloc[i] / B.iloc[i - 1] - 1))}
        if kons is not None and h in kons.columns:
            kk = kons[h]
            on = kk[(kk.index >= takvim[i - 5]) & (kk.index <= takvim[i - 1])].dropna()
            so = kk[(kk.index >= takvim[i]) & (kk.index <= takvim[min(i + 2, len(takvim) - 1)])].dropna()
            if len(on) >= 3:
                e["kons_once"] = float(on.mean())
            if len(so) >= 2:
                e["kons_sonra"] = float(so.mean())
        ol.append(e)
    d = pd.DataFrame(ol)
    if d.empty:
        return {}
    genel = {
        "olay": int(len(d)),
        "tepki_mutlak_ort": _r(d.tepki.abs().mean()),
        "tepki_ort": _r(d.tepki.mean()), "tepki_t": _r(t_stat(d.tepki.to_numpy()), 2),
        "oncesi_ort": _r(d.oncesi_6g.mean()), "oncesi_t": _r(t_stat(d.oncesi_6g.to_numpy()), 2),
        "sonrasi_ort": _r(d.sonrasi_5g.mean()), "sonrasi_t": _r(t_stat(d.sonrasi_5g.to_numpy()), 2),
        "oncesi_yukselen_sonrasi": _r(d[d.oncesi_6g > 0.02].tepki.mean()),
        "oncesi_dusen_sonrasi": _r(d[d.oncesi_6g < -0.02].tepki.mean()),
        "gap_tepki_korelasyon": _r(d.gap.corr(d.sonrasi_5g)),
    }
    # AKD: bilanco oncesi akis sonraki tepkiyi/ sonrasi gunleri ongoruyor mu?
    ak = d.dropna(subset=["kons_once"]) if "kons_once" in d else d.iloc[0:0]
    if len(ak) >= 20:
        genel["akd_once_n"] = int(len(ak))
        genel["kons_once_tepki_spearman"] = _r(ak.kons_once.rank().corr(ak.tepki.rank()))
        genel["kons_once_sonrasi5_spearman"] = _r(ak.kons_once.rank().corr(ak.sonrasi_5g.rank()))
        ust, alt = ak[ak.kons_once >= ak.kons_once.quantile(0.7)], ak[ak.kons_once <= ak.kons_once.quantile(0.3)]
        genel["kons_once_ust_tepki"] = _r(ust.tepki.mean())
        genel["kons_once_alt_tepki"] = _r(alt.tepki.mean())
    hisse = {}
    for h, g in d.groupby("hisse"):
        hisse[h] = {"n": int(len(g)), "tepki_mutlak": _r(g.tepki.abs().mean(), 4), "tepki_ort": _r(g.tepki.mean(), 4),
                    "yukari_orani": _r((g.tepki > 0).mean(), 2), "oncesi_ort": _r(g.oncesi_6g.mean(), 4),
                    "sonrasi_ort": _r(g.sonrasi_5g.mean(), 4), "son": g.sort_values("tepki_gun").iloc[-1][["ceyrek", "tepki"]].to_dict()}
        hisse[h]["son"]["tepki"] = _r(hisse[h]["son"]["tepki"], 4)
    return {"genel": genel, "hisse": hisse, "olaylar": d.round(4).to_dict("records")}


# ------------------------------------------------------------------ ana
def main(argv=None) -> int:
    arg = list(argv if argv is not None else sys.argv[1:])
    if "--haftalik" in arg:
        try:
            son = json.loads(CIKTI_AYRINTI.read_text(encoding="utf-8"))["veri"]["akd_son"]
            if (pd.Timestamp.now() - pd.Timestamp(son)).days < 7:
                print(f"firsat_gunluk: taze ({son})")
                return 0
        except (OSError, ValueError, KeyError):
            pass
    hisseler = list(BIST30)
    a = kanit.akd_yukle(True)
    P = fiyat_yukle()
    Y = hedefler(P, hisseler)
    Z = ozellikler(a, hisseler)
    F = Z.join(Y, how="inner")
    rapor = {"veri": {"akd_gun": int(a.tarih.nunique()), "akd_son": str(a.tarih.max().date()), "hisse": len(hisseler),
                       "satir": int(F.kons.notna().sum())}}
    rapor["sinama"] = sinama(F)
    rapor["profil"] = hisse_profil(F, a, P, hisseler)
    rapor["kurum"] = kurum_bilgi(a, F, hisseler)
    rapor["bilanco"] = bilanco(P, a, F)
    print(json.dumps({k: rapor[k] for k in ("veri", "sinama")}, ensure_ascii=False, indent=1))
    if "bilanco" in rapor and rapor["bilanco"]:
        print(json.dumps(rapor["bilanco"]["genel"], ensure_ascii=False, indent=1))
    if rapor["kurum"]:
        print(json.dumps(rapor["kurum"]["ozet"], ensure_ascii=False, indent=1))
    if "--yaz" in arg:
        CIKTI_AYRINTI.parent.mkdir(parents=True, exist_ok=True)
        CIKTI_AYRINTI.write_text(json.dumps(rapor, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print("yazildi:", CIKTI_AYRINTI)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
