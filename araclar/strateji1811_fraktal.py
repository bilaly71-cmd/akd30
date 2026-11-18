"""strateji1811 B: onayli Williams fraktali (k=2, 5 dk) + supurme x kurum akisi (18.11.2026). LLM yok.
On kayit (kosudan once, dondurulmus): C:/dev/_notlar/akd30/strateji_1811/B_FRAKTAL_KAYIT.md  -- tanim degistirme.
Veri: veri/_onbellek/bt1511/<GUN>.pkl (yalniz OKUR, yazmaz), gunler <= 2026-11-17.
Cikti: veri/strateji1811_fraktal.json + ekrana tablo.
Kullanim: python strateji1811_fraktal.py
"""
from __future__ import annotations
import json, pickle
from pathlib import Path
import numpy as np

KOK = Path(__file__).resolve().parents[1] / "veri"
ONB = KOK / "_onbellek" / "bt1511"
SON = "2026-11-17"
GUNLER = sorted(p.stem for p in ONB.glob("*.pkl") if p.stem <= SON)
TERS = ["IYM", "MDS", "AYX", "GRM", "DZY", "SKY", "IAZ", "GNI"]
HS = (30, 60)
T0, T1, NC = 600, 1080, 96
SEED, NR = 20261118, 100


def mumlar(P):
    seg = P[T0:T1].reshape(NC, 5)
    with np.errstate(all="ignore"):
        return seg[:, 0], seg.max(1), seg.min(1), seg[:, 4], np.isfinite(seg).all(1)


def fraktallar(Hi, Lo, ok):
    dip, tep = np.zeros(NC, bool), np.zeros(NC, bool)
    for j in range(2, NC - 2):
        if not ok[j - 2:j + 3].all(): continue
        nb = [j - 2, j - 1, j + 1, j + 2]
        dip[j] = all(Lo[j] < Lo[i] for i in nb)
        tep[j] = all(Hi[j] > Hi[i] for i in nb)
    return dip, tep


def net(s, k, w0, m):
    if k not in s["kur"]: return 0.0
    r = s["L"][s["kur"].index(k)]
    a, b = float(r[w0]), float(r[m])
    return (b if np.isfinite(b) else 0.0) - (a if np.isfinite(a) else 0.0) if (np.isfinite(a) or np.isfinite(b)) else 0.0


def olaylar(s, rng):
    P, X = s["P"], s["X"]
    with np.errstate(all="ignore"):
        e = np.log(P) - np.log(X)
    O, Hi, Lo, C, ok = mumlar(P)
    dip, tep = fraktallar(Hi, Lo, ok)
    # rastgele kontrol (ayni hisse-gun), ufuk basina 100 dakika ortalamasi (yonsuz)
    kont = {}
    for h in HS:
        ms = np.arange(624, T1 - 1 - h + 1)
        ms = ms[np.isfinite(e[ms + 1]) & np.isfinite(e[ms + 1 + h])]
        kont[h] = None
        if len(ms):
            dr = rng.choice(ms, NR)
            kont[h] = float(np.mean(e[dr + 1 + h] - e[dr + 1]))
    out = []
    for tur, F, yon in (("L", dip, 1), ("S", tep, -1)):
        for j in np.where(F)[0]:
            onc = [i for i in np.where(F[:j - 1])[0] if T0 + 5 * (i + 2) + 4 <= T0 + 5 * j + 4]
            if not onc: continue
            i = onc[-1]
            if tur == "L":
                sup = Lo[j] < Lo[i] and C[j] > Lo[i]
            else:
                sup = Hi[j] > Hi[i] and C[j] < Hi[i]
            if not sup: continue
            m = T0 + 5 * (j + 2) + 4; w0 = T0 + 5 * (j - 2)
            if not np.isfinite(e[m + 1]): continue
            mlb = net(s, "MLB", w0, m); ters = sum(net(s, k, w0, m) for k in TERS)
            K = "K+" if (mlb > 0 and ters < 0) else ("K-" if (mlb < 0 and ters > 0) else "K0")
            r = {"hs": s["hs"], "gun": s["gun"], "step": s["step"], "tur": tur, "yon": yon, "m": int(m), "K": K,
                 "akd_var": bool(np.isfinite(s["H"][m]) and np.isfinite(s["H"][w0]))}
            for h in HS:
                if m + 1 + h <= T1 and np.isfinite(e[m + 1 + h]) and kont.get(h) is not None:
                    r[f"r{h}"] = yon * float(e[m + 1 + h] - e[m + 1]) * 1e4
                    r[f"d{h}"] = r[f"r{h}"] - yon * kont[h] * 1e4
            out.append(r)
    return out


def tgun(v, g):
    v, g = np.asarray(v, float), np.asarray(g)
    if len(v) == 0: return None
    dm = np.array([v[g == d].mean() for d in sorted(set(g))])
    t = float(dm.mean() / (dm.std(ddof=1) / np.sqrt(len(dm)))) if len(dm) > 1 and dm.std(ddof=1) > 0 else None
    return {"ort": round(float(v.mean()), 1), "gun_ort": round(float(dm.mean()), 1), "t": None if t is None else round(t, 2),
            "gun+": f"{int((dm > 0).sum())}/{len(dm)}"}


def ozet(E):
    o = {"n": len(E)}
    for h in HS:
        R = [e for e in E if f"r{h}" in e]
        if not R: continue
        rv = [e[f"r{h}"] for e in R]; dv = [e[f"d{h}"] for e in R]; gg = [e["gun"] for e in R]
        o[h] = {"n": len(R), "r": tgun(rv, gg), "isabet": round(float(np.mean(np.array(rv) > 0)), 3), "fark": tgun(dv, gg)}
    return o


def fark_grup(A, B, h=60):
    """gun bazinda ort(A) - ort(B), iki grubun da oldugu gunler."""
    ga = {}; gb = {}
    for e in A:
        if f"r{h}" in e: ga.setdefault(e["gun"], []).append(e[f"r{h}"])
    for e in B:
        if f"r{h}" in e: gb.setdefault(e["gun"], []).append(e[f"r{h}"])
    ds = sorted(set(ga) & set(gb))
    if len(ds) < 2: return None
    v = np.array([np.mean(ga[d]) - np.mean(gb[d]) for d in ds])
    return {"fark_bp": round(float(v.mean()), 1), "t": round(float(v.mean() / (v.std(ddof=1) / np.sqrt(len(v)))), 2) if v.std(ddof=1) > 0 else None,
            "gun+": f"{int((v > 0).sum())}/{len(v)}"}


def main():
    rng = np.random.default_rng(SEED)
    E = []
    for g in GUNLER:
        for s in pickle.loads((ONB / f"{g}.pkl").read_bytes()):
            E += olaylar(s, rng)
    J = {"gunler": GUNLER, "tanim": "B_FRAKTAL_KAYIT.md", "evren": {}}
    yari = GUNLER[:6], GUNLER[6:]
    for ev, f in (("BIST30", lambda e: e["step"] == 1), ("DIGER70", lambda e: e["step"] == 5),
                  ("BIST30_y1", lambda e: e["step"] == 1 and e["gun"] in yari[0]), ("BIST30_y2", lambda e: e["step"] == 1 and e["gun"] in yari[1]),
                  ("YENI2_hepsi", lambda e: e["gun"] >= "2026-11-16")):
        X = [e for e in E if f(e)]; R = {}
        for tur, uy, ters_ in (("L", "K+", "K-"), ("S", "K-", "K+")):
            T = [e for e in X if e["tur"] == tur]
            R[f"{tur} tumu"] = ozet(T)
            for k in ("K+", "K-", "K0"):
                R[f"{tur} {k}"] = ozet([e for e in T if e["K"] == k])
            R[f"{tur} uyumlu-ters 60"] = fark_grup([e for e in T if e["K"] == uy], [e for e in T if e["K"] == ters_])
            R[f"{tur} akd_var_orani"] = round(float(np.mean([e["akd_var"] for e in T])), 3) if T else None
        J["evren"][ev] = R
        print(f"== {ev}")
        for ad, o in R.items():
            if isinstance(o, dict) and "n" in o:
                s = f"  {ad:8s} n {o['n']:5d}"
                for h in HS:
                    if h in o:
                        q = o[h]; s += f" | {h}dk r {q['r']['ort']} t {q['r']['t']} gun+ {q['r']['gun+']} isb {q['isabet']} fark {q['fark']['ort']} t {q['fark']['t']}"
                print(s)
            else:
                print(f"  {ad}: {o}")
    J["gun_olay"] = {g: sum(e["gun"] == g for e in E) for g in GUNLER}
    print("gun_olay", J["gun_olay"])
    (KOK / "strateji1811_fraktal.json").write_text(json.dumps(J, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
