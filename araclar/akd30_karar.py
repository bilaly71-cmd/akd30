"""kitap.karar üreticisi (22.12.2026, PROMPT_2212_STRATEJI madde 2-3). Saf hesap: dosya/ağ yok; akd30_kitap.gorunum çağırır.
Şema: {gun, an, ozet, satir:[{h, tur:"FIRSAT|FREN|IZLE", k:[kod], neden:[metin], kanit:{n,gun,isabet,fz_bp,t,durum,kapsam},
giris, gecersiz, ufuk}]}.
- FIRSAT yalnız uzun yönlü kuraldan, hüküm "tutuyor" ve birim maliyet sonrası (kayma_net_gp_bp) iken. Yoksa ozet bunu yazar.
- FREN: kısa yönlü kural, hüküm tutuyor/belirsiz ve kanıt farkı hem XU030'a hem işaretsiz hisselere göre > 0 (alma / kâr al; kısa satış önerisi değil). Gerisi IZLE.
- Gizli kural (GIZLE ya da hükmü "tutmuyor") hiç satır üretmez, kitap.json yarin/gunici'den de düşer; arşiv ve karne sürer.
  Geri gelme şartı: hüküm yeniden "tutuyor" (keşif sonrası ≥ 20 gün, net > 0, gün-t ≥ KAPI_T). Elle geri alma: GIZLE = ().
"""
from __future__ import annotations

GIZLE = ("L1", "L3", "G3")     # D16: BofA net listesi ailesi tetik değil (karne 21.12: −14 / −81 / −4 bp XU030 fazlası)
KISA = ("L2", "L4", "G1", "G2")
UFUK_DK = {"G1": 60, "G2": 15}
# 22.12 ölçümü (olcu_evren_taban.py, keşif sonrası gün portföyü, brüt): aynı pencerede işaretsiz hisselere göre fark (bp, gün-t).
# XU030 kıyası kısa tarafı şişiriyor (L2 +42 → +12). FREN için bu fark da > 0 olmalı; G2 sıfır → IZLE.
# 23.12: sayı her akşam yeniden ölçülür (olcu_evren_taban.py --yaz → akd30_pano/evren_fark.json, akd30_kitap.evren_fark okur);
# buradaki sabit yalnız o dosya yokken kullanılır. (bp, gün-t, gün sayısı)
EVREN = {"L2": (12.4, 1.07, 23), "G1": (7.8, 1.10, 26), "G2": (-0.1, -0.02, 24)}
KAPANIS_DK = 18 * 60 + 10
EN_COK = 14
KAPI_METIN = "keşif sonrası ≥ 20 gün, maliyet sonrası fark > 0, gün-t ≥ 3,5"
SIRA = {"FIRSAT": 0, "FREN": 1, "IZLE": 2}
NEDEN = {
    "L1": "BofA net alıcı (%{mlb})", "L2": "BofA satıyor (%{mlb}), IYM+GRM+AYX alıyor (%{ters})",
    "L3": "BofA satış serisi bitti ({seri} gün)", "L4": "{not}",
    "G1": "{an} patlama: 15 dk'da %{p15}, hacim {vr}×", "G2": "{an} Midas kesintisiz alıyor", "G3": "{an} listede, açılışın altında (%{acilis_fark})",
}


class _Bos(dict):
    def __missing__(self, k):
        return "?"


def _dk(s: str) -> int:
    return int(s[:2]) * 60 + int(s[3:5])


def gizli(k: str, d: dict | None) -> bool:
    durum = (d or {}).get("durum")
    return durum == "tutmuyor" or (k in GIZLE and durum != "tutuyor")


def kanit(k: str, d: dict, evren: dict | None = None) -> dict:
    """Keşif sonrası seri varsa o (keşif günleri şişkin); hüküm birimi kayma-net ise fz_bp/t o birimden."""
    o = d.get("oos") or {}
    s, kapsam = (o, "ileri") if o.get("gun") else (d, "tum")
    fz, t, gun = s.get("fz_bp"), s.get("t"), s.get("gun")
    if d.get("hukum_alan") == "kayma_net_gp_bp" and k not in KISA:
        fz, t, gun = s.get("kayma_net_gp_bp"), s.get("t_kn"), s.get("kn_gun")
    ev = (EVREN if evren is None else evren).get(k)
    return {"n": s.get("n"), "gun": gun, "isabet": s.get("isabet"), "fz_bp": fz, "t": t, "durum": d.get("durum"), "kapsam": kapsam,
            **({"evren_bp": ev[0], "evren_gun": ev[2]} if ev else {})}


def tur(k: str, d: dict, evren: dict | None = None) -> str | None:
    if gizli(k, d):
        return None
    kn = kanit(k, d, evren)
    if k not in KISA:
        return "FIRSAT" if d.get("durum") == "tutuyor" and d.get("hukum_alan") == "kayma_net_gp_bp" and (kn["fz_bp"] or 0) > 0 else "IZLE"
    return "FREN" if d.get("durum") in ("tutuyor", "belirsiz") and kn.get("evren_bp", 1) > 0 and (kn["fz_bp"] or 0) > 0 else "IZLE"


def karar(gun: str, an: str, yarin: list, gunici: list, karne: dict, evren: dict | None = None) -> dict:
    """yarin: L satırları (gündüz dünkü liste, 18:10 sonrası yarının listesi) · gunici: bugünün G olayları · karne: akd30_kitap.karne()."""
    m, aksam = _dk(an), _dk(an) >= KAPANIS_DK
    hs: dict = {}
    for o in list(yarin or []) + list(gunici or []):
        k = o.get("k"); d = karne.get(k); tr = tur(k, d, evren) if d else None
        if not tr or not o.get("hs"):
            continue
        if k in ("G1", "G2", "G3"):
            bitis = _dk(o["an"]) + UFUK_DK.get(k, 60)
            if aksam or m >= bitis:
                continue                                       # ölçülen pencere kapandı: bayat uyarı gösterilmez
            gec, uf = f"{bitis // 60:02d}:{bitis % 60:02d}'den sonra", f"{UFUK_DK.get(k, 60)} dk"
        else:
            gec, uf = ("yarın" if aksam else "bugün") + " kapanıştan sonra", "açılış→kapanış" if k != "L3" else "5 gün"
        gir = {"FREN": "Yeni alım yapma" + ("; eldeyse kâr al" if k == "G1" else "; bekle" if k == "G2" else ""),
               "FIRSAT": "ertesi gün açılış müzayedesi" if k in ("L1", "L4") else "şimdi", "IZLE": None}[tr]
        hs.setdefault(o["hs"], []).append((tr, k, NEDEN[k].format_map(_Bos(o)), kanit(k, d, evren), gir, gec, uf))
    satir = []
    for h, r in hs.items():
        # aynı hissede FREN, FIRSAT'ı bastırır; kanıt satırı en güçlü |t|'li kuraldan
        r.sort(key=lambda x: ({"FREN": 0, "FIRSAT": 1, "IZLE": 2}[x[0]], -(x[3]["t"] or 0)))
        tr, _, _, kn, gir, gec, uf = r[0]
        satir.append({"h": h, "tur": tr, "k": list(dict.fromkeys(x[1] for x in r)), "neden": list(dict.fromkeys(x[2] for x in r)),
                      "kanit": kn, "giris": gir, "gecersiz": gec, "ufuk": uf})
    satir.sort(key=lambda s: (SIRA[s["tur"]], -len(s["k"]), -(s["kanit"]["t"] or 0)))
    satir = satir[:EN_COK]
    gecen = [k for k, d in karne.items() if tur(k, d, evren) == "FIRSAT"]
    oz = ("Kapıyı geçen kural: " + ", ".join(gecen)) if gecen else f"Kapıyı geçen kural yok, bu yüzden FIRSAT yok (kapı: {KAPI_METIN})"
    return {"gun": gun, "an": an, "ozet": oz, "satir": satir}
