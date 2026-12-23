"""BofA'nın bugün hissenin cirosuna göre aldığı pay, yarın (açılıştan kapanışa) 52 hisseyi sıralıyor mu?"""

FIKIR = {
    "id": "AKD30-P01-BOFA-YARIN-2312",
    "ad": "BofA payı → yarın (puan)",
    "konu": "BofA ertesi gün",
    "yon": 1,
    "N": 1,
    "maliyet_bp": 0,               # soru "bilgi var mı"; masraf, bilgi çıkarsa eşik kuralında hesaplanır
    "mekanizma": "Büyük emir bir günde bitmez: BofA yoğun aldığı hissede ertesi gün %58 yine alıcıydı, alım baskısı sürer.",
    "itiraz": "Aynı veride yoğun alım eşiği (D13) görüldü, bu bağımsız kanıt değil; dış hisselerde işaret tersti; etki açılış boşluğunda kalabilir.",
}


def kosul(v):
    return v.pay("MLB")
