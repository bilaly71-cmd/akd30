"""15 dk grup sınaması (22.12.2026, PROMPT_2212_DAKIKA iş 2-4). Panel: panel_dakika.py. Canlı zincir import etmez.
Hücre listesi koşudan önce C:/dev/_notlar/akd30/dakika_2212/HUCRELER.md'ye yazıldı; burada değişiklik = yeni deneme.
Kullanım: python olcu_dakika15.py hucre | betim | dakika | sina | otopsi"""
import json
import sys
from pathlib import Path

import numpy as np

import karne_olcu as KO
import panel_dakika as PD

NOT = Path("C:/dev/_notlar/akd30/dakika_2212")
KESIF_SON = "2026-11-30"
M0 = PD.M0
S = np.array([600 + 15 * k - M0 for k in range(32)]); E = S + 15        # grup k: (S, E]
ESIK = {"BofA": (.21, .37), "Ak": (.14, .22), "Ters": (.19, .33), "Midas": (.07, .16)}  # |net/hacim| keşif %90'ı (BIST30, diğer); getirisiz seçildi
SABAH, OGLE = range(0, 12), range(12, 28)                               # sinyal grubu sonu 10:15-13:00, 13:15-17:00
UFUK = {"15": 15, "60": 60, "kap": 999}
TEKRAR = 2000


def hucreler() -> list[dict]:
    h = [dict(tip="buyuk", o=o, yon=y, dilim=d, ufuk=u) for o in ("BofA", "Ak") for y in (1, -1) for d in ("sabah", "ogle") for u in UFUK]
    h += [dict(tip="buyuk", o=o, yon=y, dilim="gun", ufuk=u) for o in ("Ters", "Midas") for y in (1, -1) for u in ("15", "60")]
    h += [dict(tip="bitti", o=o, yon=y, dilim="gun", ufuk=u) for o in ("BofA", "Ak") for y in (1, -1) for u in ("60", "kap")]
    return h


def ad(c: dict) -> str:
    return f"{c['o']} {'alım' if c['yon'] > 0 else 'satım'} {'bitti' if c['tip'] == 'bitti' else 'büyük'} · {c['dilim']} · {c['ufuk']}"


def tekil(I: np.ndarray, ara: int = 4) -> np.ndarray:
    """Aynı gün-hisse-hücrede işaretten sonraki 60 dk (4 grup) içinde yenisi sayılmaz."""
    out = np.zeros_like(I); son = np.full(I.shape[:2], -99)
    for k in range(I.shape[2]):
        x = I[:, :, k] & (k - son >= ara); out[:, :, k] = x; son[x] = k
    return out


def isaret(F: np.ndarray, H: np.ndarray, b30: np.ndarray, o: str, j: int, tip: str, yon: int, dilim: str) -> np.ndarray:
    """[gün, hisse, grup] bool; grup sonunda bilinenlerle."""
    es = np.where(b30, *ESIK[o])[None, :, None]
    with np.errstate(all="ignore"):
        q = (F[:, :, E, j] - F[:, :, S, j]) / (H[:, :, E] - H[:, :, S]) * yon
        if tip == "buyuk":
            I = q >= es
        else:   # son 60 dk toplam payı eşik üstünde, bu grupta iştah eşiğin %20'sine inmiş (ya da dönmüş)
            q60 = np.full_like(q, np.nan)
            q60[:, :, 4:] = (F[:, :, S[4:], j] - F[:, :, S[:-4], j]) / (H[:, :, S[4:]] - H[:, :, S[:-4]]) * yon
            I = (q60 >= es) & (q <= .2 * es)
    mask = np.zeros(32, bool); mask[list({"sabah": SABAH, "ogle": OGLE, "gun": range(0, 28)}[dilim])] = True
    return tekil(I & mask)


def getiri(P: np.ndarray, u: int) -> np.ndarray:
    """Grup sonu + 1 dk giriş → ufuk (en geç 18:10) bp, [gün, hisse, grup]."""
    a = E + 1; b = np.minimum(a + u, PD.NM - 1)
    return (P[:, :, b] / P[:, :, a] - 1) * 1e4


def adim_bp(P: np.ndarray) -> np.ndarray:
    T = sorted(KO.sozlesme()["fiyat_adim_tablosu"]); p = P[:, :, E + 1]
    a = np.full(p.shape, float(T[0][1]))
    for alt, x in T:
        a = np.where(p >= alt - 1e-9, x, a)
    return a / p * 1e4


def fark(I: np.ndarray, R: np.ndarray, kat: np.ndarray, engel: np.ndarray) -> np.ndarray:
    """İşaretli hissenin getirisi eksi aynı gün-grup-kattaki işaretsizlerin ortalaması. engel: iki yönde de aynı oyuncunun işaretlediği."""
    out = np.full(R.shape, np.nan); ok = np.isfinite(R)
    for k in (True, False):
        m = kat == k; r = np.where(ok[:, m], R[:, m], 0.0); g = ok[:, m] & ~engel[:, m]
        n = g.sum(1); ort = np.where(n >= 10, (r * g).sum(1) / np.maximum(n, 1), np.nan)
        out[:, m] = np.where(I[:, m] & ok[:, m], R[:, m] - ort[:, None], np.nan)
    return out


def gun_ort(x: np.ndarray) -> np.ndarray:
    n = np.isfinite(x).sum((1, 2)); return np.where(n > 0, np.nansum(x, (1, 2)) / np.maximum(n, 1), np.nan)


def t(x: np.ndarray) -> float:
    x = x[np.isfinite(x)]; return float(x.mean() / x.std(ddof=1) * len(x) ** .5) if len(x) > 2 else float("nan")


def kur(d: dict):
    j = {o: i for i, o in enumerate(d["oyuncu"])}; R = {u: getiri(d["P"], v) for u, v in UFUK.items()}; A = adim_bp(d["P"]); X = []
    for c in hucreler():
        I = {y: isaret(d["F"], d["H"], d["b30"], c["o"], j[c["o"]], c["tip"], y, c["dilim"]) for y in (1, -1)}
        X.append((c, I[c["yon"]], I[1] | I[-1]))
    return X, R, A


def main() -> None:
    d = PD.oku(); g = np.array(d["gun"]); kes = g <= KESIF_SON; X, R, A = kur(d); is_ = sys.argv[1]
    if is_ == "hucre":   # getirisiz sayım
        for i, (c, I, _) in enumerate(X, 1):
            print(f"| {i} | {ad(c)} | {int(I[kes].sum())} / {int(I[kes].any((1, 2)).sum())} | {int(I[~kes].sum())} / {int(I[~kes].any((1, 2)).sum())} |")
        return
    if is_ == "sina":
        def tum(perm=None):
            T = np.zeros((len(X), 2)); sat = []
            for i, (c, I, En) in enumerate(X):
                if perm is not None:
                    gi = np.arange(len(g))[:, None]; I, En = I[gi, perm], En[gi, perm]
                f = fark(I, R[c["ufuk"]], d["b30"], En); G = gun_ort(f); T[i, 0] = t(G[kes])
                if perm is None:
                    a = gun_ort(np.where(np.isfinite(f), A, np.nan)); s = dict(ad=ad(c), n=int(np.isfinite(f[kes]).sum()), n2=int(np.isfinite(f[~kes]).sum()))
                    for z, m in (("k", kes), ("d", ~kes)):
                        s[z] = float(np.nanmean(G[m])); s["t" + z] = t(G[m]); yon = 1 if np.nanmean(G[kes]) > 0 else -1
                        s["n" + z] = float(np.nanmean(yon * G[m] - a[m])); s["tn" + z] = t(yon * G[m] - a[m])
                    s["adim"] = float(np.nanmean(a)); s["mde"] = 2.8 * float(np.nanstd(G[kes], ddof=1)) / np.isfinite(G[kes]).sum() ** .5; sat.append(s)
            return T[:, 0], sat
        T0, sat = tum(); tek = int(sys.argv[2]) if len(sys.argv) > 2 else TEKRAR
        import concurrent.futures as cf
        with cf.ProcessPoolExecutor(5) as ex:
            mx = np.concatenate(list(ex.map(_perm, [(s, tek // 5) for s in range(5)])))
        kapi = float(np.quantile(mx, .95)); out = dict(kapi=kapi, tekrar=len(mx), p_en_iyi=float((mx >= np.nanmax(abs(T0))).mean()), medyan_max=float(np.median(mx)), hucre=sat)
        (NOT / "sina.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"kapı |t| {kapi:.2f} · karıştırmada en büyük |t| medyanı {np.median(mx):.2f} · gerçekte {np.nanmax(abs(T0)):.2f} p {out['p_en_iyi']:.3f}")
        for i, s in sorted(enumerate(sat, 1), key=lambda z: -abs(z[1]["tk"])):
            print(f"| {i} | {s['ad']} | {s['n']}/{s['n2']} | {s['k']:+.1f} | {s['tk']:+.2f} | {s['nk']:+.1f} ({s['tnk']:+.2f}) | {s['d']:+.1f} | {s['td']:+.2f} | {s['nd']:+.1f} | {s['adim']:.0f} | {s['mde']:.0f} |")


def _perm(a: tuple[int, int]) -> np.ndarray:
    """Gün içinde, kat (BIST30/diğer) içinde işaret satırlarını hisseler arasında karıştır; 40 hücrenin en büyük |t|'si."""
    tohum, n = a; rg = np.random.default_rng(tohum); d = PD.oku(); kes = np.array(d["gun"]) <= KESIF_SON; X, R, _ = kur(d); X = [(c, I[kes], En[kes]) for c, I, En in X]
    R = {u: v[kes] for u, v in R.items()}; G = int(kes.sum()); gi = np.arange(G)[:, None]; b = d["b30"]; kat = [np.where(b)[0], np.where(~b)[0]]; out = []
    for _ in range(n):
        p = np.tile(np.arange(len(b)), (G, 1))
        for k in kat:
            for z in range(G):
                p[z, k] = rg.permutation(k)
        out.append(np.nanmax([abs(t(gun_ort(fark(I[gi, p], R[c["ufuk"]], b, En[gi, p])))) for c, I, En in X]))
    return np.array(out)


if __name__ == "__main__":
    main()
