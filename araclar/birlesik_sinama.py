"""birlesik_sinama: AKD30-BIRLESIK-2312. Teknik (T) + kurum akışı (A) + piyasa koşulu (R) basamak basamak ne katıyor?
Ön kayıt (koşudan önce mühürlü): C:/dev/_notlar/akd30/uygulama_BIRLESIK2312/ON_KAYIT_BIRLESIK.md. Tanım ve eşik değişmez.
Zamanlama: koşullar D kapanışında bilinir → giriş D+1 açılış, çıkış D+N kapanış. Ölçü: eşit ağırlıklı evren fazlası − 10 bp.
Kullanım: python birlesik_sinama.py            (üç dönem + permütasyon + katkı → SONUC.json, RAPOR.md)
          python birlesik_sinama.py --veri     (yalnız veri paketini kurar; getiri okumaz)
Saf hesap `kosullar()` ve `olay_sec()` akd30_birlesik.py tarafından (site) da kullanılır.
"""
from __future__ import annotations
import argparse, json, math, sys, time, warnings
from itertools import combinations
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception: pass
warnings.filterwarnings("ignore", category=RuntimeWarning); warnings.filterwarnings("ignore", category=FutureWarning)

NOT = Path("C:/dev/_notlar/akd30/uygulama_BIRLESIK2312")
ONB = Path("D:/dev/akd30/_tmp/birlesik"); ONB.mkdir(parents=True, exist_ok=True)
STORE = Path("C:/dev/takas-analiz/data/store")
MAL, STRES = 0.0010, 0.0020
KESIF_SON, SINAMA_BAS = pd.Timestamp("2026-05-29"), pd.Timestamp("2026-06-01")
BUYUK, KARSI = ("MLB", "AKM"), ("IYM", "GRM", "AYX")
SEKTOR = {"banka": "AKBNK GARAN HALKB ISCTR TSKB VAKBN YKBNK", "holding": "ALARK DOHOL ENKAI KCHOL SAHOL", "oto": "DOAS FROTO TOASO",
          "hava": "PGSUS TAVHL THYAO", "enerji": "AKSEN ASTOR CANTE CWENE ENERY ZOREN", "yapi": "BTCIM CIMSA OYAKC SISE",
          "metal": "BRSAN CVKMD EREGL KRDMD TRALT TRMET", "petrokimya": "PETKM SASA TUPRS",
          "perakende": "AEFES BIMAS CCOLA MAVI MGROS ULKER", "kimya": "ECILC GUBRF HEKTS"}
SEKTOR = {k: v.split() for k, v in SEKTOR.items()}
CIFT_EK = [("TCELL", "TTKOM")]
AD = {"K01": ("Perakende sattı, büyükler aldı", 1, 5), "K02": ("Perakende kovaladı, büyükler sattı", -1, 5),
      "K03": ("Güçlü hissede büyük devam", 1, 10), "K04": ("Düşen bıçağı perakende tutuyor", -1, 10),
      "K05": ("Trendde geri çekilmede alım", 1, 5), "K06": ("Düşen trendde tepki satışı", -1, 5),
      "K07": ("Dipte sessiz toplama", 1, 10), "K08": ("Tepede sessiz dağıtım", -1, 10),
      "K09": ("Sıkışmada birikim", 1, 5), "K10": ("Sıkışmada dağıtım", -1, 5),
      "K11": ("Beklenmeyen BofA alımı", 1, 5), "K12": ("Beklenmeyen BofA satışı", -1, 5),
      "K13": ("Sektör aldı, hisse geride", 1, 5), "K14": ("Sektör çifti makası", 0, 5), "K15": ("Panik gününde büyük alım", 1, 3)}


# ------------------------------------------------------------------ veri
def _net(akd: pd.DataFrame, D, S) -> tuple[pd.DataFrame, dict]:
    akd = akd[akd.hisse.isin(S)]
    top = (akd.groupby(["tarih", "hisse"]).islem_tl.sum() / 2).unstack("hisse").reindex(index=D, columns=S)
    N = {}
    for k in sorted(set(BUYUK) | set(KARSI)):
        N[k] = akd[akd.kurum == k].groupby(["tarih", "hisse"]).net_tl.sum().unstack("hisse").reindex(index=D, columns=S).fillna(0.0)
    return top, N


def _akd_tl(a: pd.DataFrame) -> pd.DataFrame:
    a = a.copy()
    a["tarih"] = pd.to_datetime(a.tarih).dt.normalize()
    fiy = a.maliyet.where(a.maliyet > 0); yed = a.islem_tl / a.islem_lot.replace(0, np.nan)
    a["net_tl"] = a.net_lot * fiy.fillna(yed).fillna(0)
    return a


def xu030() -> pd.DataFrame:
    import kurum_ikili as KI
    x = KI.bar_yukle([])["XU030"].groupby("g").agg(o=("o", "first"), c=("c", "last"))
    import xu030_gunluk
    return xu030_gunluk.uzat(x)   # 23.12: saatlik seri geride kalınca eksik günler; CSV okunurken tazelenir


def paket(evren: str = "ana", tazele: bool = False, son_gun: str | None = None) -> dict:
    """ana = 52 hisse (1H→günlük) · dis = 52'nin dışındaki hisseler (evren_ohlcv). Önbellek _tmp/birlesik.
    son_gun: canlı kullanım (akd30_birlesik). Saatlik mum ertesi 04:40'ta geldiği için eksik son günler fiyat_1dk'dan eklenir, gün son_gun'da
    kesilir; ayrı önbellek guncel.pkl. Sınamanın dondurulmuş ana.pkl'ine dokunmaz."""
    pk = ONB / ("guncel.pkl" if son_gun else f"{evren}.pkl")
    if pk.exists() and not tazele and not son_gun: return pd.read_pickle(pk)
    import sinyal_f4 as F
    akd, hs = F._akd()
    if evren == "ana":
        G = F._gunluk(hs); X = xu030(); S = [s for s in hs if s in G]
        if son_gun:
            import akd30_birlesik as AB
            G, X = AB.gun_ekle({s: G[s] for s in S}, X, son_gun)
        D = G[S[0]].index
        for s in S: D = D.union(G[s].index)
        D = D[D >= "2024-06-01"]
        if son_gun: D = D[D <= son_gun]
        P = {k: pd.DataFrame({s: G[s][k].reindex(D) for s in S}) for k in "ohlc"}
    else:
        a, _ = F.KI.BG.yukle(); a = _akd_tl(a[~a.hisse.isin(hs)]); akd = a
        S = sorted(a.hisse.unique()); X = xu030()
        o = pd.read_csv(STORE / "evren_ohlcv.csv", parse_dates=["tarih"]); o = o[o.hisse.isin(S)]
        P = {k: o.pivot_table(index="tarih", columns="hisse", values=c).reindex(columns=S)
             for k, c in (("o", "acilis"), ("h", "yuksek"), ("l", "dusuk"), ("c", "kapanis"))}
        D = P["c"].index
    top, N = _net(akd, D, S)
    d = {"D": D, "S": S, **P, "top": top, "net": N, "xu": X.reindex(D).ffill(), "xu_tam": X}
    pd.to_pickle(d, pk)
    return d


# ------------------------------------------------------------------ koşullar (nedensel: yalnız ≤ D kapanışı)
def _sira(X: np.ndarray) -> np.ndarray:
    return pd.DataFrame(X).rank(axis=1, pct=True).values


def _artik(y, xs):
    """Günlük kesit regresyonu artığı (bütün günler tek seferde); <15 gözlem → nan."""
    X = np.stack([np.ones_like(y)] + list(xs), axis=2); ok = np.isfinite(y) & np.isfinite(X).all(axis=2)
    Xo, yo = np.where(ok[..., None], X, 0.0), np.where(ok, y, 0.0)
    A = np.einsum("dsi,dsj->dij", Xo, Xo); b = np.einsum("dsi,ds->di", Xo, yo); g = ok.sum(1) >= 15
    A[~g] = np.eye(X.shape[2]); k = np.linalg.pinv(A) @ b[..., None]
    return np.where(ok & g[:, None], y - (np.where(np.isfinite(X), X, 0.0) @ k)[..., 0], np.nan)


def teknik(p: dict) -> dict:
    C, Hh, L = p["c"], p["h"], p["l"]; xc = p["xu"].c
    ma20, ma50 = C.rolling(20).mean(), C.rolling(50).mean()
    tr = np.fmax(np.fmax((Hh - L).values, (Hh - C.shift()).abs().values), (L - C.shift()).abs().values) / C.shift().values
    tr = pd.DataFrame(tr, index=C.index, columns=C.columns)
    lo, hi = L.rolling(20).min(), Hh.rolling(20).max()
    rg = lambda n: (C / C.shift(n)).sub(xc / xc.shift(n), axis=0)
    # endeks koşulları tam geçmişten (örneklem başında ortalama boş kalmasın); ortalama yoksa ne "üstü" ne "altı" sayılır
    x = p.get("xu_tam", p["xu"]).c; xr = x.pct_change(); oy = xr.rolling(20).std(); m2, m5 = x.rolling(20).mean(), x.rolling(50).mean()
    al = lambda s: s.reindex(C.index).ffill().fillna(False).astype(bool).values
    gen = (C > ma20).where(ma20.notna()).mean(axis=1)
    return {"c": C.values, "ma20": ma20.values, "ma50": ma50.values, "rg1": rg(1).values, "rg5": rg(5).values, "rg20": rg(20).values,
            "g1": C.pct_change(fill_method=None).values, "g5": (C / C.shift(5) - 1).values,
            "konum": ((C - lo) / (hi - lo).replace(0, np.nan)).values, "sik": (tr.rolling(5).mean() / tr.rolling(20).mean()).values,
            "xu_ma20": al(x > m2), "xu_ma50": al(x > m5), "xu_alt20": al(x < m2), "xu_alt50": al(x < m5),
            "oynak": al(oy > oy.shift(1).rolling(120, min_periods=60).median()), "xu_g1": xr.reindex(C.index).values,
            "dgen": (gen - gen.shift(5)).values, "gen": gen.values,
            "ret": C.pct_change(fill_method=None).values, "logc": np.log(C.values)}


def akis(p: dict) -> dict:
    """Kurum payları: son w günün net TL'si / işlem TL'si."""
    top = p["top"]; T0 = top.fillna(0.0); var = top.notna() & (top > 0)
    def pay(kods, w):
        n = sum(p["net"][k] for k in kods)
        return (n.rolling(w, min_periods=1).sum() / T0.rolling(w, min_periods=1).sum().replace(0, np.nan)).where(var).values
    m1 = pay(("MLB",), 1); alici = (p["net"]["MLB"] > 0).where(var).rolling(5, min_periods=5).sum().values
    satici = (p["net"]["MLB"] < 0).where(var).rolling(5, min_periods=5).sum().values
    a = {"var": var.values.astype(float), "b1": pay(BUYUK, 1), "b3": pay(BUYUK, 3), "b5": pay(BUYUK, 5), "b10": pay(BUYUK, 10),
         "k5": pay(KARSI, 5), "k10": pay(KARSI, 10), "m1": m1, "m5": pay(("MLB",), 5), "alici": alici, "satici": satici}
    return a


def ciftler(S, t: dict):
    i = {s: k for k, s in enumerate(S)}; L = []
    for u in SEKTOR.values(): L += [(i[a], i[b]) for a, b in combinations([x for x in u if x in i], 2)]
    L += [(i[a], i[b]) for a, b in CIFT_EK if a in i and b in i]
    if not L: return None
    a, b = np.array(L).T
    R = pd.DataFrame(t["ret"]); s = pd.DataFrame(t["logc"][:, a] - t["logc"][:, b])
    ra, rb = R[a].set_axis(range(len(a)), axis=1), R[b].set_axis(range(len(b)), axis=1)
    kor = ra.rolling(60).corr(rb).values
    z = ((s - s.rolling(60).mean()) / s.rolling(60).std()).values
    return {"a": a, "b": b, "kor": kor, "z": z}


def kosullar(p: dict, t: dict, a: dict, cf=None) -> dict:
    """{kod: (T, A, R)}; T ve A gün×hisse bool, R gün bool. K14: çift düzeyinde (gün×çift), z işareti ayrıca."""
    S = p["S"]; gec = a["var"] == 1; sr5, sr20 = _sira(t["rg5"]), _sira(t["rg20"]); c, m20, m50 = t["c"], t["ma20"], t["ma50"]
    yak = np.abs(c / m20 - 1) <= 0.015; yatay = np.abs(t["rg5"]) <= 0.03
    m1d, m5d = np.vstack([np.full((1, len(S)), np.nan), a["m1"][:-1]]), np.vstack([np.full((1, len(S)), np.nan), a["m5"][:-1]])
    art = _sira(_artik(a["m1"], [t["rg1"], m1d, m5d]))
    esr, esb, esg = (np.full(c.shape, np.nan) for _ in range(3))
    for u in SEKTOR.values():
        ix = [S.index(x) for x in u if x in S]
        if len(ix) < 3: continue
        for j in ix:
            o = [q for q in ix if q != j]
            esr[:, j] = np.nanmean(t["rg5"][:, o], axis=1); esb[:, j] = np.nanmean(a["b3"][:, o], axis=1); esg[:, j] = np.nanmean(t["g5"][:, o], axis=1)
    K = {"K01": (sr5 <= .2, (a["b5"] >= .02) & (a["k5"] <= -.02), t["oynak"]),
         "K02": (sr5 > .8, (a["b5"] <= -.02) & (a["k5"] >= .02), t["oynak"]),
         "K03": ((sr20 > .8) & (c > m50), (a["b10"] >= .01) & (a["k10"] <= 0), t["xu_ma50"]),
         "K04": ((sr20 <= .2) & (c < m50), (a["b10"] <= -.01) & (a["k10"] >= .01), t["xu_alt50"]),
         "K05": ((m20 > m50) & yak, a["b3"] >= .02, t["xu_ma20"]),
         "K06": ((m20 < m50) & yak, a["b3"] <= -.02, t["xu_alt20"]),
         "K07": ((t["konum"] <= .25) & yatay, (a["m5"] >= .02) & (a["alici"] >= 4), t["dgen"] > 0),
         "K08": ((t["konum"] >= .75) & yatay, (a["m5"] <= -.02) & (a["satici"] >= 4), t["dgen"] < 0),
         "K09": (t["sik"] <= .75, a["b5"] >= .02, t["xu_ma20"]),
         "K10": (t["sik"] <= .75, a["b5"] <= -.02, t["xu_alt20"]),
         "K11": (t["rg1"] <= .01, art > .9, t["xu_ma50"]),
         "K12": (t["rg1"] >= -.01, art <= .1, t["xu_alt50"]),
         "K13": (t["rg5"] - esr <= -.02, (esb >= .01) & (a["b3"] >= 0), esg > 0),
         "K15": (t["g1"] <= -.02, a["b1"] >= .03, t["xu_g1"] <= -.015)}
    out = {}
    for k, (T, A, R) in K.items():
        R = np.broadcast_to(R[:, None] if R.ndim == 1 else R, T.shape)
        out[k] = (T & gec, A & gec, R)
    if cf is not None:
        i, j = cf["a"], cf["b"]; T = (cf["kor"] >= .5) & (np.abs(cf["z"]) >= 2) & gec[:, i] & gec[:, j]
        fark = (a["b5"][:, i] - a["b5"][:, j]) * np.where(cf["z"] < 0, 1, -1)   # z<0 → i ucuz
        out["K14"] = (T, fark >= .02, np.broadcast_to(t["oynak"][:, None], T.shape))
    return out


# ------------------------------------------------------------------ olaylar ve getiri
def olay_sec(M: np.ndarray, N: int) -> np.ndarray:
    """Aynı sütunda açık işlem (N gün) varken yeni sinyal sayılmaz."""
    out = np.zeros_like(M, bool); bos = np.zeros(M.shape[1], int)
    for d in range(M.shape[0]):
        y = M[d] & (bos <= d); out[d] = y; bos[y] = d + N
    return out


def getiri(p: dict, a_var: np.ndarray, ufuklar=(3, 5, 10)) -> dict:
    """Günlük evren fazlası (giriş günü açılış→kapanış, sonrası kapanış→kapanış) ve N günlük olay getirileri."""
    O, C, H, L = p["o"], p["c"], p["h"], p["l"]; ev = pd.DataFrame(a_var == 1, index=C.index, columns=C.columns)
    ro, rc = C / O - 1, C / C.shift() - 1
    G = {"ro": ro.sub(ro.where(ev).mean(axis=1), axis=0).values, "rc": rc.sub(rc.where(ev).mean(axis=1), axis=0).values}
    xo, xc = p["xu"].c.shift(), p["xu"].c     # XU030 açılışı = önceki kapanış (F4 notu); yan sütun
    for N in ufuklar:
        r = C.shift(-N) / O.shift(-1) - 1
        G[f"r{N}"] = r.values; G[f"fz{N}"] = r.sub(r.where(ev).mean(axis=1), axis=0).values
        G[f"xf{N}"] = r.sub(xc.shift(-N) / xo.shift(-1) - 1, axis=0).values
        up = pd.concat([H.shift(-j) for j in range(1, N + 1)]).groupby(level=0).max().reindex(C.index) / O.shift(-1) - 1
        dn = 1 - pd.concat([L.shift(-j) for j in range(1, N + 1)]).groupby(level=0).min().reindex(C.index) / O.shift(-1)
        G[f"up{N}"], G[f"dn{N}"] = up.values, dn.values
    return G


def agirlik(E: np.ndarray, yon: int, cf=None, H: int | None = None) -> np.ndarray:
    """Olay tablosu → hisse ağırlığı (çiftte ±0,5)."""
    if cf is None: return E.astype(float) * yon
    W = np.zeros((E.shape[0], H)); s = np.where(cf["z"] < 0, .5, -.5) * E
    np.add.at(W.T, cf["a"], s.T); np.add.at(W.T, cf["b"], -s.T)
    return W


def takvim_hazirla(E_brut: np.ndarray, W: np.ndarray, N: int, d0: int, d1: int):
    """Giriş günü (wo) ve taşıma günleri (wh) ağırlıkları + günlük açık brüt + açık gün maskesi. Karıştırma yalnız sütun sırası, bir kez hesaplanır."""
    n = W.shape[0]; w = np.zeros_like(W); w[d0:d1] = W[d0:d1]; br = np.zeros(n); br[d0:d1] = E_brut[d0:d1]
    wo, wh, bol = np.zeros_like(W), np.zeros_like(W), np.zeros(n); wo[1:] = w[:-1]
    for j in range(1, N + 1):
        bol[j:] += br[:-j]
        if j > 1: wh[j:] += w[:-j]
    ak = bol > 0
    return wo[ak], wh[ak], bol[ak], ak


def takvim_t(hz, ro, rc, N: int, q=None, mal: float = MAL) -> tuple[float, float, int]:
    """ro/rc: yalnız açık günlerin evren fazlası (hz[3] ile süzülmüş). q: hisse sütunu karıştırması."""
    wo, wh, bol, _ = hz; n = len(bol)
    if n < 10: return np.nan, np.nan, n
    if q is not None: wo, wh = wo[:, q], wh[:, q]
    x = (np.einsum("ds,ds->d", wo, ro) + np.einsum("ds,ds->d", wh, rc)) / bol - mal / N
    return float(x.mean() * 1e4), float(x.mean() / x.std(ddof=1) * math.sqrt(n)), n


def takvim(E_brut, W, G, N, d0, d1, siralar=(), mal: float = MAL):
    """Takvim portföyü: [d0, d1) sinyal günleri. Döner (günlük ort bp, t, gün, karıştırılmış t'ler)."""
    hz = takvim_hazirla(E_brut, W, N, d0, d1); ro, rc = np.nan_to_num(G["ro"])[hz[3]], np.nan_to_num(G["rc"])[hz[3]]
    g, t, n = takvim_t(hz, ro, rc, N, None, mal)
    return g, t, n, np.array([takvim_t(hz, ro, rc, N, q, mal)[1] for q in siralar]) if np.isfinite(t) else np.array([])


def olay_ozet(E, yon, G, N, d0, d1, cf=None, S=None, mal: float = MAL) -> dict:
    E = E.copy(); E[:d0] = False; E[d1:] = False
    d, h = np.where(E)
    if cf is None:
        al = lambda k: yon * G[k][d, h]
        fz, r, xf = al(f"fz{N}"), al(f"r{N}"), al(f"xf{N}")
        mfe, mae = (G[f"up{N}"], G[f"dn{N}"]) if yon > 0 else (G[f"dn{N}"], G[f"up{N}"]); mfe, mae = mfe[d, h], mae[d, h]
        ad = np.array(S)[h]
    else:
        s = np.where(cf["z"][d, h] < 0, .5, -.5); i, j = cf["a"][h], cf["b"][h]
        fz, r, xf = (s * (G[f"{k}{N}"][d, i] - G[f"{k}{N}"][d, j]) for k in ("fz", "r", "xf"))
        mfe = mae = np.full(len(d), np.nan); ad = np.array([f"{S[a]}-{S[b]}" for a, b in zip(i, j)])
    ok = np.isfinite(fz); d, fz, r, xf, mfe, mae, ad = d[ok], fz[ok], r[ok], xf[ok], mfe[ok], mae[ok], ad[ok]
    if len(fz) == 0: return {"n": 0}
    net = fz - mal; gm = pd.Series(net).groupby(d).mean(); bp = lambda v: round(float(v) * 1e4, 1)
    hs = pd.Series(net).groupby(ad).sum().sort_values(ascending=False); y = np.sort(np.unique(d)); ort = y[len(y) // 2] if len(y) > 1 else 0
    return {"n": int(len(net)), "gun": int(len(gm)), "net_bp": bp(net.mean()), "ortanca_bp": bp(np.median(net)), "stres_bp": bp(fz.mean() - STRES),
            "isabet": round(float((net > 0).mean()) * 100, 1), "ham_isabet": round(float((r - mal > 0).mean()) * 100, 1),
            "ham_bp": bp(r.mean() - mal), "xu_bp": bp(xf.mean() - mal), "y1_bp": bp(net[d < ort].mean()) if (d < ort).any() else None,
            "y2_bp": bp(net[d >= ort].mean()), "mfe_bp": bp(np.nanmean(mfe)) if np.isfinite(mfe).any() else None,
            "mae_bp": bp(np.nanmean(mae)) if np.isfinite(mae).any() else None,
            "ilk3": round(float(hs.iloc[:3].sum() / hs.sum()), 2) if hs.sum() > 0 else None}


# ------------------------------------------------------------------ koşu
def donem_ix(D, bas, son) -> tuple[int, int]:
    return int(np.searchsorted(D.values, np.datetime64(bas))), int(np.searchsorted(D.values, np.datetime64(son), side="right"))


def olc(p, bas, son, perm=0, katki_perm=0, tohum=2312) -> dict:
    t, a = teknik(p), akis(p); cf = ciftler(p["S"], t); G = getiri(p, a["var"]); K = kosullar(p, t, a, cf)
    d0, d1 = donem_ix(p["D"], bas, son); H = len(p["S"]); rng = np.random.default_rng(tohum); out = {}
    siralar = [rng.permutation(H) for _ in range(perm)]; en_t = np.full(perm, -9.0)
    for k, (T, A, R) in K.items():
        ad, yon, N = AD[k]; c = cf if k == "K14" else None; s1 = min(d1, len(p["D"]) - N)     # çıkışı bilinmeyen sinyal girmez
        if son < p["D"][-1]: s1 = max(d0, d1 - N)                                              # keşifte çıkış da dönem içinde
        o = {"ad": ad, "yon": yon, "N": N}
        for b, M in (("T", T), ("TA", T & A), ("TAR", T & A & R)):
            E = olay_sec(M, N); W = agirlik(E, yon, c, H); br = E.sum(1).astype(float)
            z = olay_ozet(E, yon, G, N, d0, s1, c, p["S"]); g, tt, gun, pt = takvim(br, W, G, N, d0, s1, siralar if b == "TAR" else ())
            z.update(tk_bp=round(g, 2) if np.isfinite(g) else None, tk_t=round(tt, 2) if np.isfinite(tt) else None, tk_gun=gun)
            if b == "TAR" and perm and np.isfinite(tt):
                pt = np.nan_to_num(pt, nan=-9)
                z["p"] = round(float((1 + (pt >= tt).sum()) / (perm + 1)), 4)
                if z["n"] >= 30: en_t = np.maximum(en_t, pt)
            o[b] = z
        out[k] = o
    if perm:
        for o in out.values():
            if o["TAR"].get("tk_t") is not None: o["TAR"]["p_aile"] = round(float((1 + (en_t >= o["TAR"]["tk_t"]).sum()) / (perm + 1)), 4)
    r = {"K": out}
    if katki_perm: r["katki"] = katki(p, t, a, cf, G, K, d0, d1, katki_perm, rng, son)
    return r


def _fark(K, G, cf, d0, d1, nD, son_gun, bas="A") -> dict:
    """bas A: T∧A − T∧¬A · bas R: T∧A∧R − T∧A∧¬R (olay eşit, yön işaretli, bp)."""
    f = {}
    for k, (T, A, R) in K.items():
        _, yon, N = AD[k]; s1 = min(d1, nD - N) if son_gun else max(d0, d1 - N); m = []
        for M in ((T & A, T & ~A) if bas == "A" else (T & A & R, T & A & ~R)):
            E = olay_sec(M, N); E[:d0] = False; E[s1:] = False; d, h = np.where(E)
            if k == "K14":
                s = np.where(cf["z"][d, h] < 0, .5, -.5); x = s * (G[f"fz{N}"][d, cf["a"][h]] - G[f"fz{N}"][d, cf["b"][h]])
            else: x = yon * G[f"fz{N}"][d, h]
            x = x[np.isfinite(x)]; m.append(x.mean() if len(x) >= 10 else np.nan)
        f[k] = (m[0] - m[1]) * 1e4
    return f


def katki(p, t, a, cf, G, K, d0, d1, B, rng, son) -> dict:
    nD, H = len(p["D"]), len(p["S"]); sg = son >= p["D"][-1]; r = {}
    f = _fark(K, G, cf, d0, d1, nD, sg, "A"); g = float(np.nanmean(list(f.values())))
    bos = []
    for _ in range(B):
        K2 = _karistir(p, t, a, cf, rng.permutation(H))
        bos.append(np.nanmean(list(_fark(K2, G, cf, d0, d1, nD, sg, "A").values())))
    bos = np.array(bos); r["A"] = {"ort_bp": round(g, 1), "p": round(float((1 + (bos >= g).sum()) / (B + 1)), 4), "bos_sd": round(float(np.nanstd(bos)), 1),
                                   "tek": {k: None if not np.isfinite(v) else round(float(v), 1) for k, v in f.items()}}
    f = _fark(K, G, cf, d0, d1, nD, sg, "R"); g = float(np.nanmean(list(f.values()))); bos = []
    for _ in range(B):
        q = int(rng.integers(20, nD - 20)); K2 = {k: (T, A, np.roll(R, q, axis=0)) for k, (T, A, R) in K.items()}
        bos.append(np.nanmean(list(_fark(K2, G, cf, d0, d1, nD, sg, "R").values())))
    bos = np.array(bos); r["R"] = {"ort_bp": round(g, 1), "p": round(float((1 + (bos >= g).sum()) / (B + 1)), 4), "bos_sd": round(float(np.nanstd(bos)), 1),
                                   "tek": {k: None if not np.isfinite(v) else round(float(v), 1) for k, v in f.items()}}
    return r


def _karistir(p, t, a, cf, q):
    """Akış tablosunun hisse sütunları karışır, teknik ve veri-var maskesi yerinde kalır (katkının boş dağılımı)."""
    return kosullar(p, t, {k: (v if k == "var" else v[:, q]) for k, v in a.items()}, cf)


def hukum(ke, s1, s12, bas: str = "TAR") -> str:
    """Ön kayıt sırası: örneği yeten dönemde net ≤ 0 → RED; örneği yetmeyen dönem hüküm vermez. (23.12: n kuralı ikisine birden önce bakıyordu,
    K08 keşifte n 61, −73 bp iken sınamadaki n 6 yüzünden BELİRSİZ çıkıyordu; raporda zaten RED.)"""
    a, b, c = ke[bas], s1[bas], s12
    if a.get("n", 0) < 30: return "BELIRSIZ (n)"
    if a["net_bp"] <= 0: return "RED"
    if b.get("n", 0) < 10: return "BELIRSIZ (n)"
    if b["net_bp"] <= 0: return "RED"
    if (a["tk_t"] or 0) >= 1.64 and a.get("p", 1) <= .05 and (b["tk_t"] or 0) >= 1.0 and c["net_bp"] > 0 and (c["t"] or 0) >= 1.64: return "ILERI_TEST"
    return "BELIRSIZ"


def birlestir(x, y) -> dict:
    """Sınama-1 + Sınama-2: olay ağırlıklı net bp ve Stouffer t (gün sayısının kökü ağırlık)."""
    L = [z for z in (x, y) if z and z.get("n", 0) >= 10 and z.get("tk_t") is not None]
    if not L: return {"n": 0, "net_bp": 0.0, "t": None}
    n = sum(z["n"] for z in L); w = [math.sqrt(z["tk_gun"]) for z in L]
    return {"n": n, "net_bp": round(sum(z["n"] * z["net_bp"] for z in L) / n, 1),
            "t": round(sum(a * z["tk_t"] for a, z in zip(w, L)) / math.sqrt(sum(a * a for a in w)), 2)}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--veri", action="store_true"); ap.add_argument("--perm", type=int, default=1000)
    ap.add_argument("--katki", type=int, default=300); ap.add_argument("--donem", choices=("kesif", "sinama1", "sinama2")); ar = ap.parse_args()
    t0 = time.time()
    if ar.veri:
        for e in ("ana", "dis"):
            p = paket(e, True); print(e, len(p["S"]), "hisse", p["D"][0].date(), "→", p["D"][-1].date(), "AKD son", p["top"].dropna(how="all").index[-1].date(), round(time.time() - t0, 1), "sn")
        return
    don = {"kesif": ("ana", pd.Timestamp("2024-10-07"), KESIF_SON), "sinama1": ("ana", SINAMA_BAS, None), "sinama2": ("dis", pd.Timestamp("2025-10-06"), None)}
    for ad in ([ar.donem] if ar.donem else don):
        ev, b, s = don[ad]; p = paket(ev); r = olc(p, b, s if s is not None else p["D"][-1], ar.perm, ar.katki)
        (NOT / f"{ad}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"== {ad} {round(time.time() - t0, 1)} sn"); yaz(r)


def yaz(r):
    f = lambda v: "·" if v is None else v
    for k, o in sorted(r["K"].items()):
        z = o["TAR"]
        print(k, f"{o['ad'][:30]:30}", *(f"| {b} n{o[b].get('n', 0)} {f(o[b].get('net_bp'))}bp %{f(o[b].get('isabet'))} t{f(o[b].get('tk_t'))}" for b in ("T", "TA", "TAR")), "| p", f(z.get("p")), "aile", f(z.get("p_aile")))
    if "katki" in r: print("KATKI A", r["katki"]["A"]["ort_bp"], "p", r["katki"]["A"]["p"], "· R", r["katki"]["R"]["ort_bp"], "p", r["katki"]["R"]["p"])


if __name__ == "__main__":
    main()
