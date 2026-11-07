"""oyun2_ortak.py: OYUN-HAZINE-0711 ortak veri katmanı (07.11.2026). LLM'siz.
Kaynak: bofa_sinyal_backtest.yukle_yogun() önbelleği (BIST30 x 02-06.11 dakikalık kümülatif NET lot, 51 kurum) + fiyat_1dk.json (önceki kapanış).
Üretir (önbellek veri/oyun2_onbellek.pkl): kurum evreni (4 sabit + brüt aktifliği en yüksek 10), dakikalık NET TL akışları F[k] (S x N),
XU030'a göre beta-arındırılmış log fiyat a (x100, %), ileri getiriler (giriş t+1), teknik özellikler (yalnız <=t bilgisi).
Dakika indeksi = günün dakikası (600 = 10:00). Sürekli seans 10:01-17:59 akışı kullanılır (açılış seansı topağı dışarıda)."""
from __future__ import annotations
import json, pickle, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bofa_sinyal_backtest as B

N = 1100
T0, T1 = 600, 1079
DERIN = ["KCHOL", "YKBNK", "EKGYO"]
SABIT4 = ["MLB", "YKR", "GRM", "IYM"]
HOLDS = [1, 5, 15, 30, 60]
VERI = B.VERI
ONB = VERI / "oyun2_onbellek.pkl"
KOK = Path("C:/dev/takas-analiz/data/raw/anlik")
AD = {"MLB": "BofA", "YKR": "Yapı Kredi", "GRM": "Garanti", "IYM": "İş Yat.", "AKM": "Ak Yat.", "TAC": "Tacirler", "YAT": "Yatırım Fin.",
      "FNY": "QNB", "MDS": "Midas", "TBY": "TEB", "VKY": "Vakıf Yat.", "DZY": "Deniz Yat.", "COL": "Kuzey", "GLB": "Global",
      "HLY": "Halk Yat.", "ZRY": "Ziraat Yat.", "OYY": "Oyak Yat.", "INF": "İnfo", "GDK": "Gedik", "A1C": "A1 Capital", "IYF": "İş Yat. (F)"}

FEAT = ["vwap", "ema9", "ema21", "ema50", "ema21_5", "ma20", "ma50", "ma20_5", "rsi1", "rsi5", "rsi15", "acilis", "onceki", "aralik_konum",
        "fib_yakin", "yuvarlak", "xu1", "xu5", "r5", "r15", "r60", "hacim5", "dk"]


def roll(F, w):
    """[t-w+1, t] toplamı; pencerede nan varsa nan."""
    x = np.nan_to_num(F); c = np.cumsum(x, -1); bad = np.cumsum(np.isnan(F), -1)
    o = np.full(F.shape, np.nan)
    o[..., w - 1:] = c[..., w - 1:] - np.concatenate([np.zeros(F.shape[:-1] + (1,)), c[..., :-w]], -1)
    nb = bad[..., w - 1:] - np.concatenate([np.zeros(F.shape[:-1] + (1,)), bad[..., :-w]], -1)
    o[..., w - 1:][nb > 0] = np.nan
    return o


def ema(x, span):
    a = 2 / (span + 1); o = np.full(len(x), np.nan); m = np.nan
    for t in range(len(x)):
        v = x[t]
        if v == v: m = v if m != m else a * v + (1 - a) * m
        o[t] = m
    return o


def sma(x, w):
    return roll(x[None], w)[0] / w


def rsi(P, k, n=14, mn=14):
    d = np.full(N, np.nan); d[k:] = P[k:] - P[:-k]
    G = np.zeros(N); Lo = np.zeros(N); C = np.zeros(N)
    for j in range(n):
        s = j * k
        dd = np.full(N, np.nan); dd[s:] = d[:N - s] if s else d
        ok = dd == dd
        G[ok] += np.clip(dd[ok], 0, None); Lo[ok] += np.clip(-dd[ok], 0, None); C[ok] += 1
    with np.errstate(all="ignore"):
        r = 100 * G / (G + Lo)
    r[(C < mn) | ~((G + Lo) > 0)] = np.nan
    return r


def onceki_kapanis():
    o = {}
    for g in sorted(p.name for p in KOK.iterdir() if (p / "fiyat_1dk.json").exists()):
        try: o[g] = json.loads((g and (KOK / g / "fiyat_1dk.json")).read_text(encoding="utf-8")).get("onceki", {})
        except Exception: o[g] = {}
    return o


def kur():
    if ONB.exists(): return pickle.loads(ONB.read_bytes())
    t0 = time.time()
    sds = B.yukle_yogun()["sds"]
    S = len(sds)
    P = np.array([s["P"] for s in sds], float); X = np.array([s["X"] for s in sds], float); H = np.array([s["H"] for s in sds], float)
    ses = np.zeros(N, bool); ses[T0 + 1:T1 + 1] = True
    # brüt aktiflik: tüm kurumlar
    gross = {}
    for i, s in enumerate(sds):
        dl = np.diff(s["L"].astype(float), axis=1, prepend=np.nan) * P[i]
        dl[:, ~ses] = np.nan
        for r, k in enumerate(s["kur"]): gross[k] = gross.get(k, 0.0) + float(np.nansum(np.abs(dl[r])))
    tot = sum(gross.values())
    sira = sorted(gross, key=lambda k: -gross[k])
    ek = [k for k in sira if k not in SABIT4][:10]
    K14 = SABIT4 + ek
    pay = {k: gross[k] / tot for k in sira[:25]}
    F = np.full((len(K14), S, N), np.nan)
    for i, s in enumerate(sds):
        okH = np.isfinite(H[i])
        for j, k in enumerate(K14):
            L = s["L"][s["kur"].index(k)].astype(float) if k in s["kur"] else np.where(okH, 0.0, np.nan)
            f = np.diff(L, prepend=np.nan) * P[i]; f[~ses] = np.nan
            F[j, i] = f
    # beta (hisse başına, 5 dk getiriler)
    hs = [s["hs"] for s in sds]; gun = [s["gun"] for s in sds]
    beta = {}
    for h in sorted(set(hs)):
        ix = [i for i in range(S) if hs[i] == h]; xs, ys = [], []
        for i in ix:
            m = np.arange(T0 + 5, T1 + 1, 5)
            y = np.log(P[i, m] / P[i, m - 5]); x = np.log(X[i, m] / X[i, m - 5]); ok = np.isfinite(x) & np.isfinite(y)
            xs.append(x[ok]); ys.append(y[ok])
        x = np.concatenate(xs); y = np.concatenate(ys)
        beta[h] = float(np.dot(x - x.mean(), y - y.mean()) / max(np.dot(x - x.mean(), x - x.mean()), 1e-12))
    A = np.array([100 * (np.log(P[i]) - beta[hs[i]] * np.log(X[i])) for i in range(S)])
    Araw = 100 * np.log(P)
    # özellikler
    onc = onceki_kapanis()
    FE = np.full((S, len(FEAT), N), np.nan, np.float32)
    dV = np.diff(H, axis=1, prepend=np.nan); dV[:, ~ses] = np.nan; dV = np.clip(dV, 0, None)
    for i in range(S):
        p = P[i].copy(); p[:T0] = np.nan; p[T1 + 1:] = np.nan
        v = np.nan_to_num(dV[i]); pv = np.nan_to_num(p) * v
        cv = np.cumsum(v); cpv = np.cumsum(pv)
        with np.errstate(all="ignore"): vw = np.where(cv > 0, cpv / cv, np.nan)
        e = {}
        for sp, ad in [(9, "ema9"), (21, "ema21"), (50, "ema50"), (105, "ema21_5")]: e[ad] = ema(p, sp)
        e["ma20"] = sma(p, 20); e["ma50"] = sma(p, 50); e["ma20_5"] = sma(p, 100)
        ac = p[np.isfinite(p)][0] if np.isfinite(p).any() else np.nan
        hi = np.fmax.accumulate(np.nan_to_num(p, nan=-np.inf)); lo = np.fmin.accumulate(np.nan_to_num(p, nan=np.inf))
        with np.errstate(all="ignore"):
            konum = np.where(hi > lo, (p - lo) / (hi - lo), np.nan)
            step = 10 ** np.floor(np.log10(p)) / 20; md = np.mod(p, step); yuv = np.minimum(md, step - md) / p * 100
        pc = onc.get(gun[i], {}).get(hs[i])
        x = X[i]
        col = {"vwap": (p / vw - 1) * 100}
        for ad in ["ema9", "ema21", "ema50", "ema21_5", "ma20", "ma50", "ma20_5"]:
            with np.errstate(all="ignore"): col[ad] = (p / e[ad] - 1) * 100
        col["rsi1"] = rsi(p, 1); col["rsi5"] = rsi(p, 5); col["rsi15"] = rsi(p, 15, mn=6)
        col["acilis"] = (p / ac - 1) * 100
        col["onceki"] = (p / pc - 1) * 100 if pc else np.full(N, np.nan)
        col["aralik_konum"] = konum
        col["fib_yakin"] = np.min(np.abs(konum[None] - np.array([0.382, 0.5, 0.618])[:, None]), 0)
        col["yuvarlak"] = yuv
        a = A[i]
        for w, ad in [(1, "xu1"), (5, "xu5")]:
            o = np.full(N, np.nan); o[w:] = 100 * np.log(x[w:] / x[:-w]); col[ad] = o
        for w, ad in [(5, "r5"), (15, "r15"), (60, "r60")]:
            o = np.full(N, np.nan); o[w:] = a[w:] - a[:-w]; col[ad] = o
        v5 = roll(dV[i][None], 5)[0]
        with np.errstate(all="ignore"): col["hacim5"] = v5 / ((cv) / np.maximum(np.arange(N) - T0, 1) * 5)
        col["dk"] = np.arange(N, dtype=float)
        for j, ad in enumerate(FEAT): FE[i, j] = col[ad]
        FE[i, :, :T0] = np.nan; FE[i, :, T1 + 1:] = np.nan
    out = dict(hs=hs, gun=gun, gunler=sorted(set(gun)), K14=K14, pay=pay, F=F.astype(np.float32), A=A, Araw=Araw, P=P, X=X, H=H,
               FE=FE, beta=beta)
    ONB.write_bytes(pickle.dumps(out)); print(f"oyun2 önbellek: {S} hisse-gün, {time.time()-t0:.0f} sn", flush=True)
    return out


def ileri(A, h):
    """giriş t+1, çıkış t+1+h; çıkış seans sonunu aşarsa nan."""
    S = A.shape[0]; o = np.full(A.shape, np.nan)
    t = np.arange(N); ok = t + 1 + h <= T1
    o[:, ok] = A[:, t[ok] + 1 + h] - A[:, t[ok] + 1]
    return o


if __name__ == "__main__":
    D = kur(); print(D["K14"]); print({k: round(v * 100, 1) for k, v in D["pay"].items()})


# ---- dönüş (flip) ve olay yardımcıları (oyun2_dongu + oyun2_sinyal ortak) ----
def geri(a, k):
    if k == 0: return a.copy()
    o = np.full(a.shape, np.nan); o[..., k:] = a[..., :-k]; return o


def hisse_satirlari(hs):
    d = {}
    for i, h in enumerate(hs): d.setdefault(h, []).append(i)
    return d


def esik(V, rows_by_hs, q, egitim):
    """hisse başına |V| q-kantili, yalnız egitim satırlarından (egitim: bool S)."""
    th = np.full(V.shape[0], np.nan)
    for h, ix in rows_by_hs.items():
        tr = [i for i in ix if egitim[i]]
        if not tr: continue
        v = np.abs(V[tr, T0:T1 + 1]); v = v[np.isfinite(v) & (v > 0)]
        if len(v) > 50: th[ix] = np.quantile(v, q)
    return th


def flip(Fj, L, Bw, q, yon, rows_by_hs, egitim):
    """yon=+1: [t-Bw-L+1, t-Bw] net <= -qL ve [t-Bw+1, t] net >= +qB (satıştan alışa dönüş). yon=-1 ayna."""
    sB = roll(Fj, Bw); sL = geri(roll(Fj, L), Bw)
    qL = esik(roll(Fj, L), rows_by_hs, q, egitim)[:, None]; qB = esik(sB, rows_by_hs, q, egitim)[:, None]
    with np.errstate(invalid="ignore"):
        m = (yon * sL <= -qL) & (yon * sB >= qB)
    m[:, :T0 + L + Bw] = False
    return m


def patlama(Fj, W, q, yon, rows_by_hs, egitim):
    s = roll(Fj, W); th = esik(s, rows_by_hs, q, egitim)[:, None]
    with np.errstate(invalid="ignore"):
        m = yon * s >= th
    m[:, :T0 + W] = False
    return m


def secim(m, R, bosluk):
    """çakışmasız olaylar: satır başına t > son + bosluk; R sonlu olmalı."""
    out = []
    for i in range(m.shape[0]):
        son = -10 ** 6
        for t in np.flatnonzero(m[i] & np.isfinite(R[i])):
            if t > son + bosluk: out.append((i, t)); son = t
    return out


def rastgele_z(ev, R, yon, lo, rng, nperm=2000):
    """olay getirisi ortalamasının aynı satırdaki rastgele dakikalara göre z'si (lo: en erken dakika)."""
    if not ev: return np.nan
    obs = np.mean([yon * R[i, t] for i, t in ev])
    sims = np.zeros(nperm)
    cache = {}
    for i, _ in ev:
        if i not in cache:
            ok = np.flatnonzero(np.isfinite(R[i])); cache[i] = ok[ok >= lo]
    for i, t in ev:
        c = cache[i]
        if len(c) == 0: continue
        sims += yon * R[i, c[rng.integers(0, len(c), nperm)]]
    sims /= len(ev)
    return float((obs - sims.mean()) / max(sims.std(), 1e-9))


def olc(ev, R, yon, cost=0.20):
    if not ev: return dict(n=0)
    r = np.array([yon * R[i, t] for i, t in ev])
    return dict(n=len(r), ort=float(r.mean()), isabet=float((r > 0).mean()), net=float(r.mean() - cost), med=float(np.median(r)),
                gun=len({0}))
