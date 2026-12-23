"""akd30_kanit_defteri: sızıntı yok, kayıt düşmez, iki ölçü karışmaz, hüküm RAPOR.md'den (23.12.2026)."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_kanit_defteri as KD  # noqa: E402

SIZINTI = re.compile(r"bilal|users[\\/]|[a-z]:[\\/]|_notlar|[\w.+-]+@[\w-]+\.\w|https?://|\w\.(?:py|md|jsonl?|csv|m?js|txt|ps1|cmd)\b", re.I)


@pytest.mark.parametrize("ham, son", [
    ("Bilal'in Fib bölgesi tutuyor mu", "Kullanıcının Fib bölgesi tutuyor mu"),
    ("Karar Bilal'e kaldı. Bilal kazananı erken bölüyor", "Karar kullanıcıya kaldı. Kullanıcı kazananı erken bölüyor"),
    ("onayla kullanır (SONUC_EFLOUD_ISABET.md:17).", "onayla kullanır."),
    ("daha yakın (+24 vs +10, SONUC_v6.md:34).", "daha yakın (+24 vs +10)."),
    ("değilse yarım; akd30_kitap.py:478, :917) eşit boydan", "değilse yarım) eşit boydan"),
    ("4. deneme, ön kayıt _notlar/akd30/KAYIT_3011.md)", "4. deneme, ön kayıt)"),
    ("On kayitli, muhur 6906629e5fff9dcd (REJIM_RAPOR.md)", "On kayitli"),
    ("bkz C:\\Users\\bilal\\x\\y ve D:/dev/a b", "bkz ve b"),
    ("yaz: a.b@c.com ya da @hesap_adi", "yaz: ya da"),
    ("bilal-klon yüklü oturum", "karar klonu yüklü oturum"),
    ("İş+Garanti+AYX ve MLB/GRM payı; bkz C-GRM-TERS", "İş+Garanti+Ahlatcı ve BofA/Garanti payı; bkz C-GRM-TERS"),
    ("6 kurum (BofA MLB, İş IYM, Ak (AKM), YKR)", "6 kurum (BofA, İş, Ak, YKR)"),
])
def test_temiz_ad_yol_dosya_dusurur(ham, son):
    assert KD.temiz(ham) == son


@pytest.mark.parametrize("s", ["OB/AT/BC/GP bölgesi, L1/L2/L4 girişi", "L2 +13,2 → +26,5 @50K", "fark −0,012..+0,006 ; t 1,64", "B30-TEPKI-SURPRIZ-20261204 kartı", "~1/3'e iniyor"])
def test_temiz_masum_metne_dokunmaz(s):
    assert KD.temiz(s) == s


def test_tek_cumle_kesmeyi_gizlemez():
    a = "Kapanışta görülen akış fiyata çoktan girmiş oluyor, ertesi güne iz kalmıyor. İkinci cümle görünmez."
    assert KD.tek_cumle(a, 220) == a.split(" İkinci")[0]
    assert KD.tek_cumle("Çok kısa. " + a, 220).startswith("Çok kısa. Kapanışta")
    b = "Kazanç birkaç büyük işlemden geliyor ve ort. 0,3 birim fark maliyetle siliniyor. Sonrası."
    assert KD.tek_cumle(b, 220).endswith("siliniyor.")
    u = KD.tek_cumle("sözcük " * 80, 110)
    assert u.endswith("sözcük…") and len(u) <= 110


def _kayit(i, **ek):
    return {"id": f"X-{i}", "tarih": f"2026-12-{i % 28 + 1:02d}", "soru": f"Soru {i} işe yarar mı?", "hukum": "RED", "neden": "Neden cümlesi burada duruyor ve yeterince uzun.", "proje": "p", **ek}


def test_defter_kayit_dusmez_en_yeni_ustte():
    d = KD.defter([_kayit(1), _kayit(3), _kayit(3, id="X-3b", hukum="BELİRSİZ"), _kayit(2, hukum="tuhaf")], boz=1)
    assert [x[4] for x in d["k"]] == ["X-3b", "X-3", "X-2", "X-1"]            # aynı günde sonra yazılan üstte
    assert [x[1] for x in d["k"]] == ["B", "R", "?", "R"] and d["n"] == 4 and d["okunamayan"] == 1   # tanınmayan hüküm uydurulmaz


def test_defter_tavani_neden_kisaltarak_tutar():
    L = [_kayit(i, neden="uzun neden " * 60) for i in range(400)]
    d = KD.defter(L)
    assert len(d["k"]) == 400 and KD._bayt(d) <= KD.SINIR_BAYT
    with pytest.raises(ValueError):
        KD.defter(L, sinir=20_000)


def test_pay_gun_esit_standart_hatadan():
    assert KD.pay(44.14, 1.92) == pytest.approx(1.96 * 44.14 / 1.92, rel=.01)
    assert KD.pay(-0.53, -0.04) > 1.96 * .53 / .04                            # küçük t: yuvarlama payı geniş tarafa
    assert KD.pay(5.0, 0.0) is None and KD.pay(None, None) is None


def _kok(tmp_path, hukum="RED", n0=41):
    z = lambda n, net, tk, t: {"n": n, "net_bp": net, "tk_bp": tk, "tk_t": t, "p_aile": .7}
    kt = {"A": {"ort_bp": 1.0, "p": .4}, "R": {"ort_bp": -1.0, "p": .6}}
    f = lambda a, b, c: {"K": {"K01": {"ad": "Deneme", "yon": 1, "N": 5, "T": a, "TA": b, "TAR": c}}, "katki": kt}
    ke, s1 = f(z(400, 1, 1, 1), z(80, 1, 1, 1), z(41, -53.7, -8.9, -.58)), f(z(480, -8.1, -1.86, -.37), z(40, 59.5, 27.33, 1.31), z(22, 86.8, 40.41, 1.16))
    for ad, d in (("kesif", ke), ("sinama1", s1), ("sinama2", {"K": {}, "katki": kt})):
        (tmp_path / f"{ad}.json").write_text(json.dumps(d), encoding="utf-8")
    (tmp_path / "RAPOR.md").write_text(f"| Kod | a | b | c | d |\n|---|---|---|---|---|\n| K01 | Deneme (AL) | {n0} · −54 · −0,58 | 22 · +87 · 1,16 | {hukum} |\n", encoding="utf-8")
    return tmp_path


def test_birlesim_olculer_karismaz(tmp_path):
    k = KD.birlesim(_kok(tmp_path))["k"][0]
    assert k["h"] == "RED" and k["ned"] == "keşifte eksi"
    assert k["b"][2][:3] == [22, 86.8, 40.41]                                 # işlem başına ve gün başına ayrı alan
    assert k["b"][2][3] == pytest.approx(1.96 * 40.41 / 1.16, rel=.01)        # pay tk'den; net'ten olsaydı ≈147 olurdu
    assert k["d"][2] is None                                                  # ölçülmeyen dönem 0 yazılmaz


def test_birlesim_tutarsiz_kaynakta_durur(tmp_path):
    with pytest.raises(ValueError):
        KD.birlesim(_kok(tmp_path, n0=99))                                    # RAPOR başka koşunun tablosu
    with pytest.raises(ValueError):
        KD.birlesim(_kok(tmp_path, hukum="?"))


def test_yaz_ayni_icerikte_dokunmaz(tmp_path):
    p, d = tmp_path / "x.json", {"v": 1, "k": [[1, "ş"]]}
    assert KD.yaz(p, d) == "yazıldı" and KD.yaz(p, d) == "aynı" and KD.yaz(p, {**d, "v": 2}) == "yazıldı"
    assert json.loads(p.read_text(encoding="utf-8"))["uretim"] and not list(tmp_path.glob("*.tmp"))


@pytest.mark.skipif(not KD.DEFTER.exists(), reason="defter bu makinede yok")
def test_gercek_defter_sizintisiz_ve_eksiksiz():
    kayit, boz = KD.defter_oku(KD.DEFTER)
    d = KD.defter(kayit, boz)
    assert boz == 0 and len(d["k"]) == len(kayit) >= 323 and KD._bayt(d) <= KD.SINIR_BAYT
    kacak = [(x[4], m.group()) for x in d["k"] for a in x[2:] for m in [SIZINTI.search(a)] if m]
    assert not kacak, kacak[:5]
    assert not [x[4] for x in d["k"] if not x[2] or not x[3] or x[1] == "?"]


@pytest.mark.skipif(not (KD.BIRLESIK / "RAPOR.md").exists(), reason="birleşim klasörü bu makinede yok")
def test_gercek_birlesim_rapora_uyar():
    d = KD.birlesim(KD.BIRLESIK)
    assert len(d["k"]) == 15 and {h: sum(x["h"] == h for x in d["k"]) for h in ("RED", "BELIRSIZ", "ILERI_TEST")} == {"RED": 9, "BELIRSIZ": 6, "ILERI_TEST": 0}
    assert all(b[3] for x in d["k"] for b in x["b"]) and round(d["aile_p"][0], 2) == .68   # RAPOR: "en küçük aile p'si keşifte 0,68"
