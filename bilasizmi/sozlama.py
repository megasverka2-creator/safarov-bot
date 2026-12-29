# -*- coding: utf-8 -*-
"""
SOZLAMALAR — Railway → Variables

  BOT_TOKEN    — @BotFather bergan token (MAJBURIY)
  ADMIN_ID     — sizning Telegram ID'ingiz (statistika, tarqatma, import)
  QOSHIMCHA_ADMINLAR — ixtiyoriy: yana adminlar ID'lari, vergul bilan
                 (masalan 123,456). Ular ham admin buyruqlaridan foydalanadi;
                 ogohlantirishlar faqat ADMIN_ID ga boradi.
  DATA_DIR     — Railway Volume ulangan papka, masalan /data (MAJBURIY:
                 bo'lmasa har deploy'da hamma test o'chib ketadi)
  WEBAPP_URL   — Mini App manzili. Berilmasa Railway'ning o'z domeni
                 (RAILWAY_PUBLIC_DOMAIN) olinadi — odatda yozish shart emas.
  HOMIY_KANAL  — ixtiyoriy: natija sahifasi tagida kichik havola
                 (masalan @safaroov_blog). Bo'sh bo'lsa — hech narsa chiqmaydi.
  REKLAMA_BOT  — reklama bo'yicha murojaat boti (berilmasa
                 @Sutuur_bot). Mini App bosh sahifasida ikkinchi karta
                 (reklama joyi) shu botni ochadi. Bo'sh qiymat qo'yilsa karta chiqmaydi.
  ZAKOVAT_OCHIQ — Zakovat bo'limi odamlarga ko'rinsinmi: 1 — ha. Berilmasa
                 yashirin: menyu, matn va bosh sahifada chiqmaydi, faqat
                 adminlar /zakovat bilan ochadi. Tuzilganlari ishlayveradi.

MAJBURIY KANALLAR Railway'da emas, botning o'zida boshqariladi (admin):
  /kanallar, /kanal_qosh @kanal yoki kanaldan postni botga forward qiling.
"""

import os
import re

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0") or "0")
ADMINLAR = ({ADMIN_ID} | {int(x) for x in re.findall(
    r"\d+", os.environ.get("QOSHIMCHA_ADMINLAR", ""))}) - {0}


def admin_mi(uid):
    return uid in ADMINLAR


ZAKOVAT_OCHIQ = os.environ.get("ZAKOVAT_OCHIQ", "").strip() == "1"


def zakovat_mumkin(uid):
    """Shu odam zakovat tuzib, kanalga joylay oladimi?"""
    return ZAKOVAT_OCHIQ or admin_mi(uid)


PORT = int(os.environ.get("PORT", "8080"))
HOMIY_KANAL = os.environ.get("HOMIY_KANAL", "").strip().lstrip("@")
REKLAMA_BOT = os.environ.get("REKLAMA_BOT", "Sutuur_bot").strip().lstrip("@")
# initData imzosi qancha amal qiladi (Mini App uzoq ochiq tursa ham)
IMZO_MUDDATI = int(os.environ.get("IMZO_MUDDATI", "86400"))

# Ishga tushganda get_me() dan to'ldiriladi
BOT_NOMI = os.environ.get("BOT_USERNAME", "").strip().lstrip("@")


# Arab, fors, ibroniy kabi o'ngdan chapga yoziladigan harflar
_RTL = re.compile("[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFF]")


def ism_b(matn):
    """Ismni matn ichiga xavfsiz qo'yish. Ism arabcha bo'lsa, butun xabar
    o'ngdan chapga aylanib ketmasligi uchun u yo'nalish belgilari bilan
    o'raladi (LRM + FSI ... PDI + LRM). Lotin ismlar o'zgarmaydi."""
    matn = str(matn or "")
    if _RTL.search(matn):
        return "\u200e\u2068" + matn + "\u2069\u200e"
    return matn


def webapp_url():
    url = os.environ.get("WEBAPP_URL", "").strip()
    if not url:
        domen = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
        url = f"https://{domen}/" if domen else ""
    if url and not url.endswith("/"):
        url += "/"
    return url


def test_havolasi(kod):
    """Do'stlarga yuboriladigan havola: bot ochiladi va /start q_KOD."""
    return f"https://t.me/{BOT_NOMI}?start=q_{kod}"
