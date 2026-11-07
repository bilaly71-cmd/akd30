"""aksam.cmd Windows komut yorumlayicisinda bozulmasin (05-06.11.2026: LF satir sonu + Turkce karakter
yuzunden cmd satirlari kaydirdi, hicbir adim/log olmadan cikti; akd30 panolari 2 gun donuk kaldi)."""
from pathlib import Path
import os

CMD = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz")) / "araclar" / "aksam.cmd"


def test_aksam_cmd_crlf_ve_ascii():
    b = CMD.read_bytes()
    assert not b.startswith(b"\xef\xbb\xbf"), "BOM olmasin"
    assert all(x < 128 for x in b), "yalniz ASCII (Turkce karakter cmd'yi bozar)"
    assert b.count(b"\n") == b.count(b"\r\n"), "tum satir sonlari CRLF olmali"
