"""akd30_birlesik: hisse başına Akış · Teknik · Piyasa (akşam) + izlenen birleşimlerin ileri kaydı (4x15 B1-B4, 23.12.2026).

Ne yapar: `birlesik_sinama.kosullar()` tanımını (23.12'de mühürlü, değişmez) son kapanan güne uygular.
  1) akd30_pano/birlesik.json   hisse panelindeki üç satır + eşleşen birleşim + geçmiş karnesi (site)
  2) veri/birlesik_kayit.jsonl  o akşamın eşleşmeleri, sonuç bilinmeden; satır bir kez yazılır, değişmez
Yalnız BELİRSİZ kalan altı birleşim izlenir (ADAY). RED olan dokuzu ekrana da kayda da girmez. Hiçbiri kanıtlı değil: "izleniyor".
Puan: aynı pencerede eşit ağırlıklı 52 hisse evrenine göre fark (D+1 açılış → D+N kapanış), AL'da 10 bp maliyet düşülür;
SAT = "yeni alım yapma" ölçüsü (kaçınma, işlem değil) olduğundan maliyetsiz. HUKUM_GUN olaylı günden önce ortalama YAZILMAZ.
Mühürlü karttaki birleşimlerin (KARTTA) ortalaması burada hiç yazılmaz; sonucu yalnız kartın ölçü betiği, plan gününde basar.

Kullanım: python akd30_birlesik.py [GUN] [--yaz]     akşam zincirinde akd30_pano.py çağırır (hata panoyu durdurmaz)
Geri alma: akd30_pano.py'deki "birlesik" bloğunu sil; site birlesik.json yoksa bölümü çizmez.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))
ANLIK = KOK / "data/raw/anlik"
CIKTI = KOK / "data/raw/akd30_pano/birlesik.json"
KAYIT = Path(__file__).resolve().parents[1] / "veri/birlesik_kayit.jsonl"
GECMIS = Path("C:/dev/_notlar/akd30/uygulama_BIRLESIK2312")     # kesif.json, sinama1.json, sinama2.json (dondu)
ADAY = ("K02", "K03", "K11", "K12", "K13", "K14")
KARTTA = {"K02": "AKD30-FRENHAVUZ-2312", "K12": "AKD30-FRENHAVUZ-2312"}
HUKUM_GUN = 20
EN_AZ_HISSE = 45            # 52 hissenin en az bu kadarında o günün AKD'si ve fiyatı yoksa gün işlenmez (yarım gün verisi kayda girmesin)
SICRAMA = 0.115             # günlük marj ±%10: üstü bedelsiz/bölünme ya da bozuk baskı


# ------------------------------------------------------------------ eksik gün: dakika dosyasından günlük mum
def _oku(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def gun_mumu(d: dict, h: str) -> dict | None:
    """fiyat_1dk içeriği → {o,h,l,c}. o = ilk baskı (09:55 müzayedesi), c = 18:10'a kadarki son fiyat."""
    o = {k: v for k, v in ((d.get("ohl") or {}).get(h) or {}).items() if "09:55" <= k <= "18:10" and v and all(x and x > 0 for x in v)}
    f = {k: v for k, v in ((d.get("f") or {}).get(h) or {}).items() if "09:55" <= k <= "18:10" and v and v > 0}
    if not f or max(f) < "17:55":
        return None
    ilk, son = (o[min(o)][0] if o else f[min(f)]), f[max(f)]
    return {"o": float(ilk), "h": float(max([son, ilk, *f.values(), *(v[1] for v in o.values())])),
            "l": float(min([son, ilk, *f.values(), *(v[2] for v in o.values())])), "c": float(son)}


def gun_ekle(G: dict, X: pd.DataFrame, son_gun: str, kok: Path | None = None) -> tuple[dict, pd.DataFrame]:
    """Saatlik mumu henüz gelmemiş son günleri fiyat_1dk'dan ekler. Hissenin saatlikteki SON günü de dakikadan yeniden kurulur: o gün seans
    içinde çekilmişse yarımdır (22.12: kapanış ortanca 7 bp eksikti; tam günlerde iki kaynak birebir aynı, 23.12 ölçümü 263 hisse-gün)."""
    kok = kok or ANLIK; ilk = min(x.index.max() for x in G.values())
    gunler = sorted(p.name for p in kok.glob("20??-??-??") if ilk <= pd.Timestamp(p.name) <= pd.Timestamp(son_gun)); G = dict(G)
    for g in gunler:
        d = _oku(kok / g / "fiyat_1dk.json")
        if not d:
            continue
        T = pd.Timestamp(g)
        for h, x in G.items():
            if x.index.max() > T:
                continue
            m = gun_mumu(d, h); x = x[x.index < T]
            on = (d.get("onceki") or {}).get(h)
            if on and len(x) and str(x.index[-1].date()) == str((d.get("onceki_tarih") or {}).get(h)) and abs(on / float(x.c.iloc[-1]) - 1) > SICRAMA:
                x = x * (on / float(x.c.iloc[-1])); G[h] = x      # 24.12: bölünme günü, kaynak dünkü kapanışı böldü ama mum arşivi henüz eski ölçekte
            if m and len(x) and abs(m["c"] / float(x.c.iloc[-1]) - 1) <= SICRAMA:
                G[h] = pd.concat([x, pd.DataFrame([{k: m[k] for k in x.columns}], index=pd.DatetimeIndex([T], name=x.index.name))])
        if X.index.max() < T:
            m = gun_mumu(d, "XU030")
            if m:
                X = pd.concat([X, pd.DataFrame([{k: m[k] for k in X.columns}], index=pd.DatetimeIndex([T], name=X.index.name))])
    return G, X


# ------------------------------------------------------------------ o günün satırı
def _s(x, n=4):
    return None if x is None or not np.isfinite(x) else round(float(x), n)


def eslesme(p: dict, K: dict, cf, i: int) -> dict:
    """i. gün: {kod: [[hisse, R], ...]}; K14'te [ucuz, pahalı, R]. Yalnız ADAY, T ve A birlikte."""
    S, out = p["S"], {}
    for k in ADAY:
        if k not in K:
            continue
        T, A, R = K[k]; ix = np.where(T[i] & A[i])[0]
        if k == "K14":
            L = []
            for j in ix:
                a, b = S[cf["a"][j]], S[cf["b"][j]]
                L.append([a, b, int(R[i][j])] if cf["z"][i][j] < 0 else [b, a, int(R[i][j])])
        else:
            L = [[S[j], int(R[i][j])] for j in ix]
        if L:
            out[k] = L
    return out


def hisse_satirlari(p: dict, t: dict, a: dict, i: int) -> dict:
    """Panelin Akış ve Teknik satırlarının sayıları (oranlar kesir). s5: 5 günlük göreli getiride kaçıncı (1 = en güçlü).
    m1 / ms: BofA'nın o günkü payı ve sırası (1 = cirosuna göre en çok aldığı); ertesi gün izi AKD30-P01 kartında sınanıyor."""
    sm = pd.Series(np.where(a["var"][i] == 1, a["m1"][i], np.nan)).rank(ascending=False, method="min")
    s5 = pd.Series(t["rg5"][i]).rank(ascending=False, method="min"); out = {}
    for j, h in enumerate(p["S"]):
        if not np.isfinite(t["c"][i, j]) or a["var"][i, j] != 1:
            continue
        m2, m5, c = t["ma20"][i, j], t["ma50"][i, j], t["c"][i, j]
        tr = 1 if c > m2 > m5 else -1 if c < m2 < m5 else 0
        out[h] = {"m1": _s(a["m1"][i, j]), "ms": int(sm[j]) if np.isfinite(sm[j]) else None, "b1": _s(a["b1"][i, j]), "b5": _s(a["b5"][i, j]), "k5": _s(a["k5"][i, j]), "rg5": _s(t["rg5"][i, j]), "s5": int(s5[j]) if np.isfinite(s5[j]) else None,
                  "rg20": _s(t["rg20"][i, j]), "k20": _s(t["konum"][i, j], 2), "tr": tr}
    return out


def piyasa(t: dict, p: dict, i: int) -> dict:
    x = p["xu"].c
    return {"xu50": int(t["xu_ma50"][i]), "alt50": int(t["xu_alt50"][i]), "xu20": int(t["xu_ma20"][i]), "oynak": int(t["oynak"][i]),
            "gen": _s(t["gen"][i], 3), "dgen": _s(t["dgen"][i], 3), "xu5": _s(x.iloc[i] / x.iloc[i - 5] - 1)}


def gecmis(kok: Path | None = None) -> dict:
    """23.12 sınamasının üç dönemi: {kod: {"TA": [[n, net bp], ...], "TAR": [...]}} (keşif, sınama-1, 40 dış hisse). Ölçülmeyen dönem null."""
    out = {k: {"TA": [], "TAR": []} for k in ADAY}
    for ad in ("kesif", "sinama1", "sinama2"):
        d = (_oku((kok or GECMIS) / f"{ad}.json") or {}).get("K") or {}
        for k in ADAY:
            for b in ("TA", "TAR"):
                z = (d.get(k) or {}).get(b) or {}
                out[k][b].append([z["n"], round(z["net_bp"])] if z.get("n") else None)
    return out


# ------------------------------------------------------------------ Klasik ekranın bağlamı (4x15 A9, B11, B13)
EKRAN_SEKTOR = {"Banka": "AKBNK GARAN HALKB ISCTR VAKBN YKBNK", "Holding": "ENKAI KCHOL SAHOL", "Otomotiv": "FROTO TOASO", "Havacılık": "PGSUS TAVHL THYAO",
                "Metal ve maden": "EREGL KRDMD TRALT TRMET", "Petrol ve kimya": "GUBRF PETKM SASA TUPRS", "Gıda ve market": "AEFES BIMAS MGROS",
                "Telekom": "TCELL TTKOM"}                   # birlesik_sinama.SEKTOR ölçüm içindir (dondu); burada tek hisselik gruplar "Sanayi ve diğer"de toplanır
EKRAN_GUN = 21


def ekran_eki(p: dict, gun: str, kodlar=None, takvim=None) -> dict:
    """gecmis20: BIST30 toplamı, son 21 gün, mn TL (bugünün netinin kaçıncı olduğunu site canlıdan sıralar) · sk: hissenin sektör adı ·
    bl: sıradaki bilanço [çeyrek, geçen yıl aynı çeyreğin açıklandığı gün]. Hepsi olgu; sinyal değil."""
    import bilanco_takvim as BT
    import evren
    B = [h for h in (kodlar or evren.liste(gun)) if h in p["S"]]
    tam = (p["top"][B].notna() & (p["top"][B] > 0)).sum(axis=1) >= max(1, len(B) - 2)       # iki hisseden çok eksik gün toplam sayılmaz
    N = {k: (p["net"][k][B].sum(axis=1)[tam] / 1e6).round(1).iloc[-EKRAN_GUN:] for k in ("MLB", "AKM")}
    ad = {h: k for k, v in EKRAN_SEKTOR.items() for h in v.split()}
    ceyrek, T = takvim or BT.oku(); bl = {}
    for h in B:
        t = T.get(h) or []; dolu = [i for i, x in enumerate(t) if x]
        i = dolu[-1] + 1 if dolu else None                                                    # açıklanmamış ilk çeyrek
        if i is None or i < 4 or not t[i - 4]:
            continue
        y, q = int(ceyrek[i - 4][:4]) + 1, ceyrek[i - 4][-1]
        bl[h] = [f"{q}Ç{y % 100:02d}", (dt.datetime.fromisoformat(t[i - 4]) + dt.timedelta(hours=3)).strftime("%Y-%m-%d")]
    return {"gecmis20": {"g": [str(d)[:10] for d in N["MLB"].index], **{k: v.tolist() for k, v in N.items()}},
            "sk": {h: ad.get(h, "Sanayi ve diğer") for h in B}, "bl": bl}


# ------------------------------------------------------------------ ileri kayıt
def kayit_oku(yol: Path | None = None) -> list[dict]:
    try:
        return [json.loads(s) for s in (yol or KAYIT).read_text(encoding="utf-8").splitlines() if s.strip()]
    except OSError:
        return []


def kaydet(gun: str, olay: dict, piy: dict, sayim: dict, yol: Path | None = None, simdi: dt.datetime | None = None) -> bool:
    """Gün daha önce yazıldıysa dokunmaz. Kayıt ancak sonraki seans açılmadan (gün + 1, 09:40) yazılabilir; geç kalan gün 'gec' damgası taşır ve puana girmez."""
    yol = yol or KAYIT
    if any(k["gun"] == gun for k in kayit_oku(yol)):
        return False
    s = simdi or dt.datetime.now(); son = dt.datetime.fromisoformat(gun) + dt.timedelta(days=1, hours=9, minutes=40)
    k = {"gun": gun, "uretim": s.isoformat(timespec="seconds"), "piyasa": piy, "sayim": sayim, "olay": olay}
    if s > son:
        k["gec"] = 1
    with yol.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(k, ensure_ascii=False, separators=(",", ":")) + "\n")
    return True


def olay_getirileri(p: dict, G: dict, kayitlar: list[dict], kod: str) -> list[dict]:
    """Kayıttaki olayların kapanmış getirileri. Aynı hissede (çiftte) açık işlem varken yeni sinyal sayılmaz; sonucu olmayan ayrı sayılır."""
    import birlesik_sinama as B
    _, yon, N = B.AD[kod]; gi = {str(d)[:10]: i for i, d in enumerate(p["D"])}; hi = {h: j for j, h in enumerate(p["S"])}; bos: dict = {}; out = []
    for k in sorted((k for k in kayitlar if not k.get("gec")), key=lambda k: k["gun"]):
        i = gi.get(k["gun"])
        if i is None:
            continue
        for o in (k["olay"].get(kod) or []):
            hs = tuple(o[:-1])
            if bos.get(hs, -1) > i or any(h not in hi for h in hs):
                continue
            bos[hs] = i + N
            v = [G[f"fz{N}"][i, hi[h]] for h in hs]; r = .5 * (v[0] - v[1]) if yon == 0 else yon * v[0]
            out.append({"gun": k["gun"], "h": "-".join(hs), "R": o[-1], "r": None if not np.isfinite(r) else float(r - (0 if yon < 0 else B.MAL))})
    return out


def canli_karne(p: dict, kayitlar: list[dict]) -> dict:
    """{kod: {gun, n, acik, ort_bp?}}. ort_bp yalnız HUKUM_GUN olaylı günden sonra ve mühürlü kartta olmayan birleşimde."""
    import birlesik_sinama as B
    if not kayitlar:
        return {k: {"gun": 0, "n": 0, "acik": 0} for k in ADAY}
    G = B.getiri(p, p["top"].notna().values & (p["top"] > 0).values); out = {}
    for k in ADAY:
        L = olay_getirileri(p, G, kayitlar, k); ok = [x for x in L if x["r"] is not None]; gun = len({x["gun"] for x in ok})
        z = {"gun": gun, "n": len(ok), "acik": len(L) - len(ok)}
        if gun >= HUKUM_GUN and k not in KARTTA:
            z["ort_bp"] = round(float(np.mean([x["r"] for x in ok])) * 1e4, 1); z["isabet"] = round(100 * float(np.mean([x["r"] > 0 for x in ok])))
        out[k] = z
    return out


# ------------------------------------------------------------------ üretim
def uret(gun: str, p: dict | None = None, kayit_yol: Path | None = None, yaz: bool = False, simdi: dt.datetime | None = None) -> dict:
    import birlesik_sinama as B
    p = p or B.paket("ana", son_gun=gun); D = [str(d)[:10] for d in p["D"]]
    if D[-1] != gun:
        raise ValueError(f"{gun} fiyatı yok (son gün {D[-1]})")
    i = len(D) - 1; t, a = B.teknik(p), B.akis(p); cf = B.ciftler(p["S"], t); K = B.kosullar(p, t, a, cf)
    nf, na = int(np.isfinite(t["c"][i]).sum()), int((a["var"][i] == 1).sum())
    if min(nf, na) < EN_AZ_HISSE:
        raise ValueError(f"{gun} eksik: fiyat {nf}, AKD {na} / {len(p['S'])} hisse")
    if str(p["xu_tam"].index.max())[:10] < gun:
        raise ValueError(f"{gun} XU030 yok")
    olay, piy, H = eslesme(p, K, cf, i), piyasa(t, p, i), hisse_satirlari(p, t, a, i)
    if yaz:
        kaydet(gun, olay, piy, {"fiyat": nf, "akd": na}, kayit_yol, simdi)
    for k, L in olay.items():
        for o in L:
            for h in o[:-1]:
                if h in H:
                    e = [k, o[-1]] + ([1 if h == o[0] else -1, o[1] if h == o[0] else o[0]] if k == "K14" else [])
                    H[h].setdefault("a", []).append(e)
    gc, cn = gecmis(), canli_karne(p, kayit_oku(kayit_yol))
    ad = {k: {"ad": B.AD[k][0], "yon": B.AD[k][1], "N": B.AD[k][2], "gecmis": gc[k], "canli": cn[k], **({"kart": KARTTA[k]} if k in KARTTA else {})} for k in ADAY}
    try:                                                     # kartı açık yeni fikirler (fikir_sina, 23.12): aynı şema, aynı panel satırı
        import fikir_sina
        for k, z in fikir_sina.ekran(p).items():
            for h in z.pop("hs"):
                if h in H: H[h].setdefault("a", []).append([k, 1])
            ad[k] = z
    except Exception as e:
        print("birlesik fikir HATA", type(e).__name__, str(e)[:160], file=sys.stderr)
    try:
        ek = ekran_eki(p, gun)
    except Exception as e:                                   # ekran bağlamı eksik kalsın, üç katman ve ileri kayıt durmasın
        ek = {}; print("birlesik ekran eki HATA", type(e).__name__, str(e)[:160], file=sys.stderr)
    return {"gun": gun, "uretim": (simdi or dt.datetime.now()).strftime("%Y-%m-%d %H:%M"), "evren": len(p["S"]), "piyasa": piy, "aday": ad, "h": H, **ek}


def yaz_json(d: dict, yol: Path | None = None) -> None:
    yol = yol or CIKTI; g = yol.with_suffix(".tmp"); g.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"); os.replace(g, yol)


def kart_yaz(gun: str, p: dict) -> str:
    """Yarının net AL/SAT kartları (akd30_kart, 24.12). Hata akşam çıktısını durdurmaz."""
    try:
        import akd30_kart
        return " | " + akd30_kart.aksam(gun, p)
    except Exception as e:  # noqa: BLE001
        return f" | kart HATA {type(e).__name__}: {str(e)[:120]}"


def aksam(gun: str) -> str:
    import birlesik_sinama as B
    p = B.paket("ana", son_gun=gun); d = uret(gun, p, yaz=True); yaz_json(d); n = {k: sum(1 for h in d["h"].values() for e in h.get("a", []) if e[0] == k) for k in ADAY}
    return f"{gun} {len(d['h'])} hisse, eşleşme " + " ".join(f"{k}:{v}" for k, v in n.items() if v) + kart_yaz(gun, p)


if __name__ == "__main__":
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
    arg = [x for x in sys.argv[1:] if not x.startswith("--")]
    g = arg[0] if arg else max(p.name for p in ANLIK.glob("20??-??-??"))
    if "--yaz" in sys.argv:
        print("birlesik", aksam(g))
    else:
        d = uret(g); print(json.dumps({k: v for k, v in d.items() if k != "h"}, ensure_ascii=False)[:1500])
        for h in ("ISCTR", "TAVHL", "TUPRS"): print(h, d["h"].get(h))
        print("eslesen", {h: x["a"] for h, x in d["h"].items() if x.get("a")}); print("bayt", len(json.dumps(d, ensure_ascii=False, separators=(",", ":"))))
