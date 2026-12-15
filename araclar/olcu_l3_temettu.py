"""O7 ölçümü (16.12.2026): hak kullanım (ex) günleri AKD30 kitap karnesini ne kadar bozuyor? Salt okur, hiçbir dosya yazmaz.

Nüfus ve tanım akd30_kitap'tan içe aktarılır (kopya hesap yok): satırlar _arsiv_satir(p, True), seri _seri, hüküm hukum, keşif
KESIF_BITIS; kayma karne_olcu.kayma_bp (_w5 içinden). Hak günleri olcu_d19_kap.hak_yukle (44 hisse-gün), tutarlar
veri/hak_temettu_1612.json (Fintables MCP, 16.12).

Tutuş pencereleri (akd30_kitap.sonuc_doldur :561-583, UFUK :45):
  L3   = D kapanış → 5 işlem günü sonra kapanış (gece taşır): (D, s] içindeki ex günü fiyatı açılışta düşürür → düzeltme.
  L1/L2/L4 = sonuç günü açılış → kapanış; ex düşüşü açılıştan ÖNCE (önceki kapanış → açılış) → pencerede değil, düzeltme 0.
           İstisna: açılış = 09:55-10:30 ilk anlık; o anlık önceki kapanışa birebir eşitse (bayat, ex öncesi fiyat) düşüş
           pencereye girer → aynı düzeltme. "brüt+zorla" = sonuç günü ex olan her olayda pencere içi say (üst sınır).
  G3   = gün içi 60 dk → gece yok, düzeltme 0.
Düzeltme (fz = YON × (hisse getirisi − XU030 getirisi), bp):
  hisse tarafı  +YON × 1e4 × temettü / p0          (long alır, short öder; p0 = D kapanışı, _arsiv_satir fiyatı)
  endeks tarafı −YON × 1e4 × Σ w_j × temettü_j / P_j(önceki kapanış)   (XU030 fiyat endeksi ex günü bu kadar düşer)
  bedelsiz      fiyat_1dk düzeltilmemiş: c1 × (1 + oran) ile geri alınır (bu dönemde evrende bedelsiz yok, satır yine basılır)
  brüt = brüt temettü, net = Fintables net (%15 stopaj) iki tarafta da.
w_j = bugünkü XU030 üyelerinin fiili dolaşım piyasa değeri payı (resmi ağırlık değil, VEKİL; mertebe için).
Komut: python araclar/olcu_l3_temettu.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_kitap as AK  # noqa: E402
import karne_olcu as KO  # noqa: E402
import olcu_d19_kap as D19  # noqa: E402

HAK_JSON = Path(__file__).resolve().parents[1] / "veri/hak_temettu_1612.json"
KARTLAR = ("L3", "L1", "L2", "L4", "G3")
GECE = {"L3"}                                   # gece taşıyan kart(lar): yalnız bunlarda ex günü pencereye girer
O6 = {"L3": (-94, -2.08, -113.1, -132.2, -2.36), "L1": (None, None, None, -20.2, None), "L2": (None, None, None, -3.6, -0.20),
      "L4": (None, None, None, None, None), "G3": (None, None, None, -16.0, None)}


def hak() -> tuple[dict, dict, dict, dict]:
    H = json.loads(HAK_JSON.read_text(encoding="utf-8"))
    tem = {(r["k"], r["t"]): r for r in H["temettu"]}
    sa = {(r["k"], r["t"]): r for r in H["sermaye"]}
    top = float(sum(H["xu030_ffpd"].values()))
    w = {k: v / top for k, v in H["xu030_ffpd"].items()}
    return tem, sa, w, D19.hak_yukle()


def satirlar() -> dict[str, list[dict]]:
    """_karne ile birebir aynı satırlar (_arsiv_satir) + aynı süzgeç sırasıyla hs / sonuc_gun eşlemesi."""
    v: dict[str, list] = {k: [] for k, *_ in AK.KURAL}
    kodlar = set(v)
    for p in sorted(AK.ARSIV.glob("*.json")) if AK.ARSIV.exists() else []:
        rows = AK._arsiv_satir(p, True)
        a = AK._oku(p) or {}
        D, meta = a.get("gun"), []
        if a and D not in AK.HARIC_GUN:
            meta += [(o["k"], o["hs"], None) for o in a.get("gunici") or []
                     if o.get("fz_bp") is not None and not o.get("haric") and o["k"] in kodlar]
            for kod in ("L1", "L2", "L3", "L4"):
                meta += [(kod, x["hs"], x.get("sonuc_gun")) for x in ((a.get("liste") or {}).get(kod) or [])
                         if x.get("fz_bp") is not None and not x.get("haric")]
        if len(meta) != len(rows) or any(m[0] != r[0] for m, r in zip(meta, rows)):
            raise SystemExit(f"eşleme bozuk: {p.name} satır {len(rows)} meta {len(meta)}")
        for (k, x), (_, hs, s) in zip(rows, meta):
            v[k].append({"r": x, "hs": hs, "s": s})
    return v


def _onceki_kapanis(hs: str, g: str, gunler: list[str]) -> float | None:
    i = gunler.index(g) if g in gunler else None
    if not i:
        return None
    d = KO.fiyat_gun(gunler[i - 1]).get(hs)
    return KO._ac_kap(d)[2] if d else None


def _bayat(hs: str, g: str, gunler: list[str]) -> tuple[float | None, float | None, bool]:
    """Sonuç günü açılışı (_ac_kap: 09:55-10:30 ilk anlık) önceki kapanışa birebir eşitse ilk anlık bayat (ex öncesi fiyat) sayılır."""
    a = KO._ac_kap(KO.fiyat_gun(g).get(hs))[1]
    pc = _onceki_kapanis(hs, g, gunler)
    return a, pc, bool(a and pc and abs(a - pc) < 1e-9)


def _endeks(yon: int, g: str, T: tuple, gunler: list[str], tur: str, haric_hs: set, out: dict) -> None:
    tem, _, w, _ = T
    for (j, gj), tj in tem.items():
        if gj == g and j in w and j not in haric_hs:
            pj = _onceki_kapanis(j, g, gunler)
            y = tj[tur] / pj if pj else tj["verim"] / 100 * (tj[tur] / tj["brut"])
            out["endeks"] -= yon * 1e4 * w[j] * y
            out["iex"].append((f"{j} {g[8:10]}.{g[5:7]}", -yon * 1e4 * w[j] * y))


def duzeltme(o: dict, k: str, T: tuple, gunler: list[str], tur: str, haric_hs: set, zorla: bool = False) -> dict:
    """Tek olayın düzeltmesi (bp). tur: 'brut' | 'net'. haric_hs: endeks tarafında yok sayılacak hisseler (duyarlılık).
    Açılış→kapanış kartları (L1/L2/L4): ex düşüşü pencere dışıdır; YALNIZ ilk anlık bayatsa (_bayat) pencereye girer.
    zorla: sonuç günü ex olan her olayda düşüş pencere içi sayılır (üst sınır duyarlılığı)."""
    tem, sa, w, _ = T
    out = {"hisse": 0.0, "endeks": 0.0, "bedelsiz": 0.0, "ex": [], "bex": [], "iex": []}
    if k in ("L1", "L2", "L4") and o["s"]:
        t = tem.get((o["hs"], o["s"]))
        if t:
            a, _, b = _bayat(o["hs"], o["s"], gunler)
            if a and (b or zorla):
                out["hisse"] += AK.YON[k] * 1e4 * t[tur] / a
                out["ex"].append(o["s"])
        if _bayat("XU030", o["s"], gunler)[2]:
            _endeks(AK.YON[k], o["s"], T, gunler, tur, haric_hs, out)
        return out
    if k not in GECE or not o["s"]:
        return out
    D, fz, _, p0 = o["r"]
    yon, hs = AK.YON[k], o["hs"]
    pencere = [g for g in gunler if D < g <= o["s"]]
    for g in pencere:
        t = tem.get((hs, g))
        if t and p0:
            out["hisse"] += yon * 1e4 * t[tur] / p0
            out["ex"].append(g)
        b = sa.get((hs, g))
        if b:
            c1 = KO._ac_kap(KO.fiyat_gun(o["s"]).get(hs))[2]
            f = 1 + (b.get("bedelsiz_yuzde") or 0) / 100
            if c1 and p0:
                out["bedelsiz"] += yon * 1e4 * (c1 / p0) * (f - 1)
            out["bex"].append(g)
        _endeks(yon, g, T, gunler, tur, haric_hs, out)
    return out


def kart(k: str, olay: list[dict], S: dict, adj: list[float] | None) -> dict:
    """akd30_kitap._karne'nin kart döngüsü aynen (tek fark: fz + düzeltme)."""
    r = [(x["r"][0], x["r"][1] + (adj[i] if adj else 0.0), *x["r"][2:]) for i, x in enumerate(olay)]
    d = AK._seri(r, k == "L1", S)
    kb = AK.KESIF_BITIS.get(k)
    oos = AK._seri([x for x in r if x[0] > kb], k == "L1", S) if kb else d
    d["oos"], d["durum"] = oos, AK.hukum(d, oos, k)
    gm: dict = {}
    for x in r:
        gm.setdefault(x[0], []).append(x[1])
    d["tNW"] = KO.nw_t([float(np.mean(v)) for _, v in sorted(gm.items())], 4) if k in GECE else None
    d["fz_ham"] = float(np.mean([x[1] for x in r])) if r else None
    return d


def _f(v, n=1) -> str:
    return "—" if v is None else f"{v:+.{n}f}".replace(".", ",")


def main() -> int:
    S = AK._sozlesme()
    T = hak()
    gunler = AK.islem_gunleri()
    V = satirlar()
    print(f"Nüfus: akd30_kitap arşivi {gunler[0]}→{gunler[-1]} ({len(gunler)} işlem günü); hak günleri {len(T[3])} (hak_yukle), "
          f"tutarlı {len(T[0])} temettü + {len(T[1])} sermaye artırımı")
    print("kart varyant  | n   gün | ex'li(h) endeks'li | ort.düz bp | fz_bp  t(gün) | gp_bp   kn_gp   t_kn  | tNW   | oos gün kn    | hüküm")
    varyant = {"L3": [("önce", None, set(), False), ("brüt", "brut", set(), False), ("net", "net", set(), False),
                      ("brüt−FROTO", "brut", {"FROTO"}, False)],
               "G3": [("önce", None, set(), False), ("brüt", "brut", set(), False)]}
    detay = {}
    for k in KARTLAR:
        olay = V[k]
        for ad, tur, hh, zo in varyant.get(k, [("önce", None, set(), False), ("brüt", "brut", set(), False),
                                              ("brüt+zorla", "brut", set(), True)]):
            dz = [duzeltme(o, k, T, gunler, tur, hh, zo) if tur else None for o in olay]
            adj = [x["hisse"] + x["endeks"] + x["bedelsiz"] for x in dz] if tur else None
            d = kart(k, olay, S, adj)
            ne = sum(bool(x and x["ex"]) for x in dz)
            ni = sum(bool(x and x["iex"]) for x in dz)
            oa = float(np.mean(adj)) if adj else 0.0
            o = d["oos"]
            print(f"{k:4} {ad:10}| {d['n']:<4}{d['gun']:>3} | {ne:>6} {ni:>9} | {_f(oa, 2):>9} | {d['fz_bp']:>5} {_f(d['t'], 2):>6} | "
                  f"{_f(d.get('gp_bp')):>7} {_f(d.get('kayma_net_gp_bp')):>7} {_f(d.get('t_kn'), 2):>6} | {_f(d['tNW'], 2):>5} | "
                  f"{o.get('kn_gun') or 0:>3} {_f(o.get('kayma_net_gp_bp')):>7} | {d['durum']}")
            if k in GECE and tur:
                detay[ad] = (olay, dz)
    ref = O6["L3"]
    print(f"O6 sağlama L3 (fz, t, gp, kn, t_kn) = {ref}")
    # L3 olay listesi: endeks tarafı ex günü ve hisse tarafı ex günü
    olay, dz = detay["brüt"]
    grup: dict = {}
    for o, x in zip(olay, dz):
        for e, b in x["iex"]:
            grup.setdefault(e, []).append(b)
    print("L3 endeks tarafı (brüt, ex günü: olay sayısı, olay başı bp): " + "; ".join(
        f"{e}: {len(v)} olay {_f(float(np.mean(v)))}" for e, v in sorted(grup.items(), key=lambda z: z[0][-2:] + z[0][-5:-3])))
    tem, sa, w, H = T
    l3hs = {o["hs"] for o in olay}
    for (h, g), tur in sorted(H.items(), key=lambda z: z[0][1]):
        if h in l3hs and g <= gunler[-1]:
            pen = [f"{o['r'][0][8:10]}.{o['r'][0][5:7]}→{o['s'][8:10]}.{o['s'][5:7]}" for o in olay if o["hs"] == h]
            ic = [o for o in olay if o["hs"] == h and o["r"][0] < g <= o["s"]]
            print(f"  L3 hissesi {h} ex {g[8:10]}.{g[5:7]} ({tur}): pencere içi {len(ic)} | {h} L3 pencereleri {', '.join(pen)}")
    for k in ("L1", "L2", "L4"):
        sg = [(o["hs"], o["s"]) for o in V[k] if (o["hs"], o["s"]) in H]
        nb = sum(_bayat(h, s, gunler)[2] for h, s in sg)
        print(f"  {k}: sonuç günü ex olan {len(sg)} olay {[f'{h} {s[8:10]}.{s[5:7]}' for h, s in sg]}; ilk anlığı bayat {nb} "
              f"(bayat değilse ex düşüşü açılıştan önce, pencere dışı)")
    evren: set = set()
    for g in gunler:
        evren |= set(KO.fiyat_gun(g))
    bed = sorted({h for h, _ in sa})
    print(f"Bedelsiz: dönemde {len(sa)} hisse-gün {bed}; fiyat_1dk evreninde ({len(evren)} hisse) olan: {[h for h in bed if h in evren] or 'yok'}")
    print("Ex günü (önceki kapanışa göre) ilk anlık / 10:01 / beklenen: " + "; ".join(
        f"{h} {g[8:10]}.{g[5:7]} {_f(100 * (a / pc - 1), 2)}% / "
        f"{_f(100 * (KO.fiyat_gun(g)[h].get('10:01', a) / pc - 1), 2)}% / −{t['verim']:.2f}%{' BAYAT' if b else ''}".replace(".", ",")
        .replace(f"{g[8:10]},{g[5:7]}", f"{g[8:10]}.{g[5:7]}")
        for (h, g), t in sorted(tem.items(), key=lambda z: z[0][1]) if h in evren and g in gunler
        for a, pc, b in [_bayat(h, g, gunler)] if a and pc))
    print("XU030 ilk anlık bayat mı (üye ex günleri): " + ", ".join(
        f"{g[8:10]}.{g[5:7]} {'BAYAT' if _bayat('XU030', g, gunler)[2] else 'değil'}"
        for g in sorted({g for (j, g) in tem if j in w and g in gunler})))
    ws = sorted(((j, w[j]) for (j, g) in tem if j in w and g <= gunler[-1]), key=lambda z: -z[1])
    print("XU030 ağırlık vekili (ex'li üyeler): " + ", ".join(f"{j} %{100 * v:.1f}".replace(".", ",") for j, v in ws))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
