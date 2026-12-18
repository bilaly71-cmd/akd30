"""kurum_seyir: YÜKSELİŞ SÜRERKEN baskın net alıcının maliyet konumu ve karşısındaki satıcı sınıfı (18.12.2026).
Ön kayıt promptu: C:/dev/_notlar/akd30/kurum_seyir_1812/PROMPT.md (testten önce yazıldı).
Olay (h, t): AKD'si var, hissenin son 5 gün XU030 fazlası > 0 ve kapanış 20g ortalama üstü.
Giriş t+1 açılış, çıkış t+5 kapanış (4 gece, kitap L3 ile aynı); getiri XU030 fazlası, kayma-net (gidiş-dönüş 1 adım).
S1: baskın alıcının (pay >= %5) 10g net-alış ağırlıklı maliyetine göre kapanış bandı x alıcı sınıfı.
S2: alıcı sınıfı x baskın satıcı sınıfı matrisi. S3: erken bozulma işaretleri (a payı 3 gün düşüyor, b maliyet altı, c alıcı kimliği değişti).
Ölçü: gün portföyü (o günün olaylarının eşit ağırlıklı ort.), hücre - aynı günün diğer olayları, Newey-West t (gecikme 4).
Aşamalar: kesif (<=2026-05-29) -> ADAY.json (dondurulur) ; holdout (2026-06-01 ->) TEK açılış -> HOLDOUT.json.
Kullanım: C:/dev/takas-analiz/.venv/Scripts/python.exe kurum_seyir.py kesif|holdout
"""
from __future__ import annotations
import hashlib, json, math, sys
from pathlib import Path
import numpy as np
import pandas as pd

try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass

GERI = Path(r"C:\dev\akd30\veri\akd_geri_2511.csv")
OHLC = Path(r"C:\dev\takas-analiz\data\store\evren_ohlcv.csv")
XU = Path(r"C:\dev\akd30\veri\xu030_gunluk.csv")
MALIYET = Path(r"C:\dev\akd30\veri\islem_maliyet.json")
ESLEME = Path(r"C:\dev\akd30\veri\b20\esleme.csv")
NOT = Path(r"C:\dev\_notlar\akd30\kurum_seyir_1812")
KESIF_SON = "2026-05-29"; HOLD_BAS = "2026-06-01"
PAY_MIN = 0.05; UFUK = 5; MA = 20; MAL_PENCERE = 10; NW_LAG = 4
BANT_ETIKET = ["altı", "0-3%", "3-8%", "8%+"]
SINIFLAR = ["yabanci", "banka", "fon", "diger"]
YABANCI = {"MLB", "HSY", "CSF", "DBY", "JPM", "GSY", "CIT"}
BANKA = {"GRM", "IYM", "AKM", "YKR"}
N_ONCE = 69          # aile sayacı (devir notu: N 69 + bu iş)


def bant(oran: float) -> str:
    """kapanış / maliyet - 1 -> bant etiketi."""
    if oran < 0: return BANT_ETIKET[0]
    if oran < 0.03: return BANT_ETIKET[1]
    if oran < 0.08: return BANT_ETIKET[2]
    return BANT_ETIKET[3]


def fon_kurumlari() -> set:
    e = pd.read_csv(ESLEME)
    return set(e[e.kanit.isin(["A", "B"])].kurum) - BANKA


def sinif(k: str, fon: set) -> str:
    if k in YABANCI: return "yabanci"
    if k in BANKA: return "banka"
    if k in fon: return "fon"
    return "diger"


def kapi_t(n: int) -> float:
    return 2.5 + 0.25 * math.log10(n)


def nw_t(x, lag: int = NW_LAG):
    """ort, Newey-West (Bartlett) t."""
    x = np.asarray([v for v in x if np.isfinite(v)], float)
    n = len(x)
    if n < 8: return (float(x.mean()) if n else float("nan")), float("nan")
    m = x.mean(); e = x - m
    v = float(e @ e) / n
    for L in range(1, min(lag, n - 1) + 1):
        v += 2 * (1 - L / (lag + 1)) * float(e[L:] @ e[:-L]) / n
    se = math.sqrt(max(v, 1e-18) / n)
    return float(m), float(m / se)


def kayma_tablosu():
    S = json.loads(MALIYET.read_text(encoding="utf-8"))
    return S["fiyat_adim_tablosu"], S["kayma"]["gidis_donus_adim"]


def kayma_bp(fiyat: float, tablo, gd: float) -> float:
    adim = tablo[0][1]
    for esik, a in tablo:
        if fiyat >= esik: adim = a
    return gd * adim / fiyat * 1e4


def veri_imza() -> str:
    h = hashlib.sha256()
    for p in (GERI, OHLC, XU, MALIYET, ESLEME):
        h.update(p.name.encode()); h.update(str(p.stat().st_size).encode())
        with open(p, "rb") as f:
            h.update(f.read(1 << 20))
    return h.hexdigest()[:16]


def yukle():
    akd = pd.read_csv(GERI, parse_dates=["tarih"])
    oh = pd.read_csv(OHLC, parse_dates=["tarih"])
    xu = pd.read_csv(XU, parse_dates=["Date"]).set_index("Date")
    return akd, oh, xu


def olaylar(akd, oh, xu) -> pd.DataFrame:
    tablo, gd = kayma_tablosu(); fon = fon_kurumlari()
    O = oh.pivot(index="tarih", columns="hisse", values="acilis")
    C = oh.pivot(index="tarih", columns="hisse", values="kapanis")
    xo = xu.Open.reindex(O.index); xc = xu.Close.reindex(O.index)
    a = akd.merge(oh[["tarih", "hisse", "kapanis"]], on=["tarih", "hisse"], how="left")
    px = a.maliyet.where(a.maliyet > 0, a.kapanis)
    a["px"] = px
    a["net_tl"] = a.net_lot * px
    tot = a.groupby(["tarih", "hisse"]).islem_tl.sum() / 2
    a = a.join(tot.rename("toplam"), on=["tarih", "hisse"])
    a["pay"] = a.net_tl / a.toplam.replace(0, np.nan)
    gun = {k: g for k, g in a.groupby(["hisse", "tarih"])}
    gecmis = {k: g.sort_values("tarih") for k, g in a.groupby(["hisse", "kurum"])}
    rows = []
    for h in sorted(a.hisse.unique()):
        if h not in C.columns: continue
        c = C[h].dropna(); idx = list(c.index); pos = {d: i for i, d in enumerate(idx)}
        o = O[h].reindex(c.index); xcc = xc.reindex(c.index); xoo = xo.reindex(c.index)
        ma = c.rolling(MA).mean()
        prev_dom = None
        for d in sorted(a[a.hisse == h].tarih.unique()):
            g = gun[(h, d)]
            i = pos.get(d)
            if i is None: continue
            # önceki AKD günü baskın alıcısı (kimlik değişimi) için AKD günleri sırası
            gi = g.sort_values("net_tl")
            alici = gi.iloc[-1]; satici = gi.iloc[0]
            dom_k = alici.kurum if alici.pay >= PAY_MIN else None
            onceki = prev_dom; prev_dom = dom_k
            if i < MA or i + UFUK >= len(idx): continue
            if not (c.iloc[i] > ma.iloc[i]): continue
            if not np.isfinite(xcc.iloc[i]) or not np.isfinite(xcc.iloc[i - 5]): continue
            fz5 = c.iloc[i] / c.iloc[i - 5] - xcc.iloc[i] / xcc.iloc[i - 5]
            if not fz5 > 0: continue
            if dom_k is None: continue
            e1 = i + 1; e5 = i + UFUK
            if not all(np.isfinite(v) for v in (o.iloc[e1], c.iloc[e5], xoo.iloc[e1], xcc.iloc[e5])): continue
            # 10g net-alış ağırlıklı maliyet
            gh = gecmis[(h, dom_k)]
            lo = idx[max(0, i - MAL_PENCERE + 1)]
            w = gh[(gh.tarih >= lo) & (gh.tarih <= d) & (gh.net_lot > 0)]
            if len(w) == 0: continue
            mal = float((w.net_lot * w.px).sum() / w.net_lot.sum())
            # alıcı payı son 3 AKD günü
            son = gh[gh.tarih <= d].tail(3)
            pay_dusuyor = bool(len(son) == 3 and son.tarih.iloc[0] >= idx[max(0, i - 6)]
                               and son.pay.iloc[0] > son.pay.iloc[1] > son.pay.iloc[2])
            sat_pay = -satici.net_tl / satici.toplam if satici.toplam else np.nan
            satici_k = satici.kurum if (np.isfinite(sat_pay) and sat_pay >= PAY_MIN) else None
            ret = o.iloc[e1]
            brut = c.iloc[e5] / ret - 1
            xr = xcc.iloc[e5] / xoo.iloc[e1] - 1
            kb = kayma_bp(float(ret), tablo, gd)
            tepe = c.iloc[i:e5 + 1].max()
            fz = brut - xr
            rows.append(dict(
                tarih=d, hisse=h, alici=dom_k, a_sinif=sinif(dom_k, fon), a_pay=float(alici.pay),
                maliyet=mal, oran=float(c.iloc[i] / mal - 1), bant=bant(float(c.iloc[i] / mal - 1)),
                satici=satici_k, s_sinif=sinif(satici_k, fon) if satici_k else None,
                pay_dusuyor=pay_dusuyor, kimlik_degisti=(onceki is not None and onceki != dom_k),
                maliyet_alti=bool(c.iloc[i] < mal),
                mutlak_bp=float(brut * 1e4 - kb), fazla_bp=float(fz * 1e4), net_bp=float(fz * 1e4 - kb),
                devam=bool(fz > 0), bozulma=bool(fz < 0 or c.iloc[e5] <= 0.97 * tepe),
                mfe=float(c.iloc[i + 1:e5 + 1].max() / ret - 1), mae=float(c.iloc[i + 1:e5 + 1].min() / ret - 1)))
    return pd.DataFrame(rows)


def hucre(ev: pd.DataFrame, maske, alan: str = "net_bp") -> dict:
    """hücre vs aynı günün diğer olayları; gün portföyü; NW t."""
    A = ev[maske]; B = ev[~maske]
    if len(A) == 0: return dict(n=0, n_gun=0, ort=np.nan, t_mutlak=np.nan, fark=np.nan, t_fark=np.nan)
    ga = A.groupby("tarih")[alan].mean(); gb = B.groupby("tarih")[alan].mean()
    ortak = ga.index.intersection(gb.index)
    d = (ga.loc[ortak] - gb.loc[ortak]).sort_index()
    m, t = nw_t(ga.sort_index().values)
    fm, ft = nw_t(d.values)
    return dict(n=int(len(A)), n_gun=int(len(ga)), n_gun_fark=int(len(ortak)), ort=m, t_mutlak=t, fark=fm, t_fark=ft,
                mutlak_ort=float(A.groupby("tarih").mutlak_bp.mean().mean()),
                devam=float(A.devam.mean()), bozulma=float(A.bozulma.mean()),
                bozulma_diger=float(B.bozulma.mean()) if len(B) else np.nan)


def hucreler(ev: pd.DataFrame) -> dict:
    """Tüm hücreler (anahtar -> maske). Aile sayısı = len."""
    H = {}
    for b in BANT_ETIKET: H[f"S1|bant={b}"] = ev.bant == b
    for s in SINIFLAR: H[f"S1|alici={s}"] = ev.a_sinif == s
    for s in SINIFLAR:
        for b in BANT_ETIKET: H[f"S1|alici={s}|bant={b}"] = (ev.a_sinif == s) & (ev.bant == b)
    for s in SINIFLAR: H[f"S2|satici={s}"] = ev.s_sinif == s
    for a_ in SINIFLAR:
        for s in SINIFLAR: H[f"S2|alici={a_}|satici={s}"] = (ev.a_sinif == a_) & (ev.s_sinif == s)
    H["S3|a_pay_3gun_dusuyor"] = ev.pay_dusuyor
    H["S3|b_maliyet_alti"] = ev.maliyet_alti
    H["S3|c_kimlik_degisti"] = ev.kimlik_degisti
    return H


def tablo(ev: pd.DataFrame, alan="net_bp") -> list[dict]:
    out = []
    for k, m in hucreler(ev).items():
        r = hucre(ev, m, alan); r["hucre"] = k; out.append(r)
    return out


def aday_sec(rows: list[dict], n_deneme: int, kac: int = 3, min_gun: int = 30, esik: float = 2.0) -> list[dict]:
    """Keşif kuralı (ön kayıtlı): n_gun_fark >= 30 ve |t_fark| >= 2; |t| sırasıyla en çok 3; yön keşif işareti."""
    ad = [r for r in rows if r.get("n_gun_fark", 0) >= min_gun and np.isfinite(r["t_fark"]) and abs(r["t_fark"]) >= esik]
    ad.sort(key=lambda r: -abs(r["t_fark"]))
    return [dict(hucre=r["hucre"], yon=1 if r["fark"] > 0 else -1, kesif_t=round(r["t_fark"], 2),
                 kesif_fark_bp=round(r["fark"], 1), kesif_n_gun=r["n_gun_fark"]) for r in ad[:kac]]


def hukum(t_yon: float, kapi: float, n_gun: int, min_gun: int = 30) -> str:
    """t_yon: aday yönüne çevrilmiş t. KABUL ancak t>=kapi ve t>=3; 2<=t<3 ILERI_TEST/BELIRSIZ."""
    if not np.isfinite(t_yon) or n_gun < min_gun: return "BELIRSIZ"
    if t_yon >= max(kapi, 3.0): return "TERFI-ADAY"
    if t_yon >= 2.0: return "ILERI_TEST"
    if t_yon > 0: return "BELIRSIZ"
    return "RED"


def kesif():
    akd, oh, xu = yukle(); ev = olaylar(akd, oh, xu)
    NOT.mkdir(parents=True, exist_ok=True)
    k = ev[ev.tarih.dt.strftime("%Y-%m-%d") <= KESIF_SON]
    # bitiş t+5 de keşif içinde olmalı: tarih <= keşif_son - 5 iş günü ~ -8 takvim günü
    k = k[k.tarih <= pd.Timestamp(KESIF_SON) - pd.Timedelta(days=8)]
    rows = tablo(k); n = N_ONCE + len(rows)
    ad = aday_sec(rows, n)
    ev.to_pickle(NOT / "olaylar.pkl")
    out = dict(imza=veri_imza(), n_olay=int(len(k)), n_gun=int(k.tarih.nunique()), n_hucre=len(rows), N=n,
               kapi=round(max(kapi_t(n), 3.0), 3), taban_net_bp=float(k.net_bp.mean()),
               taban_bozulma=float(k.bozulma.mean()), tablo=rows)
    (NOT / "KESIF.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    aj = dict(imza=out["imza"], N=n, kapi=out["kapi"], kural="hücre vs aynı gün diğer olaylar, net_bp, NW t lag 4",
              adaylar=ad)
    if not (NOT / "ADAY.json").exists():
        (NOT / "ADAY.json").write_text(json.dumps(aj, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        print("ADAY.json zaten var (dondurulmuş) — üzerine yazılmadı")
    print(f"keşif olay {len(k)} gün {k.tarih.nunique()} hücre {len(rows)} N {n} kapı {out['kapi']}")
    print(f"taban net {out['taban_net_bp']:.1f} bp, bozulma %{100*out['taban_bozulma']:.0f}")
    for r in sorted(rows, key=lambda r: -abs(r["t_fark"]) if np.isfinite(r["t_fark"]) else 0)[:14]:
        print(f"  {r['hucre']:<38} n{r['n']:>5} g{r['n_gun_fark']:>4} fark {r['fark']:>7.1f} t {r['t_fark']:>5.2f} | ort {r['ort']:>7.1f} t {r['t_mutlak']:>5.2f} boz %{100*r['bozulma']:.0f}")
    print("ADAY:", json.dumps(ad, ensure_ascii=False))


def holdout():
    aj = json.loads((NOT / "ADAY.json").read_text(encoding="utf-8"))
    if (NOT / "HOLDOUT.json").exists():
        sys.exit("HOLDOUT.json var: tek açılış kullanıldı")
    akd, oh, xu = yukle()
    if veri_imza() != aj["imza"]: print("UYARI: veri imzası değişti", veri_imza(), aj["imza"])
    ev = pd.read_pickle(NOT / "olaylar.pkl")
    h = ev[ev.tarih >= pd.Timestamp(HOLD_BAS)]
    H = hucreler(h); sonuc = []
    for a in aj["adaylar"]:
        r = hucre(h, H[a["hucre"]]); t_yon = a["yon"] * r["t_fark"]
        sonuc.append(dict(**a, **{k: (float(v) if isinstance(v, (int, float, np.floating)) else v) for k, v in r.items()},
                          t_yon=t_yon, hukum=hukum(t_yon, aj["kapi"], r.get("n_gun_fark", 0))))
    (NOT / "HOLDOUT.json").write_text(json.dumps(dict(n_olay=int(len(h)), n_gun=int(h.tarih.nunique()), sonuc=sonuc),
                                                 ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(f"holdout olay {len(h)} gün {h.tarih.nunique()}")
    for s in sonuc: print(s["hucre"], "t_yon", round(s["t_yon"], 2), "fark", round(s["fark"], 1), "n_gun", s["n_gun_fark"], s["hukum"])


def otopsi():
    """Keşif penceresinde kazanan (fazla>0) vs kaybeden olayların ortak özellikleri (yalnız keşif; holdout'a bakmaz)."""
    ev = pd.read_pickle(NOT / "olaylar.pkl")
    k = ev[ev.tarih <= pd.Timestamp(KESIF_SON) - pd.Timedelta(days=8)].copy()
    k["ay"] = k.tarih.dt.to_period("Q").astype(str)
    out = {}
    for ad, g in (("kazanan", k[k.devam]), ("kaybeden", k[~k.devam])):
        out[ad] = dict(n=len(g), mfe_med=float(g.mfe.median() * 1e4), mae_med=float(g.mae.median() * 1e4),
                       a_pay_med=float(g.a_pay.median()), oran_med=float(g.oran.median()),
                       sinif={s: float((g.a_sinif == s).mean()) for s in SINIFLAR},
                       bant={b: float((g.bant == b).mean()) for b in BANT_ETIKET})
    out["ceyrek_devam"] = {q: float(g.devam.mean()) for q, g in k.groupby("ay")}
    out["bant_net_bp"] = {b: float(k[k.bant == b].net_bp.mean()) for b in BANT_ETIKET}
    out["bant_bozulma"] = {b: float(k[k.bant == b].bozulma.mean()) for b in BANT_ETIKET}
    out["hisse_top"] = k.groupby("hisse").net_bp.agg(["count", "mean"]).sort_values("count", ascending=False).head(5).round(1).to_dict()
    (NOT / "OTOPSI.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    {"kesif": kesif, "holdout": holdout, "otopsi": otopsi}[sys.argv[1]]()
