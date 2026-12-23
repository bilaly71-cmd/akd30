"""Fren havuzu ölçüsü (kart AKD30-FRENHAVUZ-2312; 4x15 D1). Soru: "K12 ya da K02 uyarısı varken almamak ne kazandırır?"
Olay = veri/birlesik_kayit.jsonl'de K12 (beklenmeyen BofA satışı) ya da K02 (perakende kovaladı, büyükler sattı) eşleşmesi (teknik ve akış birlikte;
piyasa koşulu aranmaz). Kayıt her akşam, sonuç bilinmeden yazılır; 'gec' damgalı kayıt sayılmaz. Sinyal D kapanışı → pencere D+1 açılış … D+5 kapanış.
Aynı hissede pencere açıkken yeni sinyal sayılmaz (iki kural tek havuz).
F_T (bp) = T gününde açık olayların eşit ağırlıklı ortalaması: −(hissenin günlük getirisi − 52 hisse eşit ağırlık ortalaması). Artı = uyarı haklı.
Brüt: alım yapılmıyor, maliyet yok. Karar t'si = min(düz t, Newey-West 5): günlük seride ardışık ilişki 0,14 ölçüldü.
Kullanım: python olcu_fren_havuz.py            ileri sayım; plan bakışına (kart) ulaşılmadıysa GETİRİ HESAPLAMAZ
          python olcu_fren_havuz.py --gecmis   22.12'ye kadar (görülmüş veri): güç girdisi. Hüküm vermez.
Canlı zincir bunu import etmez."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_birlesik as AB
import birlesik_sinama as B
import karne_olcu as KO

KART = "AKD30-FRENHAVUZ-2312"
ILK_SINYAL = "2026-12-23"         # D; ilk pencere günü T = 24.12.2026
PLAN = (40, 80, 120, 160)
KODLAR, N = ("K12", "K02"), 5


def olay_tablosu(p: dict, kayitlar: list[dict]) -> np.ndarray:
    """gün × hisse bool: kayıttaki K12 ∪ K02, açık pencere varken yenisi yok."""
    gi = {str(d)[:10]: i for i, d in enumerate(p["D"])}; hi = {h: j for j, h in enumerate(p["S"])}; M = np.zeros((len(p["D"]), len(p["S"])), bool)
    for k in kayitlar:
        i = gi.get(k["gun"])
        if i is None or k.get("gec") or k["gun"] < ILK_SINYAL:
            continue
        for kod in KODLAR:
            for h, _ in k["olay"].get(kod) or []:
                if h in hi:
                    M[i, hi[h]] = True
    return B.olay_sec(M, N)


def olayli_gunler(p: dict, E: np.ndarray) -> list[int]:
    """En az bir açık olayı olan ve kapanışı bilinen T günlerinin sırası (getiri okumaz)."""
    return list(np.where(B.takvim_hazirla(E.sum(1).astype(float), E.astype(float), N, 0, len(p["D"]))[3])[0])


def gun_degeri(p: dict, E: np.ndarray) -> np.ndarray:
    """F_T (bp), olaylı günler sırasıyla."""
    G = B.getiri(p, (p["top"].notna() & (p["top"] > 0)).values); wo, wh, bol, ak = B.takvim_hazirla(E.sum(1).astype(float), -E.astype(float), N, 0, len(p["D"]))
    ro, rc = np.nan_to_num(G["ro"])[ak], np.nan_to_num(G["rc"])[ak]
    return (np.einsum("ds,ds->d", wo, ro) + np.einsum("ds,ds->d", wh, rc)) / bol * 1e4


def ozet(x: np.ndarray, olay: int) -> dict:
    t, nw = KO.t_ort(x) or 0.0, KO.nw_t(x, 5) or 0.0
    return {"gun": len(x), "olay": olay, "ort": float(x.mean()), "sdG": float(x.std(ddof=1)), "t": float(t), "nw5": float(nw), "karar_t": float(min(t, nw)),
            "poz_gun": float((x > 0).mean()), "yari": [float(v.mean()) for v in np.array_split(x, 2)], "top3_gunsuz": float(np.sort(x)[:-3].mean())}


def hukum(o: dict, b: int, esik: float) -> str:
    """Kart kapi.kural; yuvarlanmamış sayılarla."""
    if o["olay"] < 30:
        return "BELİRSİZ"
    if o["ort"] > 0 and o["karar_t"] >= esik and min(o["yari"]) > 0:
        return "KABUL"
    if b >= 80 and o["ort"] <= 0:
        return "RED"
    return "BELİRSİZ"


def _bas(o: dict) -> str:
    return json.dumps({k: ([round(q, 2) for q in v] if isinstance(v, list) else round(v, 2) if isinstance(v, float) else v) for k, v in o.items()}, ensure_ascii=False)


def gecmis() -> dict:
    p = B.paket("ana"); t, a = B.teknik(p), B.akis(p); K = B.kosullar(p, t, a, None); M = np.zeros_like(K["K12"][0])
    for k in KODLAR:
        M |= K[k][0] & K[k][1]
    E = B.olay_sec(M, N); return ozet(gun_degeri(p, E), int(E.sum()))


def main() -> None:
    if "--gecmis" in sys.argv:
        print("geçmiş (≤ 22.12, görülmüş)", _bas(gecmis())); return
    kay = AB.kayit_oku(); son = max(x.name for x in AB.ANLIK.glob("20??-??-??")); p = B.paket("ana", son_gun=son)
    E = olay_tablosu(p, kay); gun = olayli_gunler(p, E); D = [str(d)[:10] for d in p["D"]]
    bekle = [g for g in D if g >= ILK_SINYAL and g not in {k["gun"] for k in kay}]
    b = max([q for q in PLAN if q <= len(gun)], default=0)
    print(f"{KART}: ileri olaylı gün {len(gun)}, olay {int(E.sum())}; sıradaki bakış {next((q for q in PLAN if q > len(gun)), 'bitti')}; kayıtsız sinyal günü {len(bekle)} {bekle[:5]}")
    if b:
        import onkayit as O
        kes = gun[b - 1]; q = dict(p, D=p["D"][:kes + 1], top=p["top"].iloc[:kes + 1], xu=p["xu"].iloc[:kes + 1], **{k: p[k].iloc[:kes + 1] for k in "ohlc"})
        z = ozet(gun_degeri(q, E[:kes + 1]), int(E[:kes].sum()))
        print(f"bakış {b} (kesim {D[kes]}) → {hukum(z, b, O.bakis_esigi(O.kart_oku(KART), b)['t'])}", _bas(z))


if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
    main()
