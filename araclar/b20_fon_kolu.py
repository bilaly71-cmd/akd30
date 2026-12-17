"""B20 · "fon kolu" ölçüsü: PYŞ fon portföy lotu değişimi ↔ grup aracı kurumunun aylık AKD neti.

Sıra: tazelik (fon_lot.csv) → eşleme (PYŞ → aracı kurum, kanıt sütunlu) → ölçü (hisse×ay) → etiket önerisi.

Kaynaklar
- Fon tarafı: Fintables MCP `veri_sorgula` (fon_portfoy_dagilim_raporlari + ..._sembol_agirliklari + fonlar),
  PORTAL/bulten/v11/fintables_dogrudan.py üzerinden (aynı uç). Sunucu tavanı 300 satır → pencereli sorgu, LIMIT açık.
- AKD tarafı: veri/akd_geri_2511.csv (günlük hisse×kurum net_lot; 2024-10-09 … 2026-11-11).
- Eşleme kanıtı: KAP kurumsal bilgi kartı (Fintables doküman havuzu, 04.03.2026 sürümü), 17.12.2026 aramaları.

Dönem hizası: fon raporu (yil, ay) = o ayın SONU portföyü. ΔL(m) = L(m) − L(m−1) yalnız m ve m−1 raporu
OLAN fonlardan (dengeli panel; fon açılış/kapanış ve eksik rapor sahte Δ üretmesin). AKD neti = takvim ayı m'nin
günlük net_lot toplamı. Ay, TATIL takvimine göre tam işlem günü sayısına sahipse ve hisse o ayın ≥%95 gününde
varsa alınır. Sermaye artırımı (bedelli/bedelsiz) olan hisse-ay dışarıda (lot ölçeği kırılır).

Etiket kuralı (ölçüden ÖNCE yazıldı, 17.12.2026):
  FON_KOLU : kanıt A/B, n>=60, Spearman r>=0.30, p<0.01, işaret uyumu>=%60, r − medyan(diğer kurumlar) >= 0.15, kendi kurum sırası <=3
  ZAYIF    : r>=0.15, p<0.05, fark>=0.10
  YOK      : diğerleri. Hiç FON_KOLU yoksa öneri DÜŞÜR.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import shutil
import sys
import time
import urllib.error
from pathlib import Path

import pandas as pd

KOK = Path(__file__).resolve().parents[1]
ARAC = KOK / "araclar"
VERI = KOK / "veri"
CIKTI = VERI / "b20"
AKD_GERI = VERI / "akd_geri_2511.csv"
FON_LOT = Path("C:/dev/takas-analiz/data/raw/mcp/fon_lot.csv")
FIYAT = Path("C:/dev/takas-analiz/data/raw/mcp/fiyat.csv")
FD_YOL = "C:/dev/PORTAL/bulten/v11"
AMAC = "B20 fon kolu: PYS fon lot degisimi ile grup araci kurum AKD neti (akd30)"
TAVAN = 300
T0, T1 = 2024 * 12 + 11, 2026 * 12 + 11        # Kasım 2024 … Kasım 2026 (ay indeksi yil*12+ay)
PENCERE = 5                                     # 5 ay × 51 hisse ≤ 255 satır < 300

# --- Eşleme (kod çiftleri; unvanlar çalışırken MCP'den çekilir) ---------------------------------------
_KART = "KAP kurumsal bilgi kartı (Fintables doküman havuzu, 04.03.2026)"
_B = "unvan kökü aynı; sermaye bağı bu çalışmada kartta doğrulanmadı"
ESLEME: list[tuple[str, str, str, str]] = [
    ("AKP", "AKM", "A", f"{_KART}: AKBNK kartında AK YATIRIM MENKUL DEĞERLER (bağlı ortaklık) ve AK PORTFÖY YÖNETİMİ"),
    ("FPY", "FNY", "A", f"{_KART}: QNBTR kartında QNB Yatırım Menkul Değerler (mali bağlı ortaklık) ve QNB Portföy Yönetimi"),
    ("OPO", "OYA", "A", f"{_KART}: OYYAT (Oyak Yatırım Menkul) kartında OYAK PORTFÖY YÖNETİMİ"),
    ("SKP", "TRA", "A", f"{_KART}: TERA (Tera Yatırım Menkul) kartında Tera Portföy Yönetimi (bağlı ortaklık)"),
    ("OMP", "OMD", "A", f"{_KART}: OSMEN kartında Osmanlı Portföy Yönetimi (bağlı ortaklık)"),
    ("EUP", "GLB", "A", f"{_KART}: GLBMD kartında Global MD Portföy Yönetimi (bağlı ortaklık)"),
    ("CP1", "ACP", "A", f"{_KART}: A1CAP kartında A1 Capital Portföy Yönetim (bağlı ortaklık)"),
    ("UNP", "UNS", "A", f"{_KART}: UNLU kartında Ünlü Menkul Değerler (doğrudan bağlı) ve Ünlü Portföy Yönetimi"),
    ("GEP", "GDK", "A", f"{_KART}: INVEO kartında Gedik Yatırım (bağlı) ve Inveo Portföy (bağlı); ad farklı, grup aynı"),
    ("HFP", "COL", "A", f"{_KART}: HEDEF kartında KUZEY MENKUL (bağlı) ve HEDEF PORTFÖY; ad farklı, grup aynı"),
    ("GPY", "GRM", "A", f"{_KART}: GARAN kartında GARANTİ PORTFÖY YÖNETİMİ ve GARANTİ YATIRIM MENKUL KIYMETLER satırları"),
    ("KCP", "YKR", "B", f"{_KART}: YKBNK kartında YAPI KREDİ YATIRIM (bağlı) görüldü; YK Portföy satırı aramada görülmedi"),
    ("ISP", "IYM", "A", f"{_KART}: ISMEN (İş Yatırım) kartında İş Portföy Yönetimi satırı; ISCTR kartında İŞ YATIRIM (bağlı ortaklık)"),
    ("ZPY", "ZRY", "B", f"{_B}; ana ortaklık borsada değil, kart yok"),
    ("TEY", "TBY", "B", _B), ("EPY", "DZY", "B", _B), ("HPY", "HSY", "B", _B), ("KTP", "KVY", "B", _B),
    ("TCR", "TAC", "B", _B), ("APY", "ATA", "B", _B), ("PHP", "PHC", "B", _B), ("BLP", "BLS", "B", _B),
    ("FIP", "FBY", "B", _B), ("LAT", "AYX", "B", _B), ("VVP", "BLU", "B", _B), ("STP", "STJ", "B", _B),
    ("KIG", "TVM", "B", _B), ("MSP", "MSA", "B", _B), ("MUP", "AXM", "B", _B), ("PSP", "ALM", "B", _B),
    ("VKO", "VKY", "X", "ad benzer (VAKIF KATILIM PORTFÖY ↔ Vakıf Yatırım) ama kartta ortak ana ortaklık yok → EŞLENMEDİ"),
]
PYS_OLCU = [p for p, _, k, _ in ESLEME if k in ("A", "B")]

ESIK = {"n": 60, "r": 0.30, "p": 0.01, "isaret": 0.60, "fark": 0.15, "sira": 3}
ESIK_ZAYIF = {"r": 0.15, "p": 0.05, "fark": 0.10}


# --- yardımcılar (saf) ---------------------------------------------------------------------------------
def kisa_ad(unvan: str) -> str:
    """'ZİRAAT PORTFÖY YÖNETİMİ A.Ş.' → 'Ziraat Portföy' (Türkçe büyük/küçük harf)."""
    s = (unvan or "").replace(" YÖNETİMİ", "").replace(" Yönetimi", "").replace(" A.Ş.", "").replace(" AŞ", "").strip()
    alt = str.maketrans({"I": "ı", "İ": "i"})
    return " ".join(w[:1] + w[1:].translate(alt).lower() for w in s.split())


def ayristir(yanit: str) -> list[dict]:
    """veri_sorgula yanıtı (JSON içinde markdown tablo) → [{kolon: değer}]; sayılar float, boş → None."""
    try:
        t = json.loads(yanit).get("table") or ""
    except (ValueError, AttributeError):
        t = yanit
    sat = [s.strip().strip("|").split("|") for s in t.splitlines() if s.strip().startswith("|")]
    if len(sat) < 2:
        return []
    bas = [x.strip() for x in sat[0]]
    out = []
    for s in sat[2:]:
        d = {}
        for b, v in zip(bas, s):
            v = v.strip()
            if v == "":
                d[b] = None
                continue
            try:
                d[b] = float(v)
            except ValueError:
                d[b] = v
        out.append(d)
    return out


def ay_ix(t: dt.date | str) -> int:
    t = dt.date.fromisoformat(str(t)[:10]) if not isinstance(t, dt.date) else t
    return t.year * 12 + t.month


def ix_ay(i: int) -> str:
    y, m = divmod(i, 12)
    if m == 0:
        y, m = y - 1, 12
    return f"{y}-{m:02d}"


def beklenen_gun(ix: int, tatil: set) -> int:
    y, m = divmod(ix, 12)
    if m == 0:
        y, m = y - 1, 12
    g, n = dt.date(y, m, 1), 0
    while g.month == m:
        if g.weekday() < 5 and g not in tatil:
            n += 1
        g += dt.timedelta(days=1)
    return n


def spearman(x, y) -> tuple[float, float, int]:
    """Spearman r, iki yönlü p (t → normal yaklaşımı), n."""
    a = pd.DataFrame({"x": list(x), "y": list(y)}).dropna()
    n = len(a)
    if n < 5 or a.x.nunique() < 2 or a.y.nunique() < 2:
        return float("nan"), float("nan"), n
    r = float(a.x.rank().corr(a.y.rank()))
    if abs(r) >= 1:
        return r, 0.0, n
    t = r * math.sqrt((n - 2) / (1 - r * r))
    return r, math.erfc(abs(t) / math.sqrt(2)), n


def isaret_uyumu(x, y) -> tuple[float, int]:
    k = m = 0
    for a, b in zip(x, y):
        if a and b and not (pd.isna(a) or pd.isna(b)):
            m += 1
            k += (a > 0) == (b > 0)
    return (k / m if m else float("nan")), m


def fon_payi(dfon, net) -> float:
    """Kurum netinin en çok ne kadarı aynı yöndeki grup fon Δ'sıyla açıklanabilir (üst sınır)."""
    pay = sum(min(abs(a), abs(b)) for a, b in zip(dfon, net) if a and b and (a > 0) == (b > 0))
    top = sum(abs(b) for b in net)
    return pay / top if top else float("nan")


def etiket(s: dict) -> str:
    if s.get("kanit") not in ("A", "B"):
        return "YOK"
    ok = lambda v: v is not None and not (isinstance(v, float) and math.isnan(v))  # noqa: E731
    r, p, fark = s.get("r"), s.get("p"), s.get("fark")
    if not (ok(r) and ok(p) and ok(fark)):
        return "YOK"
    if (s["n"] >= ESIK["n"] and r >= ESIK["r"] and p < ESIK["p"] and ok(s.get("isaret")) and s["isaret"] >= ESIK["isaret"]
            and fark >= ESIK["fark"] and s.get("sira", 99) <= ESIK["sira"]):
        return "FON_KOLU"
    if r >= ESIK_ZAYIF["r"] and p < ESIK_ZAYIF["p"] and fark >= ESIK_ZAYIF["fark"]:
        return "ZAYIF"
    return "YOK"


def aylik_akd(akd: pd.DataFrame, tatil: set, hisseler: list[str], kapsama: float = 0.95,
              takvim: dict | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Günlük AKD → (hisse, ay_ix, kurum) aylık net; yalnız tam aylar ve kapsaması yeten hisse-aylar.

    Dönüş: (aylık net pivot [index=(hisse, ix), kolon=kurum], ay kalite tablosu)."""
    d = akd[akd.hisse.isin(hisseler)].copy()
    d["tarih"] = pd.to_datetime(d.tarih).dt.date
    d["ix"] = d.tarih.map(ay_ix)
    gun = d.groupby("ix").tarih.nunique()
    takvim = takvim or {}
    # İki kaynak da yalnız FAZLA sayar (fiyat.csv 2026'da tatil satırı taşıyor; TATIL 2024-25 bayramlarını içermiyor) → küçüğü
    kal = pd.DataFrame({"gun": gun, "beklenen": [min(takvim.get(i, 99), beklenen_gun(i, tatil)) for i in gun.index]})
    kal["takvim"] = ["fiyat" if takvim.get(i, 99) < beklenen_gun(i, tatil) else "tatil" for i in gun.index]
    kal["tam"] = kal.gun >= kal.beklenen
    hg = d.groupby(["hisse", "ix"]).tarih.nunique().rename("hgun").reset_index()
    hg = hg.merge(kal[["gun", "tam"]], left_on="ix", right_index=True)
    hg["ok"] = hg.tam & (hg.hgun >= kapsama * hg.gun)
    ok = set(map(tuple, hg[hg.ok][["hisse", "ix"]].values))
    net = d.groupby(["hisse", "ix", "kurum"]).net_lot.sum().unstack("kurum").fillna(0.0)
    net = net[[k in ok for k in net.index]]
    kal["hisse_ok"] = hg[hg.ok].groupby("ix").size().reindex(kal.index).fillna(0).astype(int)
    return net, kal


def olc(delta: pd.DataFrame, net: pd.DataFrame, pys: str, kurum: str, evrensel: list[str], dislanan: set) -> dict:
    """delta: index=(hisse, ix), kolon=PYŞ; net: index=(hisse, ix), kolon=kurum."""
    ort = delta.index.intersection(net.index)
    ort = [k for k in ort if k not in dislanan]
    x = delta.loc[ort, pys] if pys in delta.columns else pd.Series(dtype=float)
    x = x[x != 0]
    s = {"pys": pys, "kurum": kurum, "n": int(len(x))}
    if kurum not in net.columns or len(x) < 5:
        s.update(r=float("nan"), p=float("nan"), isaret=float("nan"), fon_payi=float("nan"), fark=float("nan"), sira=99,
                 diger_medyan=float("nan"), kapsama=float("nan"))
        return s
    y = net.loc[x.index, kurum]
    s["r"], s["p"], _ = spearman(x, y)
    s["isaret"], s["isaret_n"] = isaret_uyumu(x, y)
    s["fon_payi"] = fon_payi(x.tolist(), y.tolist())
    s["kapsama"] = float(x.abs().sum() / y.abs().sum()) if y.abs().sum() else float("nan")
    diger = {k: spearman(x, net.loc[x.index, k])[0] for k in evrensel if k != kurum and k in net.columns}
    dv = [v for v in diger.values() if not math.isnan(v)]
    s["diger_medyan"] = float(pd.Series(dv).median()) if dv else float("nan")
    s["fark"] = s["r"] - s["diger_medyan"] if dv else float("nan")
    s["sira"] = 1 + sum(v > s["r"] for v in dv)
    s["sira_n"] = len(dv) + 1
    # kararlılık: dönemi ortadan ikiye böl (ölçü sonrası eklenen sağlamlık bilgisi; etiket kuralını değiştirmez)
    ix = pd.Series([k[1] for k in x.index], index=x.index)
    orta = ix.median()
    for ad, m in (("ilk", ix <= orta), ("son", ix > orta)):
        s[f"r_{ad}"], s[f"p_{ad}"], s[f"n_{ad}"] = spearman(x[m], y[m])
    s["en_iyi_diger"] = max(diger, key=lambda k: -1e9 if math.isnan(diger[k]) else diger[k]) if diger else ""
    return s


# --- MCP çekimi ------------------------------------------------------------------------------------------
def _sorgu(q: str) -> str:
    sys.path.insert(0, FD_YOL)
    import fintables_dogrudan as fd  # noqa: PLC0415
    for den in range(4):
        try:
            return fd.sorgu(q, AMAC)
        except urllib.error.HTTPError as e:
            if e.code == 429 and den < 3:
                time.sleep(30 * (den + 1))
                continue
            raise
    raise RuntimeError("çekilemedi")


def tablo(q: str, ad: str, onbellek: bool) -> list[dict]:
    CIKTI.mkdir(parents=True, exist_ok=True)
    f = CIKTI / f"ham_{ad}.json"
    if onbellek and f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    sat = ayristir(_sorgu(q))
    if len(sat) >= TAVAN:
        raise RuntimeError(f"{ad}: {len(sat)} satır = sunucu tavanı; pencereyi daralt")
    f.write_text(json.dumps(sat, ensure_ascii=False), encoding="utf-8")
    return sat


def _dizi(xs) -> str:
    return "ARRAY[" + ",".join(f"'{x}'" for x in xs) + "]"


def sql_delta(t0: int, t1: int, hisseler: list[str], pyslar: list[str]) -> str:
    kol = ", ".join(f"ROUND(SUM(CASE WHEN f.portfoy_yonetim_sirketi_kodu = '{p}' THEN h.d ELSE 0 END)) AS {p.lower()}" for p in pyslar)
    H = _dizi(hisseler)
    return (
        "WITH r0 AS (SELECT fon_portfoy_dagilim_raporu_id AS id, fon_kodu, yil*12+ay AS t, ROW_NUMBER() OVER (PARTITION BY fon_kodu, yil, ay "
        f"ORDER BY fon_portfoy_dagilim_raporu_id DESC) AS rn FROM fon_portfoy_dagilim_raporlari WHERE ay IS NOT NULL AND yil*12+ay BETWEEN {t0 - 1} AND {t1}), "
        "r AS (SELECT id, fon_kodu, t FROM r0 WHERE rn = 1), "
        f"c AS (SELECT a.fon_kodu, a.t, a.id AS id1, b.id AS id0 FROM r a JOIN r b ON b.fon_kodu = a.fon_kodu AND b.t = a.t - 1 WHERE a.t >= {t0}), "
        "h AS (SELECT c.fon_kodu AS fon, c.t, s.fon_kodu AS hisse, s.fondaki_lot AS d FROM c JOIN fon_portfoy_dagilim_raporu_sembol_agirliklari s "
        f"ON s.fon_portfoy_dagilim_raporu_id = c.id1 WHERE s.fon_kodu = ANY({H}) "
        "UNION ALL SELECT c.fon_kodu AS fon, c.t, s.fon_kodu AS hisse, -s.fondaki_lot AS d FROM c JOIN fon_portfoy_dagilim_raporu_sembol_agirliklari s "
        f"ON s.fon_portfoy_dagilim_raporu_id = c.id0 WHERE s.fon_kodu = ANY({H})) "
        f"SELECT h.hisse, h.t, {kol} FROM h JOIN fonlar f ON f.fon_kodu = h.fon GROUP BY 1, 2 ORDER BY 1, 2 LIMIT {TAVAN}"
    )


def cek(onbellek: bool) -> dict:
    akd_h = sorted(pd.read_csv(AKD_GERI, usecols=["hisse"]).hisse.unique())
    x30 = [r["hisse_senedi_kodu"] for r in tablo(
        "SELECT hisse_senedi_kodu FROM hisse_senetleri WHERE 'XU030' = ANY(endeksler) ORDER BY 1 LIMIT 100", "xu030", onbellek)]
    # Evren = AKD dosyasının kendi hisse kümesi (akd30'un izlediği BIST30 kümesi, dönem içi üyelik); güncel XU030 kesişimi
    # ayda yalnız ~16 hisse veriyordu (AKD dosyası her ay ~35 hisse taşıyor). XU030 listesi kayıt için tutulur.
    hisseler = akd_h
    ay = tablo("SELECT yil, ay, COUNT(*) AS rapor, COUNT(DISTINCT fon_kodu) AS fon FROM fon_portfoy_dagilim_raporlari "
               "WHERE yil >= 2024 GROUP BY yil, ay ORDER BY yil, ay LIMIT 100", "rapor_ay", onbellek)
    pys_ad = tablo("SELECT portfoy_yonetim_sirketi_kodu AS pys, MIN(unvan) AS unvan FROM portfoy_yonetim_sirketleri "
                   f"WHERE portfoy_yonetim_sirketi_kodu = ANY({_dizi([e[0] for e in ESLEME])}) GROUP BY 1 ORDER BY 1 LIMIT 100", "pys_ad", onbellek)
    kurum_ad = tablo("SELECT araci_kurum_kodu AS kod, unvan FROM araci_kurumlar "
                     f"WHERE araci_kurum_kodu = ANY({_dizi([e[1] for e in ESLEME])}) ORDER BY 1 LIMIT 100", "kurum_ad", onbellek)
    sa = tablo("SELECT hisse_senedi_kodu AS hisse, CAST(tarih_europe_istanbul AS text) AS tarih, CAST(ruchan_baslangic_europe_istanbul AS text) AS ruchan, "
               "bedelsiz_oran, ic_kaynaklardan_bedelsiz_oran AS ic_bedelsiz, ihrac_orani FROM hisse_senedi_sermaye_artirimlari "
               f"WHERE hisse_senedi_kodu = ANY({_dizi(hisseler)}) AND tarih_europe_istanbul BETWEEN '2024-10-01' AND '2026-12-31' ORDER BY 1, 2 LIMIT 300",
               "sermaye", onbellek)
    parca = []
    for t0 in range(T0, T1 + 1, PENCERE):
        t1 = min(t0 + PENCERE - 1, T1)
        parca += tablo(sql_delta(t0, t1, hisseler, PYS_OLCU), f"delta_{ix_ay(t0)}_{ix_ay(t1)}", onbellek)
    return {"hisseler": hisseler, "xu030": x30, "rapor_ay": ay, "pys_ad": pys_ad, "kurum_ad": kurum_ad, "sermaye": sa, "delta": parca}


def fon_lot_tazele(onbellek: bool) -> dict:
    """fon_lot.csv'yi aynı şemayla (hisse,pys,pys_ad,donem,lot,fon_sayisi) tazeler; hisse başına en büyük 3 PYŞ,
    fonların SON aylık raporu. Fark (17.12): son raporu en son aydan 2+ ay eski fonlar (kapanmış/rapor kesmiş) alınmaz."""
    eski = pd.read_csv(FON_LOT)
    yedek = CIKTI / f"fon_lot_eski_{int(eski.donem.max())}.csv"
    CIKTI.mkdir(parents=True, exist_ok=True)
    if not yedek.exists():
        shutil.copy2(FON_LOT, yedek)
    ay = tablo("SELECT yil, ay, COUNT(*) AS rapor FROM fon_portfoy_dagilim_raporlari WHERE yil >= 2026 AND ay IS NOT NULL "
               "GROUP BY yil, ay ORDER BY yil DESC, ay DESC LIMIT 12", "fonlot_ay", onbellek)
    tam = [r for r in ay if (r["rapor"] or 0) >= 300]
    tmax = int(tam[0]["yil"]) * 12 + int(tam[0]["ay"])
    H = _dizi(sorted(eski.hisse.unique()))
    q = ("WITH r0 AS (SELECT fon_portfoy_dagilim_raporu_id AS id, fon_kodu, yil*100+ay AS donem, yil*12+ay AS t, ROW_NUMBER() OVER "
         "(PARTITION BY fon_kodu ORDER BY yil DESC, ay DESC, fon_portfoy_dagilim_raporu_id DESC) AS rn FROM fon_portfoy_dagilim_raporlari WHERE ay IS NOT NULL), "
         f"son AS (SELECT id, fon_kodu, donem FROM r0 WHERE rn = 1 AND t >= {tmax - 2}), "
         "agg AS (SELECT a.fon_kodu AS hisse, f.portfoy_yonetim_sirketi_kodu AS pys, MAX(s.donem) AS donem, SUM(a.fondaki_lot) AS lot, "
         "COUNT(DISTINCT s.fon_kodu) AS fon_sayisi FROM son s JOIN fon_portfoy_dagilim_raporu_sembol_agirliklari a ON a.fon_portfoy_dagilim_raporu_id = s.id "
         f"JOIN fonlar f ON f.fon_kodu = s.fon_kodu WHERE a.fon_kodu = ANY({H}) AND a.fondaki_lot > 0 GROUP BY 1, 2), "
         "sira AS (SELECT hisse, pys, donem, lot, fon_sayisi, ROW_NUMBER() OVER (PARTITION BY hisse ORDER BY lot DESC) AS sr FROM agg), "
         "p AS (SELECT portfoy_yonetim_sirketi_kodu AS kod, MIN(unvan) AS unvan FROM portfoy_yonetim_sirketleri GROUP BY 1) "
         "SELECT sira.hisse, sira.pys, p.unvan, sira.donem, sira.lot, sira.fon_sayisi FROM sira LEFT JOIN p ON p.kod = sira.pys "
         f"WHERE sira.sr <= 3 ORDER BY 1, 5 DESC LIMIT {TAVAN}")
    sat = tablo(q, "fonlot_top3", onbellek)
    with FON_LOT.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["hisse", "pys", "pys_ad", "donem", "lot", "fon_sayisi"])
        for r in sat:
            w.writerow([r["hisse"], r["pys"], kisa_ad(r["unvan"] or r["pys"]), int(r["donem"]), int(round(r["lot"])), int(r["fon_sayisi"])])
    return {"satir": len(sat), "hisse": len({r["hisse"] for r in sat}), "donem_max": int(max(r["donem"] for r in sat)),
            "mcp_son_tam_ay": ix_ay(tmax), "eski_donem_max": int(eski.donem.max()), "yedek": str(yedek)}


def is_takvimi(yol: Path = FIYAT) -> dict:
    """Ay indeksi → işlem günü sayısı (takas-analiz fiyat.csv'deki ayrık tarihler; TATIL listesi 2025'i kapsamıyor)."""
    try:
        t = pd.to_datetime(pd.read_csv(yol, usecols=["tarih"]).tarih.drop_duplicates())
    except Exception:  # noqa: BLE001
        return {}
    ilk, son = t.min(), t.max()
    t = t[(t > ilk + pd.offsets.MonthEnd(0)) & (t <= son - pd.offsets.MonthBegin(1))]  # yarım ilk/son ayı alma
    return {int(k): int(v) for k, v in t.groupby(t.dt.year * 12 + t.dt.month).size().items()}


def _tatil() -> set:
    try:
        sys.path.insert(0, str(ARAC))
        from akd30_viop import TATIL  # noqa: PLC0415
        return {dt.date.fromisoformat(str(t)) if not isinstance(t, dt.date) else t for t in TATIL}
    except Exception:  # noqa: BLE001
        return set()


def calis(onbellek: bool) -> dict:
    ham = cek(onbellek)
    hisseler = ham["hisseler"]
    d = pd.DataFrame(ham["delta"])
    d["hisse"] = d.hisse.astype(str)
    d["t"] = d.t.astype(int)
    delta = d.set_index(["hisse", "t"]).rename(columns=str.upper).fillna(0.0)
    delta.index.names = ["hisse", "ix"]
    tatil = _tatil()
    akd = pd.read_csv(AKD_GERI, usecols=["tarih", "hisse", "kurum", "net_lot"])
    net, kal = aylik_akd(akd, tatil, hisseler, takvim=is_takvimi())
    # her hisse-günde ≥%95 bulunan kurumlar = plasebo evreni
    hg = akd[akd.hisse.isin(hisseler)].groupby("kurum").size()
    hgtop = akd[akd.hisse.isin(hisseler)][["tarih", "hisse"]].drop_duplicates().shape[0]
    evrensel = sorted(hg[hg >= 0.95 * hgtop].index)
    dislanan = set()
    for r in ham["sermaye"]:
        for k in ("tarih", "ruchan"):
            if r.get(k):
                dislanan.add((r["hisse"], ay_ix(str(r[k]))))
    pys_ad = {r["pys"]: r["unvan"] for r in ham["pys_ad"]}
    kurum_ad = {r["kod"]: r["unvan"] for r in ham["kurum_ad"]}
    CIKTI.mkdir(parents=True, exist_ok=True)
    with (CIKTI / "esleme.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["pys", "pys_unvan_mcp", "kurum", "kurum_unvan_mcp", "kanit", "kaynak"])
        for p, k, kn, ky in ESLEME:
            w.writerow([p, pys_ad.get(p, "MCP'de yok"), k, kurum_ad.get(k, "MCP'de yok"), kn, ky])
    sonuc = []
    for p, k, kn, _ in ESLEME:
        if kn not in ("A", "B"):
            continue
        s = olc(delta, net, p, k, evrensel, dislanan)
        s["kanit"] = kn
        s["etiket"] = etiket(s)
        sonuc.append(s)
    sdf = pd.DataFrame(sonuc).sort_values("n", ascending=False)
    sdf.to_csv(CIKTI / "olcu.csv", index=False, float_format="%.4f")
    kal.assign(ay=[ix_ay(i) for i in kal.index]).to_csv(CIKTI / "ay_kalite.csv", index=False)
    ozet = {
        "uretim": dt.datetime.now().isoformat(timespec="seconds"),
        "hisse": hisseler, "evrensel_kurum": evrensel, "tatil_yuklendi": bool(tatil),
        "tam_ay": [ix_ay(i) for i in kal[kal.tam].index], "eksik_ay": [ix_ay(i) for i in kal[~kal.tam].index],
        "hisse_ay_ok": int(kal.hisse_ok.sum()), "delta_satir": len(d), "delta_ay": sorted({ix_ay(t) for t in d.t}), "dislanan_hisse_ay": sorted(f"{h} {ix_ay(i)}" for h, i in dislanan),
        "rapor_ay": ham["rapor_ay"], "esik": ESIK, "esik_zayif": ESIK_ZAYIF,
        "fon_kolu": sdf[sdf.etiket == "FON_KOLU"].kurum.tolist(), "zayif": sdf[sdf.etiket == "ZAYIF"].kurum.tolist(),
        "oneri": "ETIKET" if (sdf.etiket == "FON_KOLU").any() else "DUSUR",
    }
    (CIKTI / "ozet.json").write_text(json.dumps(ozet, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return ozet


if __name__ == "__main__":
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--onbellek", action="store_true", help="veri/b20/ham_*.json varsa MCP'ye gitme")
    ap.add_argument("--fon-lot", action="store_true", help="fon_lot.csv'yi tazele")
    a = ap.parse_args()
    if a.fon_lot:
        print(json.dumps(fon_lot_tazele(a.onbellek), ensure_ascii=False))
    o = calis(a.onbellek)
    print(json.dumps({k: o[k] for k in ("evrensel_kurum", "tam_ay", "eksik_ay", "hisse_ay_ok", "delta_satir", "oneri", "fon_kolu", "zayif")},
                     ensure_ascii=False))
    print(pd.read_csv(CIKTI / "olcu.csv").to_string(index=False, max_colwidth=12))
