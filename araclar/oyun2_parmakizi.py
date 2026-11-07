"""oyun2_parmakizi.py: OYUN-HAZINE-0711 — senaryodan çıkan hareket-öncesi parmak izlerinin ileri testi (07.11.2026). LLM'siz.
ÖN KAYIT (oyun2_senaryo sonucundan türetildi, eşikler sabit z=1, test gün-dışı: z ölçeği hisse başına eğitim günlerinden):
 P1 LONG : QNB(FNY) 5 dk net z>1 VE YKR 5 dk net z>1                (yükseliş öncesi son 5 dk izi)
 P2 SHORT: BofA(MLB) 5 dk net z>1 VE Garanti(GRM) 5 dk net z<-1     (düşüş öncesi son 5 dk izi)
 P3 SHORT: BofA 5 dk net z>1,5 VE son 15 dk arındırılmış getiri > 0 (tepe yaratan alış)
 P4 SHORT: Kuzey(COL) [-30,-6] net z>1 VE COL 5 dk net z<-1         (çevirici al→sat)
 P5 LONG : P1 VE BofA 5 dk net z>0 (motor da başlamış)
 Tutma 5/15/30 dk; giriş t+1; çakışmasız; maliyet %0,20; z rastgele girişe göre (aynı hisse-gün)."""
import sys, json
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import oyun2_ortak as O
from oyun2_ortak import T0, T1, roll, geri
import oyun2_sinyal as SG

def main():
    C = SG.Ctx(); D = C.D; K = C.K; gun = np.array(D["gun"]); rng = np.random.default_rng(7)
    F = D["F"].astype(float); A = D["A"]
    r15 = np.full(A.shape, np.nan); r15[:, 15:] = A[:, 15:] - A[:, :-15]
    def z(j, w, lag, tr):
        s = geri(roll(F[j], w), lag); sd = np.full(len(gun), np.nan)
        for h, ix in C.rbh.items():
            t = [i for i in ix if tr[i]]; v = s[t][:, T0:T1 + 1]; sd[ix] = np.nanstd(v)
        return s / sd[:, None]
    J = {k: K.index(k) for k in K}
    out = {}
    kur = {"P1": 1, "P2": -1, "P3": -1, "P4": -1, "P5": 1}
    ev = {(p, h): [] for p in kur for h in (5, 15, 30)}
    for g in D["gunler"]:
        tr = gun != g; te = gun == g
        Z = {k: z(J[k], 5, 0, tr) for k in ["FNY", "YKR", "MLB", "GRM", "COL"]}; c25 = z(J["COL"], 25, 5, tr)
        with np.errstate(invalid="ignore"):
            M = {"P1": (Z["FNY"] > 1) & (Z["YKR"] > 1), "P2": (Z["MLB"] > 1) & (Z["GRM"] < -1), "P3": (Z["MLB"] > 1.5) & (r15 > 0),
                 "P4": (c25 > 1) & (Z["COL"] < -1)}
            M["P5"] = M["P1"] & (Z["MLB"] > 0)
        for p, m in M.items():
            m = m.copy(); m[~te] = False; m[:, :T0 + 30] = False
            for h in (5, 15, 30):
                ev[(p, h)] += [(i, t, h, kur[p]) for i, t in O.secim(m, C.R[h], h)]
    for (p, h), e in ev.items():
        out[f"{p}_h{h}"] = SG.topla(C, e, rng)
        r = out[f"{p}_h{h}"]
        print(f"{p} h{h}: n{r.get('n')} ort{r.get('ort',0):+.3f} net{r.get('net',0):+.3f} ham{r.get('ham_ort',0):+.3f} is%{100*r.get('isabet',0):.0f} z{r.get('z',0):+.1f} gün+{r.get('gun_poz')}/{r.get('gun_n')} 3h n{r.get('n3')} {r.get('ort3')}")
    Path(O.VERI / "oyun2_parmakizi.json").write_text(json.dumps(out, ensure_ascii=False, default=float), encoding="utf-8")

if __name__ == "__main__":
    main()
