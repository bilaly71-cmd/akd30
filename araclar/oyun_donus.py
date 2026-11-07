"""oyun_donus.py: mekanizma testi (07.11.2026, ön kayıt). LLM'siz. oyun_analiz.yukle() verisini kullanır.

H-A "biriktirme" (accumulation): kurumun 5 dk patlaması sonrası 30 dk kendi neti AYNI yönde sürer, fiyat sürüklenir.
H-B "ateşle-çevir" (momentum ignition / envanter çevirme): patlama sonrası 30 dk kendi neti TERS döner, fiyat geri gelir.
Ölçü: patlama = 5 dk net z hisse içi %90 üstü (yön başına), 15 dk çakışmasız. Kalıcılık = sonraki 30 dk kendi neti / patlama neti.
Kontrol: aynı hissede tüm dakikalarda 5 dk net ile sonraki 30 dk netin regresyon eğimi (taban kalıcılık) + saat-eşli rastgele dakikalar.
Ayrıca "çevirme" (flip) tetik: [t-29,t-5] net ≤ -q70 ve [t-4,t] ≥ +q70 (yön aynası) → ileri 15/30 dk getiri (yön hizalı), sıfır = dairesel kaydırma.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import oyun_analiz as oa  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
rng = np.random.default_rng(11)
TC = oa.TC


def net(Cf, a, b):
    return Cf[b] - Cf[a]


def main():
    S = oa.yukle(); out = {}
    for h in oa.HIS:
        gl = S[h]["gunler"]; out[h] = {}
        for k in oa.KUR:
            sc = S[h]["sc"][k]
            rows = []  # (gi, i, a5, n30, v5, fwd5, fwd15, fwd30, es)
            for gi, g in enumerate(gl):
                Cf, Vf, E = g["Cf"][k], g["Vf"], g["E"]
                for i in range(5, TC - 31):
                    a5 = net(Cf, i - 5, i); n30 = net(Cf, i, i + 30)
                    if np.isnan(a5) or np.isnan(n30):
                        continue
                    v5 = Vf[i] - Vf[i - 5]
                    rows.append((gi, i, a5 / sc, n30 / sc, v5, oa.fwd(E, i, 5), oa.fwd(E, i, 15), oa.fwd(E, i, 30), E[i] - E[i - 5]))
            R = np.array(rows, dtype=float)
            a5, n30 = R[:, 2], R[:, 3]
            taban = float(np.polyfit(a5, n30, 1)[0])  # tüm dakikalarda kalıcılık eğimi
            res = {"taban_egim": taban}
            for yon in (1, -1):
                q = np.quantile(yon * a5, 0.90)
                idx = np.where(yon * a5 >= q)[0]
                keep, last = [], {}
                for j in idx:
                    gi, i = int(R[j, 0]), int(R[j, 1])
                    if i - last.get(gi, -999) >= 15:
                        keep.append(j); last[gi] = i
                E_ = R[keep]
                if len(E_) < 5:
                    continue
                kal = E_[:, 3] / E_[:, 2]
                ters = float(np.mean(yon * E_[:, 3] < 0) * 100)
                # kontrol: aynı dakikalardan rastgele (saat eşli ±15) ters oranı
                tk = []
                for _ in range(500):
                    pick = []
                    for j in keep:
                        gi, i = R[j, 0], R[j, 1]
                        cand = np.where((np.abs(R[:, 1] - i) <= 15))[0]
                        pick.append(cand[rng.integers(len(cand))])
                    tk.append(np.mean(yon * np.sign(R[pick, 3]) < 0) * 100)
                vs = E_[:, 4]; vmed = np.nanmedian(R[:, 4])
                hacimli = vs >= np.nanquantile(R[:, 4], 0.8)
                d = dict(n=len(keep), kalicilik_medyan=float(np.median(kal)), ters_30dk=ters, ters_kontrol=float(np.mean(tk)),
                         es5=float(np.nanmean(yon * E_[:, 8])), f5=float(np.nanmean(yon * E_[:, 5])), f15=float(np.nanmean(yon * E_[:, 6])), f30=float(np.nanmean(yon * E_[:, 7])),
                         hacim_oran=float(np.nanmean(vs) / vmed) if vmed else None,
                         hacimli_n=int(hacimli.sum()), hacimli_f15=float(np.nanmean(yon * E_[hacimli, 6])) if hacimli.any() else None,
                         hacimli_f30=float(np.nanmean(yon * E_[hacimli, 7])) if hacimli.any() else None,
                         hacimli_ters=float(np.mean(yon * E_[hacimli, 3] < 0) * 100) if hacimli.any() else None)
                res["al" if yon == 1 else "sat"] = d
            # flip tetik
            fl = {}
            for yon in (1, -1):
                ev = []
                for gi, g in enumerate(gl):
                    Cf = g["Cf"][k]
                    b = np.array([net(Cf, i - 30, i - 5) if i >= 30 else np.nan for i in range(TC)]) / sc
                    a = np.array([net(Cf, i - 5, i) if i >= 5 else np.nan for i in range(TC)]) / sc
                    qa, qb = np.nanquantile(np.abs(a), 0.7), np.nanquantile(np.abs(b), 0.7)
                    last = -999
                    for i in range(30, TC - 31):
                        if yon * a[i] >= qa and yon * b[i] <= -qb and i - last >= 15:
                            ev.append((gi, i)); last = i
                if len(ev) < 5:
                    continue
                gi_ = np.array([e[0] for e in ev]); ii = np.array([e[1] for e in ev])
                Ear = np.array([g["E"][:TC] for g in gl])
                def st(Ex):
                    return {H: np.nanmean(yon * (Ex[..., gi_, ii + 1 + H] - Ex[..., gi_, ii + 1]), axis=-1) for H in (15, 30)}
                real = st(Ear)
                Esh = np.stack([np.array([oa.kaydir_E(g["E"], int(rng.integers(30, TC - 30))) for g in gl]) for _ in range(1000)])
                nl = st(Esh)
                f15 = yon * (Ear[gi_, ii + 16] - Ear[gi_, ii + 1])
                fl["al" if yon == 1 else "sat"] = dict(n=len(ev), f15=float(real[15]), z15=oa.zp(real[15], nl[15])[0], f30=float(real[30]), z30=oa.zp(real[30], nl[30])[0],
                                                     isabet15=float(np.mean(f15 > 0) * 100))
            res["flip"] = fl
            out[h][k] = res
    Path(r"C:/dev/akd30/veri/oyun_donus.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    K = {"bofa": "BofA", "ykr": "YKR", "grm": "GRM", "iym": "IYM"}
    for h in oa.HIS:
        print(f"\n### {h}")
        print("| kurum | yön | n | patlama içi % | +5 | +15 | +30 | 30dk kendi ters % (kontrol) | kalıcılık medyan (taban eğim) | hacimli n: +15/+30, ters% | flip n: +15 (z) / +30 (z), isabet |")
        print("|---|---|---|---|---|---|---|---|---|---|---|")
        for k in oa.KUR:
            r = out[h][k]
            for y in ("al", "sat"):
                d = r.get(y); f = r["flip"].get(y)
                if not d:
                    continue
                hz = f"{d['hacimli_n']}: {d['hacimli_f15']:+.2f}/{d['hacimli_f30']:+.2f}, {d['hacimli_ters']:.0f}" if d["hacimli_f15"] is not None else "–"
                fz = f"{f['n']}: {f['f15']:+.2f} ({f['z15']:+.1f}) / {f['f30']:+.2f} ({f['z30']:+.1f}), {f['isabet15']:.0f}" if f else "–"
                print(f"| {K[k]} | {y} | {d['n']} | {d['es5']:+.2f} | {d['f5']:+.2f} | {d['f15']:+.2f} | {d['f30']:+.2f} | {d['ters_30dk']:.0f} ({d['ters_kontrol']:.0f}) | {d['kalicilik_medyan']:+.2f} ({r['taban_egim']:+.2f}) | {hz} | {fz} |")


if __name__ == "__main__":
    main()
