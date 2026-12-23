"""30 HISSE GUN ICI ALICI-SATICI ANALIZI (13.11.2026, Bilal: "alici satici dengesi ve dakika dakika AKD ciktina bak, 30 hisse detayli").
Her hisse icin bir gun (varsayilan son gun):
- fiyat yolu (acilis/kapanis/tepe/dip + saatleri), hacim TL
- gun sonu kurum dengesi: en buyuk 3 alici / 3 satici, secili 5 kurum grubu, perakende (SKY KVY TKY GNI), Midas (MDS)
- dakika dinamigi: 4 seans dilimi (fiyat + grup + perakende), kurum bazinda FIYAT YAPICI (es zamanli 5 dk korelasyon) ve ONCU (5 dk once akis -> sonraki 5 dk fiyat)
- gun karakteri etiketi (birikim / dagitim / perakende rallisi / perakende kaçisi / dengeli) + kapanis kurgusu (son 60 dk grup akisi, kapanis vs grup alis VWAP)
- gunun gun ici defter islemleri (v4 cikis)
KENDINI GELISTIRME TESTI (tum gunler): gun sonu ozellikleri -> ERTESI GUN getirisi (kesit sira korelasyonu, gun basina; t gun kumesiyle).
python gunici_hisse_analiz.py [--gun 2026-11-12] [--yaz]  -> veri/hisse_analiz_<gun>.json + _notlar/akd30/HISSE_ANALIZ_<gun>.md
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import firsat_dakika as fd  # noqa: E402
import firsat_gunici as gi  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
NOT = Path("C:/dev/_notlar/akd30")
PERAKENDE = ("SKY", "KVY", "TKY", "GNI")
# Adlar takas_radar.kurum_adi (Fintables araci_kurumlar) ile aynı; 23.12.2026'da 16 satır yanlıştı. Denetim: tests/test_firsat_gunici.py
AD = {"MLB": "BofA", "YKR": "Yapı Kredi", "GRM": "Garanti", "IYM": "İş Yat.", "AKM": "Ak Yat.", "TAC": "Tacirler", "YAT": "Yatırım Fin.",
      "FNY": "QNB", "MDS": "Midas", "TBY": "TEB", "VKY": "Vakıf Yat.", "DZY": "Deniz Yat.", "COL": "Kuzey", "GLB": "Global",
      "HLY": "Halk Yat.", "ZRY": "Ziraat Yat.", "OYY": "Oyak Yat.", "INF": "İnfo", "GDK": "Gedik", "A1C": "A1 Capital", "IYF": "İnfo",
      "HSY": "HSBC", "SKY": "Şeker", "KVY": "Kuveyt Türk", "TKY": "Turkish", "GNI": "ING", "ICT": "ICBC", "IKN": "İkon", "PHC": "Phillip",
      "ACA": "Acar", "MRS": "Marbaş", "ACP": "A1 Capital", "IAZ": "Invest AZ", "OMD": "Osmanlı", "EFG": "Burgan", "UNS": "Ünlü", "BLU": "Neo",
      "AYX": "Ahlatcı", "ATA": "Ata", "INM": "İntegral", "FBY": "Fiba", "AXM": "Aktif", "PIT": "Piramit", "ADY": "Anadolu", "AMK": "Alternatif",
      "GCM": "GCM", "DMD": "Destek", "ELP": "BtcTurk", "OYA": "Oyak", "MSA": "Meksa"}
DILIM = [(595, 720, "10:00-12:00"), (720, 840, "12:00-14:00"), (840, 960, "14:00-16:00"), (960, 1091, "16:00-18:10")]


def ad(k: str) -> str:
    return AD.get(k, k)


def ffill(a: np.ndarray) -> np.ndarray:
    a = np.asarray(a, float).copy()
    m = np.isnan(a)
    if m.all():
        return a
    idx = np.where(~m, np.arange(len(a)), 0); np.maximum.accumulate(idx, out=idx); a = a[idx]
    first = np.argmax(~m); a[:first] = a[first]
    return a


def saat(t: int) -> str:
    return f"{int(t) // 60:02d}:{int(t) % 60:02d}"


def izgara(T: np.ndarray, x: np.ndarray, adim: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """Duzensiz anlik goruntuyu 5 dk izgaraya (son deger) indirger."""
    g = np.arange(int(T[0]) - int(T[0]) % adim + adim, int(T[-1]) + 1, adim)
    j = np.searchsorted(T, g, side="right") - 1
    return g, x[np.clip(j, 0, None)]


def _kor(a, b) -> float | None:
    a, b = np.asarray(a, float), np.asarray(b, float)
    m = ~(np.isnan(a) | np.isnan(b))
    if m.sum() < 12 or a[m].std() == 0 or b[m].std() == 0:
        return None
    return float(np.corrcoef(a[m], b[m])[0, 1])


def hisse(h: str, v: dict, T: np.ndarray, defter: list[dict]) -> dict:
    fa = ffill(v["fiyat"]); hv = ffill(v["hacim"]); net = {k: np.nan_to_num(ffill(a)) for k, a in v["net"].items()}
    vol = float(hv[-1] - (hv[0] if not np.isnan(hv[0]) else 0)) or float(hv[-1])
    o, c = float(fa[0]), float(fa[-1]); ih, il = int(np.argmax(fa)), int(np.argmin(fa))
    son = {k: float(a[-1]) for k, a in net.items()}
    al = sorted([(k, x) for k, x in son.items() if x > 0], key=lambda z: -z[1])
    sa = sorted([(k, x) for k, x in son.items() if x < 0], key=lambda z: z[1])
    grup = sum(son.get(k, 0.0) for k in gi.KURUMLAR); per = sum(son.get(k, 0.0) for k in PERAKENDE)
    top5a = sum(x for _, x in al[:5]); top5s = -sum(x for _, x in sa[:5])
    denge = (top5a - top5s) / (top5a + top5s) if top5a + top5s > 0 else 0.0     # -1..+1: alis tarafi daha yogun mu
    yogun = (sum(x for _, x in al[:3]) / vol) if vol > 0 else 0.0                # en buyuk 3 alicinin hacim payi
    # dilimler
    dil = []
    for a, b, et in DILIM:
        m = np.where((T >= a) & (T < b))[0]
        if len(m) < 2:
            continue
        i0, i1 = m[0], m[-1]
        dv = hv[i1] - hv[i0]
        g = sum(net[k][i1] - net[k][i0] for k in gi.KURUMLAR if k in net); p = sum(net[k][i1] - net[k][i0] for k in PERAKENDE if k in net)
        dil.append({"dilim": et, "getiri": round((fa[i1] / fa[i0] - 1) * 100, 2), "grup_mn": round(g / 1e6, 1), "perakende_mn": round(p / 1e6, 1),
                    "grup_pay": round(g / dv * 100, 1) if dv > 0 else None})
    # fiyat yapici / oncu (5 dk izgara)
    g5, f5 = izgara(T, fa); _, h5 = izgara(T, hv)
    r5 = np.diff(np.log(f5)); dv5 = np.diff(h5); dv5[dv5 <= 0] = np.nan
    yapici, oncu = [], []
    for k in {k for k, _ in al[:6]} | {k for k, _ in sa[:6]} | set(gi.KURUMLAR) & set(net):
        _, n5 = izgara(T, net[k]); dn = np.diff(n5) / dv5
        ce = _kor(dn, r5); cl = _kor(dn[:-1], r5[1:])
        if ce is not None:
            yapici.append((k, round(ce, 2)))
        if cl is not None:
            oncu.append((k, round(cl, 2)))
    yapici.sort(key=lambda z: -abs(z[1])); oncu.sort(key=lambda z: -abs(z[1]))
    # kapanis kurgusu: son 60 dk
    j60 = int(np.searchsorted(T, T[-1] - 60))
    dv60 = hv[-1] - hv[j60]
    g60 = sum(net[k][-1] - net[k][j60] for k in gi.KURUMLAR if k in net)
    kd = gi.kurum_durum({"fiyat": fa, "hacim": hv, "net": v["net"]}, len(T) - 1)
    avw = kd.get("alis_vwap") if kd else None
    ret = (c / o - 1) * 100
    # karakter
    if grup > 0 and per < 0 and ret > 0.3:
        kar = "KURUM BİRİKİMİ (fiyat yukarı, perakende satıyor)"
    elif grup < 0 and per > 0 and ret < -0.3:
        kar = "KURUM DAĞITIMI (fiyat aşağı, perakende topluyor)"
    elif grup < 0 and per > 0 and ret > 0.3:
        kar = "PERAKENDE RALLİSİ (kurumlar satarak çıkıyor)"
    elif grup > 0 and per < 0 and ret < -0.3:
        kar = "DİPTE KURUM TOPLAMA (fiyat düştü, kurum aldı)"
    elif abs(ret) <= 0.3:
        kar = "DENGELİ / YATAY"
    else:
        kar = "KARIŞIK (" + ("yükseliş" if ret > 0 else "düşüş") + ", taraflar aynı yönde)"
    dl = [r for r in defter if r.get("h") == h]
    return {"h": h, "acilis": o, "kapanis": c, "getiri": round(ret, 2), "tepe": float(fa[ih]), "tepe_saat": saat(T[ih]), "dip": float(fa[il]), "dip_saat": saat(T[il]),
            "aralik": round((fa[ih] / fa[il] - 1) * 100, 2), "hacim_mn": round(vol / 1e6, 0),
            "alici": [(ad(k), round(x / 1e6, 1)) for k, x in al[:3]], "satici": [(ad(k), round(x / 1e6, 1)) for k, x in sa[:3]],
            "denge": round(denge, 2), "yogun3": round(yogun * 100, 1), "grup_mn": round(grup / 1e6, 1), "grup_pay": round(grup / vol * 100, 1) if vol else None,
            "perakende_mn": round(per / 1e6, 1), "midas_mn": round(son.get("MDS", 0.0) / 1e6, 1),
            "dilim": dil, "fiyat_yapici": [(ad(k), x) for k, x in yapici[:3]], "oncu": [(ad(k), x) for k, x in oncu[:3]],
            "son60_grup_pay": round(g60 / dv60 * 100, 1) if dv60 > 0 else None, "kapanis_vs_grup_alis": round((c / avw - 1) * 100, 2) if avw else None,
            "karakter": kar, "defter_n": len(dl), "defter_bp": round(sum(r.get("getiri_bp") or 0 for r in dl), 1),
            "defter": [(r.get("saat"), r.get("tur"), r.get("getiri_bp")) for r in dl]}


def ozellik(T, D) -> dict:
    """Ertesi gun testi icin gun sonu ozellikleri + kapanis."""
    out = {}
    for h, v in D.items():
        fa = ffill(v["fiyat"]); hv = ffill(v["hacim"]); net = {k: np.nan_to_num(ffill(a)) for k, a in v["net"].items()}
        vol = hv[-1]
        if not vol or np.isnan(fa[-1]):
            continue
        j60 = int(np.searchsorted(T, T[-1] - 60)); dv60 = hv[-1] - hv[j60]
        g = sum(net[k][-1] for k in gi.KURUMLAR if k in net); p = sum(net[k][-1] for k in PERAKENDE if k in net)
        g60 = sum(net[k][-1] - net[k][j60] for k in gi.KURUMLAR if k in net)
        mls = net["MLB"][-1] if "MLB" in net else 0.0
        out[h] = {"grup": g / vol, "perakende": p / vol, "grup60": g60 / dv60 if dv60 > 0 else 0.0, "bofa": mls / vol,
                  "gun_getiri": fa[-1] / fa[0] - 1, "kapanis": float(fa[-1]), "acilis": float(fa[0])}
    return out


def _sira_kor(x, y) -> float | None:
    x, y = np.asarray(x, float), np.asarray(y, float)
    if len(x) < 8:
        return None
    rx, ry = x.argsort().argsort(), y.argsort().argsort()
    return float(np.corrcoef(rx, ry)[0, 1])


def ertesi_gun_testi(gunler: list[str]) -> dict:
    F = {}
    for g in gunler:
        try:
            T, D = fd.gun_yukle(g)
        except Exception:
            continue
        if len(D) >= 10:
            F[g] = ozellik(T, D)
    gs = sorted(F)
    sonuc = {}
    for f in ("grup", "perakende", "grup60", "bofa", "gun_getiri"):
        for hedef in ("gece", "ertesi_gun", "ertesi_tam"):
            ks = []
            for a, b in zip(gs, gs[1:]):
                ortak = [h for h in F[a] if h in F[b]]
                x = [F[a][h][f] for h in ortak]
                if hedef == "gece":       # kapanis -> ertesi acilis (ilk dakika)
                    y = [F[b][h]["acilis"] / F[a][h]["kapanis"] - 1 for h in ortak]
                elif hedef == "ertesi_gun":   # ertesi gun acilis -> kapanis (gun ici)
                    y = [F[b][h]["kapanis"] / F[b][h]["acilis"] - 1 for h in ortak]
                else:
                    y = [F[b][h]["kapanis"] / F[a][h]["kapanis"] - 1 for h in ortak]
                k = _sira_kor(x, y)
                if k is not None:
                    ks.append(k)
            if len(ks) >= 4:
                a_ = np.array(ks)
                sonuc[f"{f}->{hedef}"] = {"ort_kor": round(float(a_.mean()), 3), "t": round(float(a_.mean() / (a_.std(ddof=1) / np.sqrt(len(a_)))), 2) if a_.std(ddof=1) > 0 else None,
                                          "arti_gun": f"{int((a_ > 0).sum())}/{len(a_)}", "n_gun": len(a_)}
    return {"gunler": gs, "test": sonuc,
            "not": "Kesit sira korelasyonu (30 hisse) gun basina; t = gunler arasi. Coklu test: 15 karsilastirma -> |t|>=3 ve arti_gun tutarli degilse kenar sayilmaz."}


GOLGE_ERTESI = AKD / "veri/ertesi_gun_golge.jsonl"


def ertesi_liste(gun: str, T, D) -> dict:
    """GOLGE (13.11): gun sonu skor = sira(grup net/hacim) - sira(perakende net/hacim). On hipotez: perakende akisi ters (gun ici 8/8, ertesi gun t-2,7 1/8 artı);
    canli kural DEGIL. Ust 5 / alt 5 ertesi gun puanlanir (ust-alt farki, acilis->kapanis ve kapanis->kapanis)."""
    F = ozellik(T, D); hs = sorted(F)
    if len(hs) < 10:
        return {}
    g = np.array([F[h]["grup"] for h in hs]); p = np.array([F[h]["perakende"] for h in hs])
    s = g.argsort().argsort() - p.argsort().argsort()
    o = np.argsort(-s)
    return {"gun": gun, "ust": [hs[i] for i in o[:5]], "alt": [hs[i] for i in o[-5:]], "kapanis": {h: F[h]["kapanis"] for h in hs}}


def ertesi_puanla() -> list[dict]:
    """Kayitli listeleri, ertesi gun verisi varsa puanlar (gun basina ust-alt farki bp)."""
    if not GOLGE_ERTESI.exists():
        return []
    gl = fd.gunler(); out = []
    for satir in GOLGE_ERTESI.read_text(encoding="utf-8").splitlines():
        r = json.loads(satir)
        if r["gun"] not in gl or gl.index(r["gun"]) + 1 >= len(gl):
            continue
        b = gl[gl.index(r["gun"]) + 1]
        T, D = fd.gun_yukle(b); F = ozellik(T, D)
        def ort(ls, kk):
            x = [(F[h]["kapanis"] / (F[h]["acilis"] if kk == "gun" else r["kapanis"][h]) - 1) * 1e4 for h in ls if h in F and h in r["kapanis"]]
            return float(np.mean(x)) if x else None
        u, a_ = ort(r["ust"], "gun"), ort(r["alt"], "gun"); u2, a2 = ort(r["ust"], "tam"), ort(r["alt"], "tam")
        out.append({"gun": r["gun"], "ertesi": b, "gun_ici_fark_bp": None if u is None or a_ is None else round(u - a_, 1),
                    "tam_fark_bp": None if u2 is None or a2 is None else round(u2 - a2, 1)})
    return out


def md(gun: str, H: list[dict], test: dict, defter_oz: dict) -> str:
    L = [f"# 30 hisse gün içi alıcı-satıcı analizi · {gun}", ""]
    up = sum(1 for r in H if r["getiri"] > 0)
    L += [f"Yükselen {up}/{len(H)} · grup (BofA, YKR, Deniz, Ak, İş) net toplam {sum(r['grup_mn'] for r in H):+.0f} mn TL · perakende {sum(r['perakende_mn'] for r in H):+.0f} mn TL", ""]
    L += ["| Hisse | Gün % | Aralık % | Hacim mn | Denge | Grup mn (% hacim) | Perakende mn | Karakter | Defter |", "|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(H, key=lambda r: -r["getiri"]):
        L.append(f"| {r['h']} | {r['getiri']:+.2f} | {r['aralik']:.2f} | {r['hacim_mn']:.0f} | {r['denge']:+.2f} | {r['grup_mn']:+.1f} ({r['grup_pay']:+.1f}) | {r['perakende_mn']:+.1f} | {r['karakter']} | {r['defter_n']} / {r['defter_bp']:+.0f}bp |")
    L += ["", "## Hisse ayrıntısı", ""]
    for r in sorted(H, key=lambda r: r["h"]):
        al = ", ".join(f"{k} {x:+.1f}" for k, x in r["alici"]); sa = ", ".join(f"{k} {x:+.1f}" for k, x in r["satici"])
        dl = " · ".join(f"{d['dilim']} {d['getiri']:+.2f}% grup {d['grup_mn']:+.1f} per {d['perakende_mn']:+.1f}" for d in r["dilim"])
        fy = ", ".join(f"{k} {x:+.2f}" for k, x in r["fiyat_yapici"]); on = ", ".join(f"{k} {x:+.2f}" for k, x in r["oncu"])
        L += [f"### {r['h']} {r['getiri']:+.2f}% · {r['karakter']}",
              f"- Fiyat {r['acilis']:g} → {r['kapanis']:g} · tepe {r['tepe']:g} ({r['tepe_saat']}) · dip {r['dip']:g} ({r['dip_saat']}) · hacim {r['hacim_mn']:.0f} mn",
              f"- Alıcılar: {al} · Satıcılar: {sa} (mn TL) · denge {r['denge']:+.2f} · ilk 3 alıcı hacmin %{r['yogun3']}",
              f"- Dilimler: {dl}",
              f"- Fiyatı yapan (5 dk eş zamanlı kor.): {fy or '-'} · Öncü (5 dk önce): {on or '-'}",
              f"- Kapanış kurgusu: son 60 dk grup akışı %{r['son60_grup_pay']} hacim · kapanış grup alış ort.'na göre %{r['kapanis_vs_grup_alis']}",
              f"- Defter: {r['defter_n']} işlem {r['defter_bp']:+.0f} bp " + (" ".join(f"[{s} {t} {b:+.0f}]" for s, t, b in r["defter"] if b is not None)), ""]
    L += ["## Kendini geliştirme testi: gün sonu akış → ertesi gün", "", "| Özellik → hedef | Ort. sıra kor. | t (gün) | Artı gün |", "|---|---|---|---|"]
    for k, x in sorted(test["test"].items(), key=lambda z: -abs(z[1]["t"] or 0)):
        L.append(f"| {k} | {x['ort_kor']:+.3f} | {x['t']} | {x['arti_gun']} |")
    L += ["", test["not"], "", f"Defter özeti: {json.dumps(defter_oz, ensure_ascii=False)}", "", "Eğitim amaçlıdır, yatırım tavsiyesi değildir."]
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(); ap.add_argument("--gun"); ap.add_argument("--yaz", action="store_true"); a = ap.parse_args(argv)
    gl = fd.gunler(); gun = a.gun or gl[-1]
    T, D = fd.gun_yukle(gun)
    fj = Path("C:/dev/takas-analiz/data/raw/akd30_pano/firsat.json")
    defter, doz = [], {}
    try:
        df = json.loads(fj.read_text(encoding="utf-8"))["gunici"]["defter"]
        if df.get("gun") == gun:
            defter, doz = df.get("satir", []), df.get("ozet", {})
    except Exception:
        pass
    H = [hisse(h, v, T, defter) for h, v in sorted(D.items())]
    test = ertesi_gun_testi(gl[: gl.index(gun) + 1])
    el = ertesi_liste(gun, T, D)
    out = {"gun": gun, "hisse": H, "ertesi_gun_testi": test, "defter_ozet": doz, "golge_ertesi": el}
    txt = md(gun, H, test, doz)
    if el:
        txt = txt.replace("\nEğitim amaçlıdır", f"\nGÖLGE ertesi gün listesi (kural değil, yarın puanlanır): üst {', '.join(el['ust'])} · alt {', '.join(el['alt'])}\n\nEğitim amaçlıdır")
    if a.yaz:
        if el:
            eski = GOLGE_ERTESI.read_text(encoding="utf-8").splitlines() if GOLGE_ERTESI.exists() else []
            eski = [s for s in eski if json.loads(s)["gun"] != gun] + [json.dumps(el, ensure_ascii=False)]
            GOLGE_ERTESI.write_text("\n".join(eski) + "\n", encoding="utf-8")
        out["golge_ertesi_karne"] = ertesi_puanla()
        (AKD / f"veri/hisse_analiz_{gun}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        (NOT / f"HISSE_ANALIZ_{gun}.md").write_text(txt, encoding="utf-8")
    print(txt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
