"""Kokpit ana sayfa: "Dünün en çok hareket edenleri" için hisse başına AKD en çok alan/satan 3 kurum + piyasa geneli ilk 3 net alıcı/satıcı.

Liste ön yüzle birebir (PORTAL public/index.html ~790): sirketler.json → g1 != null, |g1| <= 11, t == son (en büyük t);
yükselen = g1 azalan ilk 6, düşen = g1 artan ilk 6 (sıralama kararlı, dosya sırası korunur).
AKD: Fintables (takas_radar.anlik.Oturum, Playwright + data/_tarayici_profili; Chrome eklentisi değil, kredisiz).
Tarih kapısı: AKD sorgusunun bitiş günü (anahtar.end) sirketler.json'daki son gün değilse o hisse boş kalır (uydurma yok).
Çıktı: C:/dev/PORTAL/public/arsiv/akd30/hareket.json (/arsiv/akd30/* yalnız yöneticiye açık; yayinla.mjs 30 dk'lık döngüde commit eder)
       + ham kayıt data/raw/akd30_hareket/<GUN>.json.
Tetik: araclar/aksam.cmd (hafta içi 20:30 görev "takas-aksam"), takas_radar aksam'dan sonra.
Elle: C:/dev/takas-analiz/.venv/Scripts/python.exe C:/dev/akd30/araclar/akd30_hareket.py [--n 6] [--portal C:/dev/PORTAL]
Çıkış kodu: 0 tamam, 2 Fintables girişi düşmüş (python -m takas_radar takas-giris), 3 profil kilitli, 4 tarih uyuşmadı (yazılmadı).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

AKD = Path(__file__).resolve().parents[1]   # bu depo (kod)
KOK = Path(__import__("os").environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # veri + takas_radar paketi
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(AKD / "araclar"))
import hareket_evren  # noqa: E402
from takas_radar.anlik import GirisYok, Oturum, _bekle, hisse_sade, kurum_adi, piyasa_sade, profil_kilitli_mi  # noqa: E402

HAM = KOK / "data/raw/akd30_hareket"
# Fintables AKD sayfaları hep "bugün"ü sorar (gece/ertesi sabah boş gelir). Sayfanın kendi isteğindeki start/end, hedef güne
# çevrilir (api.fintables.com ve markets.fintables.com; oturum/yetki sayfanın kendisinde kalır). Çevrilen her adres
# window.__yeniden'e yazılır: tarih kapısı buna bakar (03.11.2026 doğrulandı: 02.11 piyasa + GUBRF, gün içi kayıtla birebir).
YAMA = r"""(() => {
  const G = '%s';
  window.__yeniden = [];
  const cevir = (u) => {
    if (typeof u !== 'string' || !/^https:\/\/[a-z]+\.fintables\.com\//.test(u) || !/[?&]start=\d{4}-\d{2}-\d{2}/.test(u)) return u;
    const y = u.replace(/([?&]start=)\d{4}-\d{2}-\d{2}/, '$1' + G).replace(/([?&]end=)\d{4}-\d{2}-\d{2}/, '$1' + G);
    window.__yeniden.push(y); return y;
  };
  const f0 = window.fetch;
  window.fetch = (i, o) => f0(typeof i === 'string' ? cevir(i) : (i instanceof Request && cevir(i.url) !== i.url ? new Request(cevir(i.url), i) : i), o);
  const x0 = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (m, u, ...r) { return x0.call(this, m, cevir(String(u)), ...r); };
})();"""


def _gun_dogrula(page, gun: str, parca: str) -> bool:
    """Bu sorgunun isteği hedef güne çevrilerek mi gitti? (parca: 'akd/list/' ya da 'code=KOD&')"""
    return any(parca in u and f"start={gun}&end={gun}" in u for u in page.evaluate("window.__yeniden || []"))


def hareket_listesi(sirketler: Path, n: int) -> tuple[str, list[dict], list[dict]]:
    l = json.loads(sirketler.read_text(encoding="utf-8"))["sirketler"]
    l, ileri = hareket_evren.ilerlet(l, KOK / "data/store/evren_ohlcv.csv")
    if ileri:
        print(f"hareket: site listesi geride, {ileri} fiyat dosyasından hesaplandı")
    son = max(x["t"] for x in l if x.get("t"))
    g = [x for x in l if x.get("g1") is not None and abs(x["g1"]) <= 11 and x.get("t") == son]
    return son, sorted(g, key=lambda x: -x["g1"])[:n], sorted(g, key=lambda x: x["g1"])[:n]


def seri(portal: Path, kod: str, n: int = 20, son: tuple[str, float] | None = None) -> list[float]:
    """Son n kapanış; site dosyası listenin gününden gerideyse (son = gün, kapanış) o gün sona eklenir."""
    try:
        f = json.loads((portal / "public/arsiv/hisse" / f"{kod}.json").read_text(encoding="utf-8"))["fiyat"]
        c = list(f["c"]) + ([son[1]] if son and son[1] is not None and f["t"][-1] < son[0] else [])
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return []
    return [x for x in c if x is not None][-n:]


def ilk3(satirlar: list[dict], anahtar: str, ad, ters: bool) -> list[dict]:
    s = [x for x in satirlar if (x[anahtar] < 0 if ters else x[anahtar] > 0)]
    s.sort(key=lambda x: x[anahtar], reverse=not ters)
    return [{"kurum": k, "ad": ad(k), "net_tl": round(x[anahtar])} for x in s[:3] for k in [x.get("kurum") or x.get("kod")]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--portal", default="C:/dev/PORTAL")
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--gun", help="AKD günü (varsayılan: sirketler.json son günü)")
    ap.add_argument("--gizli", action="store_true", help="headless (Cloudflare'de takılabilir)")
    a = ap.parse_args()
    portal = Path(a.portal)
    son, yuk, dus = hareket_listesi(portal / "public/arsiv/sirketler.json", a.n)
    if a.gun and a.gun != son:
        print(f"HATA: --gun {a.gun} ama sirketler.json son günü {son}; hareket listesi o güne ait değil.")
        return 4
    kodlar = [x["k"] for x in yuk + dus]
    print(f"hareket: sirketler son={son} | yükselen {[x['k'] for x in yuk]} | düşen {[x['k'] for x in dus]}")

    ham: dict = {"gun": son, "hisse": {}, "hisse_gun": {}}
    try:
        with Oturum(not a.gizli) as o:
            o.page.context.add_init_script(YAMA % son)
            o.page.reload(wait_until="domcontentloaded")
            o.page.wait_for_timeout(1500)
            r = _bekle(o.page, "brokerage-akd-list", None, 30)
            if not r:
                raise GirisYok("Fintables piyasa AKD verisi gelmedi (giriş düşmüş olabilir: python -m takas_radar takas-giris).")
            ham["piyasa_gun"] = son if _gun_dogrula(o.page, son, "akd/list/") else None
            ham["piyasa"] = piyasa_sade(r)
            ham["okuma"] = dt.datetime.now().isoformat(timespec="seconds")
            for k in kodlar:
                h = o.hisse(k)
                if h:
                    ham["hisse"][k] = hisse_sade(h)
                    ham["hisse_gun"][k] = son if _gun_dogrula(o.page, son, f"code={k}&") else None
                print(f"  {k}: {len(ham['hisse'].get(k, []))} kurum, gün {ham['hisse_gun'].get(k)}")
    except GirisYok as e:
        print(f"HATA: {e}")
        return 2
    except Exception as e:  # noqa: BLE001
        if profil_kilitli_mi(e):
            print("HATA: tarayıcı profili kilitli (başka takas_radar süreci açık); sonra yeniden çalıştır.")
            return 3
        raise

    HAM.mkdir(parents=True, exist_ok=True)
    (HAM / f"{son}.json").write_text(json.dumps(ham, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    if ham["piyasa_gun"] != son:
        print(f"HATA: Fintables AKD günü {ham['piyasa_gun']} ≠ sirketler.json son günü {son}; hareket.json yazılmadı.")
        return 4

    piy = ham["piyasa"]
    ad = lambda k: kurum_adi(k, piy)  # noqa: E731
    akd_yok: list[str] = []

    def kalem(x: dict) -> dict:
        k = x["k"]
        sat = ham["hisse"].get(k) if ham["hisse_gun"].get(k) == son else None
        if not sat:
            akd_yok.append(k)
        return {"k": k, "g1": x["g1"], "seri": seri(portal, k, son=(son, x.get("c"))), "alici": ilk3(sat or [], "net_tl", ad, False),
                "satici": ilk3(sat or [], "net_tl", ad, True)}

    okuma = dt.datetime.fromisoformat(ham["okuma"])
    # gün kapandıktan sonra okunduysa saat yerine "gün sonu" (seans 18:10'da biter; ertesi sabah okuma da gün sonudur)
    saat = okuma.strftime("%H:%M") if okuma.date().isoformat() == son and okuma.time() < dt.time(18, 10) else "gün sonu"
    cikti = {"gun": son, "uretim": ham["okuma"], "kaynak": "Fintables AKD",
             "yukselen": [kalem(x) for x in yuk], "dusen": [kalem(x) for x in dus],
             "piyasa": {"saat": saat, "alici": ilk3(piy, "net", ad, False), "satici": ilk3(piy, "net", ad, True)},
             "akd_yok": akd_yok}
    hedef = portal / "public/arsiv/akd30/hareket.json"
    hedef.parent.mkdir(parents=True, exist_ok=True)
    hedef.write_text(json.dumps(cikti, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"yazıldı: {hedef} | AKD yok: {akd_yok or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
