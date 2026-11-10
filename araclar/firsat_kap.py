"""FIRSAT KAP: sik gelen KAP ozel durum aciklamalari (ODA) icin tur bazli olay calismasi (gunluk veri; 10.11.2026).
Girdi veri/kap_ham.jsonl (Fintables dokuman aramasindan; satir: id, t_utc, kod, tur_sorgu, baslik, ozet). Tur = baslik/ozet anahtar kelimesi (siniflandir).
Her tur x zamanlama (seans_disi / seans_ici) icin pencereler firsat_yon ile ayni: gap, ic (yalniz seans disi), sonra (+5g), XU100'e gore fazla getiri;
baz = ayni hisselerin rastgele gunleri, plasebo = olay gunu +-12..40 kaydirma; gun-kumeli t. Hukum kapisi: n>=15, plasebo p<0.05, gun-kumeli |t|>=2,
maliyet 0.2% dusunce de ayni isaret ve >=2/3 uc ay ayni yonde. Gecmeyen = 'ipucu' / 'yok'. gap penceresi acilista olusur: gecse bile islem yapilamaz (yalniz bilgi); cagri yalniz ic / sonra penceresinden.
python firsat_kap.py [--yaz]  -> veri/firsat_kap.json
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import firsat_gunluk as fg  # noqa: E402
import firsat_yon as fy  # noqa: E402

AKD = Path(__file__).resolve().parents[1]
HAM = AKD / "veri/kap_ham.jsonl"
CIKTI = AKD / "veri/firsat_kap.json"
TURLER = [  # (ad, desen) ilk eslesen; sira onemli
    ("geri_alim", r"geri al[iı]m|payların geri|paylarının geri"),
    ("icerden_pay", r"pay alım satım bildirimi|toptan alış satış"),
    ("duran_varlik", r"finansal duran varlık"),
    ("sozlesme_is", r"yeni iş ilişki|sözleşme imzal|ihale|sipariş|iş ilişkisi"),
    ("sermaye", r"bedelsiz|bedelli|sermaye art[ıi]r|sermaye azalt"),
    ("temettu", r"kar payı|temettü|kâr payı"),
    ("hukuk", r"dava|ceza|soruşturma|idari para|rekabet kurulu|vergi inceleme"),
    ("ortaklik", r"pay satış|devral|birleşme|bölünme|iştirak|satın alma|pay devri|ortaklık"),
]
MIN_N = 15


def siniflandir(baslik: str, ozet: str) -> str | None:
    m = f"{baslik} {ozet}".replace("İ", "i").replace("I", "ı").lower()
    for ad, d in TURLER:
        if re.search(d, m):
            return ad
    return None


def olaylar(P: dict, ham: list[dict]) -> pd.DataFrame:
    C, O = P["kapanis"], P["acilis"]
    rows, goruldu = [], set()
    for r in ham:
        kodlar = [k.strip() for k in str(r["kod"]).split(",") if k.strip() in C.columns]
        if r["id"] in goruldu or len(kodlar) != 1:
            continue
        goruldu.add(r["id"])
        r = {**r, "kod": kodlar[0]}
        tur = siniflandir(r.get("baslik", ""), r.get("ozet", ""))
        if not tur:
            continue
        z = pd.Timestamp(r["t_utc"]).tz_localize(None) + pd.Timedelta(hours=3) if pd.Timestamp(r["t_utc"]).tzinfo is None else pd.Timestamp(r["t_utc"]).tz_convert(None) + pd.Timedelta(hours=3)
        saat = z.hour * 60 + z.minute
        ici = 10 * 60 <= saat <= 17 * 60 + 55
        g = fg.tepki_gunu(z, C.index)
        if g is None or g not in C.index:
            continue
        i = C.index.get_loc(g)
        w = fy.pencereler(C, O, r["kod"], i)
        if not w:
            continue
        rows.append({"hisse": r["kod"], "tur": tur, "zaman": "seans_ici" if ici else "seans_disi", "gun": str(g.date()), "i": int(i), **w})
    return pd.DataFrame(rows)


def grup_calisma(P: dict, d: pd.DataFrame, pencereler: tuple) -> dict:
    baz, p = fy.baz_ve_plasebo(P, d, b=600)
    out = {"n": int(len(d)), "gun_sayisi": int(d.gun.nunique()), "pencere": {}}
    ceyrek = pd.to_datetime(d.gun).dt.to_period("Q").astype(str)
    for k in pencereler:
        ort = float(d[k].mean())
        gun_ort = d.groupby("gun")[k].mean()
        t = float(gun_ort.mean() / (gun_ort.std() / np.sqrt(len(gun_ort)))) if len(gun_ort) > 3 and gun_ort.std() > 0 else None
        fark = ort - baz[k]
        isaret = np.sign(fark)
        cm = d.assign(q=ceyrek).groupby("q")[k].mean()
        tutan = int(((cm - baz[k]) * isaret > 0).sum())
        net = abs(fark) - fy.MALIYET
        gecti = bool(len(d) >= MIN_N and p[k] is not None and p[k] < 0.05 and t is not None and abs(t) >= 2 and net > 0 and tutan >= max(2, int(np.ceil(len(cm) * 2 / 3))))
        out["pencere"][k] = {"ort": fy._r(ort), "baz": baz[k], "fark": fy._r(fark), "t_gun_kume": fy._r(t, 2), "plasebo_p": p[k], "ceyrek_tutan": f"{tutan}/{len(cm)}",
                              "yon": "uzun" if fark > 0 else "kisa", "net_maliyet_sonrasi": fy._r(net), "hukum": ("FIYATLANIR (acilista; islem yapilamaz)" if k == "gap" else "CAGRI ADAYI") if gecti else ("ipucu" if len(d) >= MIN_N and p[k] is not None and p[k] < 0.10 else "yok")}
    return out


def calis(P: dict, ham: list[dict]) -> dict:
    d = olaylar(P, ham)
    if d.empty:
        return {"olay": 0, "gruplar": {}}
    out = {"olay": int(len(d)), "gruplar": {}}
    for (tur, zam), g in d.groupby(["tur", "zaman"]):
        if len(g) < MIN_N:
            out["gruplar"][f"{tur}|{zam}"] = {"n": int(len(g)), "hukum": "az veri"}
            continue
        pen = ("gap", "ic", "sonra") if zam == "seans_disi" else ("sonra",)
        out["gruplar"][f"{tur}|{zam}"] = grup_calisma(P, g.reset_index(drop=True), pen)
    return out


def main(argv=None) -> int:
    arg = list(argv if argv is not None else sys.argv[1:])
    ham = [json.loads(s) for s in HAM.read_text(encoding="utf-8").splitlines() if s.strip()] if HAM.exists() else []
    r = calis(fg.fiyat_yukle(), ham)
    r["ham"] = len(ham)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    if "--yaz" in arg:
        CIKTI.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
