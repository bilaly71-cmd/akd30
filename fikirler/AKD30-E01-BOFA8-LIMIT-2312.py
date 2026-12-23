"""BofA'nın bugün cironun en az %8'ini net aldığı hisse, yarın dünkü kapanıştan pahalı açılmazsa, açılıştan kapanışa öne geçiyor mu?"""
import numpy as np

FIKIR = {
    "id": "AKD30-E01-BOFA8-LIMIT-2312",
    "ad": "BofA yoğun aldı, yarın pahalı açılmazsa",
    "konu": "BofA yoğun alım",
    "yon": 1,
    "N": 1,
    "plan": (80, 160, 240, 320),   # günde 1-3 olay: hüküm için puan kartından uzun süre gerekir
    "mekanizma": "Büyük emir bir günde bitmez; yarın sürerse fiyatı taşır. Yukarı boşluklu açılışta bu kazanç açılışta ödenmiş olur.",
    "itiraz": "%8 eşiği D13'te, boşluk ayrımı P01 otopsisinde sonuç görüldükten sonra seçildi; geçmiş sayılar şişkin olabilir. Açılış seansı incedir, emir dolmayabilir.",
}


def kosul(v):
    return np.ones(v.c.shape, bool), v.pay("MLB") >= 0.08


def giris(bosluk):                 # açılış seansına dünkü kapanış fiyatından limit alış
    return bosluk <= 0
