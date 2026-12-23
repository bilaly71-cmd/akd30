"""A10a canlı yol import duman testi + manifest (16.12.2026).
Neden: canlı giriş araclar/akd30_canli.py araştırma adlı modüllere bağlı (akd30_kitap -> bt1511_sinyal, akd30_sinyal ->
bt1511_dakika_veri / holding_analiz, ...). Temizlikte biri silinir/bozulursa canlı tur yalnız " | kitap ModuleNotFoundError"
yazıp sürer; bu test onu seans öncesi yakalar.
Ölçülen: (1) akd30_canli.py'den ast ile statik çıkarılan TÜM yerel modüller (fonksiyon içi tembel import dahil, takas_radar
paketi dahil) tests/canli_yol_manifest.txt ile aynı -> yeni bağımlılık eklenince/silinince test uyarır; (2) her modül AYRI alt
süreçte, cwd geçici klasörde import edilir; import sırasında depo/veri köküne yazma, dosya silme/taşıma ve ağ bağlantısı
denemesi engellenir VE kaydedilir (modül kendi try/except'iyle yutsa bile test kırmızı).
Manifesti bilerek güncellemek: python tests/test_canli_yol_import.py --yaz
"""
import ast
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

AKD = Path(__file__).resolve().parents[1]
ARACLAR = AKD / "araclar"
KOK = Path(os.environ.get("TAKAS_KOK", "C:/dev/takas-analiz"))   # takas_radar paketi (akd30_canli ile aynı kural)
MANIFEST = Path(__file__).with_name("canli_yol_manifest.txt")
GIRIS = ARACLAR / "akd30_canli.py"


def _coz(ad: str) -> tuple[str, Path] | None:
    """Modül adı -> (görünen ad, dosya) yalnız yerelse (araclar/ ya da TAKAS_KOK altındaki paket)."""
    p = ARACLAR / (ad.replace(".", "/") + ".py")
    if p.is_file():
        return ad, p
    for p in (KOK / (ad.replace(".", "/") + ".py"), KOK / ad.replace(".", "/") / "__init__.py"):
        if p.is_file():
            return ad, p
    return None


def _paket(ad: str, dosya: Path) -> str:
    return ad if dosya.name == "__init__.py" else ad.rpartition(".")[0]


def kapanis() -> dict[str, Path]:
    """akd30_canli'den geçişli yerel import kümesi {modül adı: dosya}."""
    bulunan: dict[str, Path] = {"akd30_canli": GIRIS}
    sira = ["akd30_canli"]
    while sira:
        ad = sira.pop()
        dosya = bulunan[ad]
        agac = ast.parse(dosya.read_text(encoding="utf-8-sig"), str(dosya))   # akd30_pano.py BOM'lu
        adaylar: list[str] = []
        for d in ast.walk(agac):
            if isinstance(d, ast.Import):
                adaylar += [a.name for a in d.names]
            elif isinstance(d, ast.ImportFrom):
                taban = d.module or ""
                if d.level:   # göreli: paket içinden
                    pk = _paket(ad, dosya).split(".")
                    pk = pk[: len(pk) - (d.level - 1)] if d.level > 1 else pk
                    taban = ".".join([*pk, taban] if taban else pk)
                adaylar.append(taban)
                adaylar += [f"{taban}.{a.name}" for a in d.names]   # from paket import altmodul
        for a in adaylar:
            parca = a.split(".")
            for i in range(1, len(parca) + 1):   # paket.alt -> paket ve paket.alt
                c = _coz(".".join(parca[:i]))
                if c and c[0] not in bulunan:
                    bulunan[c[0]] = c[1]
                    sira.append(c[0])
    return dict(sorted(bulunan.items()))


def _satir(ad: str, dosya: Path) -> str:
    kok = "akd30" if ARACLAR in dosya.parents else "takas"
    return f"{ad}\t{kok}"


def test_manifest_guncel():
    simdi = {_satir(a, d) for a, d in kapanis().items()}
    kayit = {s for s in MANIFEST.read_text(encoding="utf-8").splitlines() if s and not s.startswith("#")}
    yeni, giden = sorted(simdi - kayit), sorted(kayit - simdi)
    assert not yeni and not giden, (
        f"canlı yol değişti -> yeni bağımlılık: {yeni} · artık yok: {giden}. Bilerek ise: "
        "python tests/test_canli_yol_import.py --yaz (ve yeni modüle test ekle)")


_KORUMA = r"""
import builtins, io, os, socket, sys
sys.dont_write_bytecode = True
mod, koru = sys.argv[1], [os.path.normcase(os.path.abspath(k)) for k in sys.argv[2:]]
ihlal = []
def _yasak(p):
    try:
        p = os.path.normcase(os.path.abspath(os.fspath(p)))
    except TypeError:
        return False
    return any(p == k or p.startswith(k + os.sep) for k in koru)
def _bildir(m):
    ihlal.append(m); sys.stderr.write("CANLI_YAZIM " + m + "\n")
    raise PermissionError("A10a: import sırasında canlı yazım yasak: " + m)
_ac = io.open
def _open(f, mode="r", *a, **k):
    if isinstance(mode, str) and any(c in mode for c in "wax+") and _yasak(f):
        _bildir(f"open {f} {mode}")
    return _ac(f, mode, *a, **k)
builtins.open = io.open = _open
for ad in ("replace", "rename", "remove", "unlink", "rmdir"):
    def _g(*a, _f=getattr(os, ad), _ad=ad, **k):
        if a and _yasak(a[0]):
            _bildir(f"{_ad} {a[0]}")
        return _f(*a, **k)
    setattr(os, ad, _g)
_mk = os.mkdir
def _mkdir(p, *a, **k):
    if _yasak(p) and not os.path.exists(p):
        _bildir(f"mkdir {p}")
    return _mk(p, *a, **k)
os.mkdir = _mkdir
def _ag(*a, **k):
    sys.stderr.write("AG_DENEMESI\n"); raise PermissionError("A10a: import sırasında ağ yasak")
socket.socket.connect = _ag
socket.create_connection = _ag
import importlib
importlib.import_module(mod)
print("IMPORT_OK", len(ihlal))
"""


@pytest.fixture(scope="module")
def importlar(request, tmp_path_factory):
    """Seçili modüllerin importu 4 kolda (her biri yine AYRI alt süreç + boş cwd). 23.12: sırayla 87 sn sürüyordu."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
               PYTHONPATH=os.pathsep.join([str(ARACLAR), str(KOK)]))
    secili = sorted({i.callspec.params["modul"] for i in request.session.items
                     if i.fspath == request.fspath and "modul" in getattr(getattr(i, "callspec", None), "params", {})})
    klasor = {m: tmp_path_factory.mktemp("yol") for m in secili}

    def kos(m):
        try:
            r = subprocess.run([sys.executable, "-c", _KORUMA, m, str(AKD), str(KOK)], cwd=klasor[m], env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
            return r.returncode, r.stdout or "", r.stderr or ""
        except subprocess.TimeoutExpired:
            return -1, "", "120 sn'de bitmedi"
    with ThreadPoolExecutor(4) as ex:
        return {m: (*r, [str(x) for x in klasor[m].iterdir()]) for m, r in zip(secili, ex.map(kos, secili))}


@pytest.mark.parametrize("modul", sorted(kapanis()))
def test_modul_alt_surecte_import(modul, importlar):
    rc, cikti, hata, dosya = importlar[modul]
    assert rc == 0 and "IMPORT_OK 0" in cikti, f"{modul} import edilemedi:\n{hata[-1500:]}"
    assert "CANLI_YAZIM" not in hata and "AG_DENEMESI" not in hata, f"{modul} import yan etkisi:\n{hata[-1500:]}"
    assert not dosya, f"{modul} import sırasında cwd'ye dosya yazdı: {dosya}"


if __name__ == "__main__" and "--yaz" in sys.argv:
    satirlar = [_satir(a, d) for a, d in kapanis().items()]
    MANIFEST.write_text("# A10a canlı yol manifesti: akd30_canli.py'den geçişli yerel importlar (ad<TAB>kök). "
                        "Elle değil --yaz ile.\n" + "\n".join(satirlar) + "\n", encoding="utf-8")
    print(len(satirlar), "modül ->", MANIFEST)
