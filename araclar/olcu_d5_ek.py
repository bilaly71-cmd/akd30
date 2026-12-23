"""D5 koşu SONRASI keşif (hüküm değiştirmez): gün sonu oranının gücü ne kadar 14:30'da biliniyordu, ne kadarı öğleden sonraki eşzamanlı alımdan?
Bütün dakikalık günler (olay şartı yok): kalan getiri ~ karar anındaki oran + oranın kapanışa kadarki değişimi. Çıktı: sonuc_D5_ek.json"""
import json

import numpy as np
import pandas as pd

import olcu_d5_ogleden as O

if __name__ == "__main__":
    import ortak as K
    dk, o = O.dakika_oran(), O.gunluk_oran(); S = {}
    for a in ("1230", "1430"):
        x = pd.DataFrame({"an": dk[a], "son": o.reindex(dk.index), "y": K.getiri(a, "K")["XU030"].reindex(dk.index), "once": K.getiri("OK", a)["XU030"].reindex(dk.index)}).dropna()
        z, d = (x.an - .5) / O.SAP, (x.son - x.an) / O.SAP
        S[a] = {"n": len(x), "kalan_sapma": round(float(x.y.std()), 1), "yalniz_an": O.egim(z.values, x.y.values), "an_degisim_kontrollu": O.egim(z.values, x.y.values, d.values),
                "degisim_an_kontrollu": O.egim(d.values, x.y.values, z.values), "gun_sonu": O.egim(((x.son - .5) / O.SAP).values, x.y.values),
                "oncesiyle_esanli": O.egim(z.values, x.once.values), "sapma_oran": [round(float(z.std()), 2), round(float(d.std()), 2)],
                "ilk_yari": O.egim(z.values[:len(x) // 2], x.y.values[:len(x) // 2]), "son_yari": O.egim(z.values[len(x) // 2:], x.y.values[len(x) // 2:])}
    # iki yıllık günlük veri: gün sonu oranı, karar anından ÖNCEKİ hareketle de sonrasıyla da ilişkili mi (eşzamanlılık kıyası), bütün günler
    g = o.index[(o.index >= O.BAS) & (o.index <= O.SON)]; u = ((o.reindex(g) - .5) / O.SAP).values
    S["gun_sonu_iki_yil"] = {f"{a}>{b}": O.egim(u, K.getiri(a, b)["XU030"].reindex(g).values) for a, b in (("OK", "A"), ("A", "1230"), ("1230", "1430"), ("1430", "1630"), ("1630", "K"), ("1430", "K"))}
    S["ertesi_gun"] = O.egim(u, K.getiri("OK", "K")["XU030"].shift(-1).reindex(g).values)
    (O.NOT / "sonuc_D5_ek.json").write_text(json.dumps(S, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    print(json.dumps(S, ensure_ascii=False, indent=None, default=float).replace("}, ", "},\n"))
