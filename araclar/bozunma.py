"""AKD30 bozunma bayrağı (D09 · GELISIM_4x20.md:95): HAFTALIK değerlendirme, otomatik kapatma YOK, Telegram YOK.

Eşikler ÖNCE mühürlendi: `onkayit/bozunma_esik.json` (ON_KAYIT_MUHUR.txt satırı; mühür bozuksa betik koşmaz).
Seri: kural başına gün portföyü kayma-net XU030 fazlası (karne_olcu: olcu() → o['kn'], gun_portfoyu(·, 'kn')).
Ölçüler: yürüyen 10 olaylı gün tG (L3: NW gecikme 4) ve tek yönlü alt CUSUM (Faz I = ilk 10 olaylı gün).
Bayrak = hafta sonu tG10 ≤ eşik YA DA hafta içinde C_t > h → "Bilal'e öneri: X izlemeye alınsın mı?"

  python bozunma.py            veri/bozunma.json yazar + özet
  python bozunma.py --kuru     yazmadan özet
Salt okur (karne_olcu import edilir, DEĞİŞTİRİLMEZ). Canlı modüllere dokunmaz.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import karne_olcu as K  # noqa: E402
import onkayit as O  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
ESIK_KART = AKD / "onkayit" / "bozunma_esik.json"
CIKTI = AKD / "veri" / "bozunma.json"
NW_KURAL = {"L3": 4}


# ---------------------------------------------------------------- eşik (mühürlü)
def esik_yukle(yol: Path = ESIK_KART, muhur: Path | None = None) -> dict:
    """Mühür satırı yoksa ya da hash tutmuyorsa ValueError: mühürsüz eşikle bayrak üretilmez."""
    h = O.sha256(yol)
    s = [x for x in O.muhur_satirlari(muhur) if O._norm(x["dosya"]) == O._norm(yol)]
    if not s:
        raise ValueError(f"eşik kartı mühürsüz: {yol}")
    if s[0]["sha256"] != h:
        raise ValueError(f"eşik kartı mühürden sonra değişmiş: {yol}")
    k = json.loads(Path(yol).read_text(encoding="utf-8"))
    o = k["olcu"]
    return {"t_esik": float(o["tG10"]["esik"]), "pencere": 10, "asgari": int(o["tG10"]["asgari_gun"]),
            "k": float(o["cusum"]["k"]), "h": float(o["cusum"]["h"]), "faz1": 10,
            "kart": k["kart"], "sha256": h, "muhur": s[0]["tarih"], "yol": O._norm(yol)}


# ---------------------------------------------------------------- saf ölçüler
def tg10(x, nw: int = 0, asgari: int = 6) -> float | None:
    x = list(x)
    if len(x) < asgari:
        return None
    return K.nw_t(x, nw) if nw else K.t_ort(x)


def cusum_alt(x, mu0: float, sd0: float, k: float, h: float) -> tuple[list[float], list[int]]:
    """C_t = max(0, C_{t−1} + (μ0 − x_t)/σ0 − k); C_t > h → alarm (indeks), sonra C = 0."""
    C, al, c = [], [], 0.0
    for i, v in enumerate(x):
        c = max(0.0, c + (mu0 - v) / sd0 - k)
        if c > h:
            al.append(i)
            C.append(c)
            c = 0.0
        else:
            C.append(c)
    return C, al


def hafta(g: str) -> tuple[int, int]:
    return tuple(dt.date.fromisoformat(g).isocalendar()[:2])


def degerlendir(seri: dict[str, float], E: dict, nw: int = 0) -> dict:
    """Haftalık satırlar + bölümler + yanlış alarm. seri: {gün: kn gün portföyü}, gün sırasıyla."""
    gun = sorted(seri)
    x = np.array([seri[g] for g in gun], dtype=float)
    f1 = E["faz1"]
    mu0 = sd0 = None
    C = [None] * len(x)
    alarm_gun: set[int] = set()
    if len(x) > f1:
        mu0 = max(0.0, float(x[:f1].mean()))
        sd0 = float(x[:f1].std(ddof=1))
        if sd0 > 0:
            c, al = cusum_alt(x[f1:], mu0, sd0, E["k"], E["h"])
            C[f1:] = c
            alarm_gun = {f1 + i for i in al}
    son_i: dict[tuple, int] = {}
    for i, g in enumerate(gun):
        son_i[hafta(g)] = i
    satir, onceki_son = [], -1
    for w, i in sorted(son_i.items(), key=lambda kv: kv[1]):
        t = tg10(x[max(0, i - E["pencere"] + 1): i + 1], nw, E["asgari"])
        cal = [gun[j] for j in range(onceki_son + 1, i + 1) if j in alarm_gun]
        neden = []
        if t is not None and t <= E["t_esik"]:
            neden.append(f"tG10 {t:.2f} ≤ {E['t_esik']}")
        if cal:
            neden.append(f"CUSUM > {E['h']} ({', '.join(cal)})")
        satir.append({"hafta": f"{w[0]}-W{w[1]:02d}", "gun": gun[i], "i": i,
                      "hafta_ort": float(x[onceki_son + 1: i + 1].mean()), "tG10": t,
                      "cusum": None if C[i] is None else float(C[i]),
                      "cusum_max": max([C[j] for j in range(onceki_son + 1, i + 1) if C[j] is not None], default=None),
                      "bayrak": bool(neden), "neden": "; ".join(neden)})
        onceki_son = i
    bolum = []
    for j, s in enumerate(satir):
        if s["bayrak"] and (j == 0 or not satir[j - 1]["bayrak"]):
            ileri = x[s["i"] + 1: s["i"] + 11]
            hk = "BELİRSİZ" if len(ileri) < 5 else ("YANLIŞ" if float(ileri.mean()) > 0 else "DOĞRU")
            bolum.append({"ilk_hafta": s["hafta"], "gun": s["gun"], "neden": s["neden"], "ileri_n": int(len(ileri)),
                          "ileri_ort": float(ileri.mean()) if len(ileri) else None, "hukum": hk})
    for s in satir:
        s.pop("i")
    return {"mu0": mu0, "sd0": sd0, "gun_n": len(gun), "ilk": gun[0] if gun else None, "son": gun[-1] if gun else None,
            "hafta": satir, "bolum": bolum,
            "yanlis": sum(b["hukum"] == "YANLIŞ" for b in bolum), "dogru": sum(b["hukum"] == "DOĞRU" for b in bolum),
            "belirsiz": sum(b["hukum"] == "BELİRSİZ" for b in bolum)}


def oneri(kural: str, bayrak: bool) -> str:
    return f"Bilal'e öneri: {kural} izlemeye alınsın mı?" if bayrak else ""


# ---------------------------------------------------------------- veri (karne_olcu)
def olaylar() -> dict[str, list]:
    """Kural → olay listesi ('kn' yazılmış). Sinyal: replay + canlı tek akış; aynı gün iki kaynakta varsa canlı."""
    S, sab = K.sozlesme(), K.kitap_sabitleri()
    out = dict(K.kitap_olaylari(sab, S))
    out["Alarm 60dk"] = K.alarm_olaylari(sab, S)
    rep, can = K.sinyal_olaylari(K.REPLAY, "replay", sab, S), K.sinyal_olaylari(K.KAYIT, "canlı", sab, S)
    for aile in sorted({k.split()[0] for k in list(rep) + list(can)}):
        c = can.get(f"{aile} canlı", [])
        cg = {o["gun"] for o in c}
        out[aile] = [o for o in rep.get(f"{aile} replay", []) if o["gun"] not in cg] + c
    for r in out.values():
        if r:
            K.olcu(r, S)
    return out


def g1_otopsi(olay: list, sonuc: dict) -> dict:
    """−18 haftası = brüt (fz) haftalık seride −18'e en yakın negatif hafta (4_basari.md:50 dizisiyle eşleştirme)."""
    gp = K.gun_portfoyu(olay, "fz")
    gun = sorted(gp)
    hf: dict[tuple, list] = {}
    for g in gun:
        hf.setdefault(hafta(g), []).append(g)
    dizi = [{"hafta": f"{w[0]}-W{w[1]:02d}", "son": v[-1], "brut": float(np.mean([gp[g] for g in v])), "gun": len(v)}
            for w, v in sorted(hf.items())]
    neg = [d for d in dizi if d["brut"] < 0]
    hedef = min(neg, key=lambda d: abs(d["brut"] + 18)) if neg else None
    ilk = next((b for b in sonuc["bolum"]), None)
    out = {"brut_haftalik": dizi, "eksi18_hafta": hedef, "ilk_bayrak": ilk}
    if hedef and ilk:
        out["gecikme_islem_gunu"] = gun.index(ilk["gun"]) - gun.index(hedef["son"]) if ilk["gun"] in gun else None
    return out


def kos(yaz: bool = True) -> dict:
    E = esik_yukle()
    ol = olaylar()
    kural, gecmis = [], {}
    for ad, r in ol.items():
        seri = K.gun_portfoyu(r, "kn") if r else {}
        if len(seri) < 2:
            kural.append({"kural": ad, "gun_n": len(seri), "durum": "veri yetersiz", "bayrak": False, "oneri": ""})
            continue
        D = degerlendir(seri, E, NW_KURAL.get(ad, 0))
        son = D["hafta"][-1]
        kural.append({"kural": ad, "gun_n": D["gun_n"], "ilk": D["ilk"], "son_gun": son["gun"], "hafta": son["hafta"],
                      "tG10": son["tG10"], "cusum": son["cusum"], "h": E["h"], "mu0": D["mu0"], "sd0": D["sd0"],
                      "bayrak": son["bayrak"], "neden": son["neden"], "oneri": oneri(ad, son["bayrak"]),
                      "gecmis_bayrak_bolumu": len(D["bolum"]), "yanlis_alarm": D["yanlis"], "dogru_alarm": D["dogru"],
                      "belirsiz_alarm": D["belirsiz"]})
        gecmis[ad] = D
    out = {"uretim": dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z"),
           "esik_karti": {k: E[k] for k in ("kart", "yol", "sha256", "muhur")},
           "esik": {k: E[k] for k in ("t_esik", "pencere", "asgari", "k", "h", "faz1")},
           "birim": "gün portföyü kayma-net XU030 fazlası (bp)", "eylem": "otomatik kapatma YOK; öneri Bilal'e",
           "kurallar": kural, "gecmis": gecmis}
    if "G1" in gecmis:
        out["g1_otopsi"] = g1_otopsi(ol["G1"], gecmis["G1"])
    if yaz:
        CIKTI.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out


def _f(v, n=2):
    return "—" if v is None else f"{v:+.{n}f}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AKD30 bozunma bayrağı (D09), haftalık; kapatma yok")
    ap.add_argument("--kuru", action="store_true", help="dosya yazma")
    a = ap.parse_args(argv)
    R = kos(yaz=not a.kuru)
    print(f"eşik {R['esik_karti']['kart']} mühür {R['esik_karti']['muhur']} · tG10 ≤ {R['esik']['t_esik']} · CUSUM k {R['esik']['k']} h {R['esik']['h']}")
    for k in R["kurallar"]:
        print(f"{k['kural']:11} gün {k['gun_n']:3} tG10 {_f(k.get('tG10'))} C {_f(k.get('cusum'))} bayrak {'EVET' if k['bayrak'] else '-'}"
              f" · geçmiş bölüm {k.get('gecmis_bayrak_bolumu', 0)} (yanlış {k.get('yanlis_alarm', 0)}, doğru {k.get('dogru_alarm', 0)},"
              f" belirsiz {k.get('belirsiz_alarm', 0)}) {k['oneri']}")
    g = R.get("g1_otopsi")
    if g:
        print("G1 brüt haftalık:", " → ".join(f"{d['brut']:+.0f}" for d in g["brut_haftalik"]))
        print("G1 −18 haftası:", g["eksi18_hafta"], "| ilk bayrak:", g["ilk_bayrak"], "| gecikme (işlem günü):", g.get("gecikme_islem_gunu"))
    if not a.kuru:
        print(f"YAZILDI: {CIKTI}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
