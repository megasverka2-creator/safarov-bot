# -*- coding: utf-8 -*-
"""
SAVOLLAR BANKI — "Meni qanchalik bilasiz?"
=========================================
Test muallifi shu bankdan 10 ta savol tanlaydi (yoki o'zinikini yozadi)
va har biriga O'Z javobini belgilaydi. Do'stlari esa o'sha javobni topadi.

Savollar BIRINCHI SHAXSDA ("Sevimli faslim qaysi?"): o'ynovchi ularni
muallifning o'z og'zidan eshitgandek o'qiydi, ekranda tepasida
"Muslim so'raydi" turadi.

Qoidalar:
  * har savolda AYNAN 4 ta variant, bir-biridan farqli;
  * variant qisqa (tugmaga sig'sin) — VARIANT_MAKS belgidan oshmaydi;
  * din, siyosat, millat, tashqi ko'rinish, jinsga oid savollar yo'q —
    test do'stlar orasida tarqaladi, hech kim noqulay ahvolga tushmasin.
"""

SAVOL_MAKS = 120
VARIANT_MAKS = 40
SAVOL_SONI = 10
VARIANT_SONI = 4

BANK = [
    ("Sevimli faslim qaysi?",
     ["Bahor", "Yoz", "Kuz", "Qish"]),
    ("Ertalab birinchi nima qilaman?",
     ["Telefonni ko'raman", "Choy yoki qahva ichaman",
      "Yuz-qo'limni yuvaman", "Yana 5 daqiqa uxlayman"]),
    ("Choymi yoki qahva?",
     ["Ko'k choy", "Qora choy", "Qahva", "Ikkalasi ham emas"]),
    ("Eng sevimli taomim qaysi?",
     ["Osh", "Manti", "Lag'mon", "Shashlik"]),
    ("Shirinliklardan nimani yaxshi ko'raman?",
     ["Tort", "Muzqaymoq", "Shokolad", "Holva va pishiriqlar"]),
    ("Bo'sh vaqtimni qanday o'tkazaman?",
     ["Kino yoki serial", "Do'stlar bilan", "Kitob o'qib", "Telefonda"]),
    ("Men ko'proq qanday insonman?",
     ["Ochiq, gapdon", "Kamgap, o'ychan", "Vaziyatga qarab", "Hazilkash"]),
    ("Jahlimni eng ko'p nima chiqaradi?",
     ["Yolg'on", "Kechikish", "E'tiborsizlik", "Buyruq ohangi"]),
    ("Xafa bo'lsam nima qilaman?",
     ["Yolg'iz qolaman", "Kimgadir aytaman", "Uxlayman",
      "Biror ish bilan chalg'iyman"]),
    ("Qaysi musiqa ko'proq yoqadi?",
     ["O'zbek estradasi", "Xorijiy pop", "Rep", "Tinch, mumtoz"]),
    ("Eng katta orzuim nima?",
     ["O'z biznesim", "Dunyoni ko'rish", "Mustahkam oila", "O'z uyim"]),
    ("Birinchi qaysi davlatga borardim?",
     ["Turkiya", "Yaponiya", "BAA (Dubay)", "Yevropa"]),
    ("Katta pul topsam, birinchi nimaga sarflayman?",
     ["Sayohatga", "Jamg'araman", "Yaqinlarimga sovg'a", "O'zimga"]),
    ("Dam olish kunim qanday o'tadi?",
     ["Uyda dam olaman", "Sayrga chiqaman", "Do'stlar bilan",
      "Ish yoki o'qish bilan"]),
    ("Qaysi hayvonni yaxshi ko'raman?",
     ["Mushuk", "It", "Ot", "Qushlar"]),
    ("Sevimli rangim qaysi?",
     ["Qora", "Oq", "Ko'k", "Yashil"]),
    ("Kunning qaysi vaqtini yaxshi ko'raman?",
     ["Erta tong", "Kunduz", "Kechqurun", "Yarim tun"]),
    ("Telefonda eng ko'p nima qilaman?",
     ["Telegram", "Instagram", "YouTube", "O'yin o'ynayman"]),
    ("Qaysi kino janri yoqadi?",
     ["Komediya", "Jangari", "Drama", "Fantastika"]),
    ("Uyqu bo'yicha men kimman?",
     ["Erta yotaman", "Kech yotaman", "Kunduzi ham uxlayman",
      "Juda kam uxlayman"]),
    ("Eng ko'p nimadan qo'rqaman?",
     ["Balandlik", "Qorong'ilik", "Yolg'izlik", "Hasharotlar"]),
    ("Qanday sovg'a meni ko'proq xursand qiladi?",
     ["Gul", "Kitob", "Kiyim yoki aksessuar", "Qo'lda yasalgan narsa"]),
    ("Qaysi sport menga yoqadi?",
     ["Futbol", "Kurash yoki boks", "Shaxmat", "Sport menga emas"]),
    ("Do'stlikda men qandayman?",
     ["Kam, lekin sodiq do'stlar", "Do'stim juda ko'p",
      "Eng yaqin do'stim — oilam", "Hamma bilan til topishaman"]),
    ("Maktabda qanday o'quvchi edim?",
     ["A'lochi", "Yaxshi", "Sho'x", "Ko'zga tashlanmas"]),
    ("Super kuch berilsa, qaysi birini tanlardim?",
     ["Uchish", "Ko'rinmas bo'lish", "Vaqtni boshqarish", "Fikrni o'qish"]),
    ("Ovqat pishirishni bilamanmi?",
     ["Juda yaxshi", "Oddiy taomlarni", "Faqat tuxum qovuraman",
      "Umuman yo'q"]),
    ("Uchrashuvga qanday kelaman?",
     ["Doim vaqtida", "Ozgina kechikaman", "Ancha kechikaman",
      "Hammadan oldin"]),
    ("Qaror qabul qilishda qandayman?",
     ["Tez, yurak bilan", "Uzoq o'ylayman", "Maslahatlashaman",
      "Oxirgi daqiqada"]),
    ("Sevimli ichimligim qaysi?",
     ["Kompot", "Gazli ichimlik", "Meva sharbati", "Ayron"]),
    ("Qayerda yashashni xohlardim?",
     ["Katta shaharda", "Tinch qishloqda", "Dengiz bo'yida", "Tog'larda"]),
    ("Birinchi ko'rganda odamlar meni qanday deb o'ylaydi?",
     ["Jiddiy", "Mehribon", "Kamgap", "Quvnoq"]),
    ("Tug'ilgan kunimni qanday nishonlashni yoqtiraman?",
     ["Katta bazm bilan", "Oila davrasida", "Do'stlar bilan",
      "Umuman nishonlamayman"]),
    ("Boshqa kasb tanlaganimda kim bo'lardim?",
     ["Shifokor", "Tadbirkor", "O'qituvchi", "Rassom yoki musiqachi"]),
    ("Eng sevimli bayramim qaysi?",
     ["Navro'z", "Yangi yil", "Tug'ilgan kunim", "Mustaqillik kuni"]),
    ("Qanday mashina orzu qilaman?",
     ["Sport mashina", "Katta jip", "Elektromobil", "Mashina shart emas"]),
    ("Xonamda qanday tartib?",
     ["Doim toza", "Ijodiy tartibsizlik", "Haftada bir yig'ishtiraman",
      "Kimdir yig'ishtirib qo'yadi"]),
    ("Yomg'irli kunda nima qilaman?",
     ["Uyda choy ichaman", "Yomg'irda sayr qilaman", "Kino ko'raman",
      "Uxlayman"]),
    ("Odamlar mening qaysi xislatimni qadrlaydi?",
     ["Mehribonlik", "Hazilkashlik", "Ishonchlilik", "Aql-farosat"]),
    ("Muammoga duch kelsam nima qilaman?",
     ["Darrov hal qilaman", "Yordam so'rayman", "Biroz kutaman",
      "Xavotirga tushaman"]),
    ("Qanday ish menga ko'proq yoqadi?",
     ["Odamlar bilan ishlash", "Jim, yolg'iz ishlash", "Ijodiy ish",
      "Qo'l mehnati"]),
    ("Quloqchinda ko'pincha nima tinglayman?",
     ["Musiqa", "Podkast", "Audiokitob", "Hech narsa"]),
    ("Maktabda qaysi fan yoqardi?",
     ["Matematika", "Tarix", "Adabiyot", "Jismoniy tarbiya"]),
    ("Kitob o'qishni yoqtiramanmi?",
     ["Juda ko'p o'qiyman", "Ba'zan o'qiyman", "Faqat audiokitob",
      "Kam o'qiyman"]),
    ("Mehmondorchilikda men qandayman?",
     ["Borishni yoqtiraman", "Mehmon kutishni afzal ko'raman",
      "Kamdan-kam boraman", "Faqat yaqinlarnikiga"]),
    ("Qaysi so'z meni eng yaxshi tasvirlaydi?",
     ["Mehnatkash", "Quvnoq", "Sabrli", "Qat'iyatli"]),
    ("Eng yaxshi dam olish men uchun qanday?",
     ["Dengiz bo'yida", "Tog'da", "Shahar sayohati", "Uyda, divanda"]),
    ("Hozir ko'p vaqtimni nimaga ajrataman?",
     ["Ishga", "O'qishga", "Oilamga", "O'zimga"]),
    ("Xafa bo'lsam, qancha vaqtda yarashaman?",
     ["Darrov kechiraman", "Tez xafa bo'lib, tez yarashaman",
      "Ichimda saqlayman", "Gaplashib hal qilaman"]),
    ("Ko'pincha kim bilan maslahatlashaman?",
     ["Onam bilan", "Otam bilan", "Do'stim bilan", "O'zim qaror qilaman"]),
]


def _tekshir():
    """Bank to'g'ri tuzilganini import paytida tekshiradi — xato bank
    bilan bot umuman ishga tushmasin (aks holda xato o'yin paytida chiqadi)."""
    korilgan = set()
    for savol, variantlar in BANK:
        assert savol and len(savol) <= SAVOL_MAKS, savol
        assert savol not in korilgan, f"takror savol: {savol}"
        korilgan.add(savol)
        assert len(variantlar) == VARIANT_SONI, savol
        assert len(set(variantlar)) == VARIANT_SONI, savol
        for v in variantlar:
            assert v and len(v) <= VARIANT_MAKS, v
    assert len(BANK) >= SAVOL_SONI * 3


_tekshir()


def bank_json():
    """Mini App uchun: [{"s": savol, "v": [4 variant]}, ...]"""
    return [{"s": s, "v": list(v)} for s, v in BANK]
