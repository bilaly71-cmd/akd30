"""akd30_iliski: AKD30 ilişki tabloları (program 4x15 · B5, B6, B8) → akd30_pano/iliski.json. Salt okur.

ayna    Kurumun net payı hissenin göreli getirisiyle ne kadar birlikte: aynı gün ve sonraki 5 gün. Her gün hisseler arası sıra ilişkisi, günlerin ortalaması.
karsi   Kurum × kurum ilişki; yanında 'beklenen': her hissede netler sıfıra toplandığı için rastgele alım satımda da çıkacak eksi pay.
benzer  Bugüne en çok benzeyen 10 gün ve ertesi günün getiri / aralık dağılımı. Yön söylemez.
        Kalibrasyon ve 'ustun' DONUKTUR: ön kayıtlı tek koşudan okunur (_notlar/akd30/uygulama_D2312/ON_KAYIT_B8.md → SONUC_B8.json);
        akşam koşusu yeniden ölçmez, hüküm günden güne değişmez.

Kullanım: python akd30_iliski.py                 → iliski.json (<60 sn)
          python akd30_iliski.py --kalibrasyon   → SONUC_B8.json + GUNLUK_B8.csv (sonuç varsa reddeder: tek koşu)
Geri alma: iliski.json silinir; başka hiçbir dosya buna bağlı değil.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
warnings.filterwarnings("ignore", category=RuntimeWarning)

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
CIKTI = KOK / "data/raw/akd30_pano/iliski.json"
NOT = Path("C:/dev/_notlar/akd30/uygulama_D2312")
SONUC, GUNLUK, XU_CSV = NOT / "SONUC_B8.json", NOT / "GUNLUK_B8.csv", NOT / "XU030_B8.csv"

HARIC_AKIS = "2026-11-17"                # proje kararı (onkayit.HARIC): o günün akışı kullanılmaz
TAM_GUN = 0.8                            # son gün ancak hisselerin %80'inin AKD'si gelmişse sayılır
N_KURUM, SABIT = 12, ("MLB", "AKM", "IYM", "GRM")
UFUK, HAC = 5, 10
EN_AZ_GUN, EN_AZ_HISSE = 250, 30         # bundan az gözlemli kuruma sayı yazılmaz
SON, TEKRAR, CEKIM = 60, 60, 400
FARK_ESIK, SE_KAT = 0.10, 4.0            # 'belirgin': gerçek − beklenen hem 0,10'u hem kendi belirsizliğinin 4 katını aşar
K_KOMSU, TABAN, SINAMA, T_KAPI = 10, 250, 120, 2.4
UC = np.array([.10, .25, .75, .90])      # %25-%75 ve %10-%90 bantlarının dört ucu
OZELLIK = (("g1", "Endeks, gün"), ("g5", "Endeks, 5 gün"), ("oy20", "20 günlük oynaklık"),
           ("bofa", "BofA toplam payı"), ("ak", "Ak toplam payı"), ("gen", "Yükselen hisse oranı"))
SONUC_AD = ("getiri", "aralik")


# ------------------------------------------------------------------ veri
def kup(akd: pd.DataFrame, D, S) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Bütün kurumların net payı [gün, hisse, kurum] ve ciro [gün, hisse]. AKD'si olmayan hisse-gün nan; o hissede işlemi olmayan kurum 0."""
    D, S = pd.DatetimeIndex(D), list(S); a = akd[akd.hisse.isin(S) & akd.tarih.isin(D)]; K = sorted(a.kurum.unique())
    i, j, k = D.get_indexer(a.tarih), pd.Index(S).get_indexer(a.hisse), pd.Index(K).get_indexer(a.kurum)
    N, T = np.zeros((len(D), len(S), len(K))), np.zeros((len(D), len(S)))
    np.add.at(N, (i, j, k), a.net_tl.values); np.add.at(T, (i, j), a.islem_tl.values / 2); T[T <= 0] = np.nan
    return N / T[..., None], T, K


def xu_gunluk(son: str) -> pd.DataFrame:
    """XU030 günlük OHLC. Saatlik mumdan KURULMAZ: endeksin ilk saatlik mumu önceki kapanıştan açılıyor, boşluklu günlerde (579 günün 137'si)
    aralığı şişiriyor. hisse_bant.veri 503 günde resmî günlük mumla birebir; öncesi dondurulmuş XU030_B8.csv (Fintables günlük mum)."""
    import hisse_bant as HB
    g, _, L = HB.veri(son); x = pd.DataFrame(np.exp(L[:, -1]), index=pd.to_datetime(g), columns=list("ohlc"))
    if XU_CSV.exists():
        e = pd.read_csv(XU_CSV, parse_dates=["g"]).set_index("g"); x = pd.concat([e[e.index < x.index.min()], x])
    return x[x.index <= pd.Timestamp(son)]


def veri() -> dict:
    import akd30_birlesik as AB, birlesik_sinama as BS, sinyal_f4 as F
    akd, hs = F._akd(); say = akd.groupby("tarih").hisse.nunique(); gun = say.index[say >= TAM_GUN * len(hs)].max(); son = str(gun.date())
    akd = akd[(akd.tarih <= gun) & (akd.tarih != pd.Timestamp(HARIC_AKIS))]
    G = F._gunluk(hs); G, _ = AB.gun_ekle({s: G[s] for s in hs if s in G}, BS.xu030(), son); S = sorted(G)
    D = pd.DatetimeIndex(sorted(set().union(*(G[s].index for s in S)))); D = D[D <= gun]
    X, T, K = kup(akd, D, S); s = akd[akd.tarih == gun].groupby("kurum").islem_tl.sum()
    return {"D": D, "S": S, "K": K, "X": X, "T": T, "gun": son, "ciro": s / s.sum(), "xu": xu_gunluk(son).reindex(D),
            **{k: np.column_stack([G[s][k].reindex(D).values for s in S]).astype(float) for k in "oc"}}


def kaydir(A: np.ndarray, n: int) -> np.ndarray:
    """n > 0: n gün öncesi; n < 0: |n| gün sonrası. Dışarıda kalan nan."""
    out = np.full_like(A, np.nan)
    if n > 0: out[n:] = A[:-n]
    else: out[:n] = A[-n:]
    return out


def getiriler(o, c, xc, var) -> tuple[np.ndarray, np.ndarray]:
    """(aynı gün: kapanıştan kapanışa − XU030, sonraki 5 gün: ertesi açılıştan 5. günün kapanışına − o günkü hisselerin ortalaması).
    Tanım birlesik_sinama rg1 / fz5 ile aynı."""
    bir = c / kaydir(c, 1) - 1 - (xc / kaydir(xc, 1) - 1)[:, None]
    r5 = kaydir(c, -UFUK) / kaydir(o, -1) - 1
    return bir, r5 - np.nanmean(np.where(var, r5, np.nan), axis=1, keepdims=True)


def yarin(o, c, var) -> np.ndarray:
    """Ertesi seans, açılıştan kapanışa − o günkü hisselerin ortalaması. Gece boşluğu girmez: akşam görülen veriyle alınabilecek kısım."""
    r = kaydir(c, -1) / kaydir(o, -1) - 1
    return r - np.nanmean(np.where(var, r, np.nan), axis=1, keepdims=True)


# ------------------------------------------------------------------ istatistik
def kesit_sira(P, Y, en_az: int = EN_AZ_HISSE) -> np.ndarray:
    """Her gün için hisseler arası sıra ilişkisi (Spearman). en_az hisseden azsa ya da bir taraf sabitse o gün nan (0 sayılmaz)."""
    ok = np.isfinite(P) & np.isfinite(Y)
    a, b = (pd.DataFrame(np.where(ok, Z, np.nan)).rank(axis=1).values for Z in (P, Y))
    a, b = a - np.nanmean(a, axis=1, keepdims=True), b - np.nanmean(b, axis=1, keepdims=True)
    pay, payda = np.nansum(a * b, 1), np.sqrt(np.nansum(a * a, 1) * np.nansum(b * b, 1))
    return np.where((ok.sum(1) >= en_az) & (payda > 1e-9), pay / np.where(payda > 1e-9, payda, 1), np.nan)


def hac(x, L: int = HAC) -> tuple[float, float, int]:
    """Günlük serinin (ortalama, standart hata, gün sayısı). Newey-West: 5 günlük pencereler üst üste bindiği için komşu günler bağımsız sayılmaz.
    Gün kümeli basit hatadan hiçbir zaman dar olmaz."""
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    if n < 3: return (float("nan"), float("nan"), n)
    e = x - x.mean(); g = [float(e[j:] @ e[:n - j]) / n for j in range(min(L, n - 1) + 1)]
    v = g[0] + 2 * sum((1 - j / (L + 1)) * g[j] for j in range(1, len(g)))
    return float(x.mean()), float(np.sqrt(max(v, g[0]) / (n - 1))), n


def havuz(P, Y, var) -> float:
    m = var & np.isfinite(P) & np.isfinite(Y)
    return float(np.corrcoef(P[m], Y[m])[0, 1])


# ------------------------------------------------------------------ B5 ayna
def kurum_sec(ciro: pd.Series, n: int = N_KURUM, sabit=SABIT) -> list[str]:
    """Günün cirosunda ilk n kurum; sitede izlenen dört kurum ilk n'e girmese de tabloda kalır. Sıra ciroya göre."""
    s = ciro.sort_values(ascending=False); ilk = set(s.index[:n]) | {k for k in sabit if k in s.index}
    return [k for k in s.index if k in ilk]


def ayna(d: dict, kur: list[str], ad=str) -> list[dict]:
    var = np.isfinite(d["T"]); bir, bes = getiriler(d["o"], d["c"], d["xu"].c.values, var); ert = yarin(d["o"], d["c"], var); out = []
    for k in kur:
        P = d["X"][:, :, d["K"].index(k)]; dolu = (np.abs(np.nan_to_num(P)) > 0).sum(1) >= EN_AZ_HISSE
        r = {"kod": k, "ad": ad(k), "ciro_pay": round(100 * float(d["ciro"].get(k, 0)), 1), "ayni": None, "yarin": None, "son5": None, "havuz": None, "gun": 0, "gun1": 0, "gun5": 0}
        for alan, say, Y in (("ayni", "gun", bir), ("yarin", "gun1", ert), ("son5", "gun5", bes)):
            m, se, n = hac(np.where(dolu, kesit_sira(P, Y), np.nan)); r[say] = n
            if n >= EN_AZ_GUN: r[alan] = [round(v, 3) + 0.0 for v in (m, m - 1.96 * se, m + 1.96 * se)]
        if r["ayni"]: r["havuz"] = [round(havuz(P, Y, var), 2) + 0.0 for Y in (bir, bes)]
        else: r["az_gozlem"] = True
        out.append(r)
    return out


# ------------------------------------------------------------------ B6 karşı
def on_buyukluk(v: np.ndarray, tur: int = 400) -> np.ndarray:
    """Toplamı sıfırlamak payları küçültür: s → s(1 − s/Σs). Kapatmadan SONRA büyüklük gerçekteki kadar (v) kalsın diye önceki s'yi bulur."""
    v = np.asarray(v, float); s = v.copy()
    for _ in range(tur): s = v / (1 - np.minimum(s / max(s.sum(), 1e-300), .95))
    return s


def hazirla(X: np.ndarray, var: np.ndarray) -> list[tuple]:
    """Hisse başına bir kez: (ortalama, kapatma öncesine büyütülmüş sapmalar [gün, kurum], açığın paylaşım ağırlığı)."""
    out = []
    for h in range(X.shape[1]):
        A = X[var[:, h], h]
        if len(A) < 2: continue
        m, v = A.mean(0), A.var(0); s = on_buyukluk(v); kat = np.sqrt(np.divide(s, v, out=np.zeros_like(v), where=v > 0))
        out.append((m, (A - m) * kat, s / max(s.sum(), 1e-300)))
    return out


def karistir(hz: list[tuple], ix, rng) -> np.ndarray:
    """Rastgele dünya [satır, ix kurumları]: her hissede her kurumun payları kendi günleri arasında karıştırılır (büyüklükler aynı, kimin kime denk geldiği
    rastgele); sonra her hisse-günde alınan = satılan olsun diye açık, BÜTÜN kurumlara değişkenlikleri oranında paylaştırılır."""
    ix = list(ix); out = []
    for m, z, w in hz:
        z = rng.permuted(z, axis=0); out.append(m[ix] + z[:, ix] - z.sum(1, keepdims=True) * w[ix])
    return np.concatenate(out)


def beklenen(X, var, ix, tekrar: int = TEKRAR, tohum: int = 2312) -> np.ndarray:
    rng = np.random.default_rng(tohum); hz = hazirla(X, var)
    return np.mean([np.corrcoef(karistir(hz, ix, rng).T) for _ in range(tekrar)], axis=0)


def kume_se(A: np.ndarray, g: np.ndarray, cekim: int = CEKIM, tohum: int = 2312) -> np.ndarray:
    """Havuz ilişkisinin gün kümeli standart hatası: günler (içindeki bütün hisselerle) yerine koyularak yeniden çekilir."""
    _, gi = np.unique(g, return_inverse=True); D, k = gi.max() + 1, A.shape[1]
    n = np.bincount(gi).astype(float); s, c = np.zeros((D, k)), np.zeros((D, k, k)); np.add.at(s, gi, A); np.add.at(c, gi, A[:, :, None] * A[:, None, :])
    W = np.random.default_rng(tohum).multinomial(D, np.full(D, 1 / D), size=cekim).astype(float); nb = (W @ n)[:, None]
    o = W @ s / nb; C = np.einsum("bd,dij->bij", W, c) / nb[..., None] - o[:, :, None] * o[:, None, :]
    sd = np.sqrt(np.einsum("bii->bi", C)); return (C / (sd[:, :, None] * sd[:, None, :])).std(0)


def sayi(x: float, n: int = 2) -> str:
    """+0,19 / −0,31 / 0,00"""
    y = round(float(x), n); return ("+" if y > 0 else "−" if y < 0 else "") + f"{abs(y):.{n}f}".replace(".", ",")


def cift_ozet(ad: list[str], R, E, cift: list, en_cok: int = 3) -> str:
    """Tek cümle; yalnız 'belirgin' çiftler anılır."""
    yaz = lambda q: ", ".join(f"{ad[i]}–{ad[j]} {sayi(R[i, j])} (rastgele {sayi(E[i, j])})" for i, j in q[:en_cok])
    zit, uyum = [q for q in cift if R[tuple(q)] < E[tuple(q)]], [q for q in cift if R[tuple(q)] > E[tuple(q)]]
    p = ([f"Rastgele beklenenden belirgin daha zıt: {yaz(zit)}"] if zit else []) + ([("belirgin daha uyumlu: " if zit else "Rastgele beklenenden belirgin daha uyumlu: ") + yaz(uyum)] if uyum else [])
    return "; ".join(p) + "." if p else "Rastgele beklenenin belirgin ötesine geçen çift yok."


def cift_tablosu(X, T, ix, ad, tekrar: int = TEKRAR) -> dict:
    var = np.isfinite(T); A = X[var][:, ix]; R = np.corrcoef(A.T); E = beklenen(X, var, ix, tekrar); se = kume_se(A, np.where(var)[0]); f = R - E
    q = [(i, j) for i in range(len(ix)) for j in range(i + 1, len(ix)) if abs(f[i, j]) >= FARK_ESIK and abs(f[i, j]) >= SE_KAT * se[i, j]]
    q.sort(key=lambda c: -abs(f[c])); yuv = lambda M: [[None if i == j else round(float(M[i, j]), 2) + 0.0 for j in range(len(ix))] for i in range(len(ix))]
    return {"gun": int(var.any(1).sum()), "gercek": yuv(R), "beklenen": yuv(E), "belirgin": [list(c) for c in q], "ozet": cift_ozet(ad, R, E, q)}


def karsi(d: dict, kur: list[str], ad=str, tekrar: int = TEKRAR) -> dict:
    ix = [d["K"].index(k) for k in kur]; adl = [ad(k) for k in kur]; g = np.flatnonzero(np.isfinite(d["T"]).any(1))[-SON:]
    return {"kurum": kur, "ad": adl, "tum": cift_tablosu(d["X"], d["T"], ix, adl, tekrar), "son60": cift_tablosu(d["X"][g], d["T"][g], ix, adl, tekrar)}


# ------------------------------------------------------------------ B8 benzer günler
def ozellik_tablosu(d: dict) -> tuple[np.ndarray, np.ndarray]:
    """F [gün, 6]: o günün kapanışında (akşam AKD ile) bilinen altı özellik. Y [gün, 2]: ERTESİ günün XU030 getirisi ve aralığı."""
    x = d["xu"]; r = x.c.pct_change(fill_method=None); T = np.nansum(d["T"], 1); T[T <= 0] = np.nan
    pay = lambda k: np.nansum(d["X"][:, :, d["K"].index(k)] * d["T"], 1) / T
    g = d["c"] / kaydir(d["c"], 1) - 1; n = np.isfinite(g).sum(1); gen = np.where(n >= EN_AZ_HISSE, (g > 0).sum(1) / np.maximum(n, 1), np.nan)
    F = np.column_stack([r, x.c / x.c.shift(5) - 1, r.rolling(20).std(), pay("MLB"), pay("AKM"), gen])
    return F, np.column_stack([r.shift(-1), ((x.h - x.l) / x.c.shift(1)).shift(-1)])


def adaylar(F, Y, i: int) -> np.ndarray:
    """i. gün kapanışında sonucu BİLİNEN günler: s < i, çünkü s'nin ertesi günü en geç i."""
    return np.flatnonzero(np.isfinite(F[:i]).all(1) & np.isfinite(Y[:i]).all(1))


def komsu(F, aday, i: int, k: int = K_KOMSU) -> tuple[np.ndarray, np.ndarray]:
    """i. güne en yakın k aday ve uzaklıkları. Ölçek (ortalama, sapma) yalnız adaylardan, yani geçmişten; altı özellik eşit ağırlıkta."""
    A = F[aday]; m, s = A.mean(0), A.std(0); s = np.where(s > 0, s, 1.0)
    u = np.sqrt((((A - F[i]) / s) ** 2).mean(1)); o = np.argsort(u, kind="stable")[:k]
    return aday[o], u[o]


def ceyrek(y, q):
    """Weibull (n+1) yüzdeliği: n gözlemden kurulan bant yeni gözlemi tam söylenen sıklıkta içerir. Varsayılan yöntemle 10 günlük '%50' bandı
    gerçekte %41, '%80' bandı %65 içerirdi: kusur yöntemin değil hesabın olurdu."""
    return np.quantile(y, q, axis=-1, method="weibull")


def bant_puani(b, y):
    """Dört ucun ortalama yüzdelik kaybı (küçük iyi): dar bant ödüllenir, dışarıda kalan gün uzaklığı kadar ceza yazar. b [..., 4], y [...]."""
    e = np.asarray(y)[..., None] - b; return np.maximum(UC * e, (UC - 1) * e).mean(-1)


def bantlar(F, Y, i: int) -> dict:
    a = adaylar(F, Y, i); k, u = komsu(F, a, i); s = a[-TABAN:]
    return {"aday": a, "komsu": k, "uzaklik": u, "benzer": ceyrek(Y[k].T, UC).T, "siradan": ceyrek(Y[s].T, UC).T}   # [2 sonuç, 4 uç]


def olc(b, y) -> dict:
    """b [gün, 4], y [gün] → içerme %, genişlik (yüzde puan), puan (bp)."""
    ic = lambda p, q: 100 * float(((y >= b[:, p]) & (y <= b[:, q])).mean()); gn = lambda p, q: 100 * float((b[:, q] - b[:, p]).mean())
    return {"icerme50": round(ic(1, 2), 1), "icerme80": round(ic(0, 3), 1), "genislik50": round(gn(1, 2), 2), "genislik80": round(gn(0, 3), 2),
            "puan": round(1e4 * float(bant_puani(b, y).mean()), 2)}


def kalibrasyon(F, Y, D, cekim: int = 200, tohum: int = 2312) -> tuple[dict, pd.DataFrame]:
    """Yürüyen ölçüm: her gün yalnız o güne kadar bilinenle bant kurulur, ertesi günle karşılaştırılır. Sınama-1 = son 120 gün, Sınama-2 = öncesi."""
    rng = np.random.default_rng(tohum); bil = np.isfinite(F).all(1) & np.isfinite(Y).all(1); once = np.cumsum(bil) - bil
    gun = np.flatnonzero(bil & (once >= TABAN)); B = [bantlar(F, Y, i) for i in gun]
    ben, sir = (np.stack([b[k] for b in B]) for k in ("benzer", "siradan")); y = Y[gun]
    ras = np.stack([ceyrek(Y[b["aday"]][rng.random((cekim, len(b["aday"]))).argsort(1)[:, :K_KOMSU]].transpose(2, 0, 1), UC).transpose(1, 2, 0) for b in B])   # [gün, sonuç, çekim, 4]
    puan = {k: bant_puani(v, y) for k, v in (("benzer", ben), ("siradan", sir))}; pr = bant_puani(ras, y[:, :, None]).mean(2)
    don = {"sinama1": np.arange(len(gun)) >= len(gun) - SINAMA}; don["sinama2"] = ~don["sinama1"]; out = {}
    for j, ad in enumerate(SONUC_AD):
        r = {}
        for dn, m in don.items():
            f, se, n = hac((puan["siradan"] - puan["benzer"])[m, j], 5); fr, sr, _ = hac((pr - puan["benzer"])[m, j], 5); rb = ras[m, j].reshape(-1, 4); ry = np.repeat(y[m, j], cekim)
            r[dn] = {"n": n, "ilk": str(D[gun[m][0] + 1].date()), "son": str(D[gun[m][-1] + 1].date()), "benzer": olc(ben[m, j], y[m, j]), "siradan": olc(sir[m, j], y[m, j]),
                     "rastgele10": olc(rb, ry), "fark_bp": round(1e4 * f, 2), "t": round(f / se, 2), "rastgeleye_fark_bp": round(1e4 * fr, 2), "rastgeleye_t": round(fr / sr, 2)}
        r["ustun"] = bool(r["sinama1"]["fark_bp"] > 0 and r["sinama1"]["t"] >= T_KAPI and r["sinama2"]["fark_bp"] > 0)
        r["hukum"] = "ILERI_TEST" if r["ustun"] else "RED" if r["sinama1"]["fark_bp"] <= 0 else "BELIRSIZ"; out[ad] = r
    t = pd.DataFrame({"gun": D[gun].strftime("%Y-%m-%d"), "donem": np.where(don["sinama1"], 1, 2), "uzaklik": [b["uzaklik"].mean() for b in B], "yas": [float(np.mean(i - b["komsu"])) for i, b in zip(gun, B)]})
    for k, (ad, _) in enumerate(OZELLIK): t[ad] = F[gun, k]
    for j, ad in enumerate(SONUC_AD):
        t[ad] = y[:, j]
        for k, v in (("benzer", ben), ("siradan", sir)):
            for q, u in enumerate((10, 25, 75, 90)): t[f"{ad}_{k}_{u}"] = v[:, j, q]
            t[f"{ad}_{k}_puan"] = 1e4 * puan[k][:, j]
        t[f"{ad}_rastgele_puan"] = 1e4 * pr[:, j]
    return out, t


def donuk_oku(yol: Path = SONUC) -> dict | None:
    try: return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError): return None


def benzer(d: dict, donuk: dict | None) -> dict:
    F, Y = ozellik_tablosu(d); i = int(np.flatnonzero(np.isfinite(F).all(1))[-1]); a = adaylar(F, Y, i); k, u = komsu(F, a, i); D = d["D"]; ad5 = ("en_dusuk", "c25", "orta", "c75", "en_yuksek")
    yz = lambda x, n=2: round(100 * float(x), n) + 0.0; dag = lambda y: dict(zip(ad5, (yz(v) for v in ceyrek(y, [0, .25, .5, .75, 1])))); A = F[a]; z = (F[i] - A.mean(0)) / A.std(0)
    out = {"gun": str(D[i].date()), "ozellik": [{"kod": o, "ad": n, "deger": yz(F[i, q]), "sapma": round(float(z[q]), 1) + 0.0} for q, (o, n) in enumerate(OZELLIK)],
           "gunler": [{"gun": str(D[s].date()), "uzaklik": round(float(v), 2), "oz": [yz(x) for x in F[s]], "ertesi": yz(Y[s, 0]), "aralik": yz(Y[s, 1])} for s, v in zip(k, u)],
           "ertesi": dag(Y[k, 0]), "aralik": dag(Y[k, 1]), "siradan": {"gun": int(len(a[-TABAN:])), "ertesi": dag(Y[a[-TABAN:], 0]), "aralik": dag(Y[a[-TABAN:], 1])}, "ustun": False, "kalibrasyon": None}
    if donuk:
        s = donuk["sonuc"]; al = ("n", "ilk", "son", "benzer", "siradan", "fark_bp", "t"); out["ustun"] = bool(s["getiri"]["ustun"])
        out["kalibrasyon"] = {"olcum": donuk["uretim"], **{q: {"ustun": s[q]["ustun"], "hukum": s[q]["hukum"], **{x: s[q]["sinama1"][x] for x in al}} for q in SONUC_AD}}
        b, g = out["kalibrasyon"]["getiri"], out["kalibrasyon"]["aralik"]; tam = lambda x: f"{x:.0f}"
        hal = lambda q: "daha isabetli çıktı" if q["ustun"] else "daha kötü çıktı" if q["t"] <= -2 else "üstün çıkmadı"
        out["not"] = (f"Yön söylemez: 10 günün ertesi gününde ne olduğunu gösterir. {b['n']} günlük sınamada %25-%75 bandı gerçeği %{tam(b['benzer']['icerme50'])} (beklenen %50), "
                      f"%10-%90 bandı %{tam(b['benzer']['icerme80'])} (beklenen %80) içerdi. Sıradan son 250 günün bandına göre getiri bandı {hal(b)}, "
                      f"aralık bandı {hal(g)}.")
    else:
        out["not"] = "Yön söylemez: 10 günün ertesi gününde ne olduğunu gösterir. İsabeti henüz ölçülmedi."
    return out


# ------------------------------------------------------------------ çıktı
def uret(d: dict, donuk: dict | None = None, ad=str, tekrar: int = TEKRAR, simdi: dt.datetime | None = None) -> dict:
    kur = kurum_sec(d["ciro"]); k = karsi(d, kur, ad, tekrar)
    k["not"] = ("Bir hissede alınan kadar satılır; bu yüzden büyük kurumlar rastgele işlem yapsa da birbirine zıt görünür. 'beklenen' bu kendiliğinden zıtlıktır: her kurumun payları aynı kaldı, "
                "günleri karıştırıldı. Yalnız bunun belirgin ötesindeki çift bilgi taşır. −1 tam zıt, +1 birebir aynı yön.")
    return {"gun": d["gun"], "uretim": (simdi or dt.datetime.now()).strftime("%Y-%m-%d %H:%M"), "hisse": len(d["S"]),
            "ayna": {"satir": ayna(d, kur, ad), "not": ("+1: kurumun en çok aldığı hisse en çok yükselen; 0: ilgisi yok; −1: en çok aldığı en çok düşen. Üçlü = ortalama ve %95 aralığı. 'ayni' bugünü anlatır, "
                                                        "neden-sonuç göstermez; 'son5' ertesi açılıştan 5. günün kapanışına; 0,02 gibi bir sayı aralığı sıfırı dışlasa da çok küçüktür, işlem avantajı demek değildir. 'havuz' aynı verinin tek havuzda düz ilişkisi (eski yazılarda geçen BofA 0,36).")},
            "karsi": k, "benzer": benzer(d, donuk)}


def yaz(yol: Path, metin: str) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True); g = yol.with_name(yol.name + ".tmp"); g.write_text(metin, encoding="utf-8"); os.replace(g, yol)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--kalibrasyon", action="store_true"); a = ap.parse_args(argv); t0 = time.time()
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
    if a.kalibrasyon and SONUC.exists():
        print(f"iliski: {SONUC.name} var; ön kayıt tek koşu der, yeniden ölçülmez"); return 2
    d = veri()
    if a.kalibrasyon:
        F, Y = ozellik_tablosu(d); s, t = kalibrasyon(F, Y, d["D"]); t.to_csv(GUNLUK, index=False, float_format="%.6g")
        yaz(SONUC, json.dumps({"uretim": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "gun": d["gun"], "sonuc": s}, ensure_ascii=False, indent=1)); print(json.dumps(s, ensure_ascii=False)); return 0
    sys.path.insert(0, str(KOK))
    from takas_radar.kurum_adi import kisa_ad30
    j = uret(d, donuk_oku(), kisa_ad30); m = json.dumps(j, ensure_ascii=False, separators=(",", ":")); yaz(CIKTI, m)
    print(f"iliski: {j['gun']} · {len(j['karsi']['kurum'])} kurum · belirgin çift {len(j['karsi']['tum']['belirgin'])} (son 60 gün {len(j['karsi']['son60']['belirgin'])}) · "
          f"benzer ustun={j['benzer']['ustun']} · {len(m.encode()) / 1024:.1f} KB · {time.time() - t0:.0f} sn")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
