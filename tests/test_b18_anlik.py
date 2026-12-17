"""b18_anlik: sentetik Fintables taklidi (ağ yok). Taban, yeni/revizyon/duzeltme/silindi, idempotent, eksik sayfa,
429, toplu silinme kalkanı, atomik yazım, --kuru, --taban-dosya."""
import gzip
import hashlib
import json
import os
import re
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import b18_anlik as B  # noqa: E402

KOLON = ("hedef_fiyat_id",) + B.ALAN


def satir(i, h="AKBNK", k="GRM", yayin="2026-12-01T07:00:00.000Z", tav="al", hedef="100.0000000000", mp="false"):
    return {"hedef_fiyat_id": str(i), "hisse_senedi_kodu": h, "araci_kurum_kodu": k, "yayin_tarihi_europe_istanbul": yayin,
            "tavsiye": tav, "hedef_fiyat": hedef, "hedef_fiyat_tarihi_europe_istanbul": "", "model_portfoyde": mp,
            "araci_kurum_rapor_dokuman_id": ""}


def _md(rows, cols):
    bas = "| " + " | ".join(cols) + " |"
    ayr = "| " + " | ".join("---" for _ in cols) + " |"
    return "\n".join([bas, ayr] + ["| " + " | ".join(str(r[c]) for c in cols) + " |" for r in rows])


class Sunucu:
    """veri_sorgula taklidi: 300 tavan, COUNT, isteğe bağlı kesik sayfa / hata dizisi."""

    def __init__(self, rows, tavan=300, bos_sayfa=None, atla=None, hata=()):
        self.rows, self.tavan, self.bos_sayfa, self.atla = rows, tavan, bos_sayfa, atla or set()
        self.hata, self.sql, self.sayfa = list(hata), [], 0

    def __call__(self, sql):
        self.sql.append(sql)
        if self.hata:
            e = self.hata.pop(0)
            if e is not None:
                raise e
        if "COUNT(*)" in sql:
            ids = [int(r["hedef_fiyat_id"]) for r in self.rows]
            return json.dumps({"row_count": 1, "table": _md([{"n": len(ids), "m": max(ids) if ids else ""}], ("n", "m"))})
        self.sayfa += 1
        son = int(re.search(r"> (\d+)", sql).group(1))
        sec = sorted((r for r in self.rows if int(r["hedef_fiyat_id"]) > son and int(r["hedef_fiyat_id"]) not in self.atla),
                     key=lambda r: int(r["hedef_fiyat_id"]))[:self.tavan]
        if self.bos_sayfa == self.sayfa:
            sec = []
        return json.dumps({"row_count": len(sec), "table": _md(sec, KOLON) if sec else "", "notes": []})


def http429():
    return urllib.error.HTTPError("https://x", 429, "Too Many Requests", {}, None)


@pytest.fixture
def ortam(tmp_path):
    uykular = []

    def kos(rows, *argv, sunucu=None, simdi="2026-12-17T18:30:00"):
        s = sunucu or Sunucu(rows)
        rc = B.main(list(argv), kok=tmp_path, sorgu_fn=s, uyku=uykular.append, simdi=simdi)
        return rc, s
    kos.kok, kos.uykular = tmp_path, uykular
    return kos


def jl(yol):
    return [json.loads(x) for x in yol.read_text(encoding="utf-8").splitlines()] if yol.exists() else []


TABAN = [satir(i, h=f"H{i % 40}", k=f"K{i % 9}") for i in range(1, 701)]   # 3 sayfa (300+300+100)


def test_taban_fark_satiri_yazmaz(ortam):
    rc, s = ortam(TABAN)
    assert rc == 0
    oz = jl(ortam.kok / "ozet.jsonl")
    assert len(oz) == 1 and oz[0]["tur"] == "taban" and oz[0]["satir"] == 700 and oz[0]["count"] == 700
    assert oz[0]["sorgu"] == 4                                              # COUNT + 3 sayfa
    assert not (ortam.kok / "fark.jsonl").exists()
    durum = (ortam.kok / "durum.json").read_bytes()
    assert hashlib.sha256(durum).hexdigest() == oz[0]["sha256"]
    assert len(json.loads(durum)) == 700
    assert len(list((ortam.kok / "anlik").glob("*.json.gz"))) == 1
    assert all(u >= 1.0 for u in ortam.uykular) and len(ortam.uykular) == 3  # ≥1,2 sn aralık


def test_yeni_revizyon_duzeltme_silindi(ortam):
    ortam(TABAN)
    yeni = [dict(r) for r in TABAN if r["hedef_fiyat_id"] != "5"]          # 5 silindi
    yeni[0]["hedef_fiyat"] = "120.0000000000"                               # id 1 revizyon (hedef)
    yeni[1]["yayin_tarihi_europe_istanbul"] = "2026-12-17T09:00:00.000Z"   # id 2 revizyon (yeni rapor yerinde)
    yeni[2]["model_portfoyde"] = "true"                                     # id 3 yalnız düzeltme
    yeni += [satir(701, h="THYAO", k="YKR"), satir(702)]                   # 2 yeni
    rc, _ = ortam(yeni, simdi="2026-12-18T18:30:00")
    assert rc == 0
    f = {(x["tur"], x["id"]): x for x in jl(ortam.kok / "fark.jsonl")}
    assert set(f) == {("revizyon", "1"), ("revizyon", "2"), ("duzeltme", "3"), ("silindi", "5"), ("yeni", "701"), ("yeni", "702")}
    r1 = f[("revizyon", "1")]
    assert r1["eski"]["hedef_fiyat"] == "100.0000000000" and r1["yeni"]["hedef_fiyat"] == "120.0000000000"
    assert r1["alanlar"] == ["hedef_fiyat"] and r1["anlik"] == "2026-12-18T18:30:00"
    assert f[("silindi", "5")]["eski"]["hisse_senedi_kodu"] == "H5" and f[("silindi", "5")]["yeni"] is None
    assert f[("yeni", "701")]["h"] == "THYAO" and f[("yeni", "701")]["k"] == "YKR"
    oz = jl(ortam.kok / "ozet.jsonl")[-1]
    assert (oz["tur"], oz["yeni"], oz["revizyon"], oz["duzeltme"], oz["silindi"], oz["satir"]) == ("fark", 2, 2, 1, 1, 701)
    assert set(json.loads((ortam.kok / "durum.json").read_text(encoding="utf-8"))) == {r["hedef_fiyat_id"] for r in yeni}


def test_ayni_gun_ikinci_kosu_idempotent(ortam):
    ortam(TABAN)
    ortam(TABAN + [satir(701)])
    durum1 = (ortam.kok / "durum.json").read_bytes()
    rc, _ = ortam(TABAN + [satir(701)], simdi="2026-12-17T18:45:00")
    assert rc == 0
    oz = jl(ortam.kok / "ozet.jsonl")
    assert len(oz) == 3 and [oz[-1][t] for t in B.TURLER] == [0, 0, 0, 0]
    assert len(jl(ortam.kok / "fark.jsonl")) == 1                          # yalnız 701
    assert (ortam.kok / "durum.json").read_bytes() == durum1
    assert len(list((ortam.kok / "anlik").glob("*.json.gz"))) == 2          # değişmeyen görüntü yeniden kopyalanmaz


@pytest.mark.parametrize("sunucu_kw", [{"bos_sayfa": 2}, {"atla": {350, 351}}])
def test_eksik_sayfa_durum_korunur(ortam, sunucu_kw):
    ortam(TABAN)
    once = {p.name: p.read_bytes() for p in ortam.kok.iterdir() if p.is_file()}
    rows = TABAN + [satir(701)]
    rc, _ = ortam(rows, sunucu=Sunucu(rows, **sunucu_kw))
    assert rc == 3
    sonra = {p.name: p.read_bytes() for p in ortam.kok.iterdir() if p.is_file() and p.name != "hata.jsonl"}
    assert sonra == once                                                    # durum/fark/ozet dokunulmadı
    assert jl(ortam.kok / "hata.jsonl")[-1]["kod"] == 3


def test_dusuk_tavan_tam_cekilir(ortam):
    rc, s = ortam(TABAN, sunucu=Sunucu(TABAN, tavan=250))                   # sunucu tavanı 300'ün altına düşerse
    assert rc == 0 and jl(ortam.kok / "ozet.jsonl")[0]["satir"] == 700


def test_429_bir_bekle_dene_ikincide_dur(ortam):
    rc, _ = ortam(TABAN, sunucu=Sunucu(TABAN, hata=[None, http429()]))
    assert rc == 0 and max(ortam.uykular) >= B.BEKLE_429
    durum = (ortam.kok / "durum.json").read_bytes()
    rc, _ = ortam(TABAN + [satir(701)], sunucu=Sunucu(TABAN, hata=[http429(), http429()]))
    assert rc == 5 and (ortam.kok / "durum.json").read_bytes() == durum
    assert len(jl(ortam.kok / "ozet.jsonl")) == 1


def test_toplu_silinme_kalkani(ortam):
    ortam(TABAN)
    rc, _ = ortam(TABAN[:300])
    assert rc == 4 and len(json.loads((ortam.kok / "durum.json").read_text(encoding="utf-8"))) == 700
    rc, _ = ortam(TABAN[:300], "--zorla")
    assert rc == 0 and jl(ortam.kok / "ozet.jsonl")[-1]["silindi"] == 400


def test_atomik_yazim_hata_durumu_bozmaz(ortam, monkeypatch):
    ortam(TABAN)
    durum = (ortam.kok / "durum.json").read_bytes()
    gercek = os.replace

    def bozuk(a, b):
        if Path(b).name == "durum.json":
            raise OSError("disk dolu (taklit)")
        return gercek(a, b)
    monkeypatch.setattr(B.os, "replace", bozuk)
    rc, _ = ortam(TABAN + [satir(701)])
    assert rc == 1
    assert (ortam.kok / "durum.json").read_bytes() == durum
    assert not list(ortam.kok.rglob("*.tmp"))                               # geçici dosya ve kilit kalmadı


def test_kuru_hicbir_sey_yazmaz(ortam):
    rc, _ = ortam(TABAN, "--kuru")
    assert rc == 0 and not any(ortam.kok.iterdir())
    ortam(TABAN)
    once = {p.name: p.read_bytes() for p in ortam.kok.iterdir() if p.is_file()}
    rc, _ = ortam(TABAN + [satir(701)], "--kuru")
    assert rc == 0 and {p.name: p.read_bytes() for p in ortam.kok.iterdir() if p.is_file()} == once


def test_taban_dosya_ve_kayip_durum(ortam, tmp_path_factory):
    ham = tmp_path_factory.mktemp("ham") / "b18_hf_ham.json"
    ham.write_text(json.dumps({"cekildi": "2026-12-17T08:29:39", "hedef": {"row_count": 700, "sorgu": 3, "satir": TABAN}}),
                   encoding="utf-8")
    assert B.main(["--taban-dosya", str(ham)], kok=ortam.kok) == 0
    oz = jl(ortam.kok / "ozet.jsonl")
    assert oz[0]["tur"] == "taban" and oz[0]["anlik"] == "2026-12-17T08:29:39" and oz[0]["sorgu"] == 0
    assert not (ortam.kok / "fark.jsonl").exists()
    assert B.main(["--taban-dosya", str(ham)], kok=ortam.kok) == 2           # durum varken ikinci taban reddedilir
    rc, _ = ortam(TABAN + [satir(701)])
    assert rc == 0 and [x["id"] for x in jl(ortam.kok / "fark.jsonl")] == ["701"]
    kopya = sorted((ortam.kok / "anlik").glob("*.json.gz"))[-1]
    (ortam.kok / "durum.json").unlink()
    rc, _ = ortam(TABAN + [satir(701)])
    assert rc == 2                                                          # durum kayıp → sessiz yeniden taban yok
    assert B.main(["--taban-dosya", str(kopya)], kok=ortam.kok) == 0          # son kopyadan geri kurulum
    assert len(json.loads(gzip.decompress(kopya.read_bytes()))) == 701
    rc, _ = ortam(TABAN + [satir(701)])
    assert rc == 0 and jl(ortam.kok / "ozet.jsonl")[-1]["yeni"] == 0
