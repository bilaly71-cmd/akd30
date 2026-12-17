"""17.12.2026: B06/B16 OLGU satırları (araclar/akd30_olgu.py), YALNIZ sentetik veri. Olgu = kart tanımı, getiri yok."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

ARACLAR = Path(__file__).resolve().parents[1] / "araclar"
sys.path.insert(0, str(ARACLAR))

import akd30_olgu as O  # noqa: E402

EV = ("AEFES", "AKBNK")
BAZ = [("K1", 500.0, 2000.0), ("K2", 400.0, 2000.0), ("K3", 300.0, 2000.0), ("K4", 200.0, 2000.0), ("K5", 100.0, 2000.0),
       ("S", -1500.0, 2000.0)]


def takvim_yap(n=80, bas=date(2026, 9, 1)):
    out, d = [], bas
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def akd_yap(tk):
    return {(d, h): list(BAZ) for d in tk for h in EV}


# ------------------------------------------------------------------ B06 yeni oyuncu
def test_yeni_oyuncu_sira_3_ve_ilk_kez():
    tk = takvim_yap()
    akd = akd_yap(tk)
    T = tk[70]
    akd[(T, "AEFES")] = [("YENI", 450.0, 2000.0)] + list(BAZ)        # 2. sıra, 60 günde hiç ilk 5'te yok
    r = O.yeni_oyuncu(akd, [T], EV)
    assert len(r) == 1 and r[0]["hisse"] == "AEFES" and r[0]["tur"] == "yeni_oyuncu"
    assert r[0]["kurum"] == ["YENI"] and r[0]["sira"] == [2]
    assert r[0]["metin"].startswith("Yeni oyuncu · ")
    assert "sinyal değil" in r[0]["aciklama"] and "getiri iddiası yok" in r[0]["aciklama"]


def test_yeni_oyuncu_sira_4_olgu_degil():
    tk = takvim_yap()
    akd = akd_yap(tk)
    T = tk[70]
    akd[(T, "AEFES")] = [("YENI", 250.0, 2000.0)] + list(BAZ)        # 4. sıra: kartta bayrak değil (A)
    assert O.yeni_oyuncu(akd, [T], EV) == []


def test_yeni_oyuncu_60_gun_icinde_ilk5_olmus_kurum_yeni_degil():
    tk = takvim_yap()
    akd = akd_yap(tk)
    T = tk[70]
    akd[(tk[20], "AEFES")] = [("ESKI", 900.0, 2000.0)] + list(BAZ)   # T−50: ilk 5'te idi
    akd[(T, "AEFES")] = [("ESKI", 900.0, 2000.0)] + list(BAZ)
    assert O.yeni_oyuncu(akd, [T], EV) == []


def test_yeni_oyuncu_isinma_yok():
    tk = takvim_yap(n=40)                                             # 60 günlük geriye bakış dolmadı
    akd = akd_yap(tk)
    T = tk[-1]
    akd[(T, "AEFES")] = [("YENI", 900.0, 2000.0)] + list(BAZ)
    assert O.yeni_oyuncu(akd, [T], EV) == []


def test_endeks_gunu_notu():
    tk = takvim_yap(n=90, bas=date(2026, 9, 1))
    akd = akd_yap(tk)
    T = tk[70]
    O.b06.ENDEKS_I = O.b06.ENDEKS_I | {T}
    try:
        akd[(T, "AKBNK")] = [("YENI", 900.0, 2000.0)] + list(BAZ)
        r = O.yeni_oyuncu(akd, [T], EV)
        assert len(r) == 1 and "endeks dengeleme" in r[0]["aciklama"]
    finally:
        O.b06.ENDEKS_I = O.b06.ENDEKS_I - {T}


# ------------------------------------------------------------------ B16 takas teyidi
def gecmis_yaz(kl: Path, h: str, dosya_tarih: str, tarihler: list[str], bakiye: dict[str, list[int]]):
    """gecmis JSON: tarihler yeniden eskiye 'YYYYMMDD'; kurum dizisi ilk değer en yeni bakiye, sonrakiler geriye fark (base36)."""
    def b36(v: int) -> str:
        s, n = "", abs(v)
        while True:
            n, r = divmod(n, 36)
            s = "0123456789abcdefghijklmnopqrstuvwxyz"[r] + s
            if n == 0:
                break
        return ("-" if v < 0 else "") + s
    kur = {}
    for k, b in bakiye.items():                                       # b: tarihler sırasında bakiye
        fark = [b[0]] + [b[i] - b[i - 1] for i in range(1, len(b))]
        kur[k] = ",".join(b36(x) for x in fark)
    (kl / "gecmis").mkdir(parents=True, exist_ok=True)
    (kl / "gecmis" / f"{h}_gecmis_{dosya_tarih.replace('-', '')}.json").write_text(
        json.dumps({"tarihler": ",".join(t.replace("-", "") for t in tarihler), "kurumlar": kur}), encoding="utf-8")


def test_takas_teyitli_ve_teyitsiz(tmp_path):
    tk = takvim_yap(n=20, bas=date(2026, 12, 1))
    T, T1, T2 = tk[5], tk[6], tk[7]
    akd = {(T, "AEFES"): [("MLB", 1000.0, 5000.0), ("XX", -1000.0, 5000.0)],
           (T, "AKBNK"): [("MLB", 1000.0, 5000.0), ("XX", -1000.0, 5000.0)]}
    tar = [T2, T1, T]                                                  # yeniden eskiye
    gecmis_yaz(tmp_path, "AEFES", T2, tar, {"MLB": [10800, 10000, 9000]})   # Δ(T+2) = +800 → %80 teyitli
    gecmis_yaz(tmp_path, "AKBNK", T2, tar, {"MLB": [10100, 10000, 9000]})   # Δ = +100 → %10 teyitsiz
    gidx = O.gecmis_indeks(EV, tmp_path)
    r = O.takas_teyidi(akd, [T], EV, tk, gidx, bugun=tk[-1], raw=tmp_path)
    by = {x["hisse"]: x for x in r}
    assert by["AEFES"]["teyit"] is True and abs(by["AEFES"]["oran"] - 0.8) < 1e-9 and by["AEFES"]["kaynak"] == "a"
    assert by["AKBNK"]["teyit"] is False and by["AKBNK"]["metin"].startswith("Takas teyitsiz · ")
    assert all("getiri iddiası yok" in x["aciklama"] for x in r)


def test_takas_yb_disi_ve_bekleyen_yazilmaz(tmp_path):
    tk = takvim_yap(n=20, bas=date(2026, 12, 1))
    T = tk[5]
    akd = {(T, "AEFES"): [("ZZZ", 1000.0, 5000.0), ("XX", -1000.0, 5000.0)],      # YB değil
           (T, "AKBNK"): [("MLB", 1000.0, 5000.0), ("XX", -1000.0, 5000.0)]}      # YB ama T+2 takası yok
    gidx = O.gecmis_indeks(EV, tmp_path)
    assert O.takas_teyidi(akd, [T], EV, tk, gidx, bugun=tk[6], raw=tmp_path) == []   # bekliyor → satır yok


def test_takas_esitlikte_yazilmaz(tmp_path):
    tk = takvim_yap(n=20, bas=date(2026, 12, 1))
    T, T1, T2 = tk[5], tk[6], tk[7]
    akd = {(T, "AEFES"): [("MLB", 1000.0, 5000.0), ("GRM", 1000.0, 5000.0), ("XX", -2000.0, 5000.0)]}
    gecmis_yaz(tmp_path, "AEFES", T2, [T2, T1, T], {"MLB": [10800, 10000, 9000], "GRM": [10800, 10000, 9000]})
    assert O.takas_teyidi(akd, [T], EV, tk, O.gecmis_indeks(EV, tmp_path), bugun=tk[-1], raw=tmp_path) == []


def test_yuzde_ve_lot_bicimi():
    assert O._yuzde(0.004) == "%0,4" and O._yuzde(0.72) == "%72" and O._yuzde(-0.2) == "%−20"
    assert O._lot(1_250_000) == "1,2 mn" or O._lot(1_250_000) == "1,3 mn"
    assert O._lot(690_000) == "690 bin"


# ------------------------------------------------------------------ B18 hedef raporu + kurum net satıcı (O30 hakem DÜŞÜR → olgu)
def _rapor(h="AEFES", k="S", tav="al", y="2026-12-15T08:30:00.000Z", hedef="55.5000000000", mp="false"):
    return {"hisse_senedi_kodu": h, "araci_kurum_kodu": k, "tavsiye": tav, "yayin_tarihi_europe_istanbul": y,
            "hedef_fiyat": hedef, "model_portfoyde": mp}


def _b18(raporlar, gunler=None, akd=None):
    tk = takvim_yap(n=120)
    gunler = gunler or [d for d in tk if "2026-12-08" <= d <= "2026-12-17"]
    return O.hedef_dagitim(akd or akd_yap(tk), gunler, EV, tk, raporlar)


def test_b18_al_raporu_kurum_net_satici_olgu():
    r = _b18([_rapor()])
    assert len(r) == 1
    x = r[0]
    assert (x["hisse"], x["gun"], x["tur"], x["kurum"], x["sira"]) == ("AEFES", "2026-12-15", "hedef_dagitim", "S", 1)
    assert x["metin"].startswith("Hedef AL · ") and x["metin"].endswith(" net satıcı")
    assert x["aciklama"].startswith(O.DEGIL) and O.NOT_B18 in x["aciklama"]
    assert "seans içinde (11:30)" in x["aciklama"] and "55,50 TL" in x["aciklama"]


def test_b18_alici_kurum_ve_olumsuz_tavsiye_yazilmaz():
    assert _b18([_rapor(k="K1")]) == []                      # kurum net alıcı
    assert _b18([_rapor(tav="tut")]) == []                   # nötr
    assert _b18([_rapor(tav="sat")]) == []                   # olumsuz
    assert _b18([_rapor(k="YOK")]) == []                     # kurum AKD'de yok


def test_b18_pano_gunu_disi_ve_evren_disi_yazilmaz():
    assert _b18([_rapor(y="2026-11-02T08:30:00.000Z")]) == []
    assert _b18([_rapor(h="THYAO")]) == []


def test_b18_snk_bls_esleme_ve_tatil_yayini_sonraki_gun():
    tk = takvim_yap(n=120)
    akd = akd_yap(tk)
    akd[("2026-12-14", "AKBNK")] = list(BAZ) + [("BLS", -50.0, 2000.0)]
    r = O.hedef_dagitim(akd, [d for d in tk if d >= "2026-12-08"], EV, tk,
                        [_rapor(h="AKBNK", k="SNK", tav="endeks_ustu", y="2026-12-13T10:00:00.000Z")])   # Pazar
    assert len(r) == 1 and r[0]["gun"] == "2026-12-14" and r[0]["kurum"] == "BLS" and r[0]["sira"] == 2
    assert "işlem günü dışında" in r[0]["aciklama"]


def test_b18_ayni_gun_iki_rapor_tek_satir_en_erken():
    r = _b18([_rapor(y="2026-12-15T12:00:00.000Z"), _rapor(y="2026-12-15T05:00:00.000Z")])
    assert len(r) == 1 and "seans açılmadan (08:00)" in r[0]["aciklama"]


def test_b18_raporlar_goruntu_ve_fark(tmp_path):
    import gzip
    (tmp_path / "anlik").mkdir()
    (tmp_path / "anlik" / "20261217_082939.json.gz").write_bytes(
        gzip.compress(json.dumps({"1": _rapor(), "2": _rapor(h="AKBNK")}).encode("utf-8")))
    fark = [{"tur": "revizyon", "yeni": _rapor(hedef="60")}, {"tur": "silindi", "yeni": None, "eski": _rapor()},
            {"tur": "duzeltme", "yeni": _rapor(k="K9")}]
    (tmp_path / "fark.jsonl").write_text("\n".join(json.dumps(x) for x in fark) + "\n", encoding="utf-8")
    r = O.b18_raporlar(tmp_path)
    assert len(r) == 3 and r[-1]["hedef_fiyat"] == "60"
    assert O.b18_raporlar(tmp_path / "yok") == []


def test_b18_satici_siralamasi_ilk5_disi_yazilmaz():
    tk = takvim_yap(n=120)
    akd = akd_yap(tk)
    akd[("2026-12-15", "AEFES")] = [("A1", -900.0, 2000.0), ("A2", -800.0, 2000.0), ("A3", -700.0, 2000.0),
                                    ("A4", -600.0, 2000.0), ("A5", -500.0, 2000.0), ("A6", -10.0, 2000.0), ("B", 3510.0, 2000.0)]
    gun = [d for d in tk if d >= "2026-12-08"]
    assert O.hedef_dagitim(akd, gun, EV, tk, [_rapor(k="A6")]) == []                    # 6. satıcı
    r = O.hedef_dagitim(akd, gun, EV, tk, [_rapor(k="A5")])
    assert len(r) == 1 and r[0]["sira"] == 5
