"""Net kartların ileri testi (24.12.2026; kartlar AKD30-KART-SAT-2412 ve AKD30-KART-AL-2412). Canlı zincir bunu import etmez.
Soru: ekrandaki kart, kendi kuralıyla (akşam ilk 3, açılış şartı, 1 ATR stop, 1,5 ATR hedef, yoksa kapanış) maliyet sonrası para kazandırıyor mu,
ve bunu kurum akışı mı sağlıyor, yoksa yalnız "ucuz/pahalı açılmadı" şartı mı?
Olay   = veri/kart_aksam.jsonl (akd30_kart.aksam her akşam, sonuç bilinmeden 52 hissenin payını, ATR'sini, kapanışını ve seçilen kartları yazar).
         Açılış emri toplanmaya başladıktan (09:40) sonra yazılan satır 'gec' damgalıdır, sayılmaz. Aynı günün birden çok satırında son geçerli olan.
Sonuç  = ertesi günün günlük mumu: açılıştan giriş, stop/hedef akd30_kart.seviyeler ile. Aynı gün ikisi de değdiyse STOP (kötümser). Maliyet 10 bp.
Kontrol = aynı gün aynı açılış şartını tutan, BofA sinyali olmayan hisseler (SAT: pay > −%2, AL: pay < %8); aynı stop, hedef, maliyet. En az 5 hisse.
         Neden: yukarı açılan hisse akış olmadan da geri veriyor (ayrı dönem +17 bp); kontrolsüz SAT sonucu bunu akışın başarısı gibi gösterir.
F_T    = T günü giren kartların eşit ağırlıklı ortalaması, bp. Karar t'si = min(düz t, Newey-West 5).
Kullanım: python olcu_kart_ileri.py            sayım; plan bakışına ulaşılmadıysa GETİRİ HESAPLAMAZ
          python olcu_kart_ileri.py --gecmis   görülmüş veri: güç girdisi ve BIST30 alt kümesi. Hüküm vermez."""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_kart as AK
import evren

KARTLAR = {-1: "AKD30-KART-SAT-2412", 1: "AKD30-KART-AL-2412"}
ILK_SINYAL = "2026-12-24"            # D; ilk işlem günü T = 25.12.2026
PLAN = (80, 160, 240, 320)
KONTROL_EN_AZ, KONTROL_T = 5, 2.0


def sabitler() -> dict:
    """Kartın donmuş kuralı; mühürdeki 'sabitler' ile aynı olmalı."""
    return {"en_cok": AK.EN_COK, "al_pay": AK.AL_PAY, "sat_pay": AK.SAT_PAY, "ters_pay": AK.TERS_PAY, "ters": list(AK.TERS), "stop_atr": AK.STOP_ATR,
            "hedef_atr": AK.HEDEF_ATR, "maliyet_yuzde": AK.MALIYET, "kontrol_en_az": KONTROL_EN_AZ, "kontrol_t": KONTROL_T}


def sabit_denetle(K: dict) -> None:
    if K["sabitler"] != sabitler():
        raise SystemExit(f"{K['kart']}: koddaki kural mühürdekinden farklı, ölçü durdu (yeni kart gerekir): {sabitler()}")


def fiyatlar(v) -> dict:
    return {"D": [str(d)[:10] for d in v.D], "S": list(v.S), "o": v.o, "h": v.h, "l": v.l, "c": v.c}


def sonuc(o: float, h: float, l: float, c: float, atr: float, y: int) -> float:
    """Tek işlemin maliyet sonrası sonucu, bp (günlük mum)."""
    s, t = AK.seviyeler(o, atr, y)
    q = s if ((l <= s) if y > 0 else (h >= s)) else t if ((h >= t) if y > 0 else (l <= t)) else c
    return y * 1e4 * (q / o - 1) - 100 * AK.MALIYET


def satirlar(kay: list[dict], F: dict) -> list[dict]:
    """Kayıt + günlük mum → işlem satırları (kart ve kontrol). Ertesi günün mumu yoksa kayıt atlanır."""
    gi, hi, out = {g: i for i, g in enumerate(F["D"])}, {h: j for j, h in enumerate(F["S"])}, []
    for k in kay:
        d, e = gi.get(k["gun"]), gi.get(k["islem_gun"])
        if d is None or e is None:
            continue
        kart, b30 = {(h, y) for h, y in k["kart"]}, set(evren.liste(k["islem_gun"]))
        for h, (m, t, atr, c0) in k["h"].items():
            j = hi.get(h)
            if j is None:
                continue
            o, yu, du, c = (float(F[a][e, j]) for a in "ohlc")
            if not all(np.isfinite(x) for x in (o, yu, du, c, F["c"][d, j])) or o <= 0 or abs(F["c"][d, j] / c0 - 1) > AK.AYAR_FARK:
                continue                                        # hak günü: dünkü kapanış ayarlanmış, canlı kart da iptal eder
            for y in (-1, 1):
                gr = "kart" if (h, y) in kart else "kontrol" if ((m > AK.SAT_PAY) if y < 0 else (m < AK.AL_PAY)) else None
                if gr and y * (o - c0) <= 0:
                    out.append({"gun": k["islem_gun"], "h": h, "y": y, "grup": gr, "r": sonuc(o, yu, du, c, atr, y), "pay": abs(m), "b30": h in b30})
    return out


def gunluk(S: list[dict], y: int, suz=lambda s: True) -> dict[str, float]:
    g: dict[str, list] = {}
    for s in S:
        if s["y"] == y and s["grup"] == "kart" and suz(s):
            g.setdefault(s["gun"], []).append(s["r"])
    return {a: float(np.mean(b)) for a, b in sorted(g.items())}


def fark(S: list[dict], y: int, f: dict[str, float]) -> dict[str, float]:
    """Kart günü ortalaması − aynı günün kontrol ortalaması."""
    k: dict[str, list] = {}
    for s in S:
        if s["y"] == y and s["grup"] == "kontrol":
            k.setdefault(s["gun"], []).append(s["r"])
    return {g: x - float(np.mean(k[g])) for g, x in f.items() if len(k.get(g, [])) >= KONTROL_EN_AZ}


def ozet(f: dict[str, float]) -> dict:
    import karne_olcu as KO
    x = np.array([f[g] for g in sorted(f)])
    if len(x) < 8:
        return {"gun": len(x)}
    t, nw = KO.t_ort(x) or 0.0, KO.nw_t(x, 5) or 0.0
    return {"gun": len(x), "ort": float(x.mean()), "sd": float(x.std(ddof=1)), "t": float(t), "nw5": float(nw), "karar_t": float(min(t, nw)),
            "yari": [float(q.mean()) for q in np.array_split(x, 2)]}


def hukum(net: dict, fk: dict, esik: float) -> str:
    """Kart kapi.kural; yuvarlanmamış sayılarla."""
    if net["ort"] > 0 and net["karar_t"] >= esik and min(net["yari"]) > 0 and fk.get("ort", -1) > 0 and fk.get("karar_t", 0) >= KONTROL_T:
        return "KABUL"
    if net["ort"] <= 0 or fk.get("ort", 1) <= 0:
        return "RED"
    return "BELİRSİZ"


def islem_ozeti(S: list[dict], y: int, suz=lambda s: True) -> str:
    x = [s["r"] for s in S if s["y"] == y and s["grup"] == "kart" and suz(s)]
    o = ozet(gunluk(S, y, suz))
    return f"n {len(x)}" + (f" işlem başı {np.mean(x):+.1f} bp kazanan %{100 * np.mean(np.array(x) > 0):.0f} · gün {o['gun']}" + (f" ort {o['ort']:+.1f} sd {o['sd']:.0f} t {o['t']:+.2f} nw {o['nw5']:+.2f}" if "ort" in o else "") if x else "")


def gecmis_kayit(v, A) -> list[dict]:
    """Aynı kaydı geçmiş günler için kurar (görülmüş veri)."""
    m, t, D = v.pay("MLB"), v.pay(*AK.TERS), [str(d)[:10] for d in v.D]
    out = []
    for i in range(len(D) - 1):
        ok = [j for j in range(len(v.S)) if all(np.isfinite(x[i, j]) for x in (A, m, t, v.c))]
        if len(ok) >= 40:
            H = {v.S[j]: [float(m[i, j]), float(t[i, j]), float(A[i, j]), float(v.c[i, j])] for j in ok}
            out.append({"gun": D[i], "islem_gun": D[i + 1], "h": H, "kart": AK.sec({h: q[0] for h, q in H.items()}, {h: q[1] for h, q in H.items()})})
    return out


def gecmis() -> None:
    import fikir_sina as FS
    import olcu_kart_seviye as KS
    v = FS.Veri(FS.paket("ana")); S = satirlar(gecmis_kayit(v, KS.atr(v)), fiyatlar(v))
    for y, ad in ((-1, "SAT"), (1, "AL")):
        esik = float(np.quantile([s["pay"] for s in S if s["y"] == y and s["grup"] == "kart"], 2 / 3))
        print(f"\n{ad}: BofA payı 2/3 yüzdeliği %{100 * esik:.2f}")
        for dn, bas, son in (("hepsi", "2024-10-07", "9999"), ("keşif", "2024-10-07", "2026-05-31"), ("ayrı dönem", "2026-06-01", "9999")):
            Q = [s for s in S if bas <= s["gun"] <= son]; f = gunluk(Q, y); fk = ozet(fark(Q, y, f))
            print(f"  {dn:<11}{islem_ozeti(Q, y)}\n{'':13}kontrol farkı: gün {fk['gun']} ort {fk['ort']:+.1f} sd {fk['sd']:.0f} karar t {fk['karar_t']:+.2f}"
                  + (f"\n{'':13}BIST30: {islem_ozeti(Q, y, lambda s: s['b30'])}\n{'':13}BIST30 dışı: {islem_ozeti(Q, y, lambda s: not s['b30'])}" if y < 0 else ""))


def main() -> None:
    if "--gecmis" in sys.argv:
        return gecmis()
    import fikir_sina as FS
    import onkayit as O
    kay = AK.aksam_oku(ILK_SINYAL)
    n = dt.datetime.now(); sinir = (n if n.hour >= 19 else n - dt.timedelta(days=1)).strftime("%Y-%m-%d")      # seans bitmeden bugünün mumu yarımdır
    son = max((x.name for x in AK.ANLIK.glob("20??-??-??") if x.name <= sinir), default=ILK_SINYAL)
    v = FS.Veri(FS.paket("ana", son_gun=son)); F = fiyatlar(v); S = satirlar(kay, F)
    kayitsiz = [g for g in F["D"][:-1] if g >= ILK_SINYAL and g not in {k["gun"] for k in kay}]
    canli = {(r["islem_gun"], r["hs"], r["yon"]) for r in AK.kayit_oku() if r["durum"] in ("stop", "hedef", "kapandi")}
    for y, ad in KARTLAR.items():
        K = O.kart_oku(ad); sabit_denetle(K); gun = [g for g in O.sayilan_gunler(K, {s["gun"] for s in S if s["y"] == y and s["grup"] == "kart"})]
        b = max([q for q in PLAN if q <= len(gun)], default=0)
        ol = {(s["gun"], s["h"], y) for s in S if s["y"] == y and s["grup"] == "kart"}; cy = {x for x in canli if x[2] == y}
        print(f"{ad}: olaylı gün {len(gun)}, işlem {len(ol)}; sıradaki bakış {next((q for q in PLAN if q > len(gun)), 'bitti')}; "
              f"kayıtsız gün {len(kayitsiz)} {kayitsiz[:5]}; canlı kartla ayrışan giriş {len(ol ^ cy)}")
        if b:                                                    # yalnız ilk b olaylı gün
            Q = [s for s in S if s["gun"] in set(gun[:b])]; f = gunluk(Q, y); n, fk = ozet(f), ozet(fark(Q, y, f)); esik = K["pay_buyuk"]
            print(f"  bakış {b} (kesim {gun[b - 1]}) → {hukum(n, fk, O.bakis_esigi(K, b)['t'])}\n  kart    {json.dumps(n)}\n  kontrol farkı {json.dumps(fk)}")
            print(f"  ikincil: BofA payı ≥ %{100 * esik:.2f}: {islem_ozeti(Q, y, lambda s: s['pay'] >= esik)}\n  ikincil: BIST30: {islem_ozeti(Q, y, lambda s: s['b30'])}")


if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
    main()
