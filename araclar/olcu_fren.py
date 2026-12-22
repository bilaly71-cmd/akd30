"""Fren portföyü ölçüsü (kart AKD30-FREN-2212). Soru: "bu uyarı varken almamak ne kazandırır?"
Olay = kitap arşivindeki L2 satırı (pencere: ertesi gün açılış 09:56 → kapanış 18:10) ya da G1 satırı (an+1 → en geç an+61).
r (bp) = [aynı pencerede işaretsiz hisselerin eşit ağırlıklı getirisi − işaretli hissenin getirisi] × 10^4. Artı = uyarı haklı.
İşaretsiz = arşivdeki 100 hisse − o gün geçerli L2 listesi − (G1 için) son 60 dk'da G1 işareti almış hisseler. Yalnız olay anında bilinen.
Gün değeri F_T = T'deki kural ortalamalarının (L2 ort, G1 ort; hangisi varsa) eşit ağırlıklı ortalaması. Brüt: alım yapılmıyor, maliyet yok.
Kullanım: python olcu_fren.py            ileri sayım; plan bakışına (kart) ulaşılmadıysa GETİRİ BASMAZ
          python olcu_fren.py --gecmis   mühürden önceki günler (görülmüş veri): otopsi, MAE/MFE, güç girdisi. Hüküm vermez.
Canlı zincir bunu import etmez."""
from __future__ import annotations

import json
import sys

import numpy as np

import akd30_kitap as A
import karne_olcu as KO

BASLANGIC = "2026-12-23"          # pencere günü (T) bundan küçük olan her olay "görülmüş"
PLAN = (20, 40, 60, 80)
KART = "AKD30-FREN-2212"
UFUK = 60


def _pencere(V: dict, a: int, b: int, hs: str, kontrol: list[str]) -> dict | None:
    """V: {hs: dakika vektörü}. Fark yolu e(j) = kontrol ort getirisi − hisse getirisi, j ∈ [a, b]."""
    if hs not in V or b <= a:
        return None
    ks = [h for h in kontrol if h != hs and h in V and np.isfinite(V[h][a]) and np.isfinite(V[h][b])]
    p = V[hs][a:b + 1]
    if len(ks) < 30 or not (np.isfinite(p[0]) and np.isfinite(p[-1])):
        return None
    K = np.array([V[h][a:b + 1] / V[h][a] - 1 for h in ks])
    e = (np.nanmean(K, 0) - (p / p[0] - 1)) * 1e4
    return {"r": float(e[-1]), "mfe": float(np.nanmax(e)), "mae": float(np.nanmin(e)), "hisse": float((p[-1] / p[0] - 1) * 1e4), "nk": len(ks)}


def olaylar(bas: str | None = None, son: str | None = None, getiri: bool = True) -> list[dict]:
    """bas ≤ T < son. getiri=False: yalnız sayım (fiyat dosyası açılmaz)."""
    gunler = A.islem_gunleri(); out = []; l2 = {}; ark = {}
    for p in sorted(A.ARSIV.glob("*.json")):
        a = A._oku(p) or {}
        if a.get("gun"):
            ark[a["gun"]] = a
    for D, a in ark.items():
        s = A._sonraki(D, gunler, 1)
        if s and a.get("liste"):
            l2[s] = (D, [o["hs"] for o in (a["liste"].get("L2") or []) if not o.get("haric")], list(a.get("mlb") or {}), a["liste"]["L2"])
    for T in sorted(set(ark) | set(l2)):
        if T in A.HARIC_GUN or (bas and T < bas) or (son and T >= son):
            continue
        D, isaret, evren, satir = l2.get(T, (None, [], [], []))
        gi = [o for o in (ark.get(T) or {}).get("gunici") or [] if o["k"] == "G1" and not o.get("haric")]
        ev100 = evren or list((ark.get(T) or {}).get("mlb") or {})
        ol = [{"k": "L2", "hs": o["hs"], "T": T, "a": 596, "b": 1090, "ters": o.get("ters"), "mlb": o.get("mlb")} for o in satir if not o.get("haric")]
        ol += [{"k": "G1", "hs": o["hs"], "T": T, "a": A._dk(o["an"]) + 1, "b": min(A._dk(o["an"]) + 1 + UFUK, 1090), "p15": o.get("p15"),
                "vr": o.get("vr"), "an": o["an"], "l2de": o["hs"] in isaret} for o in gi]
        if getiri and ol:
            f = A.fiyat(T)
            V = {h: A._vek(d, 1090) for h, d in f.items() if h != "XU030"}
            for h, d in f.items():                 # açılış müzayedesi fiyatı (09:55-10:30 ilk baskı) 09:56 noktasına
                x = A._acilis(d, 1090)
                if h in V and x and not np.isfinite(V[h][596]):
                    V[h][596:][~np.isfinite(V[h][596:])] = x
        for o in ol:
            if getiri:
                if o["k"] == "L2":
                    disi = set(isaret)
                else:
                    m = o["a"] - 1
                    disi = set(isaret) | {x["hs"] for x in gi if m - UFUK <= A._dk(x["an"]) <= m}
                w = _pencere(V, o["a"], o["b"], o["hs"], [h for h in ev100 if h not in disi and h != "XU030"])
                if not w:
                    continue
                o.update(w)
            o["gun"] = T; out.append(o)
    return out


def gun_degeri(ol: list[dict]) -> dict[str, float]:
    """F_T: kural eşit ağırlıklı (L2 günde ~17, G1 ~16 olay; kalabalık kural öbürünü ezmesin)."""
    p = [KO.gun_portfoyu([o for o in ol if o["k"] == k], "r") for k in ("L2", "G1")]
    return {T: float(np.mean([q[T] for q in p if T in q])) for T in sorted(set(p[0]) | set(p[1]))}


def ozet(ol: list[dict]) -> dict:
    g = gun_degeri(ol); x = np.array(list(g.values()))
    if len(x) < 3:
        return {"olay": len(ol), "gun": len(x)}
    r = np.array([o["r"] for o in ol])
    return {"olay": len(ol), "gun": len(x), "ort": round(float(x.mean()), 1), "sdG": round(float(x.std(ddof=1)), 1), "tG": round(KO.t_ort(x), 2),
            "nw5": round(KO.nw_t(x, 5) or 0, 2), "poz_gun": round(float((x > 0).mean()), 2), "isabet": round(float((r > 0).mean()), 2),
            "medyan_olay": round(float(np.median(r)), 1), "top3_gunsuz": round(float(np.sort(x)[:-3].mean()), 1),
            "yari": [round(float(v.mean()), 1) for v in np.array_split(x, 2)],
            "_ham": {"ort": float(x.mean()), "tG": KO.t_ort(x), "yari": [float(v.mean()) for v in np.array_split(x, 2)]}}


def _bas(o: dict) -> str:
    return json.dumps({k: v for k, v in o.items() if k != "_ham"}, ensure_ascii=False)


def hukum(o: dict, b: int, esik: float) -> str:
    """Kart kapi.kural. o = ozet(bakışın olayları), b = bakış günü, esik = onkayit.bakis_esigi(kart, b)['t']."""
    h = o.get("_ham") or {}                      # yuvarlanmamış sayılar: 3,0365 ≥ 3,04 sayılmasın
    if h.get("tG") is None or o["olay"] < 30:
        return "BELİRSİZ"
    if h["ort"] > 0 and h["tG"] >= esik and min(h["yari"]) > 0:
        return "KABUL"
    if (b >= 40 and h["ort"] <= 0) or (b >= PLAN[-1] and h["tG"] < 1):
        return "RED"
    return "BELİRSİZ"


def main() -> None:
    if "--gecmis" in sys.argv:
        ol = olaylar(son=BASLANGIC)
        for ad, s in (("FREN", ol), ("L2", [o for o in ol if o["k"] == "L2"]), ("G1", [o for o in ol if o["k"] == "G1"])):
            print(ad, _bas(ozet(s)))
            i = [o for o in s if o["T"] > "2026-11-18"]
            print("   19.11-21.12", _bas(ozet(i)))
        return
    n = olaylar(bas=BASLANGIC, getiri=False)
    gun = sorted({o["gun"] for o in n if o["gun"] < _bugun()})
    b = max([p for p in PLAN if p <= len(gun)], default=0)
    print(f"{KART}: ileri olaylı gün {len(gun)}, olay {sum(o['gun'] in gun for o in n)}; sıradaki bakış {next((p for p in PLAN if p > len(gun)), 'bitti')}")
    if b:
        ol = [o for o in olaylar(bas=BASLANGIC) if o["gun"] < _bugun()]
        gun = sorted({o["gun"] for o in ol})     # yalnız fiyatlı olayı olan günler sayılır
        b = max([p for p in PLAN if p <= len(gun)], default=0)
    if b:
        kesim = gun[b - 1]
        ol = [o for o in ol if o["gun"] <= kesim]
        import onkayit as O
        z = ozet(ol)
        print(f"bakış {b} (kesim {kesim}) → {hukum(z, b, O.bakis_esigi(O.kart_oku(KART), b)['t'])}", _bas(z))


def _bugun() -> str:
    import datetime as dt
    s = dt.datetime.now()
    return (s.date() + dt.timedelta(days=int(s.hour * 60 + s.minute >= 1100))).isoformat()


if __name__ == "__main__":
    main()
