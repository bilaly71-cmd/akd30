"""birlesik_otopsi: AKD30-BIRLESIK-2312 sonrası otopsi (KEŞİF: sonuç görüldükten sonra; hüküm vermez, yalnız ileri kart adayı ve ders üretir).
1) Üç dönemde aynı yönde kalan birleşimlerde (T∧A) kazanan ile kaybedeni ne ayırıyor. 2) Fren puanı: kaç uyarı üst üste gelince ne oluyor.
3) Kurum akışı ilişki haritası: kim alırken kim satıyor, akış aynı gün / sonraki 5 gün getiriyle ne kadar birlikte.
Kullanım: python birlesik_otopsi.py → OTOPSI.json + ekrana özet."""
import json
import numpy as np
import pandas as pd
import birlesik_sinama as B

DON = {"kesif": ("ana", "2024-10-07", "2026-05-29"), "sinama1": ("ana", "2026-06-01", None), "sinama2": ("dis", "2025-10-06", None)}
OZ = ("rg1", "rg5", "rg20", "konum", "sik", "g1")


def hazir(ev):
    p = B.paket(ev); t, a = B.teknik(p), B.akis(p); G = B.getiri(p, a["var"]); K = B.kosullar(p, t, a)
    return p, t, a, G, K


def frenler(t, a):
    """Yalnız akıştan gelen dört uyarı; hiçbiri fiyat hedefi değil."""
    n = a["m1"].shape[1]; bos = np.full((1, n), np.nan)
    art = B._sira(B._artik(a["m1"], [t["rg1"], np.vstack([bos, a["m1"][:-1]]), np.vstack([bos, a["m5"][:-1]])]))
    return {"F1 beklenmeyen BofA satışı": art <= .1, "F2 5 gün: büyükler satıyor, perakende alıyor": (a["b5"] <= -.02) & (a["k5"] >= .02),
            "F3 BofA 5 günün 4'ünde satıcı": (a["satici"] >= 4) & (a["m5"] <= -.02), "F4 perakende alımı kesitte üst %10": B._sira(a["k5"]) > .9}


def main():
    H = {e: hazir(e) for e in ("ana", "dis")}; out = {"ayirt": {}, "fren": {}, "tek_fren": {}, "iliski": {}}
    for k in ("K02", "K12", "K11", "K15"):
        ad, yon, N = B.AD[k]; out["ayirt"][k] = {}
        for d, (ev, b, s) in DON.items():
            p, t, a, G, K = H[ev]; E = B.olay_sec(K[k][0] & K[k][1], N); d0, d1 = B.donem_ix(p["D"], pd.Timestamp(b), pd.Timestamp(s) if s else p["D"][-1])
            E[:d0] = False; E[d1:] = False; i, j = np.where(E); fz = yon * G[f"fz{N}"][i, j] - B.MAL; ok = np.isfinite(fz); i, j, fz = i[ok], j[ok], fz[ok]; kz = fz > 0
            up, dn = (G[f"up{N}"], G[f"dn{N}"]) if yon > 0 else (G[f"dn{N}"], G[f"up{N}"])
            r = {"n": int(len(fz)), "kazanan_mfe": round(float(np.nanmean(up[i, j][kz])) * 1e4), "kazanan_mae": round(float(np.nanmean(dn[i, j][kz])) * 1e4),
                 "kaybeden_mfe": round(float(np.nanmean(up[i, j][~kz])) * 1e4), "kaybeden_mae": round(float(np.nanmean(dn[i, j][~kz])) * 1e4)}
            for o in OZ:
                v = t[o][i, j]; r[o] = [round(float(np.nanmedian(v[kz])), 3), round(float(np.nanmedian(v[~kz])), 3)]
            out["ayirt"][k][d] = r
    for d, (ev, b, s) in DON.items():
        p, t, a, G, K = H[ev]; d0, d1 = B.donem_ix(p["D"], pd.Timestamp(b), pd.Timestamp(s) if s else p["D"][-1]); F = frenler(t, a); gec = a["var"] == 1
        say = sum(f.astype(int) for f in F.values()); say = np.where(gec, say, -1); r = {}
        for q in range(5):
            m = (say == q) if q < 3 else (say >= 3) if q == 3 else None
            if m is None: continue
            m = m.copy(); m[:d0] = False; m[d1:] = False; x = G["fz5"][m]; x = x[np.isfinite(x)]; gi = np.where(m & np.isfinite(G["fz5"]))[0]
            gm = pd.Series(x).groupby(gi).mean(); r[str(q) + ("+" if q == 3 else "")] = {"n": int(len(x)), "gun": int(len(gm)), "fz5_bp": round(float(x.mean()) * 1e4, 1), "arti_%": round(float((x > 0).mean()) * 100, 1)}
        out["fren"][d] = r; out["tek_fren"][d] = {}
        for ad, m in F.items():
            E = B.olay_sec(m & gec, 5); g, tt, gun, _ = B.takvim(E.sum(1).astype(float), -E.astype(float), G, 5, d0, min(d1, len(p["D"]) - 5)); z = B.olay_ozet(E, -1, G, 5, d0, min(d1, len(p["D"]) - 5), None, p["S"])
            out["tek_fren"][d][ad] = {"n": z.get("n"), "net_bp": z.get("net_bp"), "isabet": z.get("isabet"), "t": round(tt, 2)}
    p, t, a, G, K = H["ana"]; top = p["top"]; ku = list(B.BUYUK + B.KARSI); P = {k: (p["net"][k] / top).values for k in ku}; ok = a["var"] == 1
    kor = lambda x, y: round(float(np.corrcoef(x[ok & np.isfinite(x) & np.isfinite(y)], y[ok & np.isfinite(x) & np.isfinite(y)])[0, 1]), 3)
    rj = {"hepsi": np.ones(ok.shape[0], bool), "endeks MA50 üstü": t["xu_ma50"], "endeks MA50 altı": t["xu_alt50"], "oynak": t["oynak"]}
    for ad, m in rj.items():
        ok = (a["var"] == 1) & m[:, None]
        out["iliski"][ad] = {"kurum": {f"{x}-{y}": kor(P[x], P[y]) for i, x in enumerate(ku) for y in ku[i + 1:]}, "ayni_gun": {x: kor(P[x], t["rg1"]) for x in ku}, "sonraki5": {x: kor(P[x], G["fz5"]) for x in ku}}
    (B.NOT / "OTOPSI.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in out["ayirt"].items():
        print(k, B.AD[k][0])
        for d, r in v.items(): print("  ", d, r)
    for d in DON: print("FREN", d, out["fren"][d]); print("   tek", out["tek_fren"][d])
    for ad, r in out["iliski"].items(): print(ad, r)


if __name__ == "__main__":
    main()
