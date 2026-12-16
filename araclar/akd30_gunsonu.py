"""G5: AKD30 gün sonu özeti (LLM yok, kurallı, en çok 10 satır; 9. satır strateji defteri).

Girdi (data/raw/akd30_pano): piyasa.json (BIST30 kurum toplamı), pencere.json (lider.g), anlik.json (hisse×kurum net lot/TL),
anlik_ozet.json (son fiyat, gün %), alarm_karne.json (+30 dk sonuçları); fiyat: anlik/<GUN>/fiyat_1dk.json (XU030, önceki kapanış).
Çıktı: akd30_pano/gun_sonu.json ({gun, an, satirlar, metin}) + data/raw/akd30_gunsonu/<GUN>.txt. Portal POST'una `gunsonu` anahtarı
(akd30_portal.gonder); sayfa kartı 18:10'dan ertesi gün 10:30'a kadar gösterir.
Tetik: akd30_canli.karne_tur kapanış dalı (18:10 sonrası bir kez, karneden sonra). Telegram: günde 1 (bayrak dosyası <GUN>.tg),
.env AKD30_TELEGRAM=0 ile kapanır; Telegram ayarı yoksa sessizce atlar.
Elle: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_gunsonu.py [--gun 2026-11-02] [--yaz] [--telegram]
Isabet tanımı (G5): nötr (getiri 0) hariç, a/b. Piyasa yönü: alarm anındaki XU030 gün değişimi (önceki kapanışa göre).
"""
from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import akd30_alarm as A  # noqa: E402

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
PANO = KOK / "data/raw/akd30_pano"
ARSIV = KOK / "data/raw/akd30_gunsonu"
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
TIP_KISA = {"satis_alisa": "satış→alış", "alis_satisa": "alış→satış", "ani_alis": "ani alış", "ani_satis": "ani satış",
            "piyasa_donusu": "piyasa dönüşü", "faz_degisimi": "faz"}
UFUK = "30"
NOT = "Eğitim amaçlıdır, yatırım tavsiyesi değildir."


def _oku(ad: str):
    try:
        return json.loads((PANO / ad).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def piyasa_trend(yon: str | None, an: str, fiyat: dict) -> str | None:
    """Alarm yönü (yukari/asagi) alarm anındaki XU030 gün değişimiyle aynıysa 'yonunde', tersse 'ters', XU030 düzse None."""
    x, onc = (fiyat.get("f") or {}).get("XU030"), (fiyat.get("onceki") or {}).get("XU030")
    if not (yon and x and onc):
        return None
    p, _ = _fiyat_at(x, A.dk(an))
    if not p or p == onc:
        return None
    return "yonunde" if (p > onc) == (yon == "yukari") else "ters"


def _fiyat_at(seri: dict, d: int, tol: int = 3):
    for i in range(tol + 1):
        v = seri.get(A.an_str(d - i))
        if v:
            return float(v), A.an_str(d - i)
    return None, None


def _puan(a: dict) -> tuple[bool | None, float | None]:
    """+30 dk: (isabet, yönlü getiri). Nötr (getiri 0) ve bekleyen → (None, ...)."""
    u = (a.get("u") or {}).get(UFUK) or {}
    if u.get("durum") not in ("tamam", "son_fiyat") or not a.get("yon") or u.get("getiri") is None:
        return None, None
    g = u["getiri"] * (1 if a["yon"] == "yukari" else -1)
    return (None if u["getiri"] == 0 else bool(u.get("isabet"))), g


def _oran(r: list[bool]) -> str:
    return f"{sum(r)}/{len(r)}"


def uret(gun: str | None = None) -> dict | None:
    gun = gun or dt.date.today().isoformat()
    ozet, piy, pen, anl, kar = (_oku(n) for n in ("anlik_ozet.json", "piyasa.json", "pencere.json", "anlik.json", "alarm_karne.json"))
    if not ozet or not any(r.get("gun") == gun for r in ozet):
        return None
    f = A.fiyat_dosya(gun) if hasattr(A, "fiyat_dosya") else {}
    an = max((r.get("saat") or "" for r in ozet), default="")
    satir: list[str] = []
    # (1) tarih · XU030 · BIST30 n↑/m↓
    g = dt.date.fromisoformat(gun)
    xs, xo = ((f.get("f") or {}).get("XU030") or {}), (f.get("onceki") or {}).get("XU030")
    xu = (list(xs.values())[-1] / xo - 1) * 100 if xs and xo else None
    yuk = sum(1 for r in ozet if (r.get("degisim") or 0) > 0)
    dus = sum(1 for r in ozet if (r.get("degisim") or 0) < 0)
    satir.append(f"{g:%d.%m} {GUNLER[g.weekday()]} · XU030 {A.yzd(xu) if xu is not None else 'veri yok'} · "
                 f"BIST30 {yuk}↑ / {dus}↓")
    # (2-3) en büyük 3 net alıcı ve 2 satıcı kurum (BIST30 toplamı), ilk 2 hissesiyle
    def kurumlar(liste, n):
        return " · ".join(f"{k['kurum']} {A.tls(k['net_tl'])} ({', '.join(h['hisse'] for h in k.get('hisseler', [])[:2])})"
                          for k in (liste or [])[:n])
    if piy:
        satir.append("Alıcılar: " + kurumlar(piy.get("alici"), 3))
        satir.append("Satıcılar: " + kurumlar(piy.get("satici"), 2))
    # (4) faz liderleri (gün, BIST30)
    ld = (((pen or {}).get("lider") or {}).get("g") or {}).get("30")
    if ld:
        t, d = (ld[0] or [])[:3], (ld[1] or [])[:3]
        satir.append(f"Toplama: {', '.join(t) or 'yok'} · Dağıtım: {', '.join(d) or 'yok'}")
    # (5) alarmlar + 30′ isabet (nötr hariç) + en iyi/en kötü; (6) piyasaya ters/yönünde
    al = (kar or {}).get("alarmlar", []) if (kar or {}).get("gun") == gun else []
    if al:
        p = [(a, *_puan(a)) for a in al]
        say = [x[1] for x in p if x[1] is not None]
        notr = sum(1 for x in p if x[1] is None and x[2] is not None)
        puanli = sorted([x for x in p if x[2] is not None], key=lambda x: x[2])
        # W2 #7 (16.11): "en iyi/en kötü alarm" satırı kaldırıldı (tek alarmı öne çıkarmak yön iddiası gibi okunuyordu).
        # Yerine canlı isabetten türeyen tek sade cümle; etiket de sayıdan gelir, sabit yazılmış kanıt cümlesi yok.
        satir.append(_alarm_satiri(len(al), say, notr))
        tr = {"ters": [], "yonunde": []}
        for a, isb, _ in p:
            t_ = a.get("trend") or piyasa_trend(a.get("yon"), a["an"], f)
            if t_ and isb is not None:
                tr[t_].append(isb)
        gun_say = len(list((KOK / "data/raw/akd30_karne").glob("*.json"))) or 1
        if tr["ters"] or tr["yonunde"]:
            satir.append(f"Göze takılan: piyasaya ters alarmlar {_oran(tr['ters'])} tuttu, piyasa yönündekiler {_oran(tr['yonunde'])} "
                         f"(30′, {'tek gün' if gun_say == 1 else f'{gun_say} gün'}, ipucu)")
    else:
        satir.append("Alarm yok")
    # (7-8) yarına devreden: en büyük 3 (hisse, 1. alıcı) — maliyet ve kapanışa göre ±%
    fiy = {r["hisse"]: r.get("son_fiyat") for r in ozet}
    dev = sorted([r for r in (anl or []) if r.get("taraf") == "alici" and r.get("sira") == 1 and r.get("net_lot")],
                 key=lambda r: -r["net_tl"])[:3]
    parca = []
    for r in dev:
        m = r["net_tl"] / r["net_lot"]
        sf = fiy.get(r["hisse"])
        parca.append(f"{r['hisse']} {r['kurum']} {A.tls(r['net_tl'])} maliyet {A._sayi(m, 2)}"
                     + (f", kapanış {A._sayi(sf, 2)} ({A.yzd((sf / m - 1) * 100)})" if sf else ""))
    if parca:
        satir.append("Yarına devreden: " + " · ".join(parca[:2]))
        if len(parca) > 2:
            satir.append("Yarına devreden: " + parca[2])
    satir = satir[:8]
    ss = _strateji_satiri(gun)   # W2 #8: "S1/S2/S3 · kayıt gün" jargonu yerine sade cümle
    if ss:
        satir.append(ss)
    satir = satir + [NOT]
    return {"gun": gun, "an": an, "uretim": dt.datetime.now().strftime("%H:%M"), "satirlar": satir, "metin": metin(satir)}


def _alarm_satiri(n_alarm: int, say: list[bool], notr: int) -> str:
    """W2 #7: tek sade cümle, hepsi günün verisinden. Yön iddiası ve tek alarm vurgusu yok."""
    if not say:
        satir = f"Alarm {n_alarm} · 30 dk sonucu henüz yok"
    else:
        pay = 100.0 * sum(say) / len(say)
        etiket = "yazı-tura" if 45 <= pay <= 55 else ("ipucu" if pay < 70 else "güçlü ipucu")
        satir = (f"Alarm {n_alarm} · 30 dk sonrasında {_oran(say)} tuttu (%{pay:.0f})"
                 + (f", {notr} alarmda fiyat değişmedi" if notr else "") + f" — {etiket}")
    return satir + "; alarm tek başına karar tetiği değil."


def _strateji_satiri(gun: str) -> str | None:
    """W2 #8: kapanış denemesi (akd30_strateji defteri) sade Türkçe. Veri yoksa None; sayı uydurmaz."""
    try:
        import akd30_strateji as S
        k = S._oku(S.ARSIV / f"{gun}.json")
        if not k or not k.get("tetik"):
            return None
        li = [x["h"] for x in (k.get("liste") or []) if x.get("h")]
        kayit = S.karne(gun).get("kayit_gun", 1)
        s = ("Kapanış denemesi: bugün " + (f"{len(li)} hisse ({', '.join(li[:3])}{'…' if len(li) > 3 else ''})" if li else "liste yok"))
        dun = [y for y in sorted(S.ARSIV.glob("*.json")) if y.stem < gun][-1:]
        if dun:
            r = [v["r"] for v in ((S._oku(dun[0]) or {}).get("sonuc") or {}).get("S1", {}).values() if "r" in v]
            if r:
                ort = sum(r) / len(r)
                s += (f" · dün {len(r)} hissenin {sum(1 for x in r if x > 0)}'ı ertesi açılışta artıdaydı "
                      f"(ortalama {A.yzd(ort)} puan)")
        return s + f" · kayıt {kayit}/{S.HEDEF_GUN} gün"
    except Exception:  # noqa: BLE001
        return None


def metin(satirlar: list[str]) -> str:
    return "AKD30 gün sonu\n" + "\n".join(satirlar)


def yaz(d: dict) -> None:
    (PANO / "gun_sonu.json").write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    ARSIV.mkdir(parents=True, exist_ok=True)
    (ARSIV / f"{d['gun']}.txt").write_text(d["metin"] + "\n", encoding="utf-8")


def telegram_acik() -> bool:
    import akd30_portal
    return akd30_portal._env("AKD30_TELEGRAM", "1") != "0"


def telegram(d: dict) -> str:
    """Günde 1 mesaj (bayrak dosyası). Ayar yoksa / kapalıysa sessizce atlar; hata fırlatmaz."""
    bayrak = ARSIV / f"{d['gun']}.tg"
    if bayrak.exists() or not telegram_acik():
        return "tg -"
    try:
        sys.path.insert(0, str(KOK))
        from takas_radar.telegram import mesaj
        mesaj(d["metin"])
        bayrak.write_text(dt.datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
        return "tg ✓"
    except Exception as e:  # noqa: BLE001
        return f"tg {type(e).__name__}"


def tur(gun: str | None = None) -> str:
    """akd30_canli kapanış dalı: üret + yaz + Telegram (bir kez). Hata fırlatmaz."""
    ek = ""
    if gun is None:   # 17.12: açılış seansı hacmi günlük kaydı (Fintables 1 dk ~12 işlem günü saklar); ayrı süreç, beklemez
        try:
            import acilis_hacim
            ek = " | " + acilis_hacim.arka_baslat()
        except Exception as e:  # noqa: BLE001
            ek = f" | açılış hacmi {type(e).__name__}"
    try:
        d = uret(gun)
        if not d:
            return "gün sonu: veri yok" + ek
        yaz(d)
        return f"gün sonu {len(d['satirlar'])} satır, {telegram(d)}" + ek
    except Exception as e:  # noqa: BLE001
        return f"gün sonu {type(e).__name__}: {str(e)[:80]}" + ek


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    arg = sys.argv[1:]
    gun = arg[arg.index("--gun") + 1] if "--gun" in arg else None
    d = uret(gun)
    if not d:
        sys.exit("veri yok")
    print(d["metin"])
    if "--yaz" in arg:
        yaz(d)
    if "--telegram" in arg:
        print(telegram(d))
