"""17.12.2026: B07 puanlayıcı — kart AKD30-B07-GERIALIM-1712 (sürüm 3, MÜHÜRLÜ 17.12 04:04) birebir. GETİRİSİZ: fiyat
dosyası açılmaz, T+k fazlası hesaplanmaz.

Kapı/istatistik işlevleri ve sabitleri kap_geri_alim'den (kg; kod_sha mühürlü, DEĞİŞTİRİLMEZ), AKD yükleme / takvim / ilk-5
olcu_b06'dan (DEĞİŞTİRİLMEZ) import edilir. Burada yalnız kartın kg'de hazır olmayan adımları var:
  - on_kapi: kg.g_on_kapi + kart veri_muhru.kural'ın kg'de olmayan iki şartı (AKD iki değer = olcu_b06.veri_muhru, kod_sha)
  - kapsam_araliklari / program_araliklari / bilinen_gunleri: olay_tanimi.plasebo 'bilinen_gun(h)'
  - birim_b (ikincil 6 b, birincilden ÖNCE: şüpheli hisse G'den çıkar), birim_ac (ikincil 6 a/c)
  - y_degerlendir + kayit: uygun Y günü (birim), isabet + b̂ (metrik.isabet/b_sapka), plasebo P_i (metrik.plasebo/P_i)
  - birincil: p_Y, p_P, D, Wilson, küme, küme permütasyon, küme bootstrap, hisse-eşit, en büyük hariç → kg.kapi_hukum
  - ikinciller 1-7, otopsi_plani tabloları, kaçan Y günlerinin nedeni
Koşu (cwd C:/dev/akd30):
  python araclar/olcu_b07.py kapi                    yalnız ön kapı (sonuç hesaplamaz)
  python araclar/olcu_b07.py g [--duzeltme NEDEN]    G TEK koşu → veri/b07_G.json + ≤ 30 satır özet
Çıkış: 0 tamam · 3 ön kapı tutmadı (G sonucu yazılmaz, hiçbir sonuç hesaplanmaz) · 4 G zaten koştu (yeniden koşu yalnız
--duzeltme ile; eski sonuç arşivlenir, fark kaydedilir: kart kapi.hukum_kapsami)."""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

ARAC = Path(__file__).resolve().parent
AKD = ARAC.parent
VERI = AKD / "veri"
sys.path.insert(0, str(ARAC))

import kap_geri_alim as kg  # noqa: E402  DEĞİŞTİRİLMEZ (kart veri_muhru.kod_sha)
import olcu_b06 as O6  # noqa: E402  DEĞİŞTİRİLMEZ

KART = AKD / "onkayit" / "AKD30-B07-GERIALIM-1712.json"
SONUC = VERI / "b07_G.json"
B06_G = VERI / "b06_G.json"
G_BAS, G_BIT = "2024-10-07", "2026-12-16"         # kart olay_tanimi.pencere (G: AKD CAL ilk günü → DONDUR)
HARIC_T = O6.HARIC_T                                # kart haric[0] (B06/B16 ile aynı): ne Y ne plasebo günü
YARIM = O6.ARIFE_G                                  # T_esle yarım gün eşiği (b07_v3_sayim.py ile aynı; plasebo dış günleri)
ARIFE_EK = frozenset({"2024-10-28"})                # YALNIZ otopsi gün tipi etiketi (ARIFE_G 2025'ten başlar) 🟡
V1_GRUP = {"ISCTR": "IYM", "SISE": "IYM", "KCHOL": "YKR", "TUPRS": "YKR", "FROTO": "YKR", "TOASO": "YKR", "YKBNK": "YKR",
           "SAHOL": "AKM", "AKBNK": "AKM", "GARAN": "GRM", "VAKBN": "VKY", "EREGL": "OYA"}   # kart v1_ozet; otopside YALNIZ etiket
B06_ANAHTAR = ("olaylar[].h", "olaylar[].T", "olaylar[].yeni[].kurum", "olaylar[].yeni[].sira")   # ikincil 3 alan süzgeci


# ---------------------------------------------------------------- küçük yardımcılar
def _sha(yol) -> str:
    return hashlib.sha256(Path(yol).read_bytes()).hexdigest()


def _jload(yol):
    return json.load(open(yol, encoding="utf-8"))


def yabanci_kodlar(yol: Path = ARAC / "sinyal_lab.py") -> frozenset:
    """sinyal_lab.YABANCI (yabancı/kurumsal ağırlıklı aracı kodlar), modül ÇALIŞTIRILMADAN ast ile okunur; yalnız otopsi etiketi."""
    try:
        for n in ast.parse(Path(yol).read_text(encoding="utf-8")).body:
            if isinstance(n, ast.Assign) and any(getattr(t, "id", None) == "YABANCI" for t in n.targets):
                return frozenset(ast.literal_eval(n.value))
    except (OSError, SyntaxError, ValueError):
        pass
    return frozenset()


def alt_ozet(kay: list[dict]) -> dict:
    """n, k, p_Y, p_P, D, Wilson (bilgi satırları; hüküm yok)."""
    n = len(kay)
    if not n:
        return {"n": 0}
    k = int(sum(r["H"] for r in kay))
    pY, pP = k / n, sum(r["P"] for r in kay) / n
    return {"n": n, "k": k, "p_Y": pY, "p_P": pP, "D": pY - pP, "wilson": list(kg.wilson(k, n))}


def grupla(kay: list[dict], anahtar) -> dict:
    f = anahtar if callable(anahtar) else (lambda r: r.get(anahtar))
    g = defaultdict(list)
    for r in kay:
        g[str(f(r))].append(r)
    return {a: alt_ozet(L) for a, L in sorted(g.items())}


def tercil(kay: list[dict], alan: str) -> dict:
    """Sıra tabanlı tercil (değer, h, T sırası; T1 en küçük) × isabet."""
    v = sorted((r[alan], r["h"], r["T"]) for r in kay if r.get(alan) is not None)
    m = len(v)
    ix = {(h, T): min(2, 3 * i // m) for i, (_, h, T) in enumerate(v)}
    g = defaultdict(list)
    for r in kay:
        if (r["h"], r["T"]) in ix:
            g[ix[(r["h"], r["T"])]].append(r)
    return {f"T{t + 1}": {**alt_ozet(L), "aralik": [min(r[alan] for r in L), max(r[alan] for r in L)]}
            for t, L in sorted(g.items())}


def dagilim(v: list) -> dict:
    v = sorted(x for x in v if x is not None)
    return {"n": len(v), "min": v[0], "medyan": v[len(v) // 2], "max": v[-1]} if v else {"n": 0}


# ---------------------------------------------------------------- ön kapı (kart veri_plani 2-4 + veri_muhru.kural)
def on_kapi(kart: dict, dogrula_yollari: dict | None = None, detay_yol=None, veri_eki_yollari=None, muhur=None,
            akd_muhru: dict | None = None, kod_yol=None) -> dict:
    """kg.g_on_kapi(dogrula iki ay, detay-G meta, tablo_y raporu (kesim G_Y_KESIM), kg.veri_eki_dogrula(kg.veri_eki_dosyalari()))
    + kart veri_muhru.kural'ın kg.g_on_kapi'de olmayan iki şartı: AKD iki değer (olcu_b06.veri_muhru ↔ kart) ve kod_sha
    (kap_geri_alim.py ↔ kart). Biri tutmazsa kod 3. Varsayılan yollar kg'den; parametreler yalnız sentetik test için."""
    dy = dogrula_yollari or {ay: kg.dogrula_yolu(ay) for ay in kg.DOGRULA_AYLAR}
    dog = {ay: (_jload(p) if Path(p).exists() else None) for ay, p in dy.items()}
    detay_yol = Path(detay_yol or kg.DETAY_G)
    try:
        det = _jload(detay_yol) if detay_yol.exists() else None
    except (json.JSONDecodeError, UnicodeDecodeError):         # yazılırken okunan yarım dosya → detay_G_eksik
        det = None
    tablo = kg.tablo_y(det.get("bildirimler") or [], kg.EVREN, kg.G_Y_KESIM) if det else None
    ek = kg.veri_eki_dogrula(veri_eki_yollari or kg.veri_eki_dosyalari(), muhur or kg.MUHUR)
    kod, ned = kg.g_on_kapi(dog, (det or {}).get("meta"), tablo[1] if tablo else None, ek)
    ned = list(ned)
    am = O6.muhur_dogrula(kart, akd_muhru if akd_muhru is not None else O6.veri_muhru())
    if am:
        ned.append("akd_muhru: " + "; ".join(am))
    ks = _sha(kod_yol or kg.__file__)
    if ks != kart["veri_muhru"]["kod_sha"]:
        ned.append(f"kod_sha: kart {kart['veri_muhru']['kod_sha'][:12]}… ≠ şimdi {ks[:12]}…")
    return {"kod": 3 if ned else 0, "neden": ned, "dogrula": {ay: kg.butunluk_karari(r) for ay, r in dog.items()},
            "detay_meta": (det or {}).get("meta"), "veri_eki": ek, "akd_muhru_fark": am, "kod_sha": ks,
            "tablo": tablo, "detay": det}


# ---------------------------------------------------------------- bilinen gün (kart olay_tanimi.plasebo)
def kapsam_araliklari(meta: dict | None) -> tuple[list, set, list]:
    """KAP liste kapsamı: her çekim segmenti [bas, son_tamam] (son_tamam yoksa: durmadıysa bit, durduysa kapsam yok) + yerel
    günlük arşiv [ilk, son]. kesik_gun kapsam dışı (eksik çekilmiş gün). Dönüş (aralıklar, kesik günler, notlar)."""
    m, ara, kes, notlar = meta or {}, [], set(), []
    for s in m.get("segmentler") or ([m] if m.get("bas") else []):
        son = s.get("son_tamam") or (None if s.get("durdu") else s.get("bit"))
        if s.get("bas") and son and str(son)[:10] >= str(s["bas"])[:10]:
            ara.append((str(s["bas"])[:10], str(son)[:10]))
        kes.update(str(x)[:10] for x in (s.get("kesik_gun") or ()))
    y = m.get("yerel") or {}
    if y.get("ilk") and y.get("son"):
        ara.append((str(y["ilk"])[:10], str(y["son"])[:10]))
    elif y.get("ilk"):
        notlar.append("yerel 'son' yok: yerel arşiv kapsama alınmadı (tutucu)")
    return sorted(ara), kes, notlar


def program_araliklari(detaylar: list[dict], evren=kg.EVREN, kesim: str | None = kg.G_Y_KESIM) -> dict:
    """Bilinen gün ikinci kolu: her tablolu bildirimin kümülatif tablosunda hisseye bağlanan satırların ilk-son işlem tarihi
    (bağlama, kodsuz, ileri ve kesim kuralı kg.tablo_y ile birebir: bildirim tek başına verilir). {h: [(ilk, son)]}."""
    out = defaultdict(set)
    for b in detaylar:
        d = b.get("detay") or {}
        if not d.get("ok") or not d.get("satirlar"):
            continue
        by = defaultdict(list)
        for h, T in kg.tablo_y([b], evren, kesim)[0]:
            by[h].append(T)
        for h, L in by.items():
            out[h].add((min(L), max(L)))
    return {h: sorted(v) for h, v in out.items()}


def bilinen_gunleri(cal: list[str], araliklar, kesik, prog_h) -> set:
    """bilinen_gun(h) = KAP liste kapsamı (kesik günler hariç) ∪ h'nin program tablo aralıkları; CAL günleri."""
    return ({d for d in cal if d not in kesik and any(a <= d <= b for a, b in araliklar)}
            | {d for d in cal if any(a <= d <= b for a, b in prog_h)})


# ---------------------------------------------------------------- lot birimi (ikincil 6)
def birim_b(Y: dict, Ya: dict, evren, g_bas: str = G_BAS, g_bit: str = G_BIT, haric=HARIC_T) -> dict:
    """(b), birincilden ÖNCE, ilk-5'e bakılmadan: JSON günlerinde (Σ işlem_lot/2 tanımlı) Q_T ≤ Σ işlem_lot/2. Bir Y günü bile
    tutmazsa hisse birim şüphelisi (G'den çıkar). Yalnız fazla büyük Q'yu yakalar (kart)."""
    out = {}
    for (h, T), Q in sorted(Y.items()):
        if h not in evren or not Q or Q <= 0 or not (g_bas <= T <= g_bit) or T in haric:
            continue
        v = Ya["islem"].get((T, h))
        if v is None:
            continue
        r = out.setdefault(h, {"gun": 0, "ihlal": []})
        r["gun"] += 1
        if Q > v:
            r["ihlal"].append({"T": T, "Q": Q, "islem_yarim": v})
    return out


def birim_ac(detaylar: list[dict], evren=kg.EVREN, kesim: str | None = kg.G_Y_KESIM) -> dict:
    """(a) ek metni adet = son tablo günü Σ nominal; (c) TL / Σ(nominal × fiyat) ∈ [0,99; 1,01] (kg.birim_denetim). Hisse
    teyitli ⇔ en az bir doğru VE hiç yanlış yok; teyitsiz hisseler 'birim_teyitsiz' alt grubu (hüküm yok)."""
    kes = kg.yayim(kesim) if kesim else None
    out = {}
    for b in detaylar:
        d = b.get("detay") or {}
        if not d.get("ok") or not d.get("satirlar") or (kes is not None and kg.yayim(b["zaman"]) > kes):
            continue
        r = kg.birim_denetim(d, b["zaman"])
        for h in sorted(set(b.get("kodlar") or ()) & set(evren)):
            s = out.setdefault(h, {"bildirim": 0, "a_dogru": 0, "a_yanlis": 0, "c_dogru": 0, "c_yanlis": 0, "c_oransiz": 0})
            s["bildirim"] += 1
            if r["adet_esit"] is not None:
                s["a_dogru" if r["adet_esit"] else "a_yanlis"] += 1
            if r["tl_teyit"] is not None:
                s["c_dogru" if r["tl_teyit"] else "c_yanlis"] += 1
            elif r["ek_TL"] is not None:
                s["c_oransiz"] += 1
    for s in out.values():
        s["teyitli"] = (s["a_dogru"] + s["c_dogru"]) > 0 and (s["a_yanlis"] + s["c_yanlis"]) == 0
    return out


# ---------------------------------------------------------------- uygun Y günü + isabet + plasebo
def kayit(h: str, T: str, Q: float, p: list[str], w: int, Ya: dict, rap: dict, fark: set) -> dict:
    """Uygun Y günü kaydı: H, b̂ (kg.isabet: ilk-5, [0,8; 2,0]·Q, |net − Q| en küçük, eşitlikte kod), P_i = plasebo günlerinde
    AYNI Q ile H_p ortalaması; otopsi alanları (b̂ sırası, |net − Q|/Q, isabetsizde Q'ya en yakın kurumun net/Q oranı)."""
    sira = Ya["sira"].get((T, h), [])
    top = list(sira)[:kg.ISABET_ILK]
    H, b = kg.isabet(sira, Q)
    r = {"h": h, "T": T, "Q": Q, "H": int(H), "b": b, "w": w, "n_plasebo": len(p), "plasebo": list(p),
         "kaynak_no": (rap.get("kaynak") or {}).get((h, T)), "karar": (rap.get("karar") or {}).get((h, T)),
         "tablo_fark": (h, T) in fark, "ilk5": [[k, n] for k, n in top], "ilk5_toplam": sum(n for _, n in top),
         "yarim": Ya["yarim"].get((T, h)), "islem": Ya["islem"].get((T, h))}
    if H:
        j = next(i for i, (k, _) in enumerate(top) if k == b)
        r.update(b_sira=j + 1, b_net=top[j][1], b_sapma=abs(top[j][1] - Q) / Q)
    elif top:
        k, n = min(top, key=lambda x: (abs(x[1] - Q), x[0]))
        r.update(en_yakin=k, en_yakin_oran=n / Q)
    ph = []
    for d in p:
        e, kb = kg.isabet(Ya["sira"].get((d, h), []), Q)
        if e:
            ph.append([d, kb])
    r["P"] = len(ph) / len(p)
    r["plasebo_isabet"] = ph
    r["q_ilk5"] = Q / r["ilk5_toplam"] if r["ilk5_toplam"] > 0 else None
    r["q_yarim"] = Q / r["yarim"] if r["yarim"] else None
    r["q_islem"] = Q / r["islem"] if r["islem"] else None
    return r


def y_degerlendir(Y: dict, rap: dict, Ya: dict, bild_h: dict, bilinen: dict, evren, g_bas: str = G_BAS, g_bit: str = G_BIT,
                  haric=HARIC_T, supheli=frozenset(), yarim=YARIM):
    """Kart birim: h ∈ EVREN, T ∈ G penceresi CAL günü, T ∉ HARIC_T, Q_T > 0, (birim şüphelisi değil), AKD(T, h) var, uyarlanan
    pencerede plasebo ≥ 10. Plasebo dış günleri = kg.plasebo_dis_gunleri(h'nin HER Y günü, h'nin TÜM bildirimleri). Dönüş
    (uygun kayıtlar, kaçanlar [neden], AKD öncesi adaylar [(h, T, Q)], dış günler {h}, pencere dışı sayımı)."""
    cal, ci = Ya["cal"], set(Ya["cal"])
    yh = defaultdict(set)
    for (h, T), q in Y.items():
        if q and q > 0:
            yh[h].add(T)
    dis = {h: kg.plasebo_dis_gunleri(sorted(yh[h]), bild_h.get(h, ()), cal, yarim) for h in sorted(set(yh) | set(bild_h))}
    fark = {(f["h"], f["T"]) for f in rap.get("fark_liste") or ()}
    uygun, kacan, aday, disari = [], [], [], Counter()
    for (h, T), Q in sorted(Y.items()):
        if h not in evren or not Q or Q <= 0:
            continue
        if not g_bas <= T <= g_bit:
            disari["pencere_disi"] += 1
            continue
        neden = "haric_T" if T in haric else "cal_disi" if T not in ci else "birim_supheli" if h in supheli else None
        p, w = [], None
        if neden is None:
            aday.append((h, T, Q))
            if T not in Ya["var"].get(h, ()):
                neden = "akd_yok"
            else:
                p, w = kg.plasebo_uyarlanan(Ya["var"].get(h, set()), dis.get(h, []), T, takvim=cal,
                                            bilinen=bilinen.get(h, set()), haric=haric)
                if w is None:
                    neden = "plasebo_az"
        if neden:
            kacan.append({"h": h, "T": T, "Q": Q, "neden": neden, **({"plasebo_90": len(p)} if neden == "plasebo_az" else {})})
            continue
        uygun.append(kayit(h, T, Q, p, w, Ya, rap, fark))
    return uygun, kacan, aday, dis, dict(disari)


# ---------------------------------------------------------------- birincil + kapı
def birincil(kay: list[dict], karar: dict | None) -> dict:
    """Kart metrik + kapi.kural: p_Y (Wilson %95), p_P, D, küme (kg.kume_ata: karar tarihi, yoksa > 60 gün), küme işaret çevirme
    p (kg.kume_permutasyon, 10.000, tohum 1712), küme bootstrap %2,5 (kg.kume_bootstrap_alt), hisse-eşit (≥ 3 Y), en büyük hisse
    hariç → kg.kapi_hukum. Bilgi: gün düzeyi p, ≥ 1 Y günlü hisse-eşit, pencere dağılımı, küme boyutları. Kayıtlara _kume yazar."""
    kay = sorted(kay, key=lambda r: (r["h"], r["T"]))
    km = kg.kume_ata([(r["h"], r["T"]) for r in kay], karar)
    for r in kay:
        r["_kume"] = km[(r["h"], r["T"])]
        r["kume"] = f"{r['_kume'][0]}|{r['_kume'][1]}"
    n = len(kay)
    H, P, hs, ku = [r["H"] for r in kay], [r["P"] for r in kay], [r["h"] for r in kay], [r["_kume"] for r in kay]
    k = int(sum(H))
    pY, pP = (k / n, sum(P) / n) if n else (None, None)
    D = pY - pP if n else None
    d = [a - b for a, b in zip(H, P)]
    p_kume = kg.kume_permutasyon(d, ku)
    boot, K = kg.kume_bootstrap_alt(H, ku)
    he_p, he_s = kg.hisse_esit(H, hs)
    hr = kg.en_buyuk_haric(H, P, hs)
    hk, ned = kg.kapi_hukum(n, k, D if n else 0.0, p_kume, boot, K, he_p, he_s, hr["p_Y"])
    he1 = kg.hisse_esit(H, hs, 1)
    kb, ki = Counter(ku), Counter()
    for x, c in zip(H, ku):
        ki[c] += x
    return {"n": n, "k": k, "p_Y": pY, "wilson": list(kg.wilson(k, n)), "p_P": pP, "D": D, "p_kume": p_kume, "boot_alt": boot,
            "K": K, "hisse_esit": he_p, "hisse_ge3": he_s, "haric": {**hr, "wilson": list(hr["wilson"])}, "hukum": hk,
            "neden": ned,
            "bilgi": {"p_gun": kg.isaret_permutasyon(d), "hisse_esit_ge1": he1[0], "hisse_ge1": he1[1],
                      "pencere": dict(sorted(Counter(str(r["w"]) for r in kay).items())),
                      "kume_boyut": [{"kume": f"{c[0]}|{c[1]}", "gun": kb[c], "isabet": ki[c]} for c in sorted(kb)]}}


# ---------------------------------------------------------------- ikinciller
def kurum_tutarliligi(kay: list[dict]) -> dict:
    """İkincil 1: isabet günü ≥ 3 olan hissede b̂'nin mod payı (eşitlikte kod alfabetik)."""
    by = defaultdict(list)
    for r in kay:
        if r["H"]:
            by[r["h"]].append(r["b"])
    out = {}
    for h, L in sorted(by.items()):
        if len(L) >= 3:
            c = Counter(L)
            mk = min(c, key=lambda x: (-c[x], x))
            out[h] = {"isabet": len(L), "mod": mk, "mod_pay": c[mk] / len(L), "dagilim": dict(sorted(c.items()))}
    return out


def b06_olaylar(yol: Path = B06_G) -> list[dict] | None:
    """İkincil 3 alan süzgeci: b06_G.json'dan YALNIZ olaylar[].h, .T, .yeni[].kurum, .yeni[].sira okunur (getiri/fiyat yok)."""
    if not Path(yol).exists():
        return None
    return [{"h": o["h"], "T": o["T"], "yeni": [{"kurum": y["kurum"], "sira": y["sira"]} for y in o.get("yeni") or ()]}
            for o in _jload(yol).get("olaylar") or ()]


def b06_kirlenme(olaylar: list[dict] | None, Y: dict, kay: list[dict]) -> dict:
    """İkincil 3: B06 bayraklı olaylarından (yeni oyuncu sıra ≤ 3) kaçının (h, T)'si Y günü ve b̂ = o olayın yeni oyuncusu (olgu)."""
    if olaylar is None:
        return {"durum": "b06_G.json yok: okunmadı", "okunan_anahtar": list(B06_ANAHTAR)}
    ev = sorted({(o["h"], o["T"], y["kurum"]) for o in olaylar for y in o["yeni"]
                 if y.get("sira") is not None and y["sira"] <= O6.BAYRAK_SIRA})
    ys = {k for k, q in Y.items() if q and q > 0}
    uy = {(r["h"], r["T"]): r for r in kay}
    bs = [e for e in ev if (e[0], e[1]) in uy and uy[(e[0], e[1])]["b"] == e[2]]
    return {"okunan_anahtar": list(B06_ANAHTAR), "olay": len(ev), "Y_gunu": sum((e[0], e[1]) in ys for e in ev),
            "uygun_Y": sum((e[0], e[1]) in uy for e in ev), "b_sapka_yeni_oyuncu": len(bs),
            "pay": len(bs) / len(ev) if ev else None, "liste": [list(e) for e in bs]}


def nokta_zaman(aday: list, sur: dict | None, Ya: dict, dis: dict, bilinen: dict, haric=HARIC_T, evren=O6.EVREN) -> dict:
    """İkincil 5: T ve plasebo AKD'si YALNIZ dosya tarihi = gün JSON (olcu_b06.T_surumu). T sürümü yoksa Y günü düşer (sonraki
    dosyadan ALINMAZ); plasebo aynı uyarlanan kural (≥ 10), aynı dış günler, aynı bilinen süzgeci, yalnız nokta-zaman günleri."""
    if sur is None:
        return {"durum": "surum yok: hesaplanmadı"}
    nz = {}
    for d, h in sur:
        if h in evren:
            r = O6.T_surumu(sur, d, h)
            if r:
                nz[(d, h)] = r
    Yn = O6.akd_yapisi(nz, evren)
    kay, dus, pen = [], Counter(), Counter()
    for h, T, Q in aday:
        if (T, h) not in nz:
            dus["T_dosyasi_yok"] += 1
            continue
        p, w = kg.plasebo_uyarlanan(Yn["var"].get(h, set()), dis.get(h, []), T, takvim=Ya["cal"],
                                    bilinen=bilinen.get(h, set()), haric=haric)
        if w is None:
            dus["plasebo_az"] += 1
            continue
        pen[str(w)] += 1
        H, _ = kg.isabet(Yn["sira"].get((T, h), []), Q)
        P = sum(kg.isabet(Yn["sira"].get((d, h), []), Q)[0] for d in p) / len(p)
        kay.append({"h": h, "T": T, "H": int(H), "P": P})
    return {**alt_ozet(kay), "aday": len(aday), "dusen": dict(dus), "pencere": dict(pen),
            "gunler": [[r["h"], r["T"], r["H"], r["P"]] for r in kay], "_nz": set(nz)}


def hacim_esli_ozet(kay: list[dict], Ya: dict) -> dict:
    """İkincil 7: plasebo günleri Σ|net|/2 ∈ [0,5; 2]·Y günü (kg.hacim_esli); Y gününün değeri yoksa ya da eşli plasebo kalmazsa
    o Y günü düşer. p_P, D, küme permütasyon p (birincilin kümeleriyle); hüküm yok."""
    out, dus = [], Counter()
    for r in kay:
        hac = {d: Ya["yarim"].get((d, r["h"])) for d in r["plasebo"] + [r["T"]]}
        if not hac.get(r["T"]):
            dus["Y_hacim_yok"] += 1
            continue
        ph = kg.hacim_esli(r["plasebo"], hac, r["T"])
        if not ph:
            dus["esli_plasebo_yok"] += 1
            continue
        P = sum(kg.isabet(Ya["sira"].get((d, r["h"]), []), r["Q"])[0] for d in ph) / len(ph)
        out.append({"h": r["h"], "T": r["T"], "H": r["H"], "P": P, "_kume": r["_kume"], "n_plasebo": len(ph)})
    o = alt_ozet(out)
    o["p_kume"] = kg.kume_permutasyon([x["H"] - x["P"] for x in out], [x["_kume"] for x in out]) if out else None
    o["dusen"] = dict(dus)
    o["plasebo_gun_dagilim"] = dagilim([x["n_plasebo"] for x in out])
    return o


# ---------------------------------------------------------------- otopsi
def _bant(x) -> str:
    if x is None:
        return "ilk5_bos"
    if x < 0.5:
        return "<0,5"
    if x < 0.8:
        return "0,5-0,8"
    if x <= 2.0:
        return "0,8-2"
    return "2-3" if x <= 3.0 else ">3"


def otopsi(kay: list[dict], kacan: list[dict], Ya: dict, kaynak: dict | None, nz: set | None, bac: dict) -> dict:
    """Kart otopsi_plani: isabetli / isabetsiz ayrı; hisse, program (küme), pencere, gün tipi, AKD kaynağı, nokta-zaman, tablo
    farkı, birim teyidi; b̂ türü / sırası / |net − Q|/Q; isabetsizde Q'ya en yakın kurumun net/Q bandı; plasebo isabetlerinin
    kurumu ve Q bandı; hisse p_P sırası (tekrar riski); kaçan Y günlerinin nedeni."""
    cal = Ya["cal"]
    ay_son = {}
    for d in cal:
        ay_son[d[:7]] = d
    tipler = (("arife", O6.ARIFE_G | ARIFE_EK), ("endeks", O6.ENDEKS_G), ("msci", O6.msci_gunleri(cal)),
              ("ay_sonu", set(ay_son.values())))
    yab = yabanci_kodlar()
    for r in kay:
        r["gun_tipi"] = "+".join(a for a, s in tipler if r["T"] in s) or "normal"
        r["akd_kaynak"] = (kaynak or {}).get((r["T"], r["h"]), "bilinmiyor")
        r["nokta_zaman_T"] = None if nz is None else (r["T"], r["h"]) in nz
        if r["H"]:
            r["b_tur"] = "grup_v1" if V1_GRUP.get(r["h"]) == r["b"] else ("yabanci" if r["b"] in yab else "diger")
    isb, isz = [r for r in kay if r["H"]], [r for r in kay if not r["H"]]
    gun = sum(r["n_plasebo"] for r in kay)
    pk = Counter(kb for r in kay for _, kb in r["plasebo_isabet"])
    qt = {}
    v = sorted((r["Q"], r["h"], r["T"]) for r in kay)
    for i, (_, h, T) in enumerate(v):
        qt[(h, T)] = min(2, 3 * i // len(v))
    qb = defaultdict(lambda: [0, 0, None, None])
    for r in kay:
        b = qb[f"T{qt[(r['h'], r['T'])] + 1}"]
        b[0] += len(r["plasebo_isabet"])
        b[1] += r["n_plasebo"]
        b[2] = r["Q"] if b[2] is None else min(b[2], r["Q"])
        b[3] = r["Q"] if b[3] is None else max(b[3], r["Q"])
    kh = defaultdict(Counter)
    for x in kacan:
        kh[x["h"]][x["neden"]] += 1
    hp = grupla(kay, "h")
    return {"isabetli": len(isb), "isabetsiz": len(isz),
            "hisse": hp, "program_kume": grupla(kay, "kume"), "pencere_w": grupla(kay, "w"), "gun_tipi": grupla(kay, "gun_tipi"),
            "akd_kaynak": grupla(kay, "akd_kaynak"), "nokta_zaman_T": grupla(kay, "nokta_zaman_T"),
            "tablo_fark": grupla(kay, "tablo_fark"),
            "birim_teyit": grupla(kay, lambda r: "teyitli" if (bac.get(r["h"]) or {}).get("teyitli") else "teyitsiz"),
            "b_tur": dict(sorted(Counter(r["b_tur"] for r in isb).items())), "b_tur_etiket": "grup_v1 = kart v1_ozet listesi; "
            "yabanci = sinyal_lab.YABANCI; yalnız etiket",
            "b_sira": dict(sorted(Counter(str(r["b_sira"]) for r in isb).items())),
            "b_sapma": dagilim([r["b_sapma"] for r in isb]),
            "isabetsiz_en_yakin_bant": dict(sorted(Counter(_bant(r.get("en_yakin_oran")) for r in isz).items())),
            "plasebo_kurum": {k: {"isabet": c, "pay_plasebo_gun": c / gun} for k, c in pk.most_common(20)},
            "plasebo_gun_toplam": gun,
            "plasebo_Q_tercil": {t: {"isabet": b[0], "gun": b[1], "oran": b[0] / b[1] if b[1] else None, "Q_aralik": [b[2], b[3]]}
                                 for t, b in sorted(qb.items())},
            "hisse_p_P_sirali": sorted(([h, o["p_P"], o["n"]] for h, o in hp.items()), key=lambda x: (-x[1], x[0])),
            "kacan": {"neden": dict(sorted(Counter(x["neden"] for x in kacan).items())),
                      "hisse": {h: dict(sorted(c.items())) for h, c in sorted(kh.items())}}}


def ayristirici_bilgi(detaylar: list[dict]) -> dict:
    """Kart metrik.Q / K22: detay-G sonrası fiyat_ofset None, kopya_ayni False, esit_satir > 0 sayıları (bilgi)."""
    ok = [b["detay"] for b in detaylar if (b.get("detay") or {}).get("ok") and b["detay"].get("satirlar")]
    return {"tablolu": len(ok), "fiyat_ofset_none": sum(d.get("fiyat_ofset") is None for d in ok),
            "kopya_ayni_false": sum(d.get("kopya_ayni") is False for d in ok),
            "esit_satir_gt0": sum((d.get("esit_satir") or 0) > 0 for d in ok)}


# ---------------------------------------------------------------- G hesabı (saf: girdi sözlüğü → sonuç)
def hesapla(V: dict) -> dict:
    """V: akd {(gün, hisse): [(kod, net, işlem|None)]}, detaylar (detay-G bildirimleri), bild (KAP liste bildirimleri),
    kapsam_meta (KAP liste meta), isteğe bağlı: tablo (kg.tablo_y çıktısı), kaynak (olcu_b06.kaynak_haritasi), sur
    (olcu_b06.surum_yukle), b06 (b06_olaylar), evren, g_bas, g_bit, kesim, haric, yarim."""
    ev = tuple(V.get("evren") or O6.EVREN)
    g_bas, g_bit = V.get("g_bas", G_BAS), V.get("g_bit", G_BIT)
    kesim, haric, yarim = V.get("kesim", kg.G_Y_KESIM), V.get("haric", HARIC_T), V.get("yarim", YARIM)
    Ya = O6.akd_yapisi(V["akd"], ev)
    cal, det = Ya["cal"], V["detaylar"]
    Y, rap = V.get("tablo") or kg.tablo_y(det, ev, kesim)
    bild_h = defaultdict(list)
    for b in V.get("bild") or ():
        if kg.geri_alim_mi(b):
            for h in kg.evren_kodlari(b, ev):
                bild_h[h].append(b)
    ara, kesik, knot = kapsam_araliklari(V.get("kapsam_meta"))
    prog = program_araliklari(det, ev, kesim)
    bilinen = {h: bilinen_gunleri(cal, ara, kesik, prog.get(h, ())) for h in ev}
    bb = birim_b(Y, Ya, ev, g_bas, g_bit, haric)
    supheli = {h for h, r in bb.items() if r["ihlal"]}
    bac = birim_ac(det, ev, kesim)
    kay, kacan, aday, dis, disari = y_degerlendir(Y, rap, Ya, bild_h, bilinen, ev, g_bas, g_bit, haric, supheli, yarim)
    bir = birincil(kay, rap.get("karar"))
    nzo = nokta_zaman(aday, V.get("sur"), Ya, dis, bilinen, haric, ev)
    nz = nzo.pop("_nz", None)
    hac = hacim_esli_ozet(kay, Ya)
    ot = otopsi(kay, kacan, Ya, V.get("kaynak"), nz, bac)
    teyitsiz = sorted({r["h"] for r in kay} - {h for h, s in bac.items() if s["teyitli"]})
    ik = {"1_kurum_tutarliligi": kurum_tutarliligi(kay),
          "2_v1_kayit": "kayıt (hesap yok): kart ikincil.2_v1_kayit (PPV ≤ 0,034; grup etiketi açılmaz)",
          "3_B06_kirlenme": b06_kirlenme(V.get("b06"), Y, kay),
          "4_Q_payi": {a: tercil(kay, a) for a in ("q_ilk5", "q_yarim", "q_islem")},
          "5_nokta_zaman": nzo,
          "6_lot_birimi": {"b": bb, "b_supheli_G_disi": sorted(supheli), "a_c": bac, "birim_teyitsiz_hisse": teyitsiz,
                           "birim_teyitsiz": alt_ozet([r for r in kay if r["h"] in teyitsiz]),
                           "birim_teyitli": alt_ozet([r for r in kay if r["h"] not in teyitsiz])},
          "7_hacim_esli": {**hac, "D_fark_birincil": (hac["D"] - bir["D"]) if hac.get("D") is not None and bir["D"] is not None
                           else None}}
    yg = [{k: v for k, v in r.items() if not k.startswith("_")} for r in sorted(kay, key=lambda r: (r["h"], r["T"]))]
    return {"tablo_y": {**{k: rap.get(k) for k in ("bildirim", "kesim_sonrasi", "evren_disi", "tablosuz", "cozulemedi", "kodsuz",
                                                   "ileri", "bos_nominal", "fark")},
                        "fark_liste": rap.get("fark_liste"), "tablosuz_liste": rap.get("tablosuz_liste"),
                        "cozulemedi_liste": rap.get("cozulemedi_liste")},
            "ayristirici": ayristirici_bilgi(det),
            "kapsam": {"liste_araliklari": ara, "kesik": sorted(kesik), "not": knot, "program_araliklari": prog},
            "Y_G": {"Q_pozitif_G": len(kay) + len(kacan), "uygun": len(kay), "kacan": ot["kacan"]["neden"], **disari},
            "birincil": bir, "G_hukum": bir["hukum"], "G_etiket": kg.nihai_etiket(bir["hukum"], None),
            "ikincil": ik, "otopsi": ot, "y_gunleri": yg, "kacan_liste": kacan}


# ---------------------------------------------------------------- yükleme + konsol
def yukle_hepsi(K: dict) -> dict:
    """G girdileri: AKD G birleşimi birebir B06 (b16.akd_yukle(akd_json_dosyalari(DONDUR), AKD_CSV)), detay-G (ön kapıda okunan),
    KAP liste (kg.yukle + meta), nokta-zaman sürümleri (olcu_b06.surum_yukle), b06_G.json alan süzgeciyle."""
    fs = O6.b16.akd_json_dosyalari(O6.DONDUR)
    akd, bilgi = O6.b16.akd_yukle(fs, O6.AKD_CSV)
    kap = _jload(kg.CIKTI)
    return {"akd": akd, "akd_bilgi": bilgi, "kaynak": O6.kaynak_haritasi(fs, akd), "detaylar": K["detay"]["bildirimler"],
            "tablo": K["tablo"], "bild": kap["bildirimler"], "kapsam_meta": kap.get("meta"), "sur": O6.surum_yukle()[0],
            "b06": b06_olaylar()}


def _f(x, n=3):
    return "—" if x is None else (f"{x:.{n}f}" if isinstance(x, float) else str(x))


def metin(res: dict) -> str:
    b, ik, ot = res["birincil"], res["ikincil"], res["otopsi"]
    t, hr, nz, hc = res["tablo_y"], b["haric"], ik["5_nokta_zaman"], ik["7_hacim_esli"]
    L = [f"B07 G — {res.get('kart', 'AKD30-B07-GERIALIM-1712')} (getirisiz; fiyat açılmadı)",
         f"Ön kapı: {res.get('on_kapi', {}).get('kod')} | veri eki {res.get('on_kapi', {}).get('veri_eki', {}).get('ok')}",
         f"Y tablosu: bildirim {t['bildirim']}, tablosuz {t['tablosuz']}, çözülemedi {t['cozulemedi']}, fark {t['fark']}, "
         f"kodsuz {t['kodsuz']}, ileri {t['ileri']}, kesim sonrası {t['kesim_sonrasi']}",
         f"Y (G, Q>0) {res['Y_G']['Q_pozitif_G']} → uygun {res['Y_G']['uygun']}; kaçan {res['Y_G']['kacan']}",
         f"Birim (b) şüpheli (G dışı): {ik['6_lot_birimi']['b_supheli_G_disi']}; teyitsiz: {ik['6_lot_birimi']['birim_teyitsiz_hisse']}",
         f"n {b['n']}  k {b['k']}  p_Y {_f(b['p_Y'])}  Wilson [{_f(b['wilson'][0])}; {_f(b['wilson'][1])}]  "
         f"p_P {_f(b['p_P'])}  D {_f(b['D'])}",
         f"Küme K {b['K']}  küme perm p {_f(b['p_kume'], 4)}  bootstrap %2,5 {_f(b['boot_alt'])}  | gün düzeyi p {_f(b['bilgi']['p_gun'], 4)}",
         f"Hisse-eşit (≥3 Y) {_f(b['hisse_esit'])} ({b['hisse_ge3']} hisse) | ≥1 Y {_f(b['bilgi']['hisse_esit_ge1'])} "
         f"({b['bilgi']['hisse_ge1']})",
         f"En büyük hariç ({hr['h']}): n {hr['n']} k {_f(hr['k'], 0)} p_Y {_f(hr['p_Y'])} Wilson [{_f(hr['wilson'][0])}; "
         f"{_f(hr['wilson'][1])}] p_P {_f(hr['p_P'])} D {_f(hr['D'])} (D bilgi)",
         f"Pencere {b['bilgi']['pencere']}",
         f"HÜKÜM G: {b['hukum']} {b['neden'] or ''} → etiket {res['G_etiket']}",
         f"İk.5 nokta-zaman: n {nz.get('n')} p_Y {_f(nz.get('p_Y'))} p_P {_f(nz.get('p_P'))} D {_f(nz.get('D'))} düşen {nz.get('dusen')}",
         f"İk.7 hacim eşli: n {hc.get('n')} p_P {_f(hc.get('p_P'))} D {_f(hc.get('D'))} küme p {_f(hc.get('p_kume'), 4)}",
         f"İk.3 B06: {ik['3_B06_kirlenme'].get('b_sapka_yeni_oyuncu', '—')}/{ik['3_B06_kirlenme'].get('olay', '—')}",
         f"İk.1 kurum tutarlılığı: " + ", ".join(f"{h} {v['mod']} {v['mod_pay']:.2f}" for h, v in ik["1_kurum_tutarliligi"].items()),
         f"Otopsi: isabetli {ot['isabetli']} / isabetsiz {ot['isabetsiz']}; b̂ türü {ot['b_tur']}; en yakın bant "
         f"{ot['isabetsiz_en_yakin_bant']}"]
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="B07 puanlayıcı (AKD30-B07-GERIALIM-1712)")
    sp = ap.add_subparsers(dest="kom", required=True)
    sp.add_parser("kapi")
    g = sp.add_parser("g")
    g.add_argument("--duzeltme")
    a = ap.parse_args(argv)
    kart = _jload(KART)
    K = on_kapi(kart)
    print(f"ön kapı: {K['kod']} | dogrula {K['dogrula']} | detay-G meta {K['detay_meta']} | veri eki {K['veri_eki']} | "
          f"AKD mührü {'TAMAM' if not K['akd_muhru_fark'] else 'FARKLI'} | kod_sha {K['kod_sha'][:12]}…"[:900])
    if K["kod"]:
        print("G KOŞMAZ (çıkış 3; kart veri_plani 2-4 / veri_muhru.kural). Nedenler:")
        for x in K["neden"]:
            print("  -", x)
        return 3
    if a.kom == "kapi":
        return 0
    if SONUC.exists() and not a.duzeltme:
        print(f"G zaten koştu ({SONUC.name}); kart: yeniden koşu yalnız kod hatası düzeltmesinde (--duzeltme NEDEN).")
        return 4
    res = {"kart": kart["kart"], "kart_surum": kart["surum"], "kos": dt.datetime.now().isoformat(timespec="seconds"),
           "puanlayici_sha": _sha(__file__), "kg_sha": K["kod_sha"],
           "on_kapi": {k: K[k] for k in ("kod", "neden", "dogrula", "detay_meta", "veri_eki", "akd_muhru_fark")}}
    V = yukle_hepsi(K)
    res.update(hesapla(V))
    res["akd_bilgi"] = V.get("akd_bilgi")
    if SONUC.exists():
        eski = _jload(SONUC)
        arsiv = SONUC.with_name(f"b07_G_{eski['kos'][:19].replace(':', '').replace('-', '')}.json")
        os.replace(SONUC, arsiv)
        eb = eski["birincil"]
        res["duzeltme"] = {"neden": a.duzeltme, "eski": arsiv.name, "eski_hukum": eski["G_hukum"], "eski_p_Y": eb["p_Y"],
                           "eski_D": eb["D"], "fark_p_Y": (res["birincil"]["p_Y"] or 0) - (eb["p_Y"] or 0),
                           "fark_D": (res["birincil"]["D"] or 0) - (eb["D"] or 0)}
    tmp = SONUC.with_suffix(".tmp")
    tmp.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, SONUC)
    print(metin(res))
    print(f"yazıldı → {SONUC}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
