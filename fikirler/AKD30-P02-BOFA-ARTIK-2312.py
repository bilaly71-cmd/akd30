"""BofA payının bugünkü fiyat hareketiyle açıklanmayan kısmı, yarın (açılıştan kapanışa) 52 hisseyi sıralıyor mu?"""

FIKIR = {
    "id": "AKD30-P02-BOFA-ARTIK-2312",
    "ad": "BofA payı, fiyattan arındırılmış → yarın (puan)",
    "konu": "BofA beklenmeyen ertesi gün",
    "yon": 1,
    "N": 1,
    "maliyet_bp": 0,
    "mekanizma": "BofA alımı aynı günkü yükselişle iç içe (ilişki 0,36); yükselişten bağımsız alım, fiyata henüz girmemiş bilgi ya da süren emir taşır.",
    "itiraz": "Artık akış K11/K12 eşiklerinde 5 günde belirsiz kaldı; bir günlük etki masrafı karşılamayacak kadar küçük olabilir.",
}


def kosul(v):
    return v.artik(v.pay("MLB"), [v.t["g1"]])
