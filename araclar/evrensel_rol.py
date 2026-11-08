"""Evrensel B'nin rol-bölünmüş sürümü (KEŞİF, ön kayıt DIŞI — A sonucundan türetilen roller kullanıldığı için sonradan eklendi).
Soru: pay-eşik eğrisi kurum-bağımsız bir doz yasası mı, yoksa yönlendirici/pasif rollerin karışımı mı?
Roller evrensel_sonuc.json A bölümünden: W15 ve W30'da aynı işaret, |ρ̄|≥0,05, |z|≥3, ≥10 hisse.
Kullanım: python evrensel_rol.py [--perm 500]"""
from __future__ import annotations
import json, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import holding_analiz as H
import evrensel_analiz as E

KOV3 = E.KOV3


def roller():
    R = json.loads((E.CIKTI / "evrensel_sonuc.json").read_text(encoding="utf-8"))
    ks = sorted({k.split("|")[0] for k in R["A"]})
    rol = {}
    for k in ks:
        if k == "DOM": continue
        a, b = R["A"].get(f"{k}|15|esz", {}).get("ALL"), R["A"].get(f"{k}|30|esz", {}).get("ALL")
        if not a or not b or a["n"] < 10 or b["n"] < 10: continue
        if min(abs(a["rho"]), abs(b["rho"])) >= 0.05 and a["rho"] * b["rho"] > 0 and min(abs(a["z"]), abs(b["z"])) >= 3:
            rol[k] = "yon" if a["rho"] > 0 else "pasif"
        else: rol[k] = "karisik"
    return rol


def main():
    P = 500
    if "--perm" in sys.argv: P = int(sys.argv[sys.argv.index("--perm") + 1])
    rol = roller(); print("roller:", {r: [k for k, v in rol.items() if v == r] for r in ("yon", "pasif")}, "karisik n", sum(v == "karisik" for v in rol.values()))
    t0 = time.time(); DATA = E.yukle_hepsi(); hs_l = sorted(DATA)
    gun_listesi = sorted({d["gun"] for D in DATA.values() for d in D})
    rng = np.random.default_rng(E.SEED + 7); U = {g: rng.uniform(1 / 8, 7 / 8, P) for g in gun_listesi}
    acc = {}; obs_hisse = {}
    for hs in hs_l:
        D = DATA[hs]
        IDX = E.kaydirma_idx([(d["gun"], len(d["t"])) for d in D], gun_listesi, U)
        for W in (15, 30):
            pays, domr, concs = [], [], []
            for d in D:
                pay, conc, onc = H.ozellik(d, W)
                ap = np.where(np.isnan(pay), -1.0, np.abs(pay)); arg = ap.argmax(0)
                dom = pay[arg, np.arange(pay.shape[1])]; dom[np.isnan(pay).all(0)] = np.nan
                rl = np.array([rol.get(d["kur"][a], "karisik") for a in arg], dtype=object)
                kr = np.array([rol.get(k, "karisik") for k in d["kur"]], dtype=object)
                for r_ in ("yon", "pasif", "karisik"):
                    pass
                pays.append((pay, kr)); domr.append((dom, rl)); concs.append(conc)
            conc = np.concatenate(concs); y0 = np.nan_to_num(conc); vm = (~np.isnan(conc)).astype(float)
            Ys, Vs = y0[IDX], vm[IDX]
            cfg = []
            for r_ in ("yon", "pasif", "karisik"):
                for ver in ("kurum", "baskin"):
                    for ad, (lo, hi) in KOV3.items():
                        wa = []; ws = []
                        for s in (1, -1):
                            ms = []
                            for (pay, kr), (dom, rl) in zip(pays, domr):
                                if ver == "kurum":
                                    m = ((s * np.nan_to_num(pay, nan=-9) >= lo) & (s * np.nan_to_num(pay, nan=-9) < hi) & (kr[:, None] == r_)).sum(0).astype(float)
                                else:
                                    m = ((s * np.nan_to_num(dom, nan=-9) >= lo) & (s * np.nan_to_num(dom, nan=-9) < hi) & (rl == r_)).astype(float)
                                ms.append(m)
                            m = np.concatenate(ms); wa.append(m); ws.append(s * m)
                        cfg.append(((r_, ver, ad), sum(wa), sum(ws)))
            Wa = np.stack([c[1] for c in cfg], 1); Ws = np.stack([c[2] for c in cfg], 1)
            num = Ws.T @ Ys; den = Wa.T @ Vs
            for gi, (key, _, _) in enumerate(cfg):
                a = acc.setdefault((W, *key), [np.zeros(P + 1), np.zeros(P + 1)])
                a[0] += np.nan_to_num(num[gi]); a[1] += np.nan_to_num(den[gi])
                if den[gi, 0] >= 8: obs_hisse.setdefault("|".join(map(str, (W, *key))), []).append(float(num[gi, 0] / den[gi, 0]))
        if hs_l.index(hs) % 20 == 19: print(f"  {hs_l.index(hs) + 1}/{len(hs_l)} {time.time() - t0:.0f} sn", flush=True)
    out = {}
    for (W, r_, ver, ad), (nu, de) in acc.items():
        with np.errstate(all="ignore"): m = nu / de
        o, nl = m[0], m[1:][~np.isnan(m[1:])]
        k = f"{W}|{ver}|{r_}|{ad}"; v = obs_hisse.get(k, [])
        out[k] = {"ort": round(float(o), 4) if np.isfinite(o) else None, "n": int(de[0]), "z": round(float((o - nl.mean()) / (nl.std() + 1e-12)), 2) if np.isfinite(o) and len(nl) > 50 else None,
                  "hisse": len(v), "poz": round(float(np.mean(np.array(v) > 0)), 2) if v else None}
    (E.CIKTI / "evrensel_rol.json").write_text(json.dumps({"roller": rol, "perm": P, "sonuc": out}, ensure_ascii=False), encoding="utf-8")
    for W in (15, 30):
        for ver in ("kurum", "baskin"):
            print(f"-- W{W} {ver}: rol | küçük(2-10) | orta(10-20) | büyük(≥20)  ort%(z, n pencere, %hisse>0)")
            for r_ in ("yon", "pasif", "karisik"):
                c = [out.get(f"{W}|{ver}|{r_}|{ad}") for ad in KOV3]
                print(f"  {r_:8s} " + " | ".join(f"{x['ort']:+.3f}(z{x['z']},n{x['n']},%{(x['poz'] or 0) * 100:.0f})" if x and x["ort"] is not None else "—" for x in c))
    print(f"bitti {time.time() - t0:.0f} sn")


if __name__ == "__main__":
    main()
