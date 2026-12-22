"""BofA dönüş alarmı otopsisi (22.12.2026): 'satis_alisa' (satıştan alışa) alarmından sonra 60 dk +19,7 bp (t 2,2) göründü. Gerçek mi?
Sınama: (a) Kasım / Aralık ayrı; (b) KIYAS = aynı dakikada, son 30 dk'da benzer kadar yükselmiş ama alarmsız 3 BIST30 hissesi
(hareketin kendisi mi, BofA mı); (c) en iyi 3 gün çıkınca; (d) plasebo: aynı hisse, aynı gün, 90 dk önce. Hüküm değil, 8 alarm türünden seçilmiş.
Kullanım: python olcu_bofa_donus.py"""
import numpy as np

import olcu_bofa_alarm as B
import olcu_dakika15 as O
import panel_dakika as PD


def main() -> None:
    d = PD.oku(); b = np.where(d["b30"])[0]; P = d["P"].astype(float); ol = B.olaylar(d); gun = np.array(d["gun"]); A = O.adim_bp(d["P"])
    isaretli = {}
    for o in ol:
        isaretli.setdefault((o["g"], o["h"]), []).append(o["m"])
    for tip in ("satis_alisa", "alis_satisa"):
        for h in (30, 60, 999):
            S = []
            for o in ol:
                if o["tip"] != tip:
                    continue
                g, m, y = o["g"], o["m"], o["y"]; e = min(m + 1 + h, PD.NM - 1); r = (P[g, :, e] / P[g, :, m + 1] - 1) * 1e4; w = (P[g, :, m] / P[g, :, m - 30] - 1) * 1e4
                kontrol = [i for i in b if i != o["h"] and not any(abs(q - m) <= 60 for q in isaretli.get((g, i), [])) and np.isfinite(r[i]) and np.isfinite(w[i])]
                es = sorted(kontrol, key=lambda i: abs(w[i] - w[o["h"]]))[:3]; pl = m - 90
                S.append((g, y * (r[o["h"]] - np.nanmean(r[b])), y * (r[o["h"]] - np.mean(r[es])), abs(w[o["h"]] - np.mean(w[es])),
                          y * ((P[g, o["h"], pl + 61] / P[g, o["h"], pl + 1] - 1) - np.nanmean(P[g, b, pl + 61] / P[g, b, pl + 1] - 1)) * 1e4 if pl > 6 and h == 60 else np.nan, A[g, o["h"], 0]))
            S = np.array(S, float); G = S[:, 0]; yu = lambda k, m: np.array([np.nanmean(S[m & (G == q), k]) for q in np.unique(G[m])]); hep = np.ones(len(S), bool); kas = gun[G.astype(int)] <= O.KESIF_SON
            p = yu(1, hep); e = yu(2, hep)
            print(f"{tip} → {'kapanış' if h > 900 else str(h) + ' dk'}: {len(S)} olay {len(p)} gün | evrene göre {p.mean():+.1f} (t {O.t(p):+.2f}) Kasım {yu(1, kas).mean():+.1f} Aralık {yu(1, ~kas).mean():+.1f} en iyi 3 gün çıkınca {np.sort(p)[:-3].mean():+.1f}"
                  f" | benzer yükselmişe göre {e.mean():+.1f} (t {O.t(e):+.2f}) Kasım {yu(2, kas).mean():+.1f} Aralık {yu(2, ~kas).mean():+.1f} eşleşme hatası {np.median(S[:, 3]):.0f} bp | adım {np.median(S[:, 5]):.0f}" + (f" | plasebo 90 dk önce {np.nanmean(S[:, 4]):+.1f}" if h == 60 else ""))


if __name__ == "__main__":
    main()
