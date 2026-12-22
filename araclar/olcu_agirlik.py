"""Karne ağırlık denetimi (22.12.2026, HUCRELER8 D): gün eşit para ↔ olay eşit para. Gün içi doğan sinyalde o gün kaç olay olacağı bilinmez;
gün eşit ağırlık sıkışık günleri küçültür. Salt okur, hüküm değiştirmez."""
import numpy as np

import karne_olcu as KO
import olcu_degme as D


def ana():
    S = KO.sozlesme(); sab = KO.kitap_sabitleri(); K = KO.kitap_olaylari(sab, S)
    for k in sorted(K):
        for alan in ("fz",):
            o = [(x["gun"], x[alan]) for x in K[k] if x.get(alan) is not None and np.isfinite(x[alan]) and x["gun"] > sab["KESIF_BITIS"].get(k, "")]
            if len(o) < 20:
                continue
            g = np.array([x[0] for x in o]); v = np.array([x[1] for x in o], float); a = D.B.tgun(v, g); b = D.tislem(v, g); ug, c = np.unique(g, return_counts=True); m = np.array([v[g == q].mean() for q in ug])
            print(f"{k} {alan} n{len(v)} gün{len(ug)} | gün-eşit {a[0]:+.1f} t{a[1]:+.2f} | olay-eşit {b[0]:+.1f} t{b[1]:+.2f} | günlük olay sayısı {c.min()}-{c.max()} ile gün sonucu ilişki {np.corrcoef(c, m)[0, 1]:+.2f}")


if __name__ == "__main__":
    ana()
