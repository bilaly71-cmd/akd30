"""Betimleme (hüküm değil): 15 dk tablosu + BofA/Ak emir başlangıcı etrafında dakika yolu + zaman hizası + araç gücü (22.12.2026).
Kullanım: python olcu_dakika_betim.py betim | dakika | guc"""
import json
import sys

import numpy as np

import olcu_dakika15 as O
import panel_dakika as PD

M0 = PD.M0
BAS = {"BofA": (.37, 50), "Ak": (.27, 30)}   # 5 dk net ÷ 5 dk hacim ve net ÷ medyan günlük hacim (bp): iki eşik de ~%95 dilim


def saat(i: int) -> str:
    m = i + M0; return f"{m // 60:02d}:{m % 60:02d}"


def kor(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """[gün, hisse]: gün içi kesitsel sıra korelasyonu, gün ortalaması ve t."""
    c = []
    for a, b in zip(x, y):
        k = np.isfinite(a) & np.isfinite(b)
        if k.sum() >= 15:
            c.append(np.corrcoef(a[k].argsort().argsort(), b[k].argsort().argsort())[0, 1])
    return float(np.mean(c)), O.t(np.array(c))


def betim(d: dict) -> None:
    b = d["b30"]; P, H, F = d["P"][:, b], d["H"][:, b], d["F"][:, b]; ad = O.adim_bp(P)
    with np.errstate(all="ignore"):
        r = (P[:, :, O.E] / P[:, :, O.S] - 1) * 1e4; h = H[:, :, O.E] - H[:, :, O.S]; q = (F[:, :, O.E] - F[:, :, O.S]) / h[..., None]
        pay = h / H[:, :, -1:]; r = r - np.nanmean(r, 1, keepdims=True); ab = np.abs(r)
    print("| grup | hacim % | medyan hareket bp | adım bp | adım/hareket | BofA pay | Ak pay | BofA aynı | sonraki | Ak aynı | sonraki |"); top = {}
    for k in range(32):
        s = [f"{saat(O.S[k])}-{saat(O.E[k])}", f"{np.nanmean(pay[:, :, k]) * 100:.1f}", f"{np.nanmedian(ab[:, :, k]):.0f}", f"{np.nanmedian(ad[:, :, k]):.0f}",
             f"{np.nanmedian(ad[:, :, k]) / np.nanmedian(ab[:, :, k]):.2f}"] + [f"{np.nanmedian(np.abs(q[:, :, k, j])) * 100:.0f}%" for j in (0, 1)]
        for j in (0, 1):
            a = kor(q[:, :, k, j], r[:, :, k]); n = kor(q[:, :, k, j], r[:, :, k + 1]) if k < 31 else (np.nan, np.nan)
            s += [f"{a[0]:+.2f}", f"{n[0]:+.2f} ({n[1]:+.1f})"]; top.setdefault(j, []).append((a[0], n[0], n[1]))
        print("| " + " | ".join(s) + " |")
    for j in (0, 1):
        x = np.array(top[j]); print(d["oyuncu"][j], "ort aynı", x[:, 0].mean().round(3), "ort sonraki", np.nanmean(x[:, 1]).round(3), "sonraki |t|>2 grup", int((abs(x[:, 2]) > 2).sum()), "/31")
    for j, o in enumerate(d["oyuncu"]):
        a = [kor(q[:, :, k, j], r[:, :, k])[0] for k in range(32)]; n = [kor(q[:, :, k, j], r[:, :, k + 1])[0] for k in range(31)]
        print(f"{o}: aynı {np.mean(a):+.3f} sonraki {np.mean(n):+.3f}")


def olay(d: dict, j: int, o: str) -> list[tuple[int, int, int, int]]:
    b = d["b30"]; H, F = d["H"][:, b], d["F"][:, b][..., j]; gh = np.nanmedian(H[:, :, -1], 0); E1, E2 = BAS[o]; out = []
    for g in range(H.shape[0]):
        for i in range(H.shape[1]):
            son = -99
            for m in range(635 - M0, 1025 - M0):
                h5 = H[g, i, m] - H[g, i, m - 5]; f5 = F[g, i, m] - F[g, i, m - 5]
                if not (h5 > 0 and np.isfinite(f5)) or m - son < 60 or abs(f5) < E1 * h5 or abs(f5) < E2 * 1e-4 * gh[i]:
                    continue
                y = 1 if f5 > 0 else -1; h30 = H[g, i, m - 5] - H[g, i, m - 35]; f30 = (F[g, i, m - 5] - F[g, i, m - 35]) * y
                if h30 > 0 and f30 < E1 / 3 * h30:
                    out.append((g, i, m, y)); son = m
    return out


def dakika(d: dict) -> None:
    b = d["b30"]; P = d["P"][:, b].astype(float); H, F = d["H"][:, b], d["F"][:, b]; lg = np.log(P); A = lg - np.nanmean(lg - lg[:, :, 6:7], 1, keepdims=True)
    r1 = np.diff(A, axis=2) * 1e4
    with np.errstate(all="ignore"):
        for j, o in enumerate(("BofA", "Ak")):
            f1 = np.diff(F[..., j], axis=2) / np.nanmedian(H[:, :, -1], 0)[None, :, None] * 1e4; s = []
            for L in range(-5, 6):
                x, y = f1[:, :, 40:-40], r1[:, :, 40 + L:r1.shape[2] - 40 + L]; k = np.isfinite(x) & np.isfinite(y); s.append(f"{L:+d}:{np.corrcoef(x[k], y[k])[0, 1]:+.3f}")
            print(o, "akış(t) × fiyat değişimi(t+L)", " ".join(s))
    sonuc = {}
    for j, o in enumerate(("BofA", "Ak")):
        ol = olay(d, j, o)
        for y, yad in ((1, "alım"), (-1, "satım")):
            e = [x for x in ol if x[3] == y]; W = np.array([(A[g, i, m - 35:m + 61] - A[g, i, m - 5]) * 1e4 * y for g, i, m, _ in e]); gg = np.array([x[0] for x in e])
            f = np.array([(F[g, i, m - 35:m + 61, j] - F[g, i, m - 5, j]) * y / np.nanmedian(H[:, i, -1]) * 1e4 for g, i, m, _ in e])
            adm = np.array([O.adim_bp(d["P"][:, b])[g, i, 0] for g, i, m, _ in e])
            c = lambda k: float(np.nanmean(W[:, 30 + k]))   # k = emrin ilk dakikasından beri dakika; tespit k=5
            u = np.nanmax(np.nanmean(W, 0)[30:]); gt = lambda v: O.t(np.array([np.nanmean(v[gg == g]) for g in np.unique(gg)]))
            sonra = {f"+{h}": (W[:, 35 + min(1 + h, 60)] - W[:, 36]) for h in (5, 15, 30, 59)}; gec = W[:, 95] - W[:, 41]
            print(f"\n{o} {yad}: {len(e)} olay {len(set(gg))} gün, adım medyan {np.median(adm):.0f} bp")
            print("  önceki 30 dk", round(-c(-30), 1), "| emir başından yol (dk:bp)", {k: round(c(k), 1) for k in (1, 3, 5, 10, 15, 20, 30, 45, 60, 65)}, "tepe", round(u, 1))
            print("  65 dk sonundaki hareketin payı %", {k: round(100 * c(k) / c(65)) for k in (1, 3, 5, 10, 15, 30)}, "| tepenin payı %", {k: round(100 * c(k) / u) for k in (1, 3, 5, 10, 15, 30)})
            print("  gördükten 1 dk sonra giren:", {k: f"{np.nanmean(v):+.1f} (t {gt(v):+.1f}, medyan {np.nanmedian(v):+.1f}, artı %{100 * np.nanmean(v > 0):.0f}, adımı aşan %{100 * np.nanmean(v > adm):.0f})" for k, v in sonra.items()}, "| 6 dk sonra giren → 60. dk", f"{np.nanmean(gec):+.1f}")
            print("  akış (günlük hacmin bp'si) dk:", {k: round(float(np.nanmean(f[:, 30 + k])), 0) for k in (-30, 1, 3, 5, 10, 15, 30, 65)})
            sonuc[f"{o} {yad}"] = dict(n=len(e), yol=[round(float(x), 2) for x in np.nanmean(W, 0)])
    (O.NOT / "dakika_yol.json").write_text(json.dumps(dict(x0=-30, not_="0 = emrin ilk dakikası, tespit 5", seri=sonuc), ensure_ascii=False), encoding="utf-8")


def guc(d: dict) -> None:
    """Araç gerçek etkiyi görüyor mu: 1. hücrenin işaretlerine +x bp eklenince t kapıyı geçiyor mu; bir de aynı grubun getirisi (eşzamanlı)."""
    kes = np.array(d["gun"]) <= O.KESIF_SON; X, R, _ = O.kur(d); P = d["P"]
    with np.errstate(all="ignore"):
        ayni = (P[:, :, O.E] / P[:, :, O.S] - 1) * 1e4
    for no in (1, 4, 7, 10, 13, 16, 19, 22):
        c, I, En = X[no - 1]; G = O.gun_ort(O.fark(I, ayni, d["b30"], En)); print(O.ad(c), "AYNI grup", round(float(np.nanmean(G[kes])), 1), "t", round(O.t(G[kes]), 1), "| doğrulama", round(float(np.nanmean(G[~kes])), 1), "t", round(O.t(G[~kes]), 1))
    for no in (2, 5):
        c, I, En = X[no - 1]; print("ekilen etki", O.ad(c), {x: round(O.t(O.gun_ort(O.fark(I, R[c["ufuk"]] + x * I, d["b30"], En))[kes]), 1) for x in (0, 5, 10, 20)})


if __name__ == "__main__":
    {"betim": betim, "dakika": dakika, "guc": guc}[sys.argv[1]](PD.oku())
