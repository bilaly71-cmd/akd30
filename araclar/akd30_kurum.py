"""AKD30 kurum profili (A1, 03.11.2026): günlük AKD geçmişinden kurum×hisse davranış etiketleri. LLM yok, kurallı.

Girdi : data/store/akd.csv (tarih,hisse,kurum,net_lot,maliyet,islem_lot,islem_tl), data/store/evren_ohlcv.csv (getiri ölçümü).
Çıktı : data/raw/akd30_pano/kurum_profil.json (yalnız yerel; POST'a girmez). Şema: _notlar/akd30/akd30_dunya/SOZLESME.md.

Ölçüler (hisse-gün):
  hacim_tl = Σ islem_tl / 2 (her işlemin alıcısı ve satıcısı ayrı satır; ohlcv hacim_tl ile oran medyanı 2,00).
  net_tl   = net_lot × maliyet; maliyet hisse-gün VWAP'ının [0,8; 1,25] dışındaysa VWAP (maliyet uçlarda bozuk: %1 dilim 0,14×).
  pay      = net_tl / hacim_tl.
1. Vurguncu (Tayvan 隔日沖): T günü yüklü alım (pay ≥ %5 VE net ≥ 10 mn TL) ve T+1'de ya da T+1..T+2 birikimli (takvim
   günleri, hissenin verisi olan günler) bu lotun ≥ %70'ini net satış = olay (T+2'de yeniden alım olayı silmez). Etiket: yüklü gün k ≥ 3, olay n ≥ 3, oran ≥ %40 ve tek yanlı binom
   p < 0,05 (taban oran = tüm havuzun olay oranı). Simetrik taraf `geri_alim`: yüklü satış → T+1..T+2'de ≥ %70 geri alım.
2. Yüzdelik (COT index): kurum×hisse net_tl'nin aktif günlerdeki (net_lot ≠ 0) dağılımı, n ≥ 40 → p5..p95.
   Dikkat: dağılım GÜN SONU netlerinden; gün içi canlı net erken saatte doğal olarak daha küçüktür.
3. Sınıf (Stockbit Bandarmology): hissenin son W (5/10) verili gününde kurum net toplamları; skor = (ilk N alıcı net −
   ilk N satıcı |net|) / pencere hacmi. Ana N = 5; N=3/5/10 etiket yönü uyumu `uyum`. Eşikler havuz dağılımından (yüzdelik).
4. Blok/virman adayı: aynı gün tek kurum |pay| ≥ %30 ve karşı yönde tek kurumun |net_lot|'u ±%10 içinde. Vurguncu ve sınıf
   hesabında varsayılan dışlanır (o iki bacağın o günkü neti 0 sayılır).
Çağrı: akd30_kurum.guncelle() canlı döngünün ilk turunda (hata fırlatmaz, tek satır). Elle:
  python araclar/akd30_kurum.py [--zorla] [--yazdir HISSE] [--kalibre]
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
import time
from pathlib import Path


AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
AKD_CSV = KOK / "data/store/akd.csv"
OHLCV_CSV = KOK / "data/store/evren_ohlcv.csv"
PROFIL_JSON = KOK / "data/raw/akd30_pano/kurum_profil.json"

# Vurguncu
YUKLU_PAY, YUKLU_TL, SATIS_ORAN, ILERI_GUN = 0.05, 10e6, 0.70, 2
ETIKET_N, ETIKET_ORAN, ETIKET_P = 3, 0.40, 0.05
KURUM_MIN_K = 20                       # kurum düzeyi etiket için en az yüklü gün
# Yüzdelik
YUZDE_NOKTA = (5, 10, 25, 50, 75, 90, 95)
YUZDE_MIN_N = 40
# Sınıf
PENCERELER = (5, 10)
TOP_N, TOP_SECENEK = 5, (3, 5, 10)
SINIF_YUZDE = (10, 30, 70, 90)         # BigDist < p10 ≤ Dist < p30 ≤ Notr ≤ p70 < Acc ≤ p90 < BigAcc
# Blok
BLOK_PAY, BLOK_ESIT, BLOK_GUN, BLOK_TL = 0.30, 0.10, 20, 5e6   # BLOK_TL: küçük tahtada 1-2 mn TL gürültüsü (RALYH) blok sayılmasın
SICRAMA = 0.25                         # |günlük getiri| > %25 → sermaye işlemi şüphesi, getiri ölçümünden dışla
def _sozlesme_bp(yedek: float = 20.0) -> float:
    """16.12 (W5 bağlama 7): gidiş-dönüş maliyet tabanı = veri/islem_maliyet.json `stres_bp` en büyüğü (bugün 20 bp,
    sözleşmenin stres satırı). Yeni anahtar yok; dosya yok/bozuk/boş liste → eski elle sabit 20 bp."""
    try:
        v = float(max(json.loads((AKD / "veri/islem_maliyet.json").read_text(encoding="utf-8"))["stres_bp"]))
        return v if 0 < v < 1e4 else yedek
    except Exception:  # noqa: BLE001
        return yedek


MALIYET_GD = _sozlesme_bp() / 1e4      # gidiş-dönüş maliyet varsayımı (0,002 = 20 bp, sözleşmeden; okunamazsa 20)

_ONBELLEK: dict = {"imza": None, "veri": None}


def _np_pd():
    """pandas/numpy yalnız üretimde yüklenir: profil()/vurguncu_mu()/yuzdelik_al() saf json + stdlib (import hızlı)."""
    import numpy as np
    import pandas as pd
    return np, pd


def _oku(yol: Path):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _yaz(yol: Path, d) -> int:
    yol.parent.mkdir(parents=True, exist_ok=True)
    m = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    gecici = yol.with_suffix(".tmp")   # canlı döngü arka planda üretirken okuyan yarım dosya görmesin
    gecici.write_text(m, encoding="utf-8")
    gecici.replace(yol)
    return len(m.encode("utf-8"))


def _anahtar(hisse: str, kurum: str) -> str:
    return f"{hisse}|{kurum}"


# ---------------------------------------------------------------- veri
def hazirla(a: pd.DataFrame) -> pd.DataFrame:
    """akd satırlarına hacim_tl, vw, net_tl, pay ve takvim sırası `i` ekler (takvim = tüm tarihlerin birleşimi)."""
    np, pd = _np_pd()
    a = a.copy()
    a["tarih"] = a["tarih"].astype(str)
    for k in ("hisse", "kurum"):                     # kategori: groupby/merge string çarpanlarına takılmasın (hız)
        if not isinstance(a[k].dtype, pd.CategoricalDtype):
            a[k] = a[k].astype(str).astype("category")
    for k in ("net_lot", "islem_lot", "islem_tl"):
        a[k] = pd.to_numeric(a[k], errors="coerce").fillna(0.0)
    a["maliyet"] = pd.to_numeric(a["maliyet"], errors="coerce")
    kod, tekil = pd.factorize(a["tarih"])
    sira = np.empty(len(tekil), dtype=int)
    sira[np.argsort(np.asarray(tekil, dtype=object))] = np.arange(len(tekil))
    a["i"] = sira[kod]
    g = a.groupby(["i", "hisse"], observed=True).agg(_il=("islem_lot", "sum"), _it=("islem_tl", "sum"))
    g["hacim_tl"] = g["_it"] / 2.0
    g["vw"] = np.where(g["_il"] > 0, g["_it"] / g["_il"].where(g["_il"] > 0, 1), np.nan)
    a = a.join(g[["hacim_tl", "vw"]], on=["i", "hisse"])
    oran = a["maliyet"] / a["vw"]
    fiy = np.where((oran > 0.8) & (oran < 1.25), a["maliyet"], a["vw"])
    a["net_tl"] = np.nan_to_num(a["net_lot"].to_numpy() * fiy)
    a["pay"] = np.where(a["hacim_tl"] > 0, a["net_tl"] / a["hacim_tl"].where(a["hacim_tl"] > 0, 1), 0.0)
    return a


def oku_akd(yol: Path = AKD_CSV) -> pd.DataFrame:
    np, pd = _np_pd()
    return hazirla(pd.read_csv(yol, dtype={"tarih": str, "hisse": "category", "kurum": "category"}))


# ---------------------------------------------------------------- blok
def blok_bul(a: pd.DataFrame, pay: float = BLOK_PAY, esit: float = BLOK_ESIT) -> pd.DataFrame:
    """Aynı gün: |pay| ≥ eşik olan kurum + karşı yönde |net_lot| ±esit içinde tek kurum → blok/virman adayı.
    Bir kurum aynı hisse-günde tek çiftte yer alır (en yakın lot eşleşmesi önce)."""
    np, pd = _np_pd()
    kolon = ["tarih", "hisse", "alici", "satici", "lot", "tl", "i"]
    buyuk = a.loc[(a["pay"].abs() >= pay) & (a["net_tl"].abs() >= BLOK_TL), ["tarih", "hisse", "kurum", "net_lot", "net_tl", "i"]]
    if buyuk.empty:
        return pd.DataFrame(columns=kolon)
    m = buyuk.merge(a.loc[a["net_lot"] != 0, ["i", "hisse", "kurum", "net_lot", "net_tl"]], on=["i", "hisse"], suffixes=("", "_k"))
    m = m[(np.sign(m["net_lot"]) == -np.sign(m["net_lot_k"])) & (m["kurum"].astype(str) != m["kurum_k"].astype(str))]
    m = m.assign(fark=(m["net_lot_k"].abs() - m["net_lot"].abs()).abs() / m["net_lot"].abs())
    m = m[m["fark"] <= esit]
    if m.empty:
        return pd.DataFrame(columns=kolon)
    al = m["net_lot"] > 0
    ku, kk = m["kurum"].astype(str), m["kurum_k"].astype(str)
    m = m.assign(hisse=m["hisse"].astype(str), alici=np.where(al, ku, kk), satici=np.where(al, kk, ku),
                 lot=np.where(al, m["net_lot"], m["net_lot_k"]).__abs__().round(),
                 tl=np.where(al, m["net_tl"], m["net_tl_k"]).__abs__().round())
    m = m.sort_values("fark").drop_duplicates(["tarih", "hisse", "alici"]).drop_duplicates(["tarih", "hisse", "satici"])
    m["lot"], m["tl"] = m["lot"].astype("int64"), m["tl"].astype("int64")
    return m[kolon].reset_index(drop=True)


def blok_disla(a: pd.DataFrame, blok: pd.DataFrame) -> pd.DataFrame:
    """Blok bacaklarının o günkü netini 0 yapar (vurguncu ve sınıf hesabını bozmasın)."""
    np, pd = _np_pd()
    if blok is None or blok.empty:
        return a
    aday = np.flatnonzero(a["i"].isin(set(blok["i"])).to_numpy())     # yalnız blok günleri taranır (hız)
    alt = a.iloc[aday]
    bacak = pd.MultiIndex.from_arrays([np.r_[blok["i"], blok["i"]].astype(int), np.r_[blok["hisse"], blok["hisse"]].astype(str),
                                       np.r_[blok["alici"], blok["satici"]].astype(str)])
    m = pd.MultiIndex.from_arrays([alt["i"].to_numpy(), alt["hisse"].astype(str).to_numpy(), alt["kurum"].astype(str).to_numpy()]).isin(bacak)
    a = a.copy()
    for k in ("net_lot", "net_tl", "pay"):
        v = a[k].to_numpy(copy=True)
        v[aday[m]] = 0.0
        a[k] = v
    return a


# ---------------------------------------------------------------- 1. vurguncu
def vurguncu_olaylar(a: pd.DataFrame, yon: int = 1, pay: float = YUKLU_PAY, tl: float = YUKLU_TL,
                     oran: float = SATIS_ORAN, ileri: int = ILERI_GUN) -> pd.DataFrame:
    """yon=+1: yüklü alım → T+1..T+ileri net satış ≥ oran (vurguncu). yon=−1: yüklü satış → geri alım.
    T+1'de hissenin verisi yoksa gün sayılmaz (yarım gözlem yok). Dönüş: hisse,kurum,tarih,i,net_lot,ileri_net,olay."""
    np, pd = _np_pd()
    s = a[(yon * a["net_lot"] > 0) & (yon * a["pay"] >= pay) & (yon * a["net_tl"] >= tl)]
    kolon = ["hisse", "kurum", "tarih", "i", "net_lot", "ileri_net", "olay"]
    if s.empty:
        return pd.DataFrame(columns=kolon)
    hg = pd.MultiIndex.from_arrays([a["hisse"], a["i"]]).unique()
    net = a.groupby(["hisse", "kurum", "i"], observed=True)["net_lot"].sum()
    h, k, i = s["hisse"].to_numpy(), s["kurum"].to_numpy(), s["i"].to_numpy()
    var1 = pd.MultiIndex.from_arrays([h, i + 1]).isin(hg)
    nx = np.zeros(len(s))
    en = np.full(len(s), -np.inf)                                     # birikimli ters yön (T+1 ya da T+1..T+2) en çoğu
    for g in range(1, ileri + 1):
        var = pd.MultiIndex.from_arrays([h, i + g]).isin(hg)
        deger = net.reindex(pd.MultiIndex.from_arrays([h, k, i + g])).fillna(0.0).to_numpy()
        nx += np.where(var, deger, 0.0)
        en = np.maximum(en, -yon * nx)
    nl = s["net_lot"].to_numpy()
    out = pd.DataFrame({"hisse": h, "kurum": k, "tarih": s["tarih"].to_numpy(), "i": i.astype(int), "net_lot": nl,
                        "ileri_net": nx, "olay": en >= oran * yon * nl})
    return out[var1].reset_index(drop=True)


def binom_ust(n: int, k: int, p: float) -> float:
    """P(X ≥ n | k deneme, p) tek yanlı binom kuyruğu (scipy yok)."""
    if n <= 0:
        return 1.0
    if n > k or p <= 0:
        return 0.0
    if p >= 1:
        return 1.0
    # 15.12.2026: log uzayında (math.comb büyük k'de float'a sığmıyordu → OverflowError, profil 02.12'den beri bayattı)
    lp, lq, lk = math.log(p), math.log1p(-p), math.lgamma(k + 1)
    lt = [lk - math.lgamma(j + 1) - math.lgamma(k - j + 1) + j * lp + (k - j) * lq for j in range(n, k + 1)]
    m = max(lt)
    return float(min(1.0, math.exp(m) * sum(math.exp(x - m) for x in lt)))


def vurguncu_ozet(ol: pd.DataFrame, n_min: int = ETIKET_N, oran_min: float = ETIKET_ORAN, p_max: float = ETIKET_P) -> tuple[dict, dict, float]:
    """(çift etiketleri, kurum etiketleri, taban oran). Yalnız etiketi geçenler yazılır (JSON küçük kalır)."""
    np, pd = _np_pd()
    if ol.empty:
        return {}, {}, 0.0
    taban = float(ol["olay"].mean())
    ol = ol.assign(hisse=ol["hisse"].astype(str), kurum=ol["kurum"].astype(str),
                   son=np.where(ol["olay"], ol["tarih"].astype(str), ""))
    cift, kurum = {}, {}
    g = ol.groupby(["hisse", "kurum"]).agg(n=("olay", "sum"), k=("olay", "size"), son=("son", "max"))
    g = g[(g["n"] >= n_min) & (g["n"] >= oran_min * g["k"])]
    for (h, k), r in g.iterrows():
        p = binom_ust(int(r["n"]), int(r["k"]), taban)
        if p < p_max:
            cift[_anahtar(h, k)] = {"n": int(r["n"]), "k": int(r["k"]), "oran": round(r["n"] / r["k"], 3), "son": r["son"], "p": round(p, 4)}
    g = ol.groupby("kurum").agg(n=("olay", "sum"), k=("olay", "size"))
    g = g[(g["k"] >= KURUM_MIN_K) & (g["n"] >= 1.5 * taban * g["k"])]
    for k, r in g.iterrows():
        p = binom_ust(int(r["n"]), int(r["k"]), taban)
        if p < p_max / 5:
            kurum[k] = {"n": int(r["n"]), "k": int(r["k"]), "oran": round(r["n"] / r["k"], 3), "p": round(p, 5)}
    return cift, kurum, taban


# ---------------------------------------------------------------- 2. yüzdelik
def yuzdelik_tablo(a: pd.DataFrame, n_min: int = YUZDE_MIN_N) -> dict:
    """Kurum×hisse aktif gün (net_lot ≠ 0) net_tl dağılımı, n ≥ n_min → p5..p95 (numpy 'linear' yüzdelik)."""
    np, pd = _np_pd()
    akt = a.loc[a["net_lot"] != 0, ["hisse", "kurum", "net_tl"]]
    say = akt.groupby(["hisse", "kurum"], observed=True).size()
    say = say[say >= n_min]
    if say.empty:
        return {}
    akt = akt[pd.MultiIndex.from_arrays([akt["hisse"], akt["kurum"]]).isin(say.index)]
    akt = akt.sort_values(["hisse", "kurum", "net_tl"])
    deger = akt["net_tl"].to_numpy()
    out, bas = {}, 0
    for (h, k), n in akt.groupby(["hisse", "kurum"], observed=True, sort=False).size().items():
        q = np.percentile(deger[bas:bas + n], YUZDE_NOKTA)
        out[_anahtar(h, k)] = {"p": [round(float(x)) for x in q], "n": int(n), "olcu": "net_tl"}
        bas += n
    return out


def yuzdelik_hesap(p: list, deger: float) -> float | None:
    """Net TL'yi 0-100'e çevirir: p5..p95 arası lineer; uçlarda dış dilimin eğimiyle uzatılıp [0,100]'e kırpılır."""
    if not p or len(p) != len(YUZDE_NOKTA) or deger is None:
        return None
    xs, ys = list(map(float, p)), list(map(float, YUZDE_NOKTA))
    if deger <= xs[0]:
        a0, a1, y0, y1 = xs[0], xs[1], ys[0], ys[1]
    elif deger >= xs[-1]:
        a0, a1, y0, y1 = xs[-2], xs[-1], ys[-2], ys[-1]
    else:
        for j in range(len(xs) - 1):
            if xs[j] <= deger <= xs[j + 1]:
                a0, a1, y0, y1 = xs[j], xs[j + 1], ys[j], ys[j + 1]
                break
    if a1 == a0:
        sonuc = (y0 + y1) / 2 if xs[0] < deger < xs[-1] else (y1 if deger >= a1 else y0)
    else:
        sonuc = y0 + (deger - a0) * (y1 - y0) / (a1 - a0)
    return round(max(0.0, min(100.0, sonuc)), 1)


# ---------------------------------------------------------------- 3. sınıf
def sinif_seri(a: pd.DataFrame, pencere: int, top: tuple = TOP_SECENEK) -> pd.DataFrame:
    """Her hisse-gün (pencere sonu) için N başına skor. Pencere = hissenin son `pencere` verili günü.
    Dönüş: hisse, tarih, i, s3, s5, s10 (N'ye göre kolon)."""
    np, pd = _np_pd()
    kolon = ["hisse", "tarih", "i"] + [f"s{n}" for n in top]
    if a.empty:
        return pd.DataFrame(columns=kolon)
    m = a.groupby(["hisse", "i", "kurum"], observed=True)["net_tl"].sum().unstack("kurum", fill_value=0.0).sort_index()
    gun = a.groupby(["hisse", "i"], observed=True).agg(tarih=("tarih", "first"), hacim_tl=("hacim_tl", "first")).reindex(m.index)
    hisse = m.index.get_level_values(0).to_numpy()
    sira = gun.groupby(level=0).cumcount().to_numpy()                 # hissenin kaçıncı verili günü
    cs = m.groupby(level=0).cumsum().to_numpy()
    ch = gun["hacim_tl"].groupby(level=0).cumsum().to_numpy()
    gec = np.arange(len(m)) - pencere                                   # pencere öncesi satır (aynı hisse ise)
    ok = sira >= pencere - 1
    onceki = sira >= pencere
    toplam = cs - np.where(onceki[:, None], cs[np.clip(gec, 0, None)], 0.0)
    hv = ch - np.where(onceki, ch[np.clip(gec, 0, None)], 0.0)
    toplam, hv = toplam[ok], hv[ok]
    srt = np.sort(toplam, axis=1)
    d = {"hisse": hisse[ok], "tarih": gun["tarih"].to_numpy()[ok], "i": m.index.get_level_values(1).to_numpy()[ok]}
    for n in top:
        al = np.clip(srt[:, ::-1][:, :n], 0, None).sum(axis=1)
        sat = -np.clip(srt[:, :n], None, 0).sum(axis=1)
        d[f"s{n}"] = np.where(hv > 0, (al - sat) / np.where(hv > 0, hv, 1), 0.0)
    return pd.DataFrame(d, columns=kolon)


def sinif_esik(seri: pd.DataFrame, n: int = TOP_N) -> list[float]:
    np, pd = _np_pd()
    return [round(float(np.percentile(seri[f"s{n}"], q)), 5) for q in SINIF_YUZDE]


def etiketle(skor: float, esik: list[float]) -> str:
    if skor < esik[0]:
        return "BigDist"
    if skor < esik[1]:
        return "Dist"
    if skor <= esik[2]:
        return "Notr"
    if skor <= esik[3]:
        return "Acc"
    return "BigAcc"


def _yon(et: str) -> int:
    return 1 if et in ("Acc", "BigAcc") else -1 if et in ("Dist", "BigDist") else 0


# ---------------------------------------------------------------- getiri (betimsel; look-ahead yok)
def getiri_iliskisi(seri: pd.DataFrame, esik: list[float], ohlcv: pd.DataFrame, n: int = TOP_N, ufuklar=(5, 10)) -> dict:
    """Pencere sonu T → giriş T+1 KAPANIŞ, çıkış girişten h işlem günü sonra kapanış; maliyet %0,2 düşülür.
    Arada |günlük| > %25 varsa gözlem dışlanır. Örtüşen pencereler: n etkin değil, yalnız betimsel."""
    np, pd = _np_pd()
    o = ohlcv.sort_values(["hisse", "tarih"]).copy()
    o["r"] = o.groupby("hisse")["kapanis"].pct_change()
    sonuc: dict = {}
    sozluk = {h: g.reset_index(drop=True) for h, g in o.groupby("hisse")}
    kayit = []
    for r in seri.itertuples(index=False):
        g = sozluk.get(r.hisse)
        if g is None:
            continue
        j = int(np.searchsorted(g["tarih"].to_numpy(), r.tarih, side="right"))   # ilk gün > T
        et = etiketle(getattr(r, f"s{n}"), esik)
        for h in ufuklar:
            if j + h >= len(g):
                continue
            if (g["r"].iloc[j + 1:j + h + 1].abs() > SICRAMA).any():
                continue
            kayit.append((et, h, r.tarih, g["kapanis"].iloc[j + h] / g["kapanis"].iloc[j] - 1 - MALIYET_GD))
    k = pd.DataFrame(kayit, columns=["et", "h", "t", "g"])
    k["fazla"] = k["g"] - k.groupby(["h", "t"])["g"].transform("mean")    # aynı gün havuz ortalamasına göre (rejim etkisi)
    for h in ufuklar:
        kh = k[k["h"] == h]
        sonuc[f"{h}g"] = {"hepsi": {"n": len(kh), "ort": round(kh["g"].mean() * 100, 2) if len(kh) else None}}
        for et, ge in kh.groupby("et"):
            sonuc[f"{h}g"][et] = {"n": len(ge), "ort": round(ge["g"].mean() * 100, 2), "med": round(ge["g"].median() * 100, 2),
                                  "fazla": round(ge["fazla"].mean() * 100, 2),
                                  "artı": round(float((ge["g"] > 0).mean()), 3)}
    return sonuc


# ---------------------------------------------------------------- üretim
def uret(a: pd.DataFrame | None = None, dislama: bool = True) -> dict:
    """Profil sözlüğünü üretir (yazmaz)."""
    np, pd = _np_pd()
    if a is None:
        a = oku_akd()
    blok = blok_bul(a)
    b = blok_disla(a, blok) if dislama else a
    ol_al, ol_sat = vurguncu_olaylar(b, 1), vurguncu_olaylar(b, -1)
    cift, kurum, taban = vurguncu_ozet(ol_al)
    gcift, gkurum, gtaban = vurguncu_ozet(ol_sat)
    son = a["tarih"].max()
    sinif, esikler = {}, {}
    for w in PENCERELER:
        s = sinif_seri(b, w)
        if s.empty:
            continue
        es = sinif_esik(s)
        esn = {n: sinif_esik(s, n) for n in TOP_SECENEK}
        esikler[f"{w}g"] = es
        for r in s.sort_values("i").groupby("hisse").tail(1).itertuples(index=False):
            ets = [etiketle(getattr(r, f"s{n}"), esn[n]) for n in TOP_SECENEK]
            et = etiketle(getattr(r, f"s{TOP_N}"), es)
            sinif.setdefault(r.hisse, {})[f"{w}g"] = {
                "skor": round(float(getattr(r, f"s{TOP_N}")), 4), "etiket": et, "top": TOP_N,
                "uyum": round(sum(_yon(x) == _yon(et) for x in ets) / len(ets), 2), "tarih": r.tarih}
    i_son = int(a["i"].max())
    blok_son = blok[blok["i"] > i_son - BLOK_GUN].sort_values(["tarih", "tl"], ascending=[False, False])
    return {
        "tarih": son, "uretim": dt.datetime.now().isoformat(timespec="seconds"), "satir": int(len(a)),
        "vurguncu": cift, "vurguncu_kurum": kurum, "geri_alim": gcift, "geri_alim_kurum": gkurum,
        "yuzdelik": yuzdelik_tablo(a),
        "sinif": sinif,
        "blok": blok_son.drop(columns="i").to_dict("records"),
        "parametre": {"yuklu_pay": YUKLU_PAY, "yuklu_tl": YUKLU_TL, "satis_oran": SATIS_ORAN, "ileri_gun": ILERI_GUN,
                      "etiket": [ETIKET_N, ETIKET_ORAN, ETIKET_P], "taban_vurguncu": round(taban, 4),
                      "taban_geri_alim": round(gtaban, 4), "olay_k": [len(ol_al), len(ol_sat)],
                      "sinif_esik": esikler, "blok": [BLOK_PAY, BLOK_ESIT], "blok_dislama": dislama},
    }


# ---------------------------------------------------------------- API
def profil(yol: Path | None = None) -> dict | None:
    """Önbellekli okur (dosya mtime değişince yeniden). Saf json + stdlib (pandas yüklemez)."""
    yol = Path(yol or PROFIL_JSON)
    try:
        imza = (str(yol), yol.stat().st_mtime_ns)
    except OSError:
        return None
    if _ONBELLEK["imza"] != imza:
        _ONBELLEK["veri"], _ONBELLEK["imza"] = _oku(yol), imza
    return _ONBELLEK["veri"]


def vurguncu_mu(hisse: str, kurum: str) -> bool:
    p = profil() or {}
    return _anahtar(hisse, kurum) in (p.get("vurguncu") or {})


def yuzdelik_al(hisse: str, kurum: str, net_tl: float) -> float | None:
    p = profil() or {}
    e = (p.get("yuzdelik") or {}).get(_anahtar(hisse, kurum))
    return yuzdelik_hesap(e["p"], net_tl) if e else None


def kaynak_imza(yol: Path) -> list[int]:
    st = Path(yol).stat()
    return [st.st_size, st.st_mtime_ns]


def guncelle(zorla: bool = False, akd_yol: Path | None = None, cikti: Path | None = None) -> str:
    """akd.csv profilin üretildiği dosya değilse (boyut + yazım anı) yeniden üretir. Hata fırlatmaz; tek satır döner.
    23.12.2026: çıktının KENDİ dosya saatine bakılmaz. Akşam telefon hesabı (tel_hesap.py) pano klasörünü geri yazınca
    21.12 profili akd.csv'den "yeni" görünüyordu ve vurguncu/yüzdelik/sınıf iki gün geride kalıyordu."""
    t0 = time.perf_counter()
    akd_yol, cikti = Path(akd_yol or AKD_CSV), Path(cikti or PROFIL_JSON)
    try:
        imza = kaynak_imza(akd_yol)      # okumadan ÖNCE: okurken değişirse sonraki çağrı yeniden üretir
        mevcut = None if zorla else _oku(cikti)
        if mevcut and mevcut.get("kaynak") == imza:
            return f"kurum_profil: güncel ({mevcut.get('tarih')}, akd.csv değişmedi)"
        d = uret(oku_akd(akd_yol))
        d["kaynak"] = imza
        b = _yaz(cikti, d)
        return (f"kurum_profil: {d['tarih']} vurguncu {len(d['vurguncu'])} çift / {len(d['vurguncu_kurum'])} kurum, "
                f"yüzdelik {len(d['yuzdelik'])}, sınıf {len(d['sinif'])}, blok {len(d['blok'])}, "
                f"{b / 1024:.0f} KB, {time.perf_counter() - t0:.1f} sn")
    except Exception as e:  # noqa: BLE001
        return f"kurum_profil: HATA {type(e).__name__}: {e}"


# ---------------------------------------------------------------- CLI
def _ad(k: str) -> str:
    try:
        sys.path.insert(0, str(KOK))
        from takas_radar.kurum_adi import kisa_ad30
        return kisa_ad30(k)
    except Exception:  # noqa: BLE001
        return k


def yazdir(hisse: str) -> None:
    p = profil() or {}
    print(f"{hisse} — profil {p.get('tarih')}")
    for b, ad in (("vurguncu", "Vurguncu"), ("geri_alim", "Geri alım")):
        for k, v in sorted((p.get(b) or {}).items()):
            if k.startswith(hisse + "|"):
                print(f"  {ad}: {_ad(k.split('|')[1])} {v['n']}/{v['k']} (oran {v['oran']:.0%}, son {v['son']})")
    for w, v in ((p.get("sinif") or {}).get(hisse) or {}).items():
        print(f"  Sınıf {w}: {v['etiket']} skor {v['skor']:+.3f} (N={v['top']}, uyum {v['uyum']:.0%})")
    yz = sorted(((k.split("|")[1], v) for k, v in (p.get("yuzdelik") or {}).items() if k.startswith(hisse + "|")),
                key=lambda x: -x[1]["n"])
    for k, v in yz[:8]:
        print(f"  Yüzdelik {_ad(k)}: n={v['n']} p5/p50/p95 = {v['p'][0] / 1e6:+.1f}/{v['p'][3] / 1e6:+.1f}/{v['p'][6] / 1e6:+.1f} mn")
    for b in p.get("blok") or []:
        if b["hisse"] == hisse:
            print(f"  Blok adayı {b['tarih']}: {_ad(b['alici'])} ← {_ad(b['satici'])} {b['lot']:,} lot {b['tl'] / 1e6:.1f} mn TL")


def kalibre() -> None:
    np, pd = _np_pd()
    a = oku_akd()
    b = blok_disla(a, blok_bul(a))
    for w in PENCERELER:
        s = sinif_seri(b, w)
        es = sinif_esik(s)
        print(f"{w}g sınıf: n={len(s)} eşik p10/p30/p70/p90 = {es}")
        print("  getiri (giriş T+1 kapanış, maliyet %0,2):",
              json.dumps(getiri_iliskisi(s, es, pd.read_csv(OHLCV_CSV, dtype={"tarih": str})), ensure_ascii=False))


if __name__ == "__main__":
    arg = sys.argv[1:]
    if "--kalibre" in arg:
        kalibre()
    else:
        print(guncelle(zorla="--zorla" in arg))
    if "--yazdir" in arg:
        yazdir(arg[arg.index("--yazdir") + 1].upper())
