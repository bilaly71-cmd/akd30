"""Bütün takımı paralel koşar (23.12.2026): python tests/kos.py [--kol 6]. Tek süreçte 118 sn sürüyordu.

Dosyalar geçen koşunun ölçülen sürelerine göre (en uzun önce, en boş kola) dağıtılır; süre dosyası veri/_onbellek/test_sure.json.
Testler birbirinin dosyasına yazmaz (hepsi tmp_path / sentetik veri), o yüzden kollar bağımsızdır. Çıkış: 0 hepsi geçti."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]
SURE = KOK / "veri/_onbellek/test_sure.json"


def dagit(dosyalar: list[str], sure: dict[str, float], kol: int) -> list[list[str]]:
    kollar: list[tuple[float, list[str]]] = [(0.0, []) for _ in range(kol)]
    for f in sorted(dosyalar, key=lambda f: (-sure.get(f, 1.0), f)):
        i = min(range(kol), key=lambda j: kollar[j][0])
        kollar[i] = (kollar[i][0] + sure.get(f, 1.0), kollar[i][1] + [f])
    return [k for _, k in kollar if k]


def main(argv: list[str]) -> int:
    kol = int(argv[argv.index("--kol") + 1]) if "--kol" in argv else 6
    t0 = time.time()
    try:
        sure = json.loads(SURE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sure = {}
    dosyalar = sorted(p.name for p in (KOK / "tests").glob("test_*.py"))
    kotu, toplam, yeni = 0, 0, {}
    with tempfile.TemporaryDirectory() as td:
        isler = []
        for i, k in enumerate(dagit(dosyalar, sure, kol)):
            log = open(Path(td) / f"{i}.txt", "w+", encoding="utf-8", errors="replace")
            isler.append((k, log, Path(td) / f"{i}.xml", subprocess.Popen(
                [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={Path(td) / f'{i}.xml'}", *[f"tests/{f}" for f in k]],
                cwd=KOK, stdout=log, stderr=subprocess.STDOUT)))
        for k, log, xml, p in isler:
            rc = p.wait()
            log.seek(0)
            m = log.read()
            log.close()
            if xml.exists():
                for c in ET.parse(xml).getroot().iter("testcase"):
                    toplam += 1
                    ad = re.sub(r"^tests\.", "", c.get("classname") or "").split(".")[0] + ".py"
                    yeni[ad] = yeni.get(ad, 0.0) + float(c.get("time") or 0)
            if rc not in (0, 5):         # 5: dosyada test yok
                kotu += 1
                print(m[-3000:])
    if not kotu:
        SURE.parent.mkdir(parents=True, exist_ok=True)
        SURE.write_text(json.dumps({f: round(yeni.get(f, 0.1), 2) for f in dosyalar}), encoding="utf-8")
    print(f"{toplam} test, {len(isler)} kol, {'HATA: ' + str(kotu) + ' kol' if kotu else 'hepsi geçti'}, {time.time() - t0:.0f} sn")
    return 1 if kotu else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
