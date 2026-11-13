"""13.11 U2 (S-STRATEJI): S1 tek başına → "ipucu":1, sıralamada en alta; Telegram'da sonda ayrı satır."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "araclar"))
import akd30_strateji as S  # noqa: E402


def test_liste_sec_ipucu_sirasi():
    t = {"S1": [{"h": "AAA"}, {"h": "BBB"}, {"h": "CCC"}], "S2": [{"h": "BBB"}, {"h": "DDD"}], "S3": []}
    oz = [{"hisse": "AAA", "mlb_net_tl": 900}, {"hisse": "BBB", "mlb_net_tl": 10},
          {"hisse": "CCC", "mlb_net_tl": 800}, {"hisse": "DDD", "mlb_net_tl": 1}]
    li = S.liste_sec(t, oz)
    assert [x["h"] for x in li] == ["BBB", "DDD", "AAA"]     # kesişim > tek kural (S2) > S1 yalnız (MLB büyük olsa da)
    assert "ipucu" not in li[0] and "ipucu" not in li[1] and li[2]["ipucu"] == 1


def test_ipucu_mu_eski_satir():
    assert S.ipucu_mu({"h": "X", "k": ["S1"]}) and not S.ipucu_mu({"h": "X", "k": ["S1", "S2"]})
    assert S.ipucu_mu({"h": "X", "k": ["S2"], "ipucu": 1})


def test_tg_metin_ipucu_sonda():
    k = {"tetik": {"S1": [{"h": "AAA"}, {"h": "BBB"}], "S2": [{"h": "BBB"}], "S3": []},
         "liste": [{"h": "BBB", "k": ["S1", "S2"]}, {"h": "AAA", "k": ["S1"], "ipucu": 1}]}
    m = S.tg_metin(k).split("\n")
    assert m[0] == "Strateji 17:55 listesi: BBB (S1·S2)"
    assert m[-2] == "İpucu (yalnız S1, aday değil): AAA" and m[-1] == S.NOT
    k2 = {"tetik": {"S1": [{"h": "AAA"}], "S2": [], "S3": []}, "liste": [{"h": "AAA", "k": ["S1"]}]}
    m2 = S.tg_metin(k2).split("\n")
    assert m2[0].endswith("aday yok") and m2[-2].endswith("AAA")
    assert "İpucu" not in S.tg_metin({"tetik": {}, "liste": []})
