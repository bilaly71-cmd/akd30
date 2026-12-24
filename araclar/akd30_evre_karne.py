"""AKD30 gün raporu KARNESİ (07.11.2026, Bilal: "hikaye anlatmak yetmez, anlattığı şey sonra ne oldu?"). LLM'siz.

Üç katman (sayfa /akd30-gun "Karne" bölümü):
  A  Evre karnesi (dakikalık, her akşam büyür): hikayedeki her kurum evresinden sonra hisse XU030'a göre evre yönünde
     gitti mi? Ufuk: +30 dk, gün kapanışı, ertesi gün kapanışı. GERİYE DÖNÜK: evrenin bittiği an ancak sonradan belli
     olur (zikzak), bu yüzden işlem sinyali değil, "anlatının doğruluğu" ölçüsü.
  B  Akşam sinyali (look-ahead YOK, akşam bilinir): hisse-gün başına BofA neti, günün 1. net alıcısı/satıcısı, son
     45 dk akışı → ertesi gün kapanış-kapanış, XU030'a göre fazla getiri.
  C  2 yıllık geçmiş (akd30_kanit.py → kurum_karne.json; 2024-10 → , T+1 kapanış girişi, XU100'e göre, %0,2 maliyet):
     günün oyuncularının kurum ve kurum×hisse karnesi. Burada yalnız okunur.
Yön işaretli getiri: alım +r, satım −r (r = hisse − XU030, puan). |r| < 0,05 → nötr (isabet paydasına girmez).
Hüküm etiketi: n < 20 ya da < 20 gün "erken"; Wilson %90 alt sınır > 0,5 "işaret var"; üst sınır < 0,5 "ters işaret"; yoksa "belirsiz".
Wilson'a olay sayısı değil ETKİN sayı girer (etkin_n: aynı günün olayları bağlı). 24.12.2026'ya dek olay sayısı giriyordu: 37 günlük gerçek
kayıtta etkisiz satıra ortalama %29 olasılıkla damga vuruyordu (hedef %10; "BofA topladı" +30 dk %51), şimdi %10. O gün 28 hükmün 4'ü
"belirsiz"e döndü (BofA günü alıcı/satıcı kapattı → ertesi gün; diğer büyük oyuncu topladı → kapanış, ertesi gün).
Çıktı: TAKAS_KOK/data/raw/akd30_pano/gunluk/karne.json (akd30-kopyala → /arsiv/akd30/gunluk/karne.json).
Kullanım: python akd30_evre_karne.py   (akd30_hikaye.py sonunda da çağrılır)
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_hikaye as H  # noqa: E402
import hak_orani as hak  # noqa: E402

KARNE_2Y = H.KOK / "data/raw/akd30_pano/kurum_karne.json"
NOTR = 0.05


def kapanis(gun: str) -> dict:
    """{hisse: (ilk fiyat, son fiyat)} gün dakikalık dosyasından (XU030 dahil)."""
    p = H.ANLIK / gun / "fiyat_1dk.json"
    if not p.exists():
        return {}
    f = json.loads(p.read_text(encoding="utf-8")).get("f", {})
    out = {}
    for h, d in f.items():
        if d:
            ks = sorted(d, key=H.dk)
            out[h] = (d[ks[0]], d[ks[-1]])
    return out


def wilson(k: float, n: float, z: float = 1.645) -> tuple[float, float]:
    if not n:
        return 0.0, 1.0
    p = k / n
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    b = 1 + z * z / n
    return (p + z * z / (2 * n) - m) / b, (p + z * z / (2 * n) + m) / b


def etkin_n(gunler: list[tuple[int, int]]) -> float:
    """Gün gün [(tutan, toplam)] → bağımsız olay karşılığı. Aynı günün evreleri aynı piyasayı paylaşır; isabet oranının gün kümeli
    hatası, olaylar bağımsız sayılınca çıkan hatanın karece kaç katıysa sayı o kadar küçülür (hiç büyümez)."""
    n, k, g = sum(t for _, t in gunler), sum(a for a, _ in gunler), len(gunler)
    if g < 2 or not 0 < k < n:
        return float(n)
    p = k / n
    kume = sum((a - p * t) ** 2 for a, t in gunler) * g / (g - 1)
    return n / max(kume / (n * p * (1 - p)), 1.0)


def hukum(k: int, n: int, gun: int, etkin: float | None = None) -> str:
    """20 olay ve 20 günden önce hüküm yok. etkin: etkin_n (verilmezse olaylar bağımsız sayılır)."""
    if n < 20 or gun < 20:
        return "erken"
    m = etkin or n
    lo, hi = wilson(k * m / n, m)
    return "işaret var" if lo > 0.5 else "ters işaret" if hi < 0.5 else "belirsiz"


class Kova:
    def __init__(self, etiket: str, aciklama: str = ""):
        self.etiket, self.aciklama, self.r = etiket, aciklama, {"30": [], "kap": [], "ert": []}
        self.gunler: dict = {}

    def ekle(self, ufuk: str, r: float | None, gun: str):
        if r is not None:
            self.r[ufuk].append(r)
            self.gunler.setdefault(ufuk, {}).setdefault(gun, []).append(r)

    def ozet(self) -> dict:
        o = {"etiket": self.etiket, "aciklama": self.aciklama}
        for u, rs in self.r.items():
            pz = [x for x in rs if abs(x) >= NOTR]
            k = sum(1 for x in pz if x > 0)
            gg = self.gunler.get(u, {})
            gort = [sum(v) / len(v) for v in gg.values()]
            gk = [(sum(1 for x in v if x >= NOTR), sum(1 for x in v if abs(x) >= NOTR)) for v in gg.values()]
            etkin = etkin_n([x for x in gk if x[1]])
            o[u] = {"n": len(rs), "isabet": round(k / len(pz), 3) if pz else None,
                    "ort": round(sum(rs) / len(rs), 2) if rs else None, "gun": len(gg),
                    "gun_tutan": sum(1 for v in gort if v > 0), "etkin": round(etkin), "hukum": hukum(k, len(pz), len(gg), etkin)}
        return o


def rel(h_a, h_b, x_a, x_b):
    if not (h_a and h_b and x_a and x_b):
        return None
    return (h_b / h_a - 1) * 100 - (x_b / x_a - 1) * 100


def hesapla() -> dict:
    gunluk = sorted(p.stem for p in H.CIKTI.glob("20*.json"))
    tum_gunler = sorted(p.name for p in H.ANLIK.iterdir() if p.is_dir() and (p / "fiyat_1dk.json").exists())
    A = {k: Kova(*v) for k, v in {
        "bofa_al": ("BofA topladı", ""), "bofa_sat": ("BofA elden çıkardı", ""),
        "diger_al": ("Diğer büyük oyuncu topladı", ""), "diger_sat": ("Diğer büyük oyuncu elden çıkardı", ""),
        "emilim": ("Fiyata karşı (düşerken toplama / yükselirken verme)", "emilim: karşı taraf yorulunca dönüş beklenir"),
        "trend": ("Fiyatla aynı yön (yükselirken toplama)", "akış fiyatı itiyor"),
        "pay_buyuk": ("Evre payı ≥ %30 (pencere hacminin)", "tek kurumun ağırlığı yüksek"),
        "pay_kucuk": ("Evre payı < %15", ""),
    }.items()}
    B = {k: Kova(*v) for k, v in {
        "bofa_al": ("BofA günü net alıcı kapattı (≥ hacmin %2'si)", ""),
        "bofa_sat": ("BofA günü net satıcı kapattı (≥ hacmin %2'si)", ""),
        "lider_al": ("Günün 1. net alıcısının yönü (alım)", "her hissede en büyük alıcı"),
        "gec_al": ("Son 45 dk büyük alım", ""), "gec_sat": ("Son 45 dk büyük satış", ""),   # GOLGE_B
    }.items()}
    son_ornek = []
    for gun in gunluk:
        d = json.loads((H.CIKTI / f"{gun}.json").read_text(encoding="utf-8"))
        fy, _, _, _ = H.yukle(gun)
        xu = fy.get("XU030") or {}
        sonraki = next((g for g in tum_gunler if g > gun), None)
        ert = kapanis(sonraki) if sonraki else {}
        for x in d["hisseler"]:
            h, f = x["kod"], fy.get(x["kod"]) or {}
            son = H.dk(x["son_an"])
            kap_h, kap_x = H.fiyat_an(f, son + 30), H.fiyat_an(xu, son + 30) if xu else None
            e_h, e_x = (ert.get(h) or (None, None))[1], (ert.get("XU030") or (None, None))[1]
            e_h = e_h and e_h / hak.oran(h, sonraki)      # 24.12: ertesi gün temettü ya da bölünmeyse fiyat bugünün ölçeğine
            # ---- A: evreler
            for a in x["aktorler"]:
                for e in a["evreler"]:
                    s = 1 if e["yon"] == "al" else -1
                    t1 = H.dk(e["t1"])
                    p1, x1 = e["f1"], H.fiyat_an(xu, t1) if xu else None
                    r30 = rel(p1, H.fiyat_an(f, t1 + 30), x1, H.fiyat_an(xu, t1 + 30) if xu else None) if t1 < son - 5 else None
                    rk = rel(p1, kap_h, x1, kap_x) if t1 < son - 5 else None
                    re_ = rel(p1, e_h, x1, e_x)
                    vals = {"30": r30, "kap": rk, "ert": re_}
                    keys = [("bofa_" if a["k"] == H.BOFA else "diger_") + e["yon"]]
                    keys.append("emilim" if s * (e["d1"] - e["d0"]) < 0 else "trend")
                    if e.get("pay") is not None:
                        keys += ["pay_buyuk"] if e["pay"] >= 0.30 else ["pay_kucuk"] if e["pay"] < 0.15 else []
                    for u, v in vals.items():
                        for k in keys:
                            A[k].ekle(u, None if v is None else s * v, gun)
            # ---- B: akşam sinyali (yalnız ertesi gün)
            r_ert = rel(kap_h, e_h, kap_x, e_x)
            if r_ert is None:
                continue
            vol = x["hacim"] or 1
            bofa = next((a for a in x["aktorler"] if a["k"] == H.BOFA), None)
            if bofa is None:
                bofa = next((r for r in x["alicilar"] + x["saticilar"] if r["k"] == H.BOFA), None)
            if bofa and abs(bofa["tl"]) >= 0.02 * vol:
                B["bofa_al" if bofa["tl"] > 0 else "bofa_sat"].ekle("ert", (1 if bofa["tl"] > 0 else -1) * r_ert, gun)
            if x["alicilar"]:
                B["lider_al"].ekle("ert", r_ert, gun)
            for g in x["gec"][:1]:
                B["gec_al" if g["tl"] > 0 else "gec_sat"].ekle("ert", (1 if g["tl"] > 0 else -1) * r_ert, gun)
    for k in B.values():
        k.r = {"ert": k.r["ert"]}
    out_B = []
    for k in B.values():
        o = k.ozet()
        out_B.append(o)
    return {"A": [k.ozet() for k in A.values()], "B": out_B, "gunler": gunluk}


def gecmis_2y() -> dict:
    """C: 2 yıllık kurum karnesi (yalnız oku). {kurum: {...}, 'kurum|hisse': {...}} sade alanlarla."""
    if not KARNE_2Y.exists():
        return {}
    d = json.loads(KARNE_2Y.read_text(encoding="utf-8"))
    def sade(v):
        return {k: v.get(k) for k in ("n", "isabet_1g", "ort_1g", "q_1g", "isabet_5g", "ort_5g", "q_fdr", "stil")}
    return {"uretim": d.get("uretim"), "veri": (d.get("yontem") or {}).get("veri"), "kiyas": "XU100",
            "kurum": {k: sade(v) | {"ad": v.get("ad")} for k, v in d.get("kurum", {}).items() if (v.get("n") or 0) >= 30},
            "kurum_hisse": {k: sade(v) for k, v in d.get("kurum_hisse", {}).items() if (v.get("n") or 0) >= 30}}


GOLGE_B = ("Son 45 dk büyük alım", "Son 45 dk büyük satış")   # 17.11 #27: B tablosundan çıktı, ölçüm sürüyor


def anlatim(r: dict, c: dict) -> list[str]:
    """Okumalık 3-5 cümle (yalnız sayının taşıdığı kadar)."""
    s = []
    n_g = len(r["gunler"])
    s.append(f"Dakikalık kayıt {n_g} gün; evre karnesi ancak 20 işlem günü civarında konuşmaya başlar, şimdilik çoğu satır \"erken\"." if n_g < 20 else
             f"Dakikalık kayıt {n_g} gün. Aynı günün hareketleri aynı piyasayı paylaştığı için tek tek kanıt sayılmaz; hüküm, sonucun günden güne tutarlı olup olmadığına bakar.")
    bofa = (c.get("kurum") or {}).get(H.BOFA)
    if bofa and bofa.get("isabet_1g") is not None:
        q = bofa.get("q_1g")
        anl = "istatistikte anlamlı" if q is not None and q < 0.10 else "anlamsız"
        s.append(f"2 yıllık geçmişte BofA'nın büyük net günlerinden (n={bofa['n']:,}".replace(",", ".")
                 + f") sonraki gün hisse, BofA'nın yönünde yalnız %{bofa['isabet_1g'] * 100:.0f} gitti "
                 f"(ort. {H.sayi(bofa['ort_1g']).replace('-', '−')} puan, {anl}). Yani \"BofA aldı\" tek başına ertesi gün için alım sinyali değil; "
                 f"tarz {bofa.get('stil')}: düşene alıyor.")
    em = next((x for x in r["A"] if x["etiket"].startswith("Fiyata karşı")), None)
    tr = next((x for x in r["A"] if x["etiket"].startswith("Fiyatla")), None)
    if em and tr and em["kap"]["n"] and tr["kap"]["n"]:
        bas, son = (f"İlk {n_g} günün eğilimi (hüküm değil)", ("", "")) if n_g < 20 else (f"{n_g} günde", tuple(f", {x['kap']['hukum']}" for x in (em, tr)))
        s.append(f"{bas}: fiyata karşı evrelerde kapanışa isabet %{(em['kap']['isabet'] or 0) * 100:.0f} (n={em['kap']['n']}{son[0]}), "
                 f"fiyatla aynı yöndekilerde %{(tr['kap']['isabet'] or 0) * 100:.0f} (n={tr['kap']['n']}{son[1]}).")
    return s


def yaz() -> dict:
    r = hesapla()
    c = gecmis_2y()
    # 17.11 T2_C #27: "Son 45 dk büyük alım/satış" (gec_al n11 %45 · gec_sat n10 %38, ikisi de "erken")
    # GÖLGE -> B tablosundan çıkar, `golge` altına taşınır. Besleme ve ölçüm aynen sürer; eski
    # arşivlerde ikisi B'de kalır (okuyucu kr.B.forEach anahtar-genel, kırılmaz).
    b_gor = [x for x in r["B"] if x["etiket"] not in GOLGE_B]
    b_golge = [x for x in r["B"] if x["etiket"] in GOLGE_B]
    out = {"uretim": dt.datetime.now().isoformat(timespec="minutes"), "gunler": r["gunler"], "notr": NOTR,
           "A": r["A"], "B": b_gor, "golge": b_golge, "C": c, "anlatim": anlatim(r, c)}
    H.CIKTI.mkdir(parents=True, exist_ok=True)
    (H.CIKTI / "karne.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"akd30_evre_karne: {len(r['gunler'])} gün, A {sum(x['kap']['n'] for x in r['A'][:4])} evre, "
          f"B {sum(x['ert']['n'] for x in r['B'])} hisse-gün, C {len(c.get('kurum_hisse', {}))} kurum×hisse")
    return out


if __name__ == "__main__":
    o = yaz()
    for x in o["A"] + o["B"]:
        print(" ", x["etiket"][:44].ljust(44), {u: (v["n"], v["isabet"], v["ort"], v["hukum"]) for u, v in x.items() if isinstance(v, dict)})
    print("\n".join(o["anlatim"]))
