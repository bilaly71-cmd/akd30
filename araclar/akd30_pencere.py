"""G1 (02.11.2026): zaman penceresi (Son 5/20/60 dk), "10 dk önce nasıldı" ve fiyat etkisi -> data/raw/akd30_pano/pencere.json.

Saf Python, mevcut seri dosyalarının farkından hesaplanır; akd30_alarm.tur() her turda çağırır, akd30_portal.py aynı tek POST'a
"pencere" anahtarıyla koyar (KV yazma sayısı değişmez).

Tanımlar (ekrandakiyle tutarlı):
  Kart (hisse) satırları: net TL = net lot × kurumun bugünkü ortalama işlem fiyatı ("mal", akd30_anlik ile aynı).
    Pencere: (lot şimdi − lot pencere başı) × mal şimdi. 10 dk önce: lot(an−10) × mal şimdi; sıra o andaki tüm kurumlar arasında.
  Piyasa: seri net TL (size × net.cost, akd30_alarm.piyasa_ozet ile aynı). Pencere = iki anın farkı. BIST100'ün diğer 70 hissesi
    5 dk adımlı (seri100): pencerede kendi başı/sonu ayrıca yazılır.
  Fiyat etkisi: akd30_alarm.Motor bölümleri (başlangıç = net eşiği ilk geçtiği an, tepe = bölümdeki en büyük net) ve
    fiyat_1dk.json (Fintables 1 dk). Fiyat yoksa null ("fiyat yok"), uydurma yok.
Biçim (kısa diziler, yük küçük kalsın):
  {"an", "adlar": {kurum: ad}, "p": {"5"|"20"|"60": {"bas", "bit", "kart": {hisse: [[[kurum, tl, lot]...alıcı], [...satıcı]]},
        "piyasa30": piyasa_ozet, "piyasa100": piyasa_ozet + bas100/bit100 | null}},
   "on10": {"an", "kart": {hisse: {kurum: [tl, sira]}}, "piyasa30": {kurum: [tl, sira]}, "piyasa100": {...}},   sira: +alıcı / −satıcı
   "etki": {hisse: {kurum: [bas, pb, tepe_an, pt, "a"|"s"]}}}   (bas "≤11:13" = gözlem başı; tepe şu an ise tepe_an/pt null)
G2: "skor": {"g"|"5"|"20"|"60": {hisse: akd30_alarm.skor() dizisi (sondaki null'lar kırpılır; maliyet yalnız "g")}},
    "s100": {"g"|...: [bas, bit]} (diğer 70'in aralığı),
    "lider": {"g"|...: {"30"|"100": [[en güçlü toplama 5 hisse], [en güçlü dağıtım 5 hisse]]}} (yalnız |skor| ≥ %5).
    Gün fiyat değişimi = önceki gün kapanışından (yoksa ilk 1 dk mumdan) son fiyata; maliyet farkı son fiyatla.
G3: "mg": {"bas", "adim": 5, "h": {hisse: {"k": [a1, a2, s1, s2], "n": [[kümülatif net mn TL]×4], "f": [fiyat]}}} son 60 dk
    5 dk adımlı mini grafik (t−60 … t, 13 nokta; seri daha yeni başladıysa kısa). k = 60 dk netine göre ilk 2 alıcı + ilk 2
    satıcı (yoksa null); n = (lot(an) − lot(t−60)) × mal şimdi (kartın 60 dk penceresiyle aynı tanım, son nokta = 60 dk neti);
    f = o dakikadaki 1 dk kapanış (FIYAT_TOL dk tolerans, yoksa bir önceki nokta).
    "isi": {"h": [30 kod], "s": [[kurum, [30 gün neti mn TL, 0 = yok]]...], "ilk5": [kurum...]} ana 6 kurum + izlenen dışı
    BIST30 toplam |net| ilk 5; net = net lot × mal (kartın Gün değeriyle aynı tanım, akd30_anlik).
    07.11: p[w]["isi"] aynı biçimde o pencerenin neti (kart farkıyla aynı tanım: lot farkı × mal; ilk 5 = o pencerenin).
B (03.11.2026, yalnız ekleme; skor/faz değişmedi; ölçü = seri net TL, skor() ile aynı):
    "em": {"g"|"5"|"20"|"60": {hisse: [kurum, pay%, "a"|"s"]}} emilim: faz sessiz/düşüşte toplama (ts/td) ya da sessiz/tepede
        dağıtım (ds/dy) iken o pencerede baskın taraftaki 1. kurum ve payı (kurumun neti / o tarafın toplam neti).
    "yg": {hisse: [kurum, ±%]} yoğun giriş: tek kurumun gün neti hissenin gün işlem TL'sinin ≥%25'i (+ alım, − satım).
        Farklı ölçü: "bel"deki %35 kendi tarafının (alıcılar) toplamına oran, yg toplam işlem hacmine oran.
    kurum_profil.json (A1) varsa (yoksa bu üç alan hiç yazılmaz):
    "v": {hisse: [kurum...]} gösterilen çiftlerden vurguncu (Tayvan: T alıp T+1/2 satan) etiketli olanlar.
    "skt": {"g"|"5"|"20"|"60": {hisse: skor%}} vurguncu kurumlar çıkarılarak Top-5 skor (yalnız skordan farklıysa).
    "yp": {hisse: {kurum: 0-100}} BIST30 gün ilk 2 alıcı + ilk 2 satıcının gün netinin kendi geçmiş gün netlerine göre yüzdeliği
        (geçmiş = tam gün; gün içi değer kısmi gündür, gün ilerledikçe kıyas anlamlanır).
Elle: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_pencere.py [GUN] [HH:MM]   (günü yeniden oynatıp yazar, kontrol için)
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
sys.path.insert(0, str(AKD / "araclar"))
import akd30_alarm as A  # noqa: E402
import akd30_anlik  # noqa: E402

PENCERELER = (1, 5, 15, 20, 30, 60)   # 04.11: 1/15/30 eklendi (Bilal: 1 dk 5 dk 15 dk 30 dk 1 saat); 20 kurum odası için kalır
ONCE = 10
MG_DK, MG_ADIM = 60, 5
ANA6 = ("MLB", "GRM", "YKR", "IYM", "ZRY", "AKM")   # portal IZLENEN ile aynı küme (akd30_alarm.ONEMLI)


def _stems(klasor: Path) -> list[str]:
    return sorted(p.stem for p in klasor.glob("*.json")) if klasor.exists() else []


def _an(stem: str) -> str:
    return f"{stem[:2]}:{stem[2:]}"


def _taban(stems: list[str], an: str, dakika: int, ilk_kabul: bool = True) -> str | None:
    """an−dakika anındaki ya da önceki son seri; yoksa (seri daha yeni başladı) günün ilki."""
    hedef = A.an_str(A.dk(an) - dakika).replace(":", "")
    aday = [s for s in stems if s <= hedef]
    if aday:
        return aday[-1]
    ilk = [s for s in stems if s < an.replace(":", "")]
    return ilk[0] if ilk and ilk_kabul else None


def _mal(gun: str) -> dict[str, dict[str, float]]:
    out = {}
    for h in akd30_anlik.BIST30:
        k = A._oku(A.ANLIK / gun / f"hisse_{h}.json")
        if k and k.get("satirlar"):
            out[h] = {s["kurum"]: (s.get("mal") or s.get("net_mal") or 0) for s in k["satirlar"]}
    return out


def _kart_degerleri(seri_h: list, mal_h: dict) -> dict[str, tuple[float, float]]:
    """{kurum: (lot, tl)} ; tl = lot × mal (yoksa seri TL)."""
    return {k: (lot, lot * mal_h[k] if mal_h.get(k) else nt) for k, lot, nt in seri_h}


def _sirala(deg: dict[str, float]) -> dict[str, int]:
    al = sorted([k for k, v in deg.items() if v > 0], key=lambda k: -deg[k])
    sa = sorted([k for k, v in deg.items() if v < 0], key=lambda k: deg[k])
    return {**{k: i for i, k in enumerate(al, 1)}, **{k: -i for i, k in enumerate(sa, 1)}}


def _fark_seri(simdi: dict, once: dict) -> dict:
    out = {}
    for h, sat in simdi.items():
        o = {r[0]: r for r in once.get(h, [])}
        s = {r[0]: r for r in sat}
        out[h] = [[k, (s.get(k, [k, 0, 0])[1] - o.get(k, [k, 0, 0])[1]), (s.get(k, [k, 0, 0])[2] - o.get(k, [k, 0, 0])[2])]
                  for k in set(s) | set(o)]
    return out


def _toplam(seriler: list[dict]) -> dict[str, float]:
    t: dict[str, float] = {}
    for seri in seriler:
        for sat in seri.values():
            for r in sat:
                t[r[0]] = t.get(r[0], 0.0) + r[2]
    return t


def hesapla(m: A.Motor, an: str, gun: str) -> dict:
    g = A.ANLIK / gun
    s30, s100 = _stems(g / "seri"), _stems(g / "seri100")
    oku30 = lambda st: A._oku(g / "seri" / f"{st}.json") or {}  # noqa: E731
    oku100 = lambda st: (A._oku(g / "seri100" / f"{st}.json") or {}).get("seri", {})  # noqa: E731
    seri = oku30(an.replace(":", ""))
    son100 = [s for s in s100 if s <= an.replace(":", "")]
    seri100 = oku100(son100[-1]) if son100 else {}
    mal = _mal(gun)
    adlar: dict[str, str] = {}
    ciftler: set[tuple[str, str]] = set()

    # ---- pencereler
    p = {}
    for w in PENCERELER:
        taban = _taban(s30, an, w)
        if not taban:
            p[str(w)] = None
            continue
        once = oku30(taban)
        kart = {}
        net_w: dict[str, dict[str, float]] = {}   # 07.11: pencere ısı haritası (kurum -> hisse -> TL, tüm kurumlar)
        for h, sat in seri.items():
            simdi_d, once_d = _kart_degerleri(sat, mal.get(h, {})), _kart_degerleri(once.get(h, []), mal.get(h, {}))
            fark = []
            for k in set(simdi_d) | set(once_d):
                lot = simdi_d.get(k, (0, 0))[0] - once_d.get(k, (0, 0))[0]
                tl_ = lot * mal[h][k] if mal.get(h, {}).get(k) else simdi_d.get(k, (0, 0))[1] - once_d.get(k, (0, 0))[1]
                if round(tl_):
                    fark.append([k, round(tl_), int(lot)])
                    net_w.setdefault(k, {})[h] = tl_
            al = sorted([f for f in fark if f[1] > 0], key=lambda f: -f[1])[:5]
            sa = sorted([f for f in fark if f[1] < 0], key=lambda f: f[1])[:5]
            kart[h] = [al, sa]
            for f in al + sa:
                ciftler.add((h, f[0]))
        d30 = _fark_seri(seri, once)
        p30 = A.piyasa_ozet([d30], "BIST30", an)
        p100 = None
        if son100:
            t100 = _taban(s100, _an(son100[-1]), w)
            if t100 and t100 < son100[-1]:
                p100 = A.piyasa_ozet([d30, _fark_seri(seri100, oku100(t100))], "BIST100", an)
                if p100:
                    p100.update(bas100=_an(t100), bit100=_an(son100[-1]))
        for P in (p30, p100):
            for x in (P or {}).get("alici", []) + (P or {}).get("satici", []):
                for y in x["hisseler"]:
                    ciftler.add((y["hisse"], x["kurum"]))
        p[str(w)] = {"bas": _an(taban), "bit": an, "kart": kart, "piyasa30": p30, "piyasa100": p100,
                     "isi": _isi_net(net_w, [h for h in akd30_anlik.BIST30 if h in seri], adlar)}

    # ---- 10 dk önce
    on10 = None
    t10 = _taban(s30, an, ONCE, ilk_kabul=False)
    anlik = A._oku(A.CIKTI / "anlik.json") or []
    if t10:
        once = oku30(t10)
        kart = {}
        gosterilen: dict[str, set] = {}
        for r in anlik:
            gosterilen.setdefault(r["hisse"], set()).add(r["kurum"])
        for h, kurumlar in gosterilen.items():
            dd = {k: v[1] for k, v in _kart_degerleri(once.get(h, []), mal.get(h, {})).items()}
            sr = _sirala(dd)
            kart[h] = {k: [round(dd.get(k, 0)), sr.get(k, 0)] for k in kurumlar}
        on10 = {"an": _an(t10), "kart": kart}
        p100_t = [s for s in s100 if s <= t10]
        for ad, dosya, seriler in (("piyasa30", "piyasa.json", [once]),
                                   ("piyasa100", "piyasa100.json", [once, oku100(p100_t[-1])] if p100_t else None)):
            P = A._oku(A.CIKTI / dosya)
            if not P or not seriler or (ad == "piyasa100" and P.get("evren") != "BIST100"):
                on10[ad] = None
                continue
            top = _toplam(seriler)
            sr = _sirala(top)
            on10[ad] = {x["kurum"]: [round(top.get(x["kurum"], 0)), sr.get(x["kurum"], 0)] for x in P.get("alici", []) + P.get("satici", [])}

    # ---- fiyat etkisi (gösterilen tüm çiftler)
    for r in anlik:
        ciftler.add((r["hisse"], r["kurum"]))
    for dosya in ("piyasa.json", "piyasa100.json"):
        P = A._oku(A.CIKTI / dosya) or {}
        for x in P.get("alici", []) + P.get("satici", []):
            for y in x.get("hisseler", []):
                ciftler.add((y["hisse"], x["kurum"]))
    b30 = set(akd30_anlik.BIST30)
    etki: dict[str, dict] = {}
    for h, k in ciftler:
        adlar.setdefault(k, akd30_anlik.ad(k))
        e = m.etki("30" if h in b30 else "100", h, k, an)
        if e:
            tepe_simdi = e["tepe_an"] == an   # tepe şu an: "tepeden beri" anlamsız -> null
            etki.setdefault(h, {})[k] = [e["bas"], e["pb"], None if tepe_simdi else e["tepe_an"], None if tepe_simdi else e["pt"],
                                         e["yon"][0]]
    prof = _profil()
    sk, s100a, lider, em, yg, skt, yp = _skorlar(m, an, g, s30, s100, seri, prof)
    mg = _mini(m, an, s30, oku30, seri, mal, adlar)
    isi = _isi(seri, mal, adlar)
    bel = belirleyici(seri, sk.get("g", {}))
    dv = devir(gun, seri, mal)
    out = {"an": an, "adlar": adlar, "p": p, "on10": on10, "etki": etki, "skor": sk, "s100": s100a, "lider": lider,
           "mg": mg, "isi": isi, "bel": bel, "devir": dv, "em": em, "yg": yg}
    if prof is not None:   # B: vurguncu / vurguncusuz skor / yüzdelik (profil yoksa alanlar yok)
        v: dict[str, list] = {}
        for h, k in sorted(ciftler):
            if _vurguncu(prof, h, k):
                v.setdefault(h, []).append(k)
        out.update(v=v, skt=skt, yp=yp)
    return out


# ---------------------------------------------------------------- B: emilim, yoğun giriş, kurum profili (A1)
EMILIM = {"ts", "td", "ds", "dy"}   # fiyat aşağı/yatay + Top-5 alım, fiyat yukarı/yatay + Top-5 satım
EM_EN_COK = 30                      # pencere başına en çok 30 hisse (|skor| büyükten; yük sınırı)
YG_PAY = 0.25                       # yoğun giriş: tek kurum gün neti ≥ hisse gün işlem TL'sinin %25'i
YP_Q = (5, 10, 25, 50, 75, 90, 95)
_PROF: dict = {"imza": None, "d": None}


def _profil() -> dict | None:
    """kurum_profil.json (A1): önce akd30_kurum.profil(), olmazsa dosyayı kendisi okur (mtime önbellekli), yoksa None."""
    try:
        import akd30_kurum
        d = akd30_kurum.profil()
        if d is not None:
            return d
    except Exception:  # noqa: BLE001
        pass
    yol = A.CIKTI / "kurum_profil.json"
    try:
        st = yol.stat()
        im = (st.st_mtime_ns, st.st_size)
        if _PROF["imza"] != im:
            _PROF.update(imza=im, d=json.loads(yol.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None
    return _PROF["d"]


def _vurguncu(prof: dict | None, h: str, k: str) -> bool:
    """Profildeki etiket (akd30_kurum.vurguncu_mu ile aynı anahtar "HISSE|KURUM"; tur başına binlerce çağrı, dosya stat'ı yok)."""
    return bool(prof) and f"{h}|{k}" in (prof.get("vurguncu") or {})


def _yuzdelik(prof: dict | None, h: str, k: str, net: float) -> float | None:
    """0-100. akd30_kurum.yuzdelik_hesap varsa o (uçları dış dilim eğimiyle uzatır); yoksa p5..p95 doğrusal, uçta 5/95."""
    if not prof:
        return None
    y = (prof.get("yuzdelik") or {}).get(f"{h}|{k}")
    ps = (y or {}).get("p")
    if not ps or len(ps) != len(YP_Q):
        return None
    try:
        import akd30_kurum
        return akd30_kurum.yuzdelik_hesap(ps, net)
    except Exception:  # noqa: BLE001
        pass
    if net <= ps[0]:
        return float(YP_Q[0])
    for i in range(1, len(ps)):
        if net <= ps[i]:
            a, b = ps[i - 1], ps[i]
            return round(YP_Q[i - 1] + (YP_Q[i] - YP_Q[i - 1]) * ((net - a) / (b - a) if b > a else 1), 1)
    return float(YP_Q[-1])


def emilim(sat: list, faz: str) -> list | None:
    """[kurum, pay%, "a"|"s"]: emilim fazında baskın taraftaki (toplama → alıcılar) 1. kurum ve o taraftaki payı."""
    if faz not in EMILIM:
        return None
    t = faz[0] == "t"
    taraf = [r for r in sat if r[2] and (r[2] > 0) == t]
    top = sum(abs(r[2]) for r in taraf)
    if not taraf or not top:
        return None
    r = max(taraf, key=lambda r: abs(r[2]))
    return [r[0], round(abs(r[2]) / top * 100), "a" if t else "s"]


def yogun(sat: list, hv: float) -> list | None:
    """[kurum, ±%]: tek kurumun neti hisse işlem TL'sinin ≥%25'i ise (en büyük |net|)."""
    if not sat or not hv or hv <= 0:
        return None
    r = max(sat, key=lambda r: abs(r[2]))
    pay = r[2] / hv
    return [r[0], round(pay * 100, 1)] if abs(pay) >= YG_PAY else None


_VSET: dict = {"id": None, "d": {}}


def _vset(prof: dict | None) -> dict[str, set]:
    """{hisse: {vurguncu kurumlar}} (profil nesnesi değişince yeniden kurulur)."""
    if not prof:
        return {}
    if _VSET["id"] is not prof:
        d: dict[str, set] = {}
        for key in prof.get("vurguncu") or {}:
            h, _, k = key.partition("|")
            d.setdefault(h, set()).add(k)
        _VSET.update(id=prof, d=d)
    return _VSET["d"]


def _skt(prof: dict | None, h: str, sat: list, hv: float, sk: float) -> float | None:
    """Vurguncu kurumlar çıkarılınca Top-5 skor (yalnız farklıysa)."""
    vk = _vset(prof).get(h)
    if not vk:
        return None
    temiz = [r for r in sat if r[0] not in vk]
    if len(temiz) == len(sat):
        return None
    v = A.skor(temiz, hv)
    return v[0] if v and v[0] != sk else None


_AKD = {"imza": None, "d": None}


def devir(gun: str, seri: dict, mal: dict) -> dict | None:
    """G7: dünden devreden. akd.json'daki son günün (bugünden önceki) 1. ve 2. net alıcısı + 1. ve 2. net satıcısı, bugünkü
    netleriyle (kartın Gün tanımı: lot × maliyet). {"gun": dün, "h": {hisse: [[kurum, dün mn, bugün mn], ...]}} (mn, 1 ondalık;
    bugün kurum yoksa 0). Durum (devam/dönüş/durdu) sayfada hesaplanır."""
    yol = A.CIKTI / "akd.json"
    try:
        st = yol.stat()
        im = (st.st_mtime, st.st_size)
        if _AKD["imza"] != im:
            _AKD.update(imza=im, d=json.loads(yol.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None
    rows = [r for r in _AKD["d"] or [] if str(r.get("gun", "")) < gun]
    if not rows:
        return None
    dun = max(r["gun"] for r in rows)
    out: dict[str, list] = {}
    for r in sorted((r for r in rows if r["gun"] == dun and r.get("sira", 9) <= 2), key=lambda r: (r["hisse"], r["taraf"] != "alici", r["sira"])):
        h = r["hisse"]
        bug = {k: v[1] for k, v in _kart_degerleri(seri.get(h, []), mal.get(h, {})).items()}
        out.setdefault(h, []).append([r["kurum"], round(r["net_tl"] / 1e6, 1), round((bug.get(r["kurum"]) or 0) / 1e6, 1)])
    return {"gun": dun, "h": out}


DAGINIK = 0.20   # karşı tarafın 1. kurumu kendi tarafının %20'sinden azını yapıyorsa "dağınık"
YOGUN = 0.35     # baskın tarafın 1. kurumu kendi tarafının ≥%35'i ise "yoğun"


def belirleyici(seri: dict, skg: dict) -> dict[str, str]:
    """G5: "Bugün kim belirleyici" tek cümle (kurallı, BIST30, gün). seri: {h: [[kurum, net_lot, net_tl], ...]}; skg: skor "g".
    Örn. "MLB alımda %45 pay, satış 37 kuruma dağınık → yoğun yükselişte toplama, alıcılar %2,1 kârda"."""
    out = {}
    pct = lambda x: f"%{round(x * 100)}"  # noqa: E731
    for h, sat in seri.items():
        al = sorted([r for r in sat if r[2] > 0], key=lambda r: -r[2])
        sa = sorted([r for r in sat if r[2] < 0], key=lambda r: r[2])
        if not al or not sa:
            continue
        ta, ts = sum(r[2] for r in al), -sum(r[2] for r in sa)
        pa, ps = al[0][2] / ta, -sa[0][2] / ts
        v = skg.get(h) or []
        kd = v[1] if len(v) > 1 else 0
        faz = A.FAZ_AD.get(v[2]) if len(v) > 2 and v[2] else None
        mal = lambda i: v[i] if len(v) > i and v[i] is not None else None  # noqa: E731
        kz = lambda x, kim: f", {kim} %{A._sayi(abs(x), 1)} {'kârda' if x >= 0 else 'zararda'}"  # noqa: E731
        if kd > 0:
            karsi = f"satış {len(sa)} kuruma dağınık" if ps < DAGINIK else f"satışta {sa[0][0]} {pct(ps)}"
            m = mal(10)
            out[h] = (f"{al[0][0]} alımda {pct(pa)} pay, {karsi} → {'yoğun ' if pa >= YOGUN else ''}{faz or 'toplama'}"
                      + (kz(m, "alıcılar") if m is not None else ""))
        elif kd < 0:
            karsi = f"alım {len(al)} kuruma dağınık" if pa < DAGINIK else f"alımda {al[0][0]} {pct(pa)}"
            m = mal(11)
            out[h] = (f"{sa[0][0]} satışta {pct(ps)} pay, {karsi} → {'yoğun ' if ps >= YOGUN else ''}{faz or 'dağıtım'}"
                      + (kz(m, "satıcılar") if m is not None else ""))
        else:
            out[h] = f"Dengeli: alımda {al[0][0]} {pct(pa)}, satışta {sa[0][0]} {pct(ps)} pay (skor nötr)"
    return out


def _mini(m: A.Motor, an: str, s30: list[str], oku30, seri: dict, mal: dict, adlar: dict) -> dict | None:
    """G3 mini grafik: son 60 dk, 5 dk adım; ilk 2 alıcı + ilk 2 satıcının kümülatif akışı (mn TL) + fiyat."""
    hedef = [A.an_str(A.dk(an) - MG_DK + i * MG_ADIM).replace(":", "") for i in range(MG_DK // MG_ADIM + 1)]
    anlar: list[str] = []
    for t in hedef:   # her hedef dakikada (ya da hemen önce) yazılmış seri; seri başlamadan önceki noktalar atlanır
        aday = [x for x in s30 if x <= t]
        if aday:   # ara boşlukta aynı seri tekrarlanır (zaman ekseni 5 dk eşit kalsın)
            anlar.append(aday[-1])
    if len(anlar) < 2:
        return None
    anlar[-1] = an.replace(":", "")   # son nokta = şimdi (seri bu an yazıldı)
    seriler = [oku30(x) for x in anlar[:-1]] + [seri]
    out: dict[str, dict] = {}
    for h in seri:
        mh = mal.get(h, {})
        lotlar = [{r[0]: (r[1], r[2]) for r in s.get(h, [])} for s in seriler]
        kurumlar = set().union(*lotlar)

        def tl_(k: str, i: int) -> float:
            a, b = lotlar[0].get(k, (0, 0)), lotlar[i].get(k, (0, 0))
            return (b[0] - a[0]) * mh[k] if mh.get(k) else b[1] - a[1]
        son = {k: tl_(k, len(seriler) - 1) for k in kurumlar}
        al = sorted([k for k, v in son.items() if round(v) > 0], key=lambda k: -son[k])[:2]
        sa = sorted([k for k, v in son.items() if round(v) < 0], key=lambda k: son[k])[:2]
        sec = (al + [None, None])[:2] + (sa + [None, None])[:2]
        if not any(sec):
            continue
        n = [[round(tl_(k, i) / 1e6, 1) for i in range(len(seriler))] if k else None for k in sec]
        f, onceki = [], None
        for x in anlar:
            v = m.fiyat_at(h, _an(x))
            onceki = v if v is not None else onceki
            f.append(onceki)
        if f and f[0] is None:   # baştaki eksikler ilk bilinen fiyatla (yalnız sona kadar hiç yoksa fiyat atlanır)
            ilk = next((v for v in f if v is not None), None)
            f = [ilk if v is None else v for v in f] if ilk is not None else None
        for k in sec:
            if k:
                adlar.setdefault(k, akd30_anlik.ad(k))
        out[h] = {"k": sec, "n": n, "f": f}
    return {"bas": _an(anlar[0]), "bit": an, "adim": MG_ADIM, "h": out} if out else None


def _isi(seri: dict, mal: dict, adlar: dict) -> dict | None:
    """G3 ısı haritası: ana 6 kurum + izlenen dışı ilk 5 (BIST30 toplam |gün neti|) × 30 hisse, mn TL (lot × mal)."""
    hisseler = [h for h in akd30_anlik.BIST30 if h in seri]
    if not hisseler:
        return None
    net: dict[str, dict[str, float]] = {}
    for h in hisseler:
        for k, (_lot, tl_) in _kart_degerleri(seri[h], mal.get(h, {})).items():
            net.setdefault(k, {})[h] = tl_
    return _isi_net(net, hisseler, adlar)


def _isi_net(net: dict[str, dict[str, float]], hisseler: list[str], adlar: dict) -> dict | None:
    """Ortak çekirdek (gün ve pencere): net = {kurum: {hisse: TL}} -> ana 6 + izlenen dışı |net| ilk 5 × hisseler, mn TL."""
    if not hisseler:
        return None
    top = sorted((k for k in net if k not in ANA6), key=lambda k: -sum(abs(v) for v in net[k].values()))[:5]
    satirlar = []
    for k in list(ANA6) + top:
        adlar.setdefault(k, akd30_anlik.ad(k))
        satirlar.append([k, [round(net.get(k, {}).get(h, 0) / 1e6, 1) or 0 for h in hisseler]])
    return {"h": hisseler, "s": satirlar, "ilk5": top}


def _son_fiyat(m: A.Motor, h: str, an: str) -> tuple[float | None, float | None]:
    """(taban = önceki gün kapanışı, yoksa günün ilk 1 dk kapanışı (G4); an'a kadarki son kapanış)."""
    f = m.fiyat.get(h) or {}
    k = [x for x in f if x <= an]
    return (m.gun_taban(h), float(f[max(k)])) if k else (None, None)


def _kirp(v: list | None) -> list | None:
    while v and v[-1] is None:
        v = v[:-1]
    return v


def _skorlar(m: A.Motor, an: str, g: Path, s30: list[str], s100: list[str], seri: dict, prof: dict | None = None):
    hac = lambda st: A._oku(g / "seri_hacim" / f"{st}.json")  # noqa: E731
    k100 = lambda st: A._oku(g / "seri100" / f"{st}.json") or {}  # noqa: E731
    son100 = [x for x in s100 if x <= an.replace(":", "")]
    b30 = set(akd30_anlik.BIST30)
    out: dict[str, dict] = {}
    araliklar: dict[str, list] = {}
    em: dict[str, dict] = {}
    skt: dict[str, dict] = {}
    yg: dict[str, list] = {}
    yp: dict[str, dict] = {}

    def ekle(w: str, h: str, sat: list, hv: float, v: list) -> None:   # B: emilim + vurguncusuz skor
        e = emilim(sat, v[2] if len(v) > 2 else "")
        if e:
            em.setdefault(w, {})[h] = e
        x = _skt(prof, h, sat, hv, v[0])
        if x is not None:
            skt.setdefault(w, {})[h] = x
    # gün
    gun: dict[str, list] = {}
    kaynak = [(seri, hac(an.replace(":", "")) or {}, an)]
    if son100:
        K = k100(son100[-1])
        kaynak.append((K.get("seri", {}), K.get("hacim", {}), _an(son100[-1])))
        araliklar["g"] = [None, _an(son100[-1])]
    for sr, hv, a_ in kaynak:
        for h, sat in sr.items():
            ac, sf = _son_fiyat(m, h, a_)
            fd = round((sf / ac - 1) * 100, 2) if ac and sf else None
            v = A.skor(sat, hv.get(h) or 0, fd, A.FAZ_FIYAT["g"], sf, maliyet=True)
            if v:
                gun[h] = _kirp(v)
                ekle("g", h, sat, hv.get(h) or 0, v)
            y = yogun(sat, hv.get(h) or 0)
            if y:
                yg[h] = y
            if prof and h in b30:
                al = sorted([r for r in sat if r[2] > 0], key=lambda r: -r[2])[:2]
                sa = sorted([r for r in sat if r[2] < 0], key=lambda r: r[2])[:2]
                for r in al + sa:
                    q = _yuzdelik(prof, h, r[0], r[2])
                    if q is not None:
                        yp.setdefault(h, {})[r[0]] = round(q)
    out["g"] = gun
    # pencereler: (seri şimdi − seri pencere başı), hacim farkı aynı iki an
    for w in PENCERELER:
        d: dict[str, list] = {}
        t = _taban(s30, an, w)
        h1, h0 = hac(an.replace(":", "")), hac(t) if t else None
        if t and h1 and h0:
            once = A._oku(g / "seri" / f"{t}.json") or {}
            for h, sat in _fark_seri(seri, once).items():
                hvw = (h1.get(h) or 0) - (h0.get(h) or 0)
                v = A.skor(sat, hvw, m.degisim(h, _an(t), an), A.FAZ_FIYAT[str(w)])
                if v:
                    d[h] = _kirp(v)
                    ekle(str(w), h, sat, hvw, v)
        if son100:
            t1 = son100[-1]
            t0 = _taban(s100, _an(t1), w)
            if t0 and t0 < t1:
                K1, K0 = k100(t1), k100(t0)
                for h, sat in _fark_seri(K1.get("seri", {}), K0.get("seri", {})).items():
                    hvw = (K1.get("hacim", {}).get(h) or 0) - (K0.get("hacim", {}).get(h) or 0)
                    v = A.skor(sat, hvw, m.degisim(h, _an(t0), _an(t1)), A.FAZ_FIYAT[str(w)])
                    if v:
                        d[h] = _kirp(v)
                        ekle(str(w), h, sat, hvw, v)
                araliklar[str(w)] = [_an(t0), _an(t1)]
        out[str(w)] = d
    lider = {}
    for k, d in out.items():
        lider[k] = {}
        for ev in ("30", "100"):
            hs = [(h, v[0]) for h, v in d.items() if ev == "100" or h in b30]
            lider[k][ev] = [[h for h, x in sorted(hs, key=lambda y: -y[1]) if x >= A.SKOR_ESIK[0]][:5],
                            [h for h, x in sorted(hs, key=lambda y: y[1]) if x <= -A.SKOR_ESIK[0]][:5]]
    for w, d_ in em.items():   # yük sınırı: |skor| en büyük EM_EN_COK hisse
        if len(d_) > EM_EN_COK:
            em[w] = dict(sorted(d_.items(), key=lambda x: -abs(out[w].get(x[0], [0])[0]))[:EM_EN_COK])
    return out, araliklar, lider, em, yg, skt, yp


def yaz(m: A.Motor, an: str, gun: str) -> int:
    v = hesapla(m, an, gun)
    metin = json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    (A.CIKTI / "pencere.json").write_text(metin, encoding="utf-8")
    return len(metin.encode("utf-8"))


if __name__ == "__main__":
    gun = sys.argv[1] if len(sys.argv) > 1 else dt.date.today().isoformat()
    an = sys.argv[2] if len(sys.argv) > 2 else _an(_stems(A.ANLIK / gun / "seri")[-1])
    m = A.replay(gun, son=A.an_str(A.dk(an) + 1))
    print(f"pencere.json {yaz(m, an, gun)} bayt @ {an}")
