# -*- coding: utf-8 -*-
"""
SOZLAMALAR — Railway → Variables

  BOT_TOKEN     — @BotFather bergan token (MAJBURIY)
  ADMIN_ID      — sizning Telegram ID'ingiz (statistika, tarqatma, stikerlar)
  DATA_DIR      — Railway Volume ulangan papka, masalan /data (MAJBURIY:
                  bo'lmasa har deploy'da baza o'chib ketadi)
  STIKER_TOPLAM — ixtiyoriy: standart stikerlar olinadigan to'plam nomi(lar)i,
                  vergul bilan. Admin /stiker bilan har birini almashtira oladi.
"""

import os

TOKEN = os.environ.get("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0") or "0")
DATA_DIR = os.environ.get("DATA_DIR", ".").strip() or "."
DB_PATH = os.environ.get("ANONIM_DB", os.path.join(DATA_DIR, "anonim.db"))
STIKER_TOPLAM = [s.strip() for s in
                 os.environ.get("STIKER_TOPLAM", "UtyaDuck,HotCherry").split(",")
                 if s.strip()]

# Bir odam bir qutiga soatiga shuncha xabar yubora oladi (spamdan himoya)
SOATLIK_CHEGARA = int(os.environ.get("SOATLIK_CHEGARA", "10"))

# Ishga tushganda get_me() dan to'ldiriladi
BOT_NOMI = os.environ.get("BOT_USERNAME", "").strip().lstrip("@")


def havola(kod):
    """Quti havolasi: bot ochiladi va /start KOD."""
    return f"https://t.me/{BOT_NOMI}?start={kod}"
