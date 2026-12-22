"""Gece / gün içi ayrışması (22.12.2026, akış DIŞI bilgi). Kaynak fikir: Lou-Polk-Skouras "A tug of war" (2019): bir hissenin gece ve gün içi
getirileri ayrı yatırımcı kitlelerinden gelir ve kendi içlerinde sürer. Soru: dünden bilinen gece/gün içi alışkanlığı, bugünün açılış→kapanış
(ya da kapanış→açılış) göreli getirisini maliyeti aşacak kadar söylüyor mu?
Evren: her gün, önceki 20 günün medyan hacmine göre ilk 100 hisse (o gün bilinen; bugünkü endeks listesi değil). Sinyal yalnız t−1 ve öncesi.
16 hücre = 4 sinyal × (en yüksek 10 / en düşük 10) × (gün içi / gece). Ölçü: seçilen 10'un ortalaması − 100'ün ortalaması, günlük t.
Keşif 2024-12-30…2026-03-31, doğrulama 2026-04-01…2026-12-18. Kapı: |t| ≥ max(karıştırma %95 [1.000 tekrar], 2,92) VE etki yönünde net (−1 adım) > 0;
sonra doğrulamada aynı yönde net > 0 ve t ≥ 1,65. Bu metin koşudan önce yazıldı (sha 110b4da7).
İLK KOŞU SONRASI (2. deneme, aynı 16 hücre): ilk 100'de seçilenler sert hareket eden hisselerdi (DSTKF, PASEU, TEHOL…; açılışı tabanda gün çok).
  b30  : yalnız bugünkü BIST30, en yüksek/en düşük 5 (Bilal'in evreni; açılışlar dakika verisiyle %96 aynı). Hayatta kalma yanlılığı var, kıyas aynı evren.
  sakin: ilk 100, ama önceki 20 günde bir kez bile |günlük| ≥ %9 görmüş hisse çıkarılır (o gün bilinen süzgeç).
Kullanım: python olcu_gece_gun.py [tekrar] [tum|b30|sakin]"""
import sys

import numpy as np
import pandas as pd

import evren
import karne_olcu as KO

YOL = "C:/dev/takas-analiz/data/store/evren_ohlcv.csv"
KESIF_SON = "2026-03-31"; N, K, PEN = 100, 10, 20
SINYAL = ("gunici20", "gece20", "gunici1", "fark20")


def t(x: np.ndarray) -> float:
    x = x[np.isfinite(x)]; return float(x.mean() / x.std(ddof=1) * len(x) ** .5)


def veri(yol: str = YOL, tur: str = "tum") -> dict:
    d = pd.read_csv(yol); p = {k: d.pivot_table(index="tarih", columns="hisse", values=k) for k in ("acilis", "kapanis", "hacim_tl")}
    return kur(p["acilis"], p["kapanis"], p["hacim_tl"], tur)


def kur(ac: pd.DataFrame, ka: pd.DataFrame, hc: pd.DataFrame, tur: str = "tum") -> dict:
    gi = (ka / ac - 1) * 1e4; ge = (ac / ka.shift(1) - 1) * 1e4
    bozuk = (ge.abs() > 1150) | (gi.abs() > 2100) | ~(hc > 0); gi = gi.mask(bozuk); ge = ge.mask(bozuk)   # hak kullanımı artığı / işlem yok
    ev = hc.rolling(PEN).median().shift(1).rank(axis=1, ascending=False) <= N
    if tur == "b30":
        ev = hc.rolling(PEN).median().shift(1).gt(0) & pd.DataFrame([[h in evren.BIST30 for h in hc.columns]] * len(hc), hc.index, hc.columns)
    if tur == "sakin":
        ev = ev & ~((ka / ka.shift(1) - 1).abs().rolling(PEN, min_periods=1).max().shift(1) >= .09)
    rg = lambda x: x.sub(x.where(ev).mean(axis=1), axis=0)          # güne göre göreli
    g, c = rg(gi), rg(ge); yu = lambda x: x.rolling(PEN, min_periods=15).mean().shift(1)
    S = {"gunici20": yu(g), "gece20": yu(c), "gunici1": g.shift(1), "fark20": yu(g) - yu(c)}
    T = sorted(KO.sozlesme()["fiyat_adim_tablosu"]); a = pd.DataFrame(float(T[0][1]), ac.index, ac.columns)
    for alt, x in T:
        a = a.mask(ac >= alt - 1e-9, x)
    return dict(gun=np.array(ac.index), hs=np.array(ac.columns), ev=ev.to_numpy(), S={k: v.to_numpy() for k, v in S.items()},
                R={"gun_ici": gi.to_numpy(), "gece": ge.shift(-1).to_numpy()}, adim=(a / ac * 1e4).to_numpy(), k=5 if tur == "b30" else K, enaz={"b30": 25, "sakin": 40}.get(tur, 60))


def sec(d: dict, s: str, ust: bool, r: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """gün başına: seçilen − evren farkı, seçilenlerin ortalama adımı, seçim matrisi"""
    ok = d["ev"] & np.isfinite(d["S"][s]); R = d["R"][r]; x = np.where(ok, d["S"][s] * (1 if ust else -1), -np.inf); ix = np.argsort(-x, 1)[:, :d["k"]]
    M = np.zeros_like(ok); np.put_along_axis(M, ix, True, 1); M &= ok; M[ok.sum(1) < d["enaz"]] = False; e = np.where(ok, R, np.nan)
    f = np.nanmean(np.where(M, R, np.nan), 1) - np.nanmean(e, 1); return f, np.nanmean(np.where(M, d["adim"], np.nan), 1), M


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1000; tur = sys.argv[2] if len(sys.argv) > 2 else "tum"; d = veri(tur=tur); k = d["k"]; g = d["gun"]; kes = g <= KESIF_SON; rg = np.random.default_rng(22); H = []
    for s in SINYAL:
        for u in (True, False):
            for r in ("gun_ici", "gece"):
                f, a, _ = sec(d, s, u, r); y = 1 if np.nanmean(f[kes]) > 0 else -1; nt = y * f - a
                H.append((f"{s} · en {'yüksek' if u else 'düşük'} {k} · {r}", np.isfinite(f[kes]).sum(), np.isfinite(f[~kes]).sum(), np.nanmean(f[kes]), t(f[kes]), np.nanmean(f[~kes]), t(f[~kes]), np.nanmean(nt[kes]), np.nanmean(nt[~kes]), t(nt[~kes]), np.nanmean(a), np.nanstd(f[kes])))
    mx = np.zeros(n); gg = np.where(kes & (d["ev"].sum(1) >= d["enaz"]))[0]
    for r in ("gun_ici", "gece"):   # şans: her gün evrenden rastgele 10; 8 bağımsız seçim/ufuk
        ok = d["ev"][gg] & np.isfinite(d["R"][r][gg]); e = np.where(ok, d["R"][r][gg], 0.0); e = np.where(ok, e - (e.sum(1) / np.maximum(ok.sum(1), 1))[:, None], 0.0)
        L = [e[i][ok[i]] for i in range(len(gg)) if ok[i].sum() >= d["enaz"]]
        X = np.stack([rg.permuted(np.tile(v, (n, 1)), axis=1)[:, :k].mean(1) for _ in range(8) for v in L], 1).reshape(n, 8, len(L))
        mx = np.maximum(mx, np.abs(X.mean(2) / X.std(2, ddof=1) * X.shape[2] ** .5).max(1))
    kapi = max(float(np.quantile(mx, .95)), 2.92); print(tur, f"şans %95 {np.quantile(mx, .95):.2f} · kapı {kapi:.2f} · en büyük {max(abs(h[4]) for h in H):.2f}")
    print("hücre | gün k/d | keşif bp (t) | doğrulama bp (t) | net keşif | net doğrulama (t) | adım | sd | sonuç")
    for h in sorted(H, key=lambda h: -abs(h[4])):
        gec = abs(h[4]) >= kapi and h[7] > 0; son = "GEÇTİ" if gec and h[8] > 0 and h[9] >= 1.65 else "keşfi geçti, doğrulamada düştü" if gec else "etki var, maliyet yiyor" if abs(h[4]) >= kapi else "-"
        print(f"{h[0]} | {h[1]}/{h[2]} | {h[3]:+.1f} ({h[4]:+.2f}) | {h[5]:+.1f} ({h[6]:+.2f}) | {h[7]:+.1f} | {h[8]:+.1f} ({h[9]:+.2f}) | {h[10]:.0f} | {h[11]:.0f} | {son}")


if __name__ == "__main__":
    main()
