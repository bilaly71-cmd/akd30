"""D17 ölçüsü (GELISIM_4x20 D17, 16.12.2026): kitap karnesinde kapanış (açık artırma) yerine 17:55-18:00 ortalaması
referans alınırsa karne ne kadar değişir. ÖLÇER, canlıya bağlamaz. SALT OKUR, hiçbir dosya yazmaz; karne_olcu'yu
import eder (değiştirmez), akd30_kitap'ı import etmez (kodu okunarak aynı formüller yazıldı).

Referans tanımı:
- Eski (kapanış) = 18:10'a kadar son fiyat (akd30_kitap._kapanis = karne_olcu._ac_kap[2] = vek[1090]).
- Yeni = 17:55..18:00 (6 dakika, dahil) ileri doldurulmuş dakika fiyatlarının EŞİT AĞIRLIKLI ortalaması (TWAP).
  anlik/<gün>/fiyat_1dk.json'da dakika hacmi yok (anahtarlar: kaynak, f, onceki, onceki_tarih, onceki_gun, z, ohl;
  hisse_*.json AKD kurum özeti, dakika hacmi değil) → VWAP değil, eşit ağırlık.
Kartlar (akd30_kitap.py, koddan):
- L1/L2/L4 (sonuc_doldur :573-588): sonuç günü açılış (09:55-10:30 ilk fiyat) → kapanış, eksi XU030 aynısı.
  Kapanış = ÇIKIŞ fiyatı.
- L3 (:561-571): D kapanışı → T+5 kapanışı, eksi XU030. Kapanış = GİRİŞ ve ÇIKIŞ.
- G1/G3 (60 dk), G2 (15 dk) (_sonuc :289-293): e = ln P − ln XU030, giriş m+1, çıkış j = min(m+1+h, 1090).
  Yalnız j > 1080 (sürekli işlem bitti) olan olaylar kapanış seansına dokunur; yeni çıkış = e'nin
  [max(m+1, 1075), 1080] ortalaması. Diğer G olayları değişmez.
Yok sayılan: 17.11 tamamı (HARIC_GUN); 16.11 12:40-14:43 aralığı kapanış penceresine değmez (haric_mi ile sınanır).

Komut: python araclar/olcu_d17_kapanis.py
"""
from __future__ import annotations

import json
import math
import sys
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import karne_olcu as KO  # noqa: E402

W0, W1 = 17 * 60 + 55, 18 * 60          # 1075, 1080: pencere (dahil)
KAP = KO.KAP                              # 1090
GK = ("G1", "G2", "G3")
LK = ("L1", "L2", "L3", "L4")


def twap(P: np.ndarray, a: int = W0, b: int = W1) -> float | None:
    x = P[a:b + 1]
    x = x[np.isfinite(x)]
    return float(x.mean()) if len(x) and x.mean() > 0 else None


def acik_artirma_goruldu(d: dict | None) -> bool:
    return any(1080 < KO._dk(k) <= KAP and v for k, v in (d or {}).items())


def pct(x, q):
    return float(np.percentile(x, q)) if len(x) else float("nan")


def ozet(ad: str, x) -> str:
    x = np.asarray(x, dtype=float)
    if not len(x):
        return f"{ad:<28} n=0"
    return (f"{ad:<28} n={len(x):5d} ort={x.mean():+7.2f} med={np.median(x):+6.2f} sd={x.std(ddof=1):6.2f} "
            f"p5={pct(x, 5):+7.2f} p95={pct(x, 95):+7.2f} |ort|={np.abs(x).mean():6.2f}")


def egim(x, y, kume) -> tuple[float, float, float]:
    """OLS y = a + b x; b, t (OLS), t (gün kümeli)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    dx = x - x.mean()
    sxx = float(dx @ dx)
    b = float(dx @ (y - y.mean())) / sxx
    u = (y - y.mean()) - b * dx
    se = math.sqrt(float(u @ u) / (len(x) - 2) / sxx)
    g = {}
    for k, v in zip(kume, dx * u):
        g[k] = g.get(k, 0.0) + v
    sec = math.sqrt(sum(v * v for v in g.values())) / sxx
    return b, b / se, b / sec


# ---------------------------------------------------------------- (a) fark dağılımı + gece geri dönüş
def kisim_a(sab: dict, S: dict) -> None:
    tum = KO._islem_gunleri()
    sat = []      # gun, hs, d, dX, on, onX, nk, nkX, tick, aa
    xu_d = []
    atla_gece = 0
    for i, g in enumerate(tum):
        if g in sab["HARIC_GUN"] or KO.haric_mi(g, W0, KAP - W0, sab):
            continue
        f = KO.fiyat_gun(g)
        X = KO.vek(f.get("XU030"))
        xc, xt = X[KAP], twap(X)
        if not (np.isfinite(xc) and xt):
            continue
        dX = 1e4 * math.log(xc / xt)
        xu_d.append(dX)
        n = tum[i + 1] if i + 1 < len(tum) else None
        gece_ok = bool(n) and n not in sab["HARIC_GUN"] and (date.fromisoformat(n) - date.fromisoformat(g)).days <= 4
        if n and not gece_ok:
            atla_gece += 1
        fn = KO.fiyat_gun(n) if gece_ok else {}
        _, xo_n, xc_n = KO._ac_kap(fn.get("XU030")) if gece_ok else (None, None, None)
        for hs, d in f.items():
            if hs.startswith("XU"):
                continue
            P = KO.vek(d)
            c, tw = P[KAP], twap(P)
            if not (np.isfinite(c) and c > 0 and tw):
                continue
            r = {"gun": g, "hs": hs, "d": 1e4 * math.log(c / tw), "dX": dX,
                 "tick": abs(c - tw) / KO.adim(c, S["fiyat_adim_tablosu"]), "aa": acik_artirma_goruldu(d)}
            if gece_ok and xo_n and xc_n:
                _, o_n, c_n = KO._ac_kap(fn.get(hs))
                if o_n and c_n:
                    r["on"] = 1e4 * math.log(o_n / c)
                    r["onX"] = 1e4 * math.log(xo_n / xc)
                    r["nk"] = 1e4 * math.log(c_n / c)
                    r["nkX"] = 1e4 * math.log(xc_n / xc)
            sat.append(r)
    gunler = sorted({r["gun"] for r in sat})
    print(f"== (a) Kapanış − 17:55-18:00 ortalaması (bp, ln) · {len(gunler)} gün ({gunler[0]}..{gunler[-1]}), "
          f"{len({r['hs'] for r in sat})} hisse, 17.11 hariç; gece eşi atlanan gün {atla_gece}")
    d = np.array([r["d"] for r in sat])
    de = np.array([r["d"] - r["dX"] for r in sat])
    print(ozet("hisse ham d", d))
    print(ozet("hisse XU030 fazlası d−dX", de))
    print(ozet("XU030 dX (gün)", xu_d))
    tk = np.array([r["tick"] for r in sat])
    print(f"|c − ortalama| fiyat adımı: ort {tk.mean():.2f} · med {np.median(tk):.2f} · p95 {pct(tk, 95):.2f} · "
          f"≥1 adım payı %{100 * (tk >= 1).mean():.1f}")
    aa = np.array([r["aa"] for r in sat])
    print(f"18:00 sonrası (açık artırma) fiyat görülen hisse-gün payı %{100 * aa.mean():.1f}; "
          f"d=0 payı %{100 * (np.abs(d) < 1e-9).mean():.1f}")
    s = [r for r in sat if "on" in r]
    kume = [r["gun"] for r in s]
    x = np.array([r["d"] for r in s]); xe = np.array([r["d"] - r["dX"] for r in s])
    on = np.array([r["on"] for r in s]); one = np.array([r["on"] - r["onX"] for r in s])
    nk = np.array([r["nk"] for r in s]); nke = np.array([r["nk"] - r["nkX"] for r in s])
    print(f"\n-- Geri dönüş (n={len(s)} hisse-gün, {len(set(kume))} gece). Eğim b: ertesi getiri (kapanıştan) = a + b·d; "
          f"geri dönüş oranı = −b")
    for ad, xx, yy in (("ham · gece (ertesi açılış)", x, on), ("fazla · gece (ertesi açılış)", xe, one),
                       ("ham · ertesi kapanış", x, nk), ("fazla · ertesi kapanış", xe, nke)):
        b, t, tc = egim(xx, yy, kume)
        print(f"  {ad:<30} b={b:+.3f} (geri dönüş %{-100 * b:.0f}) t={t:+.1f} t_gün_kümeli={tc:+.1f}")
    print("  Kova (fazla d beşlisi): ort d · ort gece · gece/d")
    q = np.quantile(xe, [0.2, 0.4, 0.6, 0.8])
    kv = np.digitize(xe, q)
    for k in range(5):
        m = kv == k
        print(f"    K{k + 1} n={m.sum():4d} d={xe[m].mean():+7.2f} gece={one[m].mean():+7.2f} "
              f"oran={one[m].mean() / xe[m].mean() if abs(xe[m].mean()) > 1e-9 else float('nan'):+.2f}")
    print("  Kova (|fazla d| ≥ 20 bp uçları, hepsi XU030 fazlası):")
    for ad, m in (("d ≥ +20", xe >= 20), ("−20 < d < 20", np.abs(xe) < 20), ("d ≤ −20", xe <= -20)):
        if m.sum():
            print(f"    {ad:<13} n={m.sum():4d} d={xe[m].mean():+7.2f} gece={one[m].mean():+7.2f} "
                  f"ertesi kapanış={nke[m].mean():+7.2f}")
    gm = {}
    for r in sat:
        gm.setdefault(r["gun"], []).append(r["d"] - r["dX"])
    v = np.array([np.mean(z) for z in gm.values()])
    print(f"  Fazla d gün ortalaması (yön sabit mi): ort {v.mean():+.2f} bp, t_gün={KO.t_ort(v):+.2f}, "
          f"negatif gün {int((v < 0).sum())}/{len(v)}")


# ---------------------------------------------------------------- (b) kitap kartları iki referansla
def kisim_b(sab: dict, S: dict) -> None:
    olay = {k: [] for k in GK + LK}
    duser = {k: 0 for k in GK + LK}
    for p in sorted(KO.ARSIV.glob("*.json")):
        try:
            a = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        D = a.get("gun")
        if not D or D in sab["HARIC_GUN"]:
            continue
        fD = KO.fiyat_gun(D)
        XD = KO.vek(fD.get("XU030"))
        for i, x in enumerate(a.get("gunici") or []):
            k = x.get("k")
            if k not in GK or x.get("fz_bp") is None or x.get("haric"):
                continue
            m = KO._dk(x["an"]); h = sab["UFUK"][k]; yon = sab["YON"][k]
            o = {"k": k, "gun": D, "sira": (m, i), "arsiv": float(x["fz_bp"]), "dokunur": False}
            P = KO.vek(fD.get(x["hs"]))
            with np.errstate(invalid="ignore", divide="ignore"):
                e = np.log(P) - np.log(XD)
            i0, j = m + 1, min(m + 1 + h, KAP)
            if i0 >= KO.N or not (np.isfinite(e[j]) and np.isfinite(e[i0])):
                duser[k] += 1
                continue
            o["eski"] = yon * (e[j] - e[i0]) * 1e4
            o["yeni"] = o["eski"]
            if j > W1 and i0 <= W1:
                w = e[max(i0, W0):W1 + 1]
                w = w[np.isfinite(w)]
                if len(w):
                    o["yeni"] = yon * (float(w.mean()) - e[i0]) * 1e4
                    o["dokunur"] = True
            olay[k].append(o)
        L = a.get("liste") or {}
        for k in LK:
            for i, x in enumerate(L.get(k) or []):
                if x.get("fz_bp") is None or x.get("haric"):
                    continue
                s, yon, hs = x.get("sonuc_gun"), sab["YON"][k], x["hs"]
                o = {"k": k, "gun": D, "sira": (0, i), "arsiv": float(x["fz_bp"]), "dokunur": True}
                fs = KO.fiyat_gun(s) if s else {}
                Ps, Xs = KO.vek(fs.get(hs)), KO.vek(fs.get("XU030"))
                if k == "L3":
                    PD = KO.vek(fD.get(hs))
                    c0, c1, x0, x1 = PD[KAP], Ps[KAP], XD[KAP], Xs[KAP]
                    t0, t1, y0, y1 = twap(PD), twap(Ps), twap(XD), twap(Xs)
                    if not all(v and np.isfinite(v) for v in (c0, c1, x0, x1, t0, t1, y0, y1)):
                        duser[k] += 1
                        continue
                    o["eski"] = yon * ((c1 / c0 - 1) - (x1 / x0 - 1)) * 1e4
                    o["yeni"] = yon * ((t1 / t0 - 1) - (y1 / y0 - 1)) * 1e4
                else:
                    _, ac, kp = KO._ac_kap(fs.get(hs))
                    _, xa, xk = KO._ac_kap(fs.get("XU030"))
                    t1, y1 = twap(Ps), twap(Xs)
                    if not all(v for v in (ac, kp, xa, xk, t1, y1)):
                        duser[k] += 1
                        continue
                    o["eski"] = yon * ((kp / ac - 1) - (xk / xa - 1)) * 1e4
                    o["yeni"] = yon * ((t1 / ac - 1) - (y1 / xa - 1)) * 1e4
                olay[k].append(o)
    # sağlama: karne_olcu.kitap_olaylari ile olay sayısı
    ko = KO.kitap_olaylari(sab, S)
    print("\n== (b) Kitap kartları: gün portföyü brüt XU030 fazlası (bp) ve tG, iki referans")
    print("   sağlama n (bu betik + düşen / karne_olcu.kitap_olaylari): "
          + " · ".join(f"{k} {len(olay[k])}+{duser[k]}/{len(ko[k])}" for k in GK + LK))
    bas = (f"{'kart':<4} {'kapsam':<5} {'olay':>5} {'dokun':>5} {'gün':>4} | {'arşiv':>7} {'tG':>5} | {'eski':>7} {'tG':>5} | "
           f"{'yeni':>7} {'tG':>5} | {'fark':>6} {'t_fark':>6} | {'sd eski→yeni':>13} | {'arşiv uyumu':>11}")
    print(bas)
    for k in GK + LK:
        kb = sab["KESIF_BITIS"].get(k)
        for kap, sec in (("tum", olay[k]), ("oos", [o for o in olay[k] if kb and o["gun"] > kb])):
            if not sec:
                continue
            for o in sec:
                o["fark"] = o["yeni"] - o["eski"]
            ga, ge, gy, gf = (KO.gun_portfoyu(sec, al) for al in ("arsiv", "eski", "yeni", "fark"))
            va, ve, vy, vf = (np.array(list(g.values())) for g in (ga, ge, gy, gf))
            tf = (lambda v: KO.nw_t(v, 4)) if k == "L3" else KO.t_ort
            uy = np.mean([abs(o["eski"] - o["arsiv"]) <= 1.0 for o in sec])
            f = lambda v: "   -" if v is None else f"{v:+5.2f}"
            print(f"{k:<4} {kap:<5} {len(sec):5d} {sum(o['dokunur'] for o in sec):5d} {len(ge):4d} | "
                  f"{va.mean():+7.2f} {f(tf(va))} | {ve.mean():+7.2f} {f(tf(ve))} | {vy.mean():+7.2f} {f(tf(vy))} | "
                  f"{vf.mean():+6.2f} {f(tf(vf)):>6} | {ve.std(ddof=1):6.1f}→{vy.std(ddof=1):6.1f} | %{100 * uy:5.1f}")
    print("   L3 t = Newey-West (gecikme 4), diğerleri tG = gün portföyü ort/(sd/√gün). 'dokun' = kapanış seansına "
          "değen olay (G: çıkış > 18:00; L: hepsi).")
    for k in GK:
        dk = [o for o in olay[k] if o["dokunur"]]
        if dk:
            print(f"   {k} dokunan alt küme: n={len(dk)} olay ort eski {np.mean([o['eski'] for o in dk]):+.2f} → "
                  f"yeni {np.mean([o['yeni'] for o in dk]):+.2f} bp")


def main() -> int:
    sab, S = KO.kitap_sabitleri(), KO.sozlesme()
    print(f"Pencere 17:55-18:00 (dakika {W0}-{W1}, 6 dk, eşit ağırlık: dakika hacmi yok). Kapanış = son fiyat ≤18:10.")
    kisim_a(sab, S)
    kisim_b(sab, S)
    return 0


if __name__ == "__main__":
    sys.exit(main())
