"""Seans doğrulama (O22, 17.12.2026): DEVAM "Oturum 22 işi" madde 1'in makine kontrolü. SALT OKUR (tur() yalnız kendi
durum dosyasını yazar).

Kullanım:  python araclar\\seans_dogrula.py [--gun 2026-12-16] [--json]
Gün verilmezse canlı logdaki son gün. Her kontrol ✓ / ✗ / ? (veri yok) + kanıt satırı.
UI kontrolleri (kitap güç title, B19 karar satırı, A18 gece sayacı, A16) tarayıcı ister: burada yok, DEVAM'da elle.

Canlı bağ (17.12, akd30_canli.dogrula_tur -> tur()): sabah SABAH'tan sonraki ilk turda bir kez (o ana kadarki seans) ve kapanış
kademesi bittikten sonraki turda bir kez (tam gün). ✗ çıkan kontrol günde BİR kez Telegram'a (uyar; gitmezse sonraki koşuda
yeniden). Akşam koşusu 18:15 ölçüsünü de (gun_olcum = tur_defteri.py --gun G --ta) yazar. Durum veri/seans_dogrula.json (gün anahtarlı: süreç gün içinde yeniden başlasa da koşu tekrarlanmaz). ~3-4 sn.
Geri alma: akd30_canli.tur() içindeki dogrula_tur satırını sil (ya da SABAH = "99:99" -> yalnız akşam).
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import re
import statistics as st
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
LOG = KOK / "logs" / "akd30_canli.log"
TA_LOG = KOK / "logs" / "akd30_ta_bolge.log"
TUR = KOK / "veri" / "tur_defteri.jsonl"
NABIZ = KOK / "veri" / "nabiz.json"
PORTAL_SON = KOK / "veri" / "portal_son.json"
PANO = Path(r"C:\dev\takas-analiz\data\raw\akd30_pano")
DURUM = KOK / "veri" / "seans_dogrula.json"
SABAH = "10:20"     # sabah koşusu bu dakikadan sonraki ilk turda (A12 ilk tur + profil + ta_bolge --tam bitmiş olur)
KAPANIS = "18:10"   # A12 kapanış kademesi (karne -> gün sonu -> arsi) bu dakikadan sonra: piyasa kapalı, yavaşlığı ✗ sayılmaz
TUR_RE = re.compile(r"^\[(\d\d):(\d\d)\] \d+/30 hisse")


def _oku_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def gun_blogu(satirlar: list[str], gun: str) -> list[str]:
    """`[=== gun ===]` başlığından bir sonraki gün başlığına kadar."""
    bas = next((i for i, s in enumerate(satirlar) if s.startswith(f"[=== {gun}")), None)
    if bas is None:
        return []
    son = next((i for i in range(bas + 1, len(satirlar)) if satirlar[i].startswith("[=== ")), len(satirlar))
    return satirlar[bas:son]


def turlar(blok: list[str]) -> list[tuple[int, str]]:
    """(dakika, satır) — yalnız tur satırları."""
    out = []
    for s in blok:
        m = TUR_RE.match(s)
        if m:
            out.append((int(m[1]) * 60 + int(m[2]), s))
    return out


DEVAM_RE = re.compile(r"^\[(\d\d):(\d\d):\d\d\] profil boş, devam")
AG_RE = re.compile(r"net::ERR_(CONNECTION|INTERNET|NAME|NETWORK|ADDRESS)\w*")
ISTEK_RE = re.compile(r"^\[(\d\d):(\d\d):(\d\d)\] başka iş profili istedi")


def profil_atlama(blok: list[str]) -> list[str]:
    """A02: 'profil boş, devam' anından sonraki ilk tur aynı ya da bir sonraki dakikada başlamalı.
    Devir süresince (profil başka işteyken) kaçan dakika devrin kendisidir, faz atlaması sayılmaz."""
    sorun = []
    devam = None
    for s in blok:
        if AG_RE.search(s):
            devam = None   # 21.12 10:46→10:50: internet kesikti (Page.goto zaman aşımı), faz hatası değil; nabız ayrıca uyarır
            continue
        m = DEVAM_RE.match(s)
        if m:
            devam = int(m[1]) * 60 + int(m[2])
            continue
        m = TUR_RE.match(s)
        if m and devam is not None:
            t = int(m[1]) * 60 + int(m[2])
            if t - devam > 1:
                sorun.append(f"devam {devam // 60:02d}:{devam % 60:02d} → tur {m[1]}:{m[2]} ({t - devam} dk)")
            devam = None
    return sorun


def devir_anlari(blok: list[str]) -> list[dt.time]:
    return [dt.time(int(m[1]), int(m[2]), int(m[3])) for s in blok if (m := ISTEK_RE.match(s))]


def _izleme_mod():
    """akd30_izleme'yi her çağrıda dosyadan yükler (gün içinde değişmişse taze kod); import yan etkisi yok, yazmaz."""
    sp = importlib.util.spec_from_file_location("akd30_izleme", KOK / "araclar" / "akd30_izleme.py")
    m = importlib.util.module_from_spec(sp)
    if str(KOK / "araclar") not in sys.path:
        sys.path.insert(0, str(KOK / "araclar"))
    sp.loader.exec_module(m)
    return m


def izleme_kontrol(gunler: list[str]) -> tuple[str, str]:
    """İlk açığa verisi olan günde kuru koşu: hukum == modülün ACIGA_HUKUM'u -> ✓, farklı/yok -> ✗; hiçbirinde veri yoksa ?."""
    m = _izleme_mod()
    bek = getattr(m, "ACIGA_HUKUM", None)
    for g in gunler:
        ac = m.izleme(m.guncelle(m.karne_oku(), g), g).get("aciga") or {}
        if ac:
            h = ac.get("hukum")
            ek = "" if g == gunler[0] else f" (bugünün açığa verisi yok, {g})"
            return ("✓" if h and h == bek else "✗",
                    f"kuru koşu {g} hukum={h!r} beklenen {bek!r}, liste {len(ac.get('liste') or [])}{ek}")
    return "?", f"açığa verisi yok: {', '.join(gunler)}"


def kontrol(gun: str | None = None) -> dict:
    L = LOG.read_text(encoding="utf-8", errors="replace").splitlines()
    if gun is None:
        bas = [s for s in L if s.startswith("[=== ")]
        gun = bas[-1][5:15] if bas else dt.date.today().isoformat()
    blok = gun_blogu(L, gun)
    T = turlar(blok)
    R: list[dict] = []

    def ekle(ad, durum, kanit):
        R.append({"ad": ad, "durum": durum, "kanit": kanit})

    # 1 log gün başlığı
    ekle("log gün başlığı", "✓" if blok else "✗", f"[=== {gun} ===] {'var' if blok else 'yok'}; {len(blok)} satır, {len(T)} tur")
    # 2 nabız
    nb = _oku_json(NABIZ) or {}
    ev_log = sum("evren_donem" in s for s in blok)
    if nb.get("gun") == gun:
        ev = [x for x in nb.get("sorun", []) if "evren_donem" in json.dumps(x, ensure_ascii=False)]
        ekle("nabız gün + evren_donem yok", "✓" if not ev and not ev_log else "✗",
             f"nabiz.json gun {nb.get('gun')} an {nb.get('an')} sorun {len(nb.get('sorun', []))}; evren_donem dosyada {len(ev)}, logda {ev_log}")
    else:
        ekle("nabız gün + evren_donem yok", "?" if not ev_log else "✗",
             f"nabiz.json gun {nb.get('gun')} (bugün değil); logda evren_donem {ev_log}")
    # 3-4 tur defteri + portal tazeliği
    td = [json.loads(s) for s in TUR.read_text(encoding="utf-8").splitlines() if s.startswith('{"t":"' + gun)]
    ekle("tur defteri satırı", "✓" if td else "✗", f"{len(td)} satır")
    pt = [dt.datetime.fromisoformat(r["t"]) for r in td if r.get("portal")]
    acik = [(b - a).total_seconds() / 60 for a, b in zip(pt, pt[1:])]
    en = max(acik) if acik else None
    # devir (profil isteği) anında portal boşluğu ≈ tur boşluğu; ≤2 dk hedefi tur başına portal itişiyle ölçülür
    dv = devir_anlari(blok)
    uzun, devirli = [], []
    for i, g in enumerate(acik):
        if g <= 2.0:
            continue
        a, b = pt[i].time(), pt[i + 1].time()
        (devirli if any(a <= x <= b for x in dv) else uzun).append((round(g, 1), a.strftime("%H:%M")))
    ps = _oku_json(PORTAL_SON) or {}
    ekle("portal ≤2 dk", "✓" if en is not None and not uzun else ("✗" if uzun else "?"),
         f"portal'lı tur {len(pt)}/{len(td)}; ardışık portal arası en uzun {en and round(en, 1)} dk; "
         f">2 dk devir dışı {len(uzun)} {uzun[:4]}, devir içi {len(devirli)} {devirli[:4]} (profil başka işte); "
         f"portal_son.json {ps.get('gun')} {ps.get('saat')}")
    # 5 ta_bolge [fintables]
    ta = TA_LOG.read_text(encoding="utf-8", errors="replace").splitlines() if TA_LOG.exists() else []
    tg = [i for i, s in enumerate(ta) if s.startswith(f"gün {gun} üretim")]
    fin = sum(1 for i in tg for s in ta[i + 1:i + 32] if "[fintables" in s)
    ekle("ta_bolge [fintables]", "✓" if fin else "✗", f"{len(tg)} üretim, [fintables] satırı {fin}")
    # 6 portal yeniden
    py = [s.strip() for s in blok if "portal yeniden" in s]
    ekle("'portal yeniden'", "✓" if py else "?", f"{len(py)} kez" + (f"; ilk: {py[0][:90]}" if py else " (hiç tetiklenmedi = portal hiç düşmedi olabilir)"))
    # 7 100✓
    ilk, iki = (T[0][1] if T else ""), (T[1][1] if len(T) > 1 else "")
    ok = bool(T) and "100✓" not in ilk and "100✓" in iki
    ekle("ilk turda 100✓ yok, ikincide var", "✓" if ok else "✗", f"1. {ilk[:7]} {'100✓' in ilk} · 2. {iki[:7]} {'100✓' in iki}")
    # 8 kitap karne güç/boş
    kt = _oku_json(PANO / "kitap.json") or {}
    kr = kt.get("kurallar") or []
    gb = sum(1 for k in kr if (k.get("karne") or {}).get("guc"))
    ekle("kitap.json karne.guc/bos", "✓" if kt.get("gun") == gun and gb else ("?" if kt.get("gun") != gun else "✗"),
         f"kitap gun {kt.get('gun')} {kt.get('saat')}; kural {len(kr)}, guc'lu {gb}, bos'lu {sum(1 for k in kr if (k.get('karne') or {}).get('bos'))}")
    # 9 karne süresi
    ks = [r["adim"]["karne"] for r in td if "karne" in (r.get("adim") or {})]
    if ks:
        ksr = sorted(ks)
        tur_sat = {m[1] + ":" + m[2]: s for _, s in T if (m := TUR_RE.match(s))}
        yavas = [(r["t"][11:16], r["adim"]["karne"], "arsi" if "arsi:" in tur_sat.get(r["t"][11:16], "") else "")
                 for r in td if (r.get("adim") or {}).get("karne", 0) > 30]
        seans = [y for y in yavas if y[0] < KAPANIS]
        kap = [y for y in yavas if y[0] >= KAPANIS]   # A12: gün sonu / arsi karne adımında, piyasa kapalı -> bilgi
        ekle("karne() ~10 sn", "✓" if not seans else "✗",
             f"n{len(ks)} p50 {st.median(ksr):.1f} p95 {ksr[int(.95 * (len(ksr) - 1))]:.1f} max {ksr[-1]:.1f} sn; "
             f">30 sn seans içi: {seans[:5]}" + (f"; kapanış kademesi (piyasa kapalı, bilgi): {kap[:3]}" if kap else ""))
    else:
        ekle("karne() ~10 sn", "?", "turda karne adımı yok")
    # 10 kurum_profil vurguncu (09:5x)
    kp = [re.search(r"kurum_profil:[^|]*", s)[0].strip() for s in blok if "kurum_profil:" in s]
    ekle("kurum_profil vurguncu", "✓" if any("vurguncu" in s or "güncel" in s for s in kp) and not any("HATA" in s for s in kp) else "✗",
         "; ".join(x[:110] for x in kp[:2]) or "satır yok")
    # 11 izleme aciga.hukum (izleme modülünü kuru koşar, yazmaz). T günü açığa verisi T+1 ~00:13'te gelir: seans içinde
    #    bugünün verisi yoksa logdaki bir önceki gün denenir. Beklenen = modülün ACIGA_HUKUM'u (karar değişirse yanlış ✗ yok).
    try:
        onceki = sorted(g for g in {s[5:15] for s in L if s.startswith("[=== ")} if g < gun)[-1:]
        durum, kanit = izleme_kontrol([gun] + onceki)
        dosya = (_oku_json(PANO / "izleme.json") or {})
        ekle("izleme aciga.hukum", durum,
             f"{kanit}; pano dosyası gun {dosya.get('gun')} {dosya.get('uretim')} aciga {'var' if dosya.get('aciga') else 'yok'}")
    except Exception as e:  # noqa: BLE001
        ekle("izleme aciga.hukum", "?", f"kuru koşu hatası {type(e).__name__}: {str(e)[:80]}")
    # 12 A02 profil sonrası atlama
    pa = profil_atlama(blok)
    n_pr = sum("profil boş, devam" in s for s in blok)
    ekle("A02 profil sonrası dakika atlaması yok", "✓" if not pa else "✗", f"'profil boş, devam' {n_pr} kez; atlama {len(pa)} {pa[:5]}; ağ hatası {sum(bool(AG_RE.search(s)) for s in blok)}")
    return {"gun": gun, "kontroller": R}


def gun_olcum(gun: str) -> dict:
    """Akşam koşusunun 18:15 ölçüsü = `tur_defteri.py --gun G --ta` ile aynı hesap (tur p50/p95, boşluk/devir, portal %,
    ta_bolge etiket sayımı). Salt okur."""
    if str(KOK / "araclar") not in sys.path:
        sys.path.insert(0, str(KOK / "araclar"))
    import tur_defteri as tdf
    sat = [d for d in tdf.oku(TUR) if str(d.get("t", "")).startswith(gun)]
    ta = tdf.ta_say(TA_LOG).get(gun, {}) if TA_LOG.exists() else {}
    return {"tur": tdf.gun_ozet(sat) if sat else {},
            "ta": {k: ta.get(k) for k in ("kosu", "yahoo_satir", "uyari_tvsiz", "etiket")}}


def _yaz(yol: Path, d: dict) -> None:
    t = yol.with_suffix(".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    t.replace(yol)


def tur(an: str, kapanis_bitti: bool = False, uyar=None, gun: str | None = None, durum: Path | None = None) -> str:
    """Canlı döngü bağı: sabah (SABAH <= an < KAPANIS, bir kez) ya da kapanış kademesi bitince (bir kez) kontrol() koşar,
    durum dosyasına yazar, yeni ✗'leri günde bir kez uyarır. Koşu yoksa "" döner (tur başına yalnız küçük JSON okuması).
    uyar False dönerse gitmedi sayılır (akd30_canli._uyar), o ✗ sonraki koşuda yeniden denenir; None/True = gitti."""
    gun = gun or dt.date.today().isoformat()
    yol = durum or DURUM
    d = _oku_json(yol) or {}
    if d.get("gun") != gun:
        d = {"gun": gun}
    if kapanis_bitti and "aksam" not in d:
        kip = "aksam"
    elif not kapanis_bitti and SABAH <= an < KAPANIS and "sabah" not in d and "aksam" not in d:
        kip = "sabah"
    else:
        return ""
    try:
        K = kontrol(gun)["kontroller"]
    except Exception as e:  # noqa: BLE001  (hata kaydedilir: aynı gün her turda yeniden denenip turu yavaşlatmasın)
        d[kip] = {"an": an, "hata": f"{type(e).__name__}: {str(e)[:120]}"}
        _yaz(yol, d)
        return f"doğrula {kip} {type(e).__name__}"
    say = {x: sum(k["durum"] == x for k in K) for x in ("✓", "✗", "?")}
    bozuk = [k for k in K if k["durum"] == "✗"]
    uyarildi = list(d.get("uyarildi", []))
    yeni = [k for k in bozuk if k["ad"] not in uyarildi]
    if yeni and uyar:
        msg = f"seans doğrula ({kip} {an}) {len(yeni)} ✗ · " + " · ".join(f"{k['ad']}: {k['kanit'][:100]}" for k in yeni[:4])
        if uyar(msg) is not False:
            uyarildi += [k["ad"] for k in yeni]
    d["uyarildi"] = uyarildi
    d[kip] = {"an": an, "say": say, "kontroller": K}
    ek = ""
    if kip == "aksam":   # 18:15 ölçüsü (tur defteri + ta etiketleri) aynı koşuda; hata doğrulama sonucunu bozmaz
        try:
            o = d[kip]["olcum"] = gun_olcum(gun)
            t = o["tur"]
            if t:
                ek = (f" · tur {t['tur']} p50 {t['p50_sn']} p95 {t['p95_sn']} sn, boşluk {t['bosluk_dk']} dk"
                      f" (devir {t['devir_dk']}), portal %{t['portal_ok_yuzde']}")
        except Exception as e:  # noqa: BLE001
            d[kip]["olcum"] = {"hata": f"{type(e).__name__}: {str(e)[:120]}"}
    _yaz(yol, d)
    return (f"doğrula {kip} ✓{say['✓']} ✗{say['✗']} ?{say['?']}"
            + (f" ({', '.join(k['ad'] for k in bozuk)})" if bozuk else "") + ek)


def main(argv: list[str]) -> str:
    gun = argv[argv.index("--gun") + 1] if "--gun" in argv else None
    r = kontrol(gun)
    if "--json" in argv:
        return json.dumps(r, ensure_ascii=False, indent=1)
    sat = [f"seans_dogrula {r['gun']}"]
    for k in r["kontroller"]:
        sat.append(f" {k['durum']} {k['ad']}: {k['kanit']}")
    d = [k["durum"] for k in r["kontroller"]]
    sat.append(f" özet: ✓ {d.count('✓')} · ✗ {d.count('✗')} · ? {d.count('?')}")
    return "\n".join(sat)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(main(sys.argv[1:]))
