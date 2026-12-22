"""PD ölçüsü (22.12.2026): G1'in aynası. Tanım 15.11'de donmuş (bt1511_sinyal PD): 15 dk hacim hızı ≥ 3× VE son 15 dk XU030'a göre ≤ −%0,5
→ 60 dk uzun. Soru: tanımdan sonraki günlerde (≥ 16.11) maliyet sonrası kazandırıyor mu?
Koşudan önce yazılan kural: birincil = kayma-net XU030 fazlası, gün portföyü, T ≥ 2026-11-16. İLERİ TEST ancak ort > 0 ve tG ≥ aile kapısı (2,915) ve
işaretsiz hisselere göre fark da > 0. RED = ort ≤ 0. Arası BELİRSİZ. Tek tanım, varyant yok. Canlı zincir import etmez."""
import concurrent.futures as cf
import json

import numpy as np

import akd30_kitap as A
import bt1511_sinyal as BS
import karne_olcu as KO
import olcu_fren as F

TANIM = "2026-11-16"


def gun_olay(g: str) -> list[dict]:
    S = KO.sozlesme(); out = []
    sd = A.anlik_seriler(g, 1090)
    ev = [r for r in BS.gun_sinyal(sd) if r["kural"] == "PD"]
    f = A.fiyat(g); V = {h: A._vek(d, 1090) for h, d in f.items()}
    for r in ev:
        m = A._dk(r["saat"])
        if A._haric_mi(g, m, 61):
            continue
        a, b = m + 1, min(m + 61, 1090)
        disi = {x["hs"] for x in ev if m - 60 <= A._dk(x["saat"]) <= m}
        w = F._pencere(V, a, b, r["hs"], [h for h in V if h not in disi and h != "XU030"])
        if not w:
            continue
        xu = (V["XU030"][b] / V["XU030"][a] - 1) * 1e4; k = KO.kayma_bp(float(V[r["hs"]][a]), S) or 0
        out.append({"gun": g, "k": "PD", "hs": r["hs"], "an": r["saat"], "p15": r["son15_bp"], "vr": r["hacim_hizi"], "ev": -w["r"], "mfe": -w["mae"],
                    "mae": -w["mfe"], "net": w["hisse"] - xu - k, "brut": w["hisse"] - xu, "evren": r["evren"]})
    return out


def olaylar() -> list[dict]:
    gl = [g for g in A.islem_gunleri() if "2026-11-02" <= g < "2026-12-22" and g not in A.HARIC_GUN]
    with cf.ProcessPoolExecutor(4) as ex:      # gün başına ~900 anlık dosya: günler bağımsız
        return [o for v in ex.map(gun_olay, gl) for o in v]


def main() -> None:
    ol = olaylar()
    for ad, s in (("keşif <16.11", [o for o in ol if o["gun"] < TANIM]), ("SONRA ≥16.11", [o for o in ol if o["gun"] >= TANIM])):
        d = {"olay": len(s), "gun": len({o["gun"] for o in s})}
        for a in ("net", "brut", "ev"):
            x = list(KO.gun_portfoyu(s, a).values())
            d[a] = [round(float(np.mean(x)), 1), round(KO.t_ort(x) or 0, 2), round(float(np.std(x, ddof=1)), 1), "top3süz", round(float(np.sort(x)[:-3].mean()), 1)]
        print(ad, json.dumps(d, ensure_ascii=False))
        for kd, q in (("kazanan", [o for o in s if o["net"] > 0]), ("kaybeden", [o for o in s if o["net"] <= 0])):
            print("  ", kd, len(q), {a: round(float(np.median([o[a] for o in q])), 1) for a in ("net", "mfe", "mae", "p15", "vr")},
                  "ort dk", round(float(np.mean([A._dk(o["an"]) for o in q]))), "B30 payı", round(float(np.mean([o["evren"] == "BIST30" for o in q])), 2))


if __name__ == "__main__":
    main()
