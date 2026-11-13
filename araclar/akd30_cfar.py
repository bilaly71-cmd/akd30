"""CFAR gölge eşiği (13.11, U2): radar mühendisliğindeki "sabit yanlış alarm oranı" fikri, AKD alarmlarına.

Her hisse × alarm ailesi × saat dilimi için eşik, o ölçünün KENDİ gürültü dağılımından kurulur (geçmiş günlerin
dakikalık seri anlıkları). Hedef: hisse başına günde en çok ~1 alarm (HEDEF_GUN), aileler ve dilimler arasında eşit
bölünür. MEVCUT ALARM KURALI DEĞİŞMEZ: canlı alarma yalnız `cfar` = {"esik", "gecti"} etiketi yazılır (S-ALARM).

Ölçüler (hepsi hissenin o anki gün hacmine oran; alarmdaki ölçü ile gürültü örneği aynı tanım):
  ani    (ani_alis/ani_satis)     : |bir kurumun önceki anlıktan bu yana net akışı| / hacim   (= alarm hacim_pay)
  donus  (alis_satisa/satis_alisa): |bir kurumun son 15 dk net akışı| / hacim                (alarm son15_tl / hacim)
  faz    (faz_degisimi)           : |ilk 5 alıcı + ilk 5 satıcı net| / hacim                  (= alarm hacim_pay)
  ayr    (ayrisma)                : |ilk 5 neti, 30 dk önceye göre değişim| / hacim            (alarm: fark / hacim; yaklaşık)
Gürültü örneği her anlıkta hissenin en büyük kurum değeri (ani/donus) ya da tek değer (faz/ayr); 10:15 öncesi yok;
faz/ayr örnekleri hacim ≥ 100 mn (alarmdaki FAZ_MIN_HACIM) şartıyla.

Yüzdelik: p = (HEDEF_GUN / (aile sayısı × dilim sayısı)) × W / dilim_dk ; eşik = gürültünün (1 − p) yüzdeliği.
  W = bağımsız deneme uzunluğu (dk): ani 1 (BIST100 diğer 70: 5, anlık aralığı), donus 15, ayr 30, faz 60 (seviye ölçüsü
  kalıcı; FAZ_BEKLE ile aynı). Örnekte beklenen aşım < 1 ise eşik = örneğin en büyüğü (uç, temkinli).
  Hücre örneği < MIN_ORNEK ise aynı grup (30 / 100) × aile × dilim havuzunun eşiği kullanılır.
piyasa_donusu / ta / ta_akd: cfar yok (hisse ölçüsü değil).

Akşam bir kez:  python araclar/akd30_cfar.py --yaz          -> veri/cfar_esik.json (canlı döngü yalnız okur, mtime önbellek)
İlk karne:      python araclar/akd30_cfar.py --karne        (geçmiş günler replay; yürüyen-ileri: D günü yalnız D'den önceki
                                                            günlerin eşiğiyle, en az 2 gün geçmiş; karne arşivindeki sonuçla)
"""
from __future__ import annotations

import datetime as dt
import json
import math
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

AKD = Path(__file__).resolve().parents[1]
ESIK_YOL = AKD / "veri/cfar_esik.json"
BASLA = "2026-11-02"            # seri_hacim + fiyat_1dk düzenli bu günden beri
PENCERE_GUN = 10                # kayan referans penceresi (son 10 işlem günü; okuma ~30-40 sn/gün)
DILIM = ((615, 720), (720, 840), (840, 960), (960, 1100))   # 10:15-12, 12-14, 14-16, 16-18:20 (kapanış dahil)
DILIM_AD = ("10-12", "12-14", "14-16", "16-18")
AILE = {"ani_alis": "ani", "ani_satis": "ani", "alis_satisa": "donus", "satis_alisa": "donus",
        "faz_degisimi": "faz", "ayrisma": "ayr"}
AILELER = ("ani", "donus", "faz", "ayr")
W = {"ani": 1, "donus": 15, "ayr": 30, "faz": 60}
W100_ANI = 5
HEDEF_GUN = 1.0
MIN_ORNEK = 60
MIN_HACIM = 100e6               # akd30_alarm.FAZ_MIN_HACIM (faz/ayr örnekleri)


def dilim(d: int) -> int | None:
    for i, (a, b) in enumerate(DILIM):
        if a <= d < b:
            return i
    return None


def _dk(an: str) -> int:
    return int(an[:2]) * 60 + int(an[3:5])


def p_hedef(aile: str, d: int, grup: str = "30") -> float:
    """Dakika başına izin verilen aşım oranı (dilim ve aile payı)."""
    w = W100_ANI if (aile == "ani" and grup == "100") else W[aile]
    a, b = DILIM[d]
    return min(0.5, HEDEF_GUN / (len(AILELER) * len(DILIM)) * w / (b - a))


def yuzdelik(x: list[float], p: float) -> float | None:
    """Üst p kuyruğunun sınırı. Örnekte beklenen aşım < 1 ise en büyük değer."""
    if not x:
        return None
    s = sorted(x)
    n = len(s)
    if n * p < 1:
        return s[-1]
    return s[max(0, min(n - 1, math.ceil((1 - p) * n) - 1))]


# ---------------------------------------------------------------- gürültü örnekleri
def ornekler(gun: str, cizelge: list | None = None) -> dict[tuple, list[float]]:
    """(hisse, aile, dilim) -> o günün dakikalık gürültü örnekleri. Grup bilgisi için ayrıca _GRUP doldurulur."""
    import akd30_alarm as A
    out: dict[tuple, list[float]] = {}
    akis: dict[str, list] = {"30": [], "100": []}
    for an, seri, hacim, s100 in (A.zaman_cizelgesi(gun) if cizelge is None else cizelge):
        if seri:
            akis["30"].append((an, seri, hacim or {}))
        if s100 and s100.get("seri"):
            akis["100"].append((an, s100["seri"], s100.get("hacim") or {}))
    for grup, sira in akis.items():
        pencere = A.ANI[grup][0] + (1 if grup == "100" else 0)
        gec: deque = deque(maxlen=60)   # (dk, {h: {k: net}}, {h: top5})
        for an, seri, hacim in sira:
            simdi = _dk(an)
            harita = {h: {r[0]: r[2] for r in sat} for h, sat in seri.items()}
            t5 = {h: A.top5_tl(sat) for h, sat in seri.items()}
            onceki = gec[-1] if gec else None
            o15 = _once(gec, simdi, 15)
            o30 = _once(gec, simdi, 30)
            di = dilim(simdi)
            if di is not None and simdi >= A.SESSIZ:
                for h, kur in harita.items():
                    hv = hacim.get(h) or 0
                    if hv <= 0:
                        continue
                    _GRUP[h] = grup
                    if onceki and 0 < simdi - onceki[0] <= pencere:
                        e = onceki[1].get(h, {})
                        out.setdefault((h, "ani", di), []).append(
                            max((abs(kur.get(k, 0.0) - e.get(k, 0.0)) for k in set(kur) | set(e)), default=0.0) / hv)
                    if o15:
                        e = o15[1].get(h, {})
                        out.setdefault((h, "donus", di), []).append(
                            max((abs(kur.get(k, 0.0) - e.get(k, 0.0)) for k in set(kur) | set(e)), default=0.0) / hv)
                    if hv >= MIN_HACIM:
                        out.setdefault((h, "faz", di), []).append(abs(t5[h]) / hv)
                        if o30 and h in o30[2] and simdi - o30[0] >= 15:
                            out.setdefault((h, "ayr", di), []).append(abs(t5[h] - o30[2][h]) / hv)
            gec.append((simdi, harita, t5))
    return out


_GRUP: dict[str, str] = {}


def _once(gec: deque, simdi: int, dakika: int):
    """akd30_alarm.Motor._once ile aynı: simdi-dakika anındaki ya da önceki en son anlık; yoksa en eski."""
    aday = None
    for x in gec:
        if x[0] <= simdi - dakika:
            aday = x
    return aday or (gec[0] if gec else None)


def gunler(once: str | None = None) -> list[str]:
    import akd30_alarm as A
    g = sorted(p.name for p in A.ANLIK.iterdir() if p.is_dir() and p.name >= BASLA and (p / "seri").exists()
               and any((p / "seri").glob("*.json")))
    return [x for x in g if once is None or x < once]


def tablo_kur(gun_ornek: dict[str, dict], gun_list: list[str]) -> dict:
    """Günlerin örneklerinden eşik tablosu."""
    birlesik: dict[tuple, list[float]] = {}
    for g in gun_list:
        for k, v in gun_ornek[g].items():
            birlesik.setdefault(k, []).extend(v)
    havuz_x: dict[tuple, list[float]] = {}
    for (h, aile, d), v in birlesik.items():
        havuz_x.setdefault((_GRUP.get(h, "30"), aile, d), []).extend(v)
    havuz: dict = {}
    for (grup, aile, d), v in havuz_x.items():
        havuz.setdefault(grup, {}).setdefault(aile, [None] * len(DILIM))[d] = _yuv(yuzdelik(v, p_hedef(aile, d, grup)))
    esik: dict = {}
    for (h, aile, d), v in birlesik.items():
        if len(v) < MIN_ORNEK:
            continue
        esik.setdefault(h, {}).setdefault(aile, [None] * len(DILIM))[d] = _yuv(yuzdelik(v, p_hedef(aile, d, _GRUP.get(h, "30"))))
    return {"gunler": gun_list, "hedef_gun": HEDEF_GUN, "dilim": DILIM_AD, "w": W, "min_ornek": MIN_ORNEK,
            "grup": {h: g for h, g in sorted(_GRUP.items()) if g == "100"}, "havuz": havuz, "esik": esik}


def _yuv(x: float | None) -> float | None:
    return None if x is None else float(f"{x:.4g}")


def hesapla(yaz: bool = True) -> str:
    """Akşam: tüm günlerden eşik tablosu -> veri/cfar_esik.json. Hata fırlatmaz."""
    try:
        gl = gunler()[-PENCERE_GUN:]
        go = {g: ornekler(g) for g in gl}
        t = tablo_kur(go, gl)
        t["uretim"] = dt.datetime.now().isoformat(timespec="minutes")
        if yaz:
            ESIK_YOL.parent.mkdir(parents=True, exist_ok=True)
            ESIK_YOL.write_text(json.dumps(t, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        return f"cfar: {len(gl)} gün, {len(t['esik'])} hisse, {ESIK_YOL.stat().st_size / 1024:.1f} KB" if yaz else "cfar: hesaplandı"
    except Exception as e:  # noqa: BLE001
        return f"cfar hata {type(e).__name__}: {str(e)[:150]}"


# ---------------------------------------------------------------- canlı etiket (yalnız okur)
_ONB: dict = {"imza": None, "t": None}
TABLO_ZORLA: dict | None = None   # replay/test: dosya yerine bu tablo
KAYIT: dict | None = None         # replay karnesi: alarm id -> ölçü (canlıda None)


def tablo() -> dict | None:
    if TABLO_ZORLA is not None:
        return TABLO_ZORLA
    try:
        st = ESIK_YOL.stat()
        imza = (st.st_mtime_ns, st.st_size)
        if _ONB["imza"] != imza:
            _ONB["t"], _ONB["imza"] = json.loads(ESIK_YOL.read_text(encoding="utf-8")), imza
        return _ONB["t"]
    except (OSError, ValueError):
        return None


def olcu(a: dict, hv: float | None) -> float | None:
    aile = AILE.get(a.get("tip"))
    if aile is None:
        return None
    if aile == "donus":
        return abs(a.get("son15_tl") or 0) / hv if hv else None
    x = a.get("hacim_pay")
    return None if x is None else float(x)


def etiket(a: dict, hv: float | None) -> dict | None:
    """Alarm -> {"esik", "gecti"} ya da None (tablo yok / aile dışı / dilim dışı). Alarmı değiştirmez."""
    aile = AILE.get(a.get("tip"))
    d = dilim(_dk(a["an"])) if aile else None
    t = tablo() if d is not None else None
    x = olcu(a, hv) if t else None
    if x is None:
        return None
    if KAYIT is not None:
        KAYIT[a["id"]] = (aile, d, x)
    h = a.get("hisse")
    e = ((t.get("esik") or {}).get(h) or {}).get(aile)
    e = e[d] if e else None
    if e is None:
        hv_ = ((t.get("havuz") or {}).get((t.get("grup") or {}).get(h, "30")) or {}).get(aile)
        e = hv_[d] if hv_ else None
    if e is None:
        return None
    return {"esik": e, "gecti": int(x >= e)}


# ---------------------------------------------------------------- ilk karne (replay, yürüyen-ileri)
def _anahtar(r: dict) -> tuple:
    return (r.get("an"), r.get("tip"), r.get("hisse"), r.get("kurum") or "")


def esik_bul(t: dict, h: str, aile: str, d: int) -> float | None:
    e = ((t.get("esik") or {}).get(h) or {}).get(aile)
    e = e[d] if e else None
    if e is None:
        hv_ = ((t.get("havuz") or {}).get((t.get("grup") or {}).get(h, "30")) or {}).get(aile)
        e = hv_[d] if hv_ else None
    return e


def replay_olc() -> tuple[dict, list[dict]]:
    """Her gün tek okuma: gürültü örnekleri + alarm replay'i (ölçü KAYIT'a). Döner (gün örnekleri, alarm satırları)."""
    global TABLO_ZORLA, KAYIT
    import akd30_alarm as A
    import akd30_karne as K
    go, sat = {}, []
    asil = A.zaman_cizelgesi
    try:
        TABLO_ZORLA, KAYIT = {"esik": {}, "havuz": {}}, {}
        for g in gunler():
            z = asil(g)
            go[g] = ornekler(g, z)
            A.zaman_cizelgesi = lambda gun, _z=z: _z
            m = A.replay(g)
            A.zaman_cizelgesi = asil
            arsiv = {_anahtar(r): r for r in (K._oku(K.ARSIV / f"{g}.json") or {}).get("sonuclar") or []}
            for a in m.alarmlar:
                if a["id"] in KAYIT:
                    aile, d, x = KAYIT[a["id"]]
                    sat.append({"gun": g, "a": {k: a.get(k) for k in ("an", "tip", "hisse", "kurum")}, "aile": aile, "d": d,
                                "x": x, "r": arsiv.get(_anahtar(a))})
            del z
    finally:
        A.zaman_cizelgesi = asil
        TABLO_ZORLA, KAYIT = None, None
    return go, sat


def karne_replay(go: dict, sat: list[dict], u: str = "30", loo: bool = False) -> dict:
    """Geçmiş günler: cfar etiketi D'den önceki günlerin tablosuyla (loo=True: D hariç tüm günler; en az 2 gün),
    sonuç karne arşivinden (akd30_karne/<GUN>.json, aynı an+tip+hisse+kurum) eşlenir."""
    import akd30_karne as K
    gl = sorted(go)
    satir, gun_say, hg = [], {}, {}
    for g in gl:
        once = [x for x in gl if x != g] if loo else [x for x in gl if x < g][-PENCERE_GUN:]
        if len(once) < 2:
            continue
        t = tablo_kur(go, once)
        say = [0, 0]
        for s_ in (x for x in sat if x["gun"] == g):
            e = esik_bul(t, s_["a"]["hisse"], s_["aile"], s_["d"])
            if e is None:
                continue
            gv = int(s_["x"] >= e)
            say[gv] += 1
            if gv:
                hg[(g, s_["a"]["hisse"])] = hg.get((g, s_["a"]["hisse"]), 0) + 1
            r = s_["r"]
            if r and r.get("yon") and (r.get("u") or {}).get(u, {}).get("durum") in ("tamam", "son_fiyat"):
                satir.append(dict(r, cfar={"esik": e, "gecti": gv}, gun=g))
        gun_say[g] = say
    out = {"gunler": list(gun_say), "gun_say": gun_say, "u": u, "loo": loo,
           "hg_max": max(hg.values(), default=0), "hg_cok": sum(1 for v in hg.values() if v > 1), "hg_n": len(hg)}
    for ad, gv in (("gecti", 1), ("gecmedi", 0)):
        out[ad] = K._ozet_grup([r for r in satir if r["cfar"]["gecti"] == gv], u)
        out[ad]["gun_ort"] = round(sum(s[gv] for s in gun_say.values()) / max(1, len(gun_say)), 1)
        out[ad]["gun_arti"] = _gun_arti([r for r in satir if r["cfar"]["gecti"] == gv], u)
    out["tip"] = {t: {ad: K._ozet_grup([r for r in satir if r["tip"] == t and r["cfar"]["gecti"] == gv], u)
                      for ad, gv in (("gecti", 1), ("gecmedi", 0))}
                  for t in sorted({r["tip"] for r in satir})}
    return out


def _gun_arti(sat: list[dict], u: str) -> str:
    """Kaç günde XU030 fazlası (yönlü) ortalaması artı: a/b."""
    g: dict[str, list[float]] = {}
    for r in sat:
        f = r["u"][u].get("fazla")
        if f is not None:
            g.setdefault(r["gun"], []).append(f * (1 if r["yon"] == "yukari" else -1))
    return f"{sum(1 for v in g.values() if sum(v) > 0)}/{len(g)}"


def _bp(x) -> str:
    return "-" if x is None else f"{x * 100:+.1f}"


def _ana(arg: list[str]) -> None:
    if ("--yaz" in arg or not arg) and "--karne" not in arg:
        print(hesapla(yaz=True))
    if "--karne" in arg:
        go, sat = replay_olc()
        print(f"replay: {len(go)} gün, {len(sat)} cfar ölçülü alarm")
        if "--yaz" in arg:   # aynı okumadan tablo (çift okuma yok)
            gl = sorted(go)[-PENCERE_GUN:]
            t = tablo_kur(go, gl) | {"uretim": dt.datetime.now().isoformat(timespec="minutes")}
            ESIK_YOL.write_text(json.dumps(t, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"cfar: {len(gl)} gün, {len(t['esik'])} hisse, {ESIK_YOL.stat().st_size / 1024:.1f} KB")
        for loo in (False, True):
            for u in ("15", "30", "60"):
                k = karne_replay(go, sat, u, loo)
                print(f"--- {'tüm-diğer-günler (LOO)' if loo else 'yürüyen-ileri'} +{u} dk · günler {k['gunler'][0]}..{k['gunler'][-1]} ({len(k['gunler'])})"
                      f" · cfar geçen hisse-gün {k['hg_n']}, >1 olan {k['hg_cok']}, en çok {k['hg_max']}")
                for ad in ("gecti", "gecmedi"):
                    o = k[ad]
                    print(f"  cfar {ad:<8} alarm/gün {o['gun_ort']:>5} | puanlı n={o.get('n', 0)} isabet %{o.get('isabet_pct', '-')}"
                          f" ort {_bp(o.get('ort_yonlu'))} bp | XU030 fazlası n={o.get('n_fazla', 0)} isabet %{o.get('isabet_fazla_pct', '-')}"
                          f" ort {_bp(o.get('ort_fazla_yonlu'))} bp, gün artı {o['gun_arti']}")
                if u == "30":
                    for t, v in k["tip"].items():
                        a, b = v["gecti"], v["gecmedi"]
                        print(f"    {t:<13} geçti n={a.get('n', 0)} %{a.get('isabet_fazla_pct', '-')} {_bp(a.get('ort_fazla_yonlu'))} bp"
                              f" | geçmedi n={b.get('n', 0)} %{b.get('isabet_fazla_pct', '-')} {_bp(b.get('ort_fazla_yonlu'))} bp")


if __name__ == "__main__":   # modül adıyla çalıştır: akd30_alarm.Motor aynı modülü (TABLO_ZORLA/KAYIT) görsün
    import akd30_cfar
    akd30_cfar._ana(sys.argv[1:])
