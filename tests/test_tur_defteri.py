"""B02 (16.12.2026): tur defteri. akd30_canli.tur_defteri_yaz her tur TEK JSONL satırı yazar; log satırı ve saglik_tur.jsonl
aynen kalır; yazım hatası turu düşürmez. araclar/tur_defteri.py günlük p50/p95, boşluk/devir dk, portal oranı verir.
Canlı süreç çalıştırılmaz (akd30_canli yalnız import edilir; main sahte Oturum ile)."""
import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_canli as c  # noqa: E402
import tur_defteri as T  # noqa: E402


def test_tek_satir_bas_bir_kez(tmp_path, monkeypatch):
    yol = tmp_path / "td.jsonl"
    monkeypatch.setattr(c, "TUR_DEFTERI", yol)
    monkeypatch.setattr(c, "_defter", {"bas": "surec"})
    monkeypatch.setattr(c, "_adim", {"akd": 4.23, "anlik": 0.01, "portal": 1.0})
    t0 = dt.datetime(2026, 12, 16, 9, 55, 5).timestamp()
    c.tur_defteri_yaz(t0, 12.3, 30, 0, True, "portal ✓")
    c.tur_defteri_yaz(t0 + 60, 70.0, 29, 1, False, "portal HTTP 500 " * 20)
    s = [json.loads(x) for x in yol.read_text(encoding="utf-8").splitlines()]
    assert len(s) == 2
    assert s[0]["t"] == "2026-12-16T09:55:05" and s[0]["sn"] == 12.3 and s[0]["hisse"] == 30
    assert s[0]["bas"] == "surec" and "bas" not in s[1]
    assert s[0]["adim"] == {"akd": 4.2, "portal": 1.0}          # <0,05 sn adım yazılmaz
    assert s[0]["portal"] is True and "portal_not" not in s[0]
    assert s[1]["portal"] is False and len(s[1]["portal_not"]) == 80 and s[1]["hata"] == 1


def test_yazim_hatasi_turu_dusurmez(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "TUR_DEFTERI", tmp_path)            # klasör: open("a") hata verir
    c.tur_defteri_yaz(time.time(), 1.0, 30, 0, True, "")       # istisna dışarı çıkmamalı


def test_yazim_suresi_ms(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "TUR_DEFTERI", tmp_path / "td.jsonl")
    monkeypatch.setattr(c, "_adim", {k: 1.234 for k in ("akd", "anlik", "fiyat", "alarm100", "strateji", "kitap", "yakin",
                                                         "viop", "endeks", "firsat", "sinyal", "karne_ta", "portal", "kurum_dk")})
    n = 300
    b = time.perf_counter()
    for i in range(n):
        c.tur_defteri_yaz(time.time(), 15.0, 30, 0, i % 50 != 0, "portal HTTP 503")
    ort_ms = (time.perf_counter() - b) / n * 1000
    boy = (tmp_path / "td.jsonl").stat().st_size / n
    print(f"tur defteri yazımı ort {ort_ms:.3f} ms/tur, {boy:.0f} B/satır")
    assert ort_ms < 20


def test_log_satiri_kaynakta_aynen():
    src = Path(c.__file__).read_text(encoding="utf-8")
    assert ('print(f"[{an}] {len(seri)}/{len(kodlar)} hisse, {time.time() - t:.1f} sn" + (f" | sorun: {\' \'.join(hata)}"'
            ' if hata else "")\n          + ("" if ok else f" | {pm}") + am + _adim_ozet(time.time() - t, an, gun), flush=True)'
            ) in src.replace("\r\n", "\n")


def _main_sahte(monkeypatch, ilk_hata):
    gorulen = []

    class O:
        n = 0

        def __enter__(self):
            O.n += 1
            if O.n == 1:
                raise ilk_hata
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(c, "Oturum", lambda *a, **k: O())
    monkeypatch.setattr(c.profil_sira, "istek_var", lambda: False)
    monkeypatch.setattr(c.profil_sira, "profil_kilitli", lambda: False)
    monkeypatch.setattr(c.profil_sira, "tutuyorum", lambda v: None)
    monkeypatch.setattr(c, "baslik_yakala", lambda o: None)
    monkeypatch.setattr(c, "giris_duzeldi", lambda: None)
    monkeypatch.setattr(c.time, "sleep", lambda s: None)
    monkeypatch.setattr(c, "_defter", {})

    def sahte_tur(o, kodlar, onceki):
        gorulen.append(dict(c._defter))
        return onceki

    monkeypatch.setattr(c, "tur", sahte_tur)
    c.main(["ASELS"], 0, dt.time(23, 59, 59))
    return gorulen


def test_main_devir_bayragi(monkeypatch):
    assert _main_sahte(monkeypatch, c.Birak()) == [{"bas": "devir"}]


def test_main_hata_bayragi(monkeypatch):
    assert _main_sahte(monkeypatch, RuntimeError("ağ")) == [{"bas": "hata"}]


def _s(t, sn, **k):
    return {"t": f"2026-12-16T{t}", "sn": sn, **k}


def test_gun_ozet():
    rows = [_s("10:00:05", 10, portal=True, bas="surec", adim={"akd": 5}),
            _s("10:01:05", 20, portal=True, adim={"akd": 9, "fiyat": 2}),
            _s("10:02:06", 12, portal=False, hata=2),               # 61 sn: kayma, boşluk değil
            _s("10:06:05", 11, portal=True, bas="devir"),           # 239 sn -> 179 sn fazla (devir)
            _s("10:08:05", 70, portal=True, bas="hata")]            # 120 sn -> 60 sn fazla (yeniden)
    o = T.gun_ozet(rows, 1.0)
    assert o["tur"] == 5 and o["ilk"] == "10:00" and o["son"] == "10:08"
    assert o["p50_sn"] == 12 and o["p95_sn"] == 60.0 and o["max_sn"] == 70
    assert o["bosluk_dk"] == 4.0 and o["devir_dk"] == 3.0 and o["yeniden_dk"] == 1.0
    assert o["devir_say"] == 1 and o["yeniden_say"] == 1          # günün ilk "surec" turu yeniden sayılmaz
    assert o["portal_ok_yuzde"] == 80.0 and o["hatali_tur"] == 1
    assert list(o["agir_adim_p95"])[0] == "akd"


def test_oku_bozuk_satir_ve_main_json(tmp_path, capsys):
    yol = tmp_path / "td.jsonl"
    yol.write_text('{"t":"2026-12-16T10:00:05","sn":10,"portal":true}\n{bozuk\n{"t":"x","sn":1}\n'
                   '{"t":"2026-12-17T10:00:05","sn":11,"portal":false}\n', encoding="utf-8")
    assert len(T.oku(yol)) == 2
    assert T.oku(tmp_path / "yok.jsonl") == []
    assert T.main(["--yol", str(yol), "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert [g["gun"] for g in d["tur"]] == ["2026-12-16", "2026-12-17"]
    assert T.main(["--yol", str(yol), "--gun", "2026-12-16"]) == 0
    assert "tur 1" in capsys.readouterr().out


def test_ta_say(tmp_path):
    log = tmp_path / "ta.log"
    log.write_text("UYARI(tvsiz): Fintables kullanılamadı (HTTP 429); Yahoo'ya düşüldü.\n"
                   "gün 2026-12-16 üretim 10:01:12 kip hizli süre 80.1 sn (import 9.0) hata 0\n"
                   "THYAO 338.5 [fintables] bölge 26 {'1D': 8}\n"
                   "ASELS 210.0 [fintables+yahoo] bölge 20 {'5m': 8}\n"
                   "XU030 13750.13 [yahoo] bölge 28 {'1D': 8}\n"
                   "gün 2026-12-17 üretim 09:56:00 kip tam süre 200 sn (import 15) hata 0\n"
                   "THYAO 339.0 [fintables] bölge 26 {'1D': 8}\n", encoding="utf-8")
    g = T.ta_say(log)
    assert g["2026-12-16"]["kosu"] == 1 and g["2026-12-16"]["yahoo_satir"] == 2
    assert g["2026-12-16"]["uyari_tvsiz"] == 1 and g["2026-12-17"]["uyari_tvsiz"] == 0
    assert g["2026-12-17"]["etiket"] == {"fintables": 1}
