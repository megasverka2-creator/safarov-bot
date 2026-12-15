# -*- coding: utf-8 -*-
"""
ZIKR ESLATMA MODULI  (@safarovblog_bot)
=======================================
Ishlash tartibi:
  1. Foydalanuvchi /zikr bosadi -> obuna bo'ladi ("Yoqildi")
  2. Har kuni bot o'sha foydalanuvchi uchun ZIKR_PER_DAY ta TASODIFIY
     vaqt tanlaydi (standart 5) va har vaqtga TAKRORSIZ zikr biriktiradi —
     ya'ni beshala zikr ham kun davomida aynan bir martadan keladi
  3. Vaqt kelganda rejadagi zikr yuboriladi + "Aytdim" tugmasi
  4. Tugma TASBEHDEK ZIKR_TAKROR marta bosiladi (standart 10).
     Har bosishda tasbeh chizig'i to'ladi: ○○○ -> ●○○ -> ●●○ -> ●●●
     Oxirgi bosishda xabar o'rnida "Hammamiz bugun: N" qoladi.
  5. Kunning BARCHA eslatmalari to'liq aytib bo'linganda — yakuniy xabar
     (ketma-ketlik + kunlik natija). Unga vaqti-vaqti bilan "Yaqinlaringizni
     taklif qiling" tugmasi qo'shiladi (har kuni emas — ZIKR_TAKLIF_KUN
     kunda bir). Tugma bosilganda bot UZATISH uchun tayyor xabar
     yuboradi: obunachi uni yaqinlariga forward qiladi, uzatilgan
     xabarda esa "Qo'shilish" tugmasi saqlanib qoladi. Do'st havolani
     ochib, keyin START qidirib o'tirmaydi — bir bosishda qo'shiladi.
     Usulni ZIKR_TAKLIF_USUL bilan almashtirish mumkin: uzatish
     (standart) / inline (BotFather'da /setinline shart) / havola.
  6. Kunlik hisob 00:00 da nolga qaytadi, oylik hisob yig'ilib boradi
  7. Oy oxirida obunachilarga umumiy natija yuboriladi
  8. /zikr_off -> "To'xtadi"

JUMA SALOVATI (alohida bo'lim, pastda):
  Juma kuni SALOVAT_SOAT da obunachilarga salovat kartasi keladi —
  hadisda aytilgan 100 marta uchun sanoqchi bilan. Sanoq har kun
  alohida yuritiladi, /salovat bilan istalgan kuni ochsa bo'ladi.

YANGI BOTGA KO'CHISH (pastda, @zikr_halqasi_bot):
  /zikr_export — zikr.db nusxasi (yangi botga /zikr_import uchun);
  /zikr_kochish — obunachilarga bir martalik e'lon. Shundan keyin bu
  botdagi eslatma va salovat ishlari to'xtaydi, /zikr va /salovat
  yangi botga yo'naltiradi;
  /zikr_hammaga — zikrga hech obuna bo'lmagan bot foydalanuvchilariga
  yangi botga bir martalik taklif.

MUHIM: bu yerda AI ISHLATILMAYDI. Zikr matnlari qat'iy ro'yxatdan olinadi,
shuning uchun noto'g'ri matn yozilishi mumkin emas va xarajat = $0.
Taklif matni ham qo'lda yozilgan — hech qanday diniy hukm yoki savob va'dasi
yo'q, faqat samimiy chaqiruv.
"""

import asyncio
import json
import logging
import os
import random
import re
import sqlite3
import tempfile
from contextlib import closing
from io import BytesIO
from urllib.parse import quote
from datetime import datetime, date, time as dtime, timedelta
from zoneinfo import ZoneInfo

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    InlineQueryResultArticle, InputTextMessageContent,
)
from telegram.error import (
    Forbidden, BadRequest, RetryAfter, TimedOut, NetworkError,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    InlineQueryHandler,
    ContextTypes,
)

try:  # Pillow — kanal banneri uchun. Bo'lmasa modul banner'siz ishlayveradi.
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
except Exception:
    Image = None

import kirill          # kirill -> lotin: qat'iy jadval, AI emas

log = logging.getLogger(__name__)
TZ = ZoneInfo("Asia/Tashkent")

DB_PATH = os.path.join(os.environ.get("DATA_DIR", "."), "zikr.db")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0") or "0")

# Kuniga nechta eslatma
PER_DAY = int(os.environ.get("ZIKR_PER_DAY", "5"))
# Bitta eslatma nechta marta aytiladi (tasbeh). 1 qilinsa — eski tartib.
# 3 dan 10 ga oshirildi (kanal egasining talabi).
TAKROR = max(1, int(os.environ.get("ZIKR_TAKROR", "10")))
# Taklif tugmasi necha kunda bir ko'rsatilsin (0 = umuman ko'rsatilmasin)
TAKLIF_HAR = int(os.environ.get("ZIKR_TAKLIF_KUN", "7"))
# Tasodifiy vaqt shu oraliqdan tanlanadi (tunda bezovta qilmaslik uchun).
# To'liq sutka kerak bo'lsa: ZIKR_FROM=0, ZIKR_TO=23
HOUR_FROM = int(os.environ.get("ZIKR_FROM", "7"))
HOUR_TO = int(os.environ.get("ZIKR_TO", "22"))

_SONLAR = {1: "bir", 2: "ikki", 3: "uch", 4: "to'rt", 5: "besh",
           6: "olti", 7: "yetti", 8: "sakkiz", 9: "to'qqiz", 10: "o'n"}


def son_soz(n):
    """4 -> "to'rt". Ro'yxatda bo'lmasa raqamning o'zi qaytadi."""
    return _SONLAR.get(int(n), str(n))


CHANNEL_ID = os.environ.get("CHANNEL_ID", "@safaroov_blog")
BOT_USERNAME = os.environ.get("BOT_USERNAME", "safarovblog_bot")

# Taklif qanday ketadi (ZIKR_TAKLIF_USUL):
#   "uzatish" (standart) — bot sizga TAYYOR xabar yuboradi, siz uni
#                 yaqinlaringizga uzatasiz. Uzatilgan xabarda "Qo'shilish"
#                 tugmasi saqlanadi. Hech qanday qo'shimcha sozlama
#                 talab qilmaydi — shuning uchun standart shu.
#   "inline"    — tugma chat tanlash oynasini ochadi va xabarni o'zi
#                 yuboradi (bir qadam kam). LEKIN BotFather'da inline
#                 rejim yoqilgan bo'lishi SHART: /setinline -> botni
#                 tanlang. Yoqilmasa do'stga faqat "@bot_nomi" degan
#                 matn tushadi — foydasi yo'q.
#   "havola"    — eski usul: t.me/share havolasi, tugmasiz oddiy matn.
TAKLIF_USUL = os.environ.get("ZIKR_TAKLIF_USUL", "uzatish").strip().lower()
if TAKLIF_USUL not in ("uzatish", "inline", "havola"):
    TAKLIF_USUL = "uzatish"

# ======================================================================
# ZIKR RO'YXATI — qat'iy, AI tegmaydi
# ======================================================================
ZIKRLAR = [
    ("الحمد لله", "Alhamdulillah",
     "Barcha maqtov — hamd Allohnikidir!"),
    ("سبحان الله", "Subhanalloh",
     "Alloh pok va benuqsondir!"),
    ("الله أكبر", "Allohu Akbar",
     "Alloh eng buyukdir!"),
    ("أستغفر الله", "Astag'firulloh",
     "Allohdan mag'firat so'rayman!"),
    ("لا إله إلا الله محمد رسول الله", "La ilaha illalloh, Muhammadur Rasululloh",
     "Allohdan o'zga iloh yo'q, Muhammad Uning elchisidir!"),
]


def tasbeh(bosildi, jami=None):
    """0,3 -> '○○○'   1,3 -> '●○○'   3,3 -> '●●●'"""
    jami = jami or TAKROR
    bosildi = max(0, min(bosildi, jami))
    return "●" * bosildi + "○" * (jami - bosildi)


def zikr_matni(arab, lotin, mano, bosildi=0):
    matn = f"{arab}\n\n«{lotin} ({mano})», deb ayting."
    if TAKROR > 1:
        matn += f"\n\n{tasbeh(bosildi)}   {bosildi}/{TAKROR}"
    return matn


def _tugma(kun, vaqt):
    """Callback ichida kun va vaqt — qaysi eslatma ekani aniq bo'lsin."""
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("Aytdim", callback_data=f"zikr_ok|{kun}|{vaqt}")]])


# ======================================================================
# BAZA
# ======================================================================
def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def _ustun(conn, jadval, nom, tur):
    """Mavjud bazaga ustun qo'shish (eski bazani buzmasdan)."""
    try:
        conn.execute(f"ALTER TABLE {jadval} ADD COLUMN {nom} {tur}")
    except sqlite3.OperationalError:
        pass  # allaqachon bor


def init_db():
    conn = db()
    conn.execute("""CREATE TABLE IF NOT EXISTS zikr_users (
        uid INTEGER PRIMARY KEY,
        active INTEGER DEFAULT 1,
        joined_at TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS zikr_plan (
        uid INTEGER,
        kun TEXT,
        vaqt TEXT,
        yuborildi INTEGER DEFAULT 0,
        PRIMARY KEY (uid, kun, vaqt))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS zikr_meta (
        k TEXT PRIMARY KEY, v TEXT)""")
    # kunlik yakun bir martadan ortiq yuborilmasligi uchun
    conn.execute("""CREATE TABLE IF NOT EXISTS zikr_yakun (
        uid INTEGER, kun TEXT, PRIMARY KEY (uid, kun))""")
    # juma salovati — har kun uchun alohida sanoq
    conn.execute("""CREATE TABLE IF NOT EXISTS zikr_salovat (
        uid INTEGER, kun TEXT, soni INTEGER DEFAULT 0,
        PRIMARY KEY (uid, kun))""")

    # --- migratsiya: yangi ustunlar ---
    _ustun(conn, "zikr_plan", "bosildi", "INTEGER DEFAULT 0")
    _ustun(conn, "zikr_plan", "zikr_idx", "INTEGER DEFAULT -1")
    _ustun(conn, "zikr_users", "streak", "INTEGER DEFAULT 0")
    _ustun(conn, "zikr_users", "oxirgi_kun", "TEXT")
    _ustun(conn, "zikr_users", "oxirgi_taklif", "TEXT")
    conn.commit()
    conn.close()


def meta_get(conn, k, default=None):
    row = conn.execute("SELECT v FROM zikr_meta WHERE k=?", (k,)).fetchone()
    return row[0] if row else default


def meta_set(conn, k, v):
    conn.execute("INSERT OR REPLACE INTO zikr_meta (k, v) VALUES (?, ?)",
                 (k, str(v)))


# ======================================================================
# HISOBLAGICHLAR (kunlik + oylik)
# ======================================================================
def _bugun():
    return datetime.now(TZ).date().isoformat()


def _shu_oy():
    return datetime.now(TZ).strftime("%Y-%m")


def kunlik_hisob(conn):
    """Bugungi umumiy son. Kun almashgan bo'lsa nolga qaytadi."""
    if meta_get(conn, "kun_sana") != _bugun():
        meta_set(conn, "kun_sana", _bugun())
        meta_set(conn, "kun_soni", "0")
    return int(meta_get(conn, "kun_soni", "0"))


def oylik_hisob(conn):
    """Shu oydagi umumiy son. Oy almashgan bo'lsa nolga qaytadi.
    Nolga qaytishdan OLDIN o'tgan oy natijasi saqlanadi — aks holda
    bot 00:05 da o'chiq bo'lsa, oylik hisobot yo'qolib ketardi."""
    joriy = meta_get(conn, "oy_nomi")
    if joriy != _shu_oy():
        if joriy:
            meta_set(conn, "oy_zaxira_nomi", joriy)
            meta_set(conn, "oy_zaxira_soni", meta_get(conn, "oy_soni", "0"))
        meta_set(conn, "oy_nomi", _shu_oy())
        meta_set(conn, "oy_soni", "0")
    return int(meta_get(conn, "oy_soni", "0"))


def hisob_oshir(conn):
    """Bitta 'Aytdim' bosilishi — kunlik ham, oylik ham +1."""
    kun = kunlik_hisob(conn) + 1
    oy = oylik_hisob(conn) + 1
    meta_set(conn, "kun_soni", kun)
    meta_set(conn, "oy_soni", oy)
    return kun


def raqam(n):
    """3847 -> '3 847'"""
    return f"{n:,}".replace(",", " ")


def holat(uid):
    """Mini App uchun foydalanuvchining zikr holati.

    Faqat O'QIYDI — hech narsani o'zgartirmaydi, shuning uchun web
    so'rovidan chaqirish xavfsiz. Qaytadigan ma'lumot faqat shu
    foydalanuvchiniki; umumiy hisoblar esa allaqachon ochiq (kunlik
    yakun xabarida hammaga ko'rsatiladi)."""
    conn = db()
    try:
        kun = _bugun()
        qator = conn.execute(
            "SELECT active, streak, oxirgi_kun FROM zikr_users WHERE uid=?",
            (uid,)).fetchone()
        yoqilgan = bool(qator[0]) if qator else False
        streak = int(qator[1] or 0) if qator else 0

        reja = []
        tugagan = aytilgan = 0
        for vaqt, yuborildi, bosildi in conn.execute(
                "SELECT vaqt, yuborildi, COALESCE(bosildi,0) FROM zikr_plan "
                "WHERE uid=? AND kun=? ORDER BY vaqt", (uid, kun)):
            bosildi = int(bosildi)
            aytilgan += min(bosildi, TAKROR)
            if bosildi >= TAKROR:
                holati = "aytildi"
                tugagan += 1
            elif int(yuborildi or 0):
                holati = "keldi"
            else:
                holati = "kutilmoqda"
            reja.append({"vaqt": vaqt, "holat": holati, "bosildi": bosildi})

        return {
            "yoqilgan": yoqilgan,
            "streak": streak,
            "takror": TAKROR,
            "kuniga": PER_DAY,
            "bugun": {"jami": len(reja), "tugagan": tugagan,
                      "aytilgan": aytilgan, "reja": reja},
            "hammasi": {"bugun": kunlik_hisob(conn), "oy": oylik_hisob(conn)},
        }
    finally:
        conn.commit()
        conn.close()


# ======================================================================
# BUYRUQLAR
# ======================================================================
async def cmd_zikr(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await _yangi_botga_yonalt(update):
        return
    uid = update.effective_user.id
    conn = db()
    conn.execute(
        "INSERT INTO zikr_users (uid, active, joined_at) VALUES (?, 1, ?) "
        "ON CONFLICT(uid) DO UPDATE SET active=1",
        (uid, datetime.now(TZ).isoformat()))
    conn.commit()
    # bugungi kun uchun hali reja bo'lmasa — darrov tuzamiz
    _reja_tuz(conn, uid, _bugun())
    conn.commit()
    conn.close()
    await update.message.reply_text("Yoqildi")


async def cmd_zikr_off(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    conn = db()
    conn.execute("UPDATE zikr_users SET active=0 WHERE uid=?", (uid,))
    conn.execute("DELETE FROM zikr_plan WHERE uid=? AND yuborildi=0", (uid,))
    conn.commit()
    conn.close()
    await update.message.reply_text("To'xtadi")


# ======================================================================
# "AYTDIM" — tasbehdek TAKROR marta bosiladi
# ======================================================================
# Telegram bitta xabarni tez-tez tahrirlashni cheklaydi (RetryAfter).
# Tasbeh 10 marta tez bosilganda har bosishga tahrir yuborilsa, cheklovga
# urilib sanoq "qotib" qolardi. Endi: sanoq DARHOL javob oynachasida
# (toast) ko'rinadi, xabar esa ko'pi bilan TAHRIR_ORALIQ soniyada bir marta
# — eng so'nggi holat bilan — yangilanadi. Oraliq bosishlar birlashadi.
TAHRIR_ORALIQ = float(os.environ.get("ZIKR_TAHRIR_ORALIQ", "1.2"))
_tahrirlar = {}   # (chat_id, message_id) -> {"oxirgi", "navbat", "vazifa"}


def _kutish_sek(e):
    ra = e.retry_after
    return ra.total_seconds() if hasattr(ra, "total_seconds") else float(ra)


async def _tahrir_ishchi(bot, kalit, h):
    loop = asyncio.get_running_loop()
    while h["navbat"] is not None:
        kut = h["oxirgi"] + TAHRIR_ORALIQ - loop.time()
        if kut > 0:
            await asyncio.sleep(kut)
        matn, tugma = h["navbat"]
        h["navbat"] = None
        try:
            await bot.edit_message_text(matn, chat_id=kalit[0],
                                        message_id=kalit[1], reply_markup=tugma)
        except RetryAfter as e:
            if h["navbat"] is None:            # yangisi kelmagan — shuni qayta
                h["navbat"] = (matn, tugma)
            await asyncio.sleep(_kutish_sek(e) + 0.3)
        except BadRequest as e:
            if "not modified" not in str(e).lower():
                log.warning("Zikr xabarini tahrirlab bo'lmadi: %s", e)
        except Exception as e:
            log.warning("Zikr xabarini tahrirlab bo'lmadi: %s", e)
        h["oxirgi"] = loop.time()


def _tahrirla(query, matn, tugma=None):
    """Xabarni (cheklov bilan) yangilaydi. Kutmaydi — darhol qaytadi."""
    loop = asyncio.get_running_loop()
    if len(_tahrirlar) > 500:                  # eski yozuvlarni tozalash
        for k in [k for k, v in _tahrirlar.items()
                  if v["navbat"] is None and loop.time() - v["oxirgi"] > 60]:
            _tahrirlar.pop(k, None)
    kalit = (query.message.chat_id, query.message.message_id)
    h = _tahrirlar.setdefault(kalit, {"oxirgi": 0.0, "navbat": None,
                                      "vazifa": None})
    h["navbat"] = (matn, tugma)
    if h["vazifa"] is None or h["vazifa"].done():
        h["vazifa"] = asyncio.create_task(
            _tahrir_ishchi(query.get_bot(), kalit, h))


def _aytdim_bazada(uid, kun, vaqt):
    """Bitta "Aytdim" — bazadagi hamma ish (thread ichida ishlaydi).

    BEGIN IMMEDIATE: umumiy hisob "o'qi -> +1 -> yoz" ko'rinishida. Ko'p
    odam bir vaqtda bossa, qulfsiz ikkitasi bir xil sonni o'qib, bittasi
    yo'qolardi."""
    conn = db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = None
        if kun is not None:
            row = conn.execute(
                "SELECT bosildi, zikr_idx FROM zikr_plan "
                "WHERE uid=? AND kun=? AND vaqt=?", (uid, kun, vaqt)).fetchone()
        if row is None:
            # eski format (zikr_ok) yoki reja tozalangan — bir marta hisoblab yopamiz
            natija = {"tur": "eski", "kunlik": hisob_oshir(conn)}
            conn.commit()
            return natija
        bosildi, idx = int(row[0] or 0), int(row[1] or 0)
        if bosildi >= TAKROR:                  # ikki marta bosib yuborilgan
            conn.commit()
            return {"tur": "tugagan"}
        bosildi += 1
        conn.execute(
            "UPDATE zikr_plan SET bosildi=? WHERE uid=? AND kun=? AND vaqt=?",
            (bosildi, uid, kun, vaqt))
        natija = {"tur": "tasbeh", "bosildi": bosildi, "idx": idx,
                  "kunlik": hisob_oshir(conn), "yakun": False}
        if bosildi >= TAKROR and _kun_yakunlandimi(conn, uid, kun):
            natija["yakun"] = True
            natija["streak"] = _streak_yangila(conn, uid, kun)
            natija["taklif"] = _taklif_vaqtimi(conn, uid, kun)
            if natija["taklif"]:
                conn.execute("UPDATE zikr_users SET oxirgi_taklif=? WHERE uid=?",
                             (kun, uid))
        conn.commit()
        return natija
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


async def on_aytdim(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id
    bolak = (query.data or "").split("|")
    kun, vaqt = (bolak[1], bolak[2]) if len(bolak) == 3 else (None, None)

    try:
        n = await asyncio.to_thread(_aytdim_bazada, uid, kun, vaqt)
    except Exception as e:
        log.warning("Zikr bosilishi saqlanmadi: %s", e)
        await query.answer("Qayta bosing", show_alert=False)
        return

    if n["tur"] == "tugagan":
        await query.answer()
        return
    if n["tur"] == "eski":
        await query.answer()
        _tahrirla(query, f"Hammamiz bugun: {raqam(n['kunlik'])}")
        return

    bosildi = n["bosildi"]
    await query.answer(f"{bosildi}/{TAKROR}")

    if bosildi < TAKROR:                       # hali tasbeh to'lmadi
        arab, lotin, mano = ZIKRLAR[n["idx"] % len(ZIKRLAR)]
        _tahrirla(query, zikr_matni(arab, lotin, mano, bosildi),
                  _tugma(kun, vaqt))
        return

    # bu eslatma to'liq aytildi
    _tahrirla(query, f"Hammamiz bugun: {raqam(n['kunlik'])}")
    if n["yakun"]:
        await _kun_yakun_xabar(context, uid, kun, n["streak"], n["kunlik"],
                               n["taklif"])


# ======================================================================
# KUNLIK YAKUN
# ======================================================================
def _kun_yakunlandimi(conn, uid, kun):
    """Shu kundagi barcha eslatmalar yuborilgan VA har biri TAKROR marta
    bosilgan bo'lsa — True. Faqat bir marta True qaytaradi."""
    row = conn.execute(
        "SELECT COUNT(*), "
        "       SUM(CASE WHEN yuborildi=1 THEN 1 ELSE 0 END), "
        "       SUM(CASE WHEN bosildi>=? THEN 1 ELSE 0 END) "
        "FROM zikr_plan WHERE uid=? AND kun=?",
        (TAKROR, uid, kun)).fetchone()
    jami = int(row[0] or 0)
    yuborilgan = int(row[1] or 0)
    tugagan = int(row[2] or 0)
    if jami == 0 or yuborilgan < jami or tugagan < jami:
        return False
    if conn.execute("SELECT 1 FROM zikr_yakun WHERE uid=? AND kun=?",
                    (uid, kun)).fetchone():
        return False                            # allaqachon yuborilgan
    conn.execute("INSERT OR IGNORE INTO zikr_yakun (uid, kun) VALUES (?, ?)",
                 (uid, kun))
    return True


def _streak_yangila(conn, uid, kun):
    """Ketma-ket to'liq kunlar soni."""
    row = conn.execute(
        "SELECT streak, oxirgi_kun FROM zikr_users WHERE uid=?",
        (uid,)).fetchone()
    streak = int(row[0] or 0) if row else 0
    oxirgi = row[1] if row else None
    if oxirgi == kun:
        return streak or 1
    try:
        kecha = (date.fromisoformat(kun) - timedelta(days=1)).isoformat()
    except Exception:
        kecha = None
    streak = streak + 1 if (oxirgi and oxirgi == kecha) else 1
    conn.execute("UPDATE zikr_users SET streak=?, oxirgi_kun=? WHERE uid=?",
                 (streak, kun, uid))
    return streak


def _taklif_vaqtimi(conn, uid, kun):
    """Taklif tugmasi HAR KUNI chiqmaydi — birinchi to'liq kunda, keyin
    TAKLIF_HAR kunda bir marta. Aks holda zerikartiradi."""
    if TAKLIF_HAR <= 0:
        return False
    row = conn.execute("SELECT oxirgi_taklif FROM zikr_users WHERE uid=?",
                       (uid,)).fetchone()
    oxirgi = row[0] if row else None
    if not oxirgi:
        return True
    try:
        farq = (date.fromisoformat(kun) - date.fromisoformat(oxirgi)).days
    except Exception:
        return True
    return farq >= TAKLIF_HAR


# --- Taklif matni va tugmasi -------------------------------------------
# DIQQAT: quyidagi TAKLIF_MATNI — kanal egasi (Muslim Safarov) tomonidan
# yozilgan va tasdiqlangan matn. Ichida hadis rivoyati bor.
# AI bu matnni YOZMAYDI, O'ZGARTIRMAYDI, QISQARTIRMAYDI.
# Tahrir kerak bo'lsa — faqat egasi qo'li bilan, shu joyda.
TAKLIF_MATNI = (
    "Halqamiz qanchalik keng bo‘lsa, hayotimiz shunchalar nurli bo‘ladi.\n\n"
    "Yaqinlaringizga ham ilining va ikki karra yaxshilik sohibi bo‘ling.\n\n"
    "Abu Mas’ud Ansoriy roziyallohu anhudan rivoyat qilinadi:\n\n"
    "«Nabiy sollallohu alayhi vasallam: “Kim bir yaxshilikka dalolat qilsa, "
    "unga o‘sha yaxshilikni qilganning ajridek ajr beriladi”, dedilar».\n\n"
    "Muslim rivoyat qilgan."
)

ULASH_MATNI = (f"Zikr halqasi. Kun davomida {son_soz(PER_DAY)} marta qisqa "
               f"eslatma keladi — aytasiz va tugmani bosasiz, xolos. "
               f"Qo'shilasizmi?")


def _qoshilish_tugma():
    """Do'stga boradigan xabardagi tugma — bosilsa bot ochiladi va
    /start zikr ishga tushadi (bot.py shu argumentni tushunadi)."""
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        "Qo'shilish", url=f"https://t.me/{BOT_USERNAME}?start=zikr")]])


def _taklif_tugma():
    """Obunachi bosadigan "taklif qilish" tugmasi. Usul TAKLIF_USUL bilan
    tanlanadi — yuqoridagi izohga qarang."""
    if TAKLIF_USUL == "uzatish":
        return InlineKeyboardMarkup([[InlineKeyboardButton(
            "Yaqinlaringizni taklif qiling", callback_data="zikr_taklif")]])
    if TAKLIF_USUL == "inline":
        # Bo'sh so'rov: chat tanlanishi bilan taklif kartasi darrov chiqadi
        return InlineKeyboardMarkup([[InlineKeyboardButton(
            "Yaqinlaringizni taklif qiling", switch_inline_query="")]])
    havola = f"https://t.me/{BOT_USERNAME}?start=zikr"
    ulash = (f"https://t.me/share/url?url={quote(havola, safe='')}"
             f"&text={quote(ULASH_MATNI, safe='')}")
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("Yaqinlaringizni taklif qiling", url=ulash)]])


UZATISH_KORSATMA = (
    "Quyidagi xabarni yaqinlaringizga uzating (forward) 👇\n\n"
    "Ular xabar ostidagi tugmani bosishi kifoya — havolani ochib, "
    "keyin qidirib o'tirmaydi."
)


async def on_taklif(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """"Taklif qiling" bosilganda: uzatish uchun tayyor xabar yuboriladi.

    Nega shunday: uzatilgan (forward) xabarda inline tugma saqlanadi.
    Ya'ni do'st oddiy havolani emas, "Qo'shilish" tugmasini ko'radi va
    bir bosishda botga tushadi. Bu usul hech qanday qo'shimcha sozlama
    talab qilmaydi — inline rejimdan farqli."""
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    try:
        await context.bot.send_message(chat_id=uid, text=UZATISH_KORSATMA)
        await context.bot.send_message(chat_id=uid, text=ULASH_MATNI,
                                       reply_markup=_qoshilish_tugma())
    except Forbidden:
        pass
    except Exception as e:
        log.warning("Taklif xabari yuborilmadi (%s): %s", uid, e)


async def on_inline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Inline so'rov: taklif kartasini qaytaradi.

    Foydalanuvchi chatni tanlagach shu natija ko'rinadi; bosilganda
    do'stga ULASH_MATNI va "Qo'shilish" tugmasi ketadi.

    So'rov matni tekshirilmaydi — bu botda inline rejimning yagona
    vazifasi shu taklif."""
    natija = InlineQueryResultArticle(
        id="zikr_taklif",
        title="Zikr halqasiga taklif qilish",
        description="Do'stingizga qo'shilish tugmasi bilan xabar ketadi",
        input_message_content=InputTextMessageContent(ULASH_MATNI),
        reply_markup=_qoshilish_tugma(),
    )
    try:
        await update.inline_query.answer([natija], cache_time=300)
    except Exception as e:
        log.warning("Inline taklif javobi ketmadi: %s", e)


async def _kun_yakun_xabar(context, uid, kun, streak, kunlik, taklif):
    qatorlar = ["Bugungi halqa to'ldi."]
    if streak >= 2:
        qatorlar.append(f"Ketma-ket {streak}-kun.")
    qatorlar.append(f"Hammamiz bugun: {raqam(kunlik)} marta.")
    if taklif:
        qatorlar.append("\n" + TAKLIF_MATNI)
    matn = "\n".join(qatorlar)
    try:
        await context.bot.send_message(
            chat_id=uid, text=matn,
            reply_markup=_taklif_tugma() if taklif else None)
    except Forbidden:
        pass
    except Exception as e:
        log.warning("Zikr yakuniy xabari (%s): %s", uid, e)


# ======================================================================
# REJA: har kuni har foydalanuvchiga PER_DAY ta tasodifiy vaqt
# ======================================================================
def _zikr_tartibi(nechta):
    """Zikrlarni TAKRORSIZ taqsimlaydi: ro'yxat aralashtiriladi va navbat
    bilan beriladi. PER_DAY=5 bo'lsa — beshalasi ham aynan bir martadan.
    PER_DAY 5 dan kam bo'lsa — tasodifiy shuncha tasi (baribir takrorsiz).
    5 dan ko'p bo'lsa — ro'yxat qaytadan aralashtirilib davom etadi."""
    tartib = []
    while len(tartib) < nechta:
        bolak = list(range(len(ZIKRLAR)))
        random.shuffle(bolak)
        tartib.extend(bolak)
    return tartib[:nechta]


def _reja_tuz(conn, uid, kun):
    """Shu foydalanuvchiga shu kun uchun tasodifiy vaqtlar tuzadi va har
    vaqtga TAKRORSIZ zikr biriktiradi. Reja bor bo'lsa — tegmaydi."""
    bor = conn.execute(
        "SELECT COUNT(*) FROM zikr_plan WHERE uid=? AND kun=?",
        (uid, kun)).fetchone()[0]
    if bor:
        return
    hozir = datetime.now(TZ)
    vaqtlar = set()
    urinish = 0
    while len(vaqtlar) < PER_DAY and urinish < 200:
        urinish += 1
        soat = random.randint(HOUR_FROM, HOUR_TO)
        daqiqa = random.randint(0, 59)
        t = f"{soat:02d}:{daqiqa:02d}"
        # bugun uchun tuzilayotgan bo'lsa — o'tib ketgan vaqtni olmaymiz
        if kun == _bugun():
            if (soat, daqiqa) <= (hozir.hour, hozir.minute):
                continue
        vaqtlar.add(t)

    vaqtlar = sorted(vaqtlar)
    tartib = _zikr_tartibi(len(vaqtlar))
    for t, idx in zip(vaqtlar, tartib):
        conn.execute(
            "INSERT OR IGNORE INTO zikr_plan (uid, kun, vaqt, zikr_idx) "
            "VALUES (?, ?, ?, ?)", (uid, kun, t, idx))


async def job_kunlik_reja(context: ContextTypes.DEFAULT_TYPE):
    """Har kuni 00:05 da: eski rejani tozalaydi, yangisini tuzadi,
    oy almashgan bo'lsa oylik natijani yuboradi."""
    conn = db()
    kun = _bugun()
    kunlik_hisob(conn)          # kun almashgani uchun nolga qaytadi

    # --- oy almashdimi? ---
    oxirgi = meta_get(conn, "oy_xabar")      # oxirgi hisobot yuborilgan oy
    # o'tgan oy: yo hali nolga qaytmagan, yo zaxirada saqlangan
    otgan_oy = meta_get(conn, "oy_nomi")
    jami = int(meta_get(conn, "oy_soni", "0"))
    if otgan_oy == _shu_oy():
        otgan_oy = meta_get(conn, "oy_zaxira_nomi")
        jami = int(meta_get(conn, "oy_zaxira_soni", "0"))
    if otgan_oy and otgan_oy != _shu_oy() and oxirgi != otgan_oy:
        meta_set(conn, "oy_xabar", otgan_oy)
        meta_set(conn, "oy_nomi", _shu_oy())
        meta_set(conn, "oy_soni", "0")
        conn.commit()
        if jami > 0:
            await _oylik_xabar(context, conn, otgan_oy, jami)

    # --- eski rejalarni tozalash (3 kundan eski) ---
    chegara = (datetime.now(TZ).date() - timedelta(days=3)).isoformat()
    conn.execute("DELETE FROM zikr_plan WHERE kun < ?", (chegara,))
    conn.execute("DELETE FROM zikr_yakun WHERE kun < ?", (chegara,))

    # --- bugungi reja ---
    users = conn.execute(
        "SELECT uid FROM zikr_users WHERE active=1").fetchall()
    for (uid,) in users:
        _reja_tuz(conn, uid, kun)
    conn.commit()
    conn.close()
    log.info("Zikr: %d foydalanuvchiga %s kuni uchun reja tuzildi",
             len(users), kun)


OYLAR = {"01": "Yanvar", "02": "Fevral", "03": "Mart", "04": "Aprel",
         "05": "May", "06": "Iyun", "07": "Iyul", "08": "Avgust",
         "09": "Sentabr", "10": "Oktabr", "11": "Noyabr", "12": "Dekabr"}


async def _oylik_xabar(context, conn, oy_nomi, jami):
    """Oy yakunida obunachilarga umumiy natijani yuboradi."""
    nom = OYLAR.get(oy_nomi.split("-")[1], oy_nomi)
    matn = f"{nom} oyida birgalikda {raqam(jami)} marta zikr aytdik."
    users = conn.execute(
        "SELECT uid FROM zikr_users WHERE active=1").fetchall()
    yuborildi = 0
    for (uid,) in users:
        try:
            await context.bot.send_message(chat_id=uid, text=matn,
                                           reply_markup=_taklif_tugma())
            yuborildi += 1
        except Forbidden:
            conn.execute("UPDATE zikr_users SET active=0 WHERE uid=?", (uid,))
            conn.commit()      # baza keyingi yuborishlar davomida band turmasin
        except Exception as e:
            log.warning("Zikr oylik xabar (%s): %s", uid, e)
    conn.commit()
    log.info("Zikr: oylik xabar %d kishiga yuborildi", yuborildi)


# ======================================================================
# YUBORISH: har daqiqada vaqti kelganlarni tekshiradi
# ======================================================================
async def job_tekshir(context: ContextTypes.DEFAULT_TYPE):
    """Har daqiqada ishlaydi. Vaqti kelgan, hali yuborilmagan eslatmalarni
    yuboradi. Baza orqali ishlagani uchun qayta ishga tushishga chidamli."""
    hozir = datetime.now(TZ)
    kun = hozir.date().isoformat()
    vaqt = hozir.strftime("%H:%M")
    conn = db()
    navbat = conn.execute(
        "SELECT uid, vaqt, zikr_idx FROM zikr_plan "
        "WHERE kun=? AND vaqt<=? AND yuborildi=0 LIMIT 100",
        (kun, vaqt)).fetchall()
    if not navbat:
        conn.close()
        return

    for uid, t, saqlangan in navbat:
        # reja tuzilganda biriktirilgan zikr. Eski qatorlarda (-1) yo'q —
        # o'shanda tasodifiy olinadi.
        idx = int(saqlangan) if saqlangan is not None and int(saqlangan) >= 0 \
            else random.randrange(len(ZIKRLAR))
        arab, lotin, mano = ZIKRLAR[idx % len(ZIKRLAR)]
        try:
            await context.bot.send_message(
                chat_id=uid, text=zikr_matni(arab, lotin, mano, 0),
                reply_markup=_tugma(kun, t))
        except Forbidden:
            # bloklagan — ro'yxatdan chiqadi
            conn.execute("UPDATE zikr_users SET active=0 WHERE uid=?", (uid,))
            conn.execute("DELETE FROM zikr_plan WHERE uid=? AND yuborildi=0",
                         (uid,))
            conn.commit()
            log.info("Zikr: %s bloklagan, ro'yxatdan chiqarildi", uid)
            continue
        except Exception as e:
            log.warning("Zikr yuborishda xato (%s): %s", uid, e)
        conn.execute(
            "UPDATE zikr_plan SET yuborildi=1, zikr_idx=?, bosildi=0 "
            "WHERE uid=? AND kun=? AND vaqt=?", (idx, uid, kun, t))
        # DARHOL commit: yozuv tranzaksiyasi keyingi send_message'lar
        # davomida ochiq qolsa, baza band turadi va "Aytdim" bosgan har
        # kim 30 soniyagacha kutib qolardi (bot qotishining asosiy sababi).
        conn.commit()
    conn.close()


# ======================================================================
# SINOV BUYRUQLARI (faqat admin)
# ======================================================================
async def cmd_zikr_sinov(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/zikr_sinov — o'zingizga darhol bitta eslatma yuboradi.
    Reja jadvaliga yozilmaydi, shuning uchun kunlik yakunga ta'sir qilmaydi."""
    if update.effective_user is None or update.effective_user.id != ADMIN_ID:
        return
    idx = random.randrange(len(ZIKRLAR))
    arab, lotin, mano = ZIKRLAR[idx]
    conn = db()
    kun, t = _bugun(), "00:00"
    conn.execute(
        "INSERT OR REPLACE INTO zikr_plan (uid, kun, vaqt, yuborildi, "
        "bosildi, zikr_idx) VALUES (?, ?, ?, 1, 0, ?)",
        (update.effective_user.id, kun, t, idx))
    conn.commit()
    conn.close()
    await update.message.reply_text(zikr_matni(arab, lotin, mano, 0),
                                    reply_markup=_tugma(kun, t))


async def cmd_zikr_yakun(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/zikr_yakun — kunlik yakuniy xabarni taklif tugmasi bilan ko'rsatadi."""
    if update.effective_user is None or update.effective_user.id != ADMIN_ID:
        return
    conn = db()
    kunlik = kunlik_hisob(conn)
    conn.close()
    await _kun_yakun_xabar(context, update.effective_user.id, _bugun(),
                           4, kunlik, True)


# ======================================================================
# KANAL BANNERI — /zikr_elon
# ======================================================================
_FONT_B = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
           "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
           "/System/Library/Fonts/Supplemental/Arial Bold.ttf"]
_FONT_R = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
           "/usr/share/fonts/dejavu/DejaVuSans.ttf",
           "/System/Library/Fonts/Supplemental/Arial.ttf"]


def _fnt(paths, size):
    for p in paths:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def make_banner(kanal=None):
    """Kanal uchun banner (1280x720). Mini App bilan bir xil binafsha-lavanda uslub.
    Arabcha matn QO'YILMAYDI — Pillow arab harflarini to'g'ri ulamaydi."""
    if Image is None:
        return None
    kanal = kanal or CHANNEL_ID
    W, H = 1280, 720
    LAV, LAV_DIM = (210, 195, 246), (150, 138, 182)
    img = Image.new("RGB", (W, H), (15, 10, 28))
    d = ImageDraw.Draw(img)
    for y in range(H):                     # yumshoq vertikal gradient
        t = y / H * 0.75
        d.line([(0, y), (W, y)],
               fill=(int(15 + 39 * t), int(10 + 27 * t), int(28 + 64 * t)))
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    g = ImageDraw.Draw(glow)
    g.ellipse([W * .52, -H * .35, W * 1.25, H * .72], fill=(75, 51, 132))
    g.ellipse([-W * .15, H * .45, W * .38, H * 1.35], fill=(54, 37, 92))
    img = Image.blend(img, glow.filter(ImageFilter.GaussianBlur(150)), 0.5)

    d = ImageDraw.Draw(img)
    d.text((90, 250), "ZIKR HALQASI", font=_fnt(_FONT_B, 86), fill=LAV)
    f34 = _fnt(_FONT_R, 34)
    d.text((94, 372), f"Kun davomida {son_soz(PER_DAY)} marta qisqa eslatma",
           font=f34, fill=LAV)
    d.text((94, 420), "Vaqti tasodifiy. Xohlagan payt to'xtatasiz.",
           font=f34, fill=LAV_DIM)
    d.line([(94, 540), (320, 540)], fill=LAV, width=2)
    d.text((94, 566), kanal, font=_fnt(_FONT_R, 26), fill=LAV_DIM)

    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def cmd_zikr_elon(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/zikr_elon [@kanal] — kanalga banner + tugma joylaydi (faqat admin).
    Kanal ko'rsatilmasa CHANNEL_ID ga tushadi.
      /zikr_elon                 -> @safaroov_blog
      /zikr_elon @Sutuur_uz      -> o'sha kanalga
    DIQQAT: kanal postida Mini App tugmasi ishlamaydi, shuning uchun
    havola tugmasi qo'yiladi — u botni ochib, zikrni darrov yoqadi."""
    if update.effective_user is None or update.effective_user.id != ADMIN_ID:
        return
    kanal = (context.args[0] if context.args else CHANNEL_ID).strip()
    if not kanal.startswith("@") and not kanal.startswith("-"):
        kanal = "@" + kanal

    rasm = make_banner(kanal)
    if rasm is None:
        await update.message.reply_text("Pillow yo'q — banner yasab bo'lmadi.")
        return
    tugma = InlineKeyboardMarkup([[InlineKeyboardButton(
        "ZIKRNI YOQISH ✅",
        url=f"https://t.me/{BOT_USERNAME}?start=zikr")]])
    matn = (f"Zikr halqasi\n\n"
            f"Botimizda kun davomida {son_soz(PER_DAY)} marta qisqa zikr "
            f"eslatmasi keladi. Har birini tasbehdek "
            f"{son_soz(TAKROR)} marta aytasiz.")
    try:
        await context.bot.send_photo(chat_id=kanal, photo=rasm,
                                     caption=matn, reply_markup=tugma)
        await update.message.reply_text(
            f"Banner {kanal} ga joylandi.\n\n"
            f"Endi o'sha postni PIN qiling — shunda tugma yuqoridagi "
            f"panelda doim ko'rinib turadi.")
    except Exception as e:
        await update.message.reply_text(
            f"Joylab bo'lmadi: {e}\n\n"
            f"Bot {kanal} da 'Post messages' huquqli admin ekanini tekshiring.")


# ======================================================================
# JUMA SALOVATI — 100 marta
# ======================================================================
# DIQQAT: bu bo'limdagi DINIY MATNLAR AI tomonidan YOZILMAYDI va
# O'ZGARTIRILMAYDI — zikr ro'yxatida bo'lgani kabi.
#
#   Hadis  — kanal egasi yuborgan rasmdan olindi. Lotinga repodagi
#            kirill.py JADVALI bilan o'girildi (AI emas: har safar bir
#            xil natija, tekshirib bo'ladi).
#            Manba: «Juma haqidagi oyat va hadis» kitobi, Bayhaqiy
#            rivoyati, Hazrati Aliy roziyallohu anhudan.
#
#   Salovat — kanal egasi yozib bergan matn (SALOVAT_LOTIN). Uni
#            /salovat_matn bilan almashtirish yoki arabcha yozuv va
#            ma'nosini qo'shish mumkin; bot avval "obunachilar shunday
#            ko'radi" deb ko'rsatadi va faqat tasdiqdan keyin saqlaydi.
SALOVAT_KUN = int(os.environ.get("SALOVAT_KUN", "4"))     # 4 = juma
SALOVAT_SONI = int(os.environ.get("SALOVAT_SONI", "100"))
SALOVAT_SOAT = int(os.environ.get("SALOVAT_SOAT", "8"))
SALOVAT_DAQIQA = int(os.environ.get("SALOVAT_DAQIQA", "0"))

HADIS_MATNI = (
    "Hazrati Aliy ibn Abu Tolib roziyallohu anhudan rivoyat qilinadi:\n\n"
    "«Kim juma kuni Nabiy sollallohu alayhi vasallamga yuz marta salavot "
    "aytsa, qiyomat kuni u yuzida bir nur bilan keladi. Odamlar: «Bu nima "
    "qilar edi?» – deyishadi».\n\n"
    "Bayhaqiy rivoyat qilgan.\n"
    "«Juma haqidagi oyat va hadis» kitobidan"
)


# Salovat — ZIKRLAR bilan AYNAN BIR XIL formatda:
#     (arabcha, lotincha o'qilishi, ma'nosi)
#
# Lotincha o'qilishini ham, ma'nosini ham kanal egasi (Muslim Safarov)
# yozib berdi. Ikkalasi HARFMA-HARF shunday qoladi — apostroflarga ham,
# ichkaridagi qavsga ham tegilmaydi. Arabcha yozuv esa o'sha o'qilishning
# so'zma-so'z qarshiligi:
#     اللهم (Allohumma)  صل (solli)  على ('ala)  محمد (Muhammadin)
#     وعلى (va 'ala)  آل (ali)  محمد (Muhammad)
# ZIKRLAR kabi harakatsiz (harakat qo'yilmagan) yozuvda.
#
# Bu matn kodda qotib turadi. Tahrir kerak bo'lsa — /salovat_matn
# orqali, egasining qo'li bilan.
SALOVAT = (
    "اللهم صل على محمد وعلى آل محمد",
    "Allohumma solli 'ala Muhammadin va 'ala ali Muhammad",
    "Allohim, sayyidimiz Muhammadga va sayyidimiz Muhammadning "
    "oilasiga O'z rahmatingni (barakangni) yog'dir",
)
SALOVAT_ARAB, SALOVAT_LOTIN, SALOVAT_MANO = SALOVAT


def salovat_matn_ol(conn):
    """Salovat matni. Avval admin qo'ygani, bo'lmasa koddagi asl matn.

    None faqat matn ataylab bo'shatilgan bo'lsa qaytadi — o'shanda juma
    xabari yuborilmaydi."""
    lotin = meta_get(conn, "salovat_lotin") or SALOVAT_LOTIN
    if not lotin:
        return None
    return {"arab": meta_get(conn, "salovat_arab") or SALOVAT_ARAB,
            "lotin": lotin,
            "mano": meta_get(conn, "salovat_mano") or SALOVAT_MANO,
            "hadis": meta_get(conn, "salovat_hadis") or HADIS_MATNI}


def salovat_soni(conn, uid, kun):
    qator = conn.execute(
        "SELECT soni FROM zikr_salovat WHERE uid=? AND kun=?",
        (uid, kun)).fetchone()
    return int(qator[0] or 0) if qator else 0


def salovat_hammasi(conn, qoshildi=0):
    """Bugun hammamiz aytgan salovat. Kun almashsa nolga qaytadi."""
    if meta_get(conn, "salovat_sana") != _bugun():
        meta_set(conn, "salovat_sana", _bugun())
        meta_set(conn, "salovat_hisob", "0")
    jami = int(meta_get(conn, "salovat_hisob", "0")) + qoshildi
    if qoshildi:
        meta_set(conn, "salovat_hisob", jami)
    return jami


def salovat_oshir(conn, uid, kun, qadam=1):
    """Sanoqni oshiradi. Chegaradan oshmaydi.
    Qaytadi: (yangi_son, haqiqatda_qo'shilgan)."""
    hozir = salovat_soni(conn, uid, kun)
    if hozir >= SALOVAT_SONI:
        return hozir, 0
    yangi = min(SALOVAT_SONI, hozir + max(1, int(qadam)))
    conn.execute(
        "INSERT OR REPLACE INTO zikr_salovat (uid, kun, soni) VALUES (?, ?, ?)",
        (uid, kun, yangi))
    return yangi, yangi - hozir


def salovat_chiziq(soni):
    """0 -> '▱▱▱▱▱▱▱▱▱▱'   32 -> '▰▰▰▱▱▱▱▱▱▱'"""
    belgi = 10
    toldi = min(belgi, int(soni * belgi / SALOVAT_SONI)) if SALOVAT_SONI else 0
    return "▰" * toldi + "▱" * (belgi - toldi)


def salovat_matni(matn, soni):
    """Ko'rinish zikr xabariga yaqin (qarang: zikr_matni), bitta farq
    bilan: ma'no ALOHIDA QATORDA turadi. Zikrlarda ma'no qisqa, shuning
    uchun qavs ichida sig'adi; salovatniki uzun va o'zining qavsi ham
    bor — qavs ichida qavs chiqib, jumla o'qilmay qolardi."""
    qatorlar = []
    if matn["arab"]:
        qatorlar.append(matn["arab"])
    bosh = f"«{matn['lotin']}», deb ayting."
    if matn["mano"]:
        bosh += "\n" + matn["mano"]
    qatorlar.append(bosh)
    qatorlar.append(f"{salovat_chiziq(soni)}   {soni}/{SALOVAT_SONI}")
    qatorlar.append(matn["hadis"])
    return "\n\n".join(qatorlar)


def salovat_tugma(kun, soni):
    if soni >= SALOVAT_SONI:
        return None
    qator = [InlineKeyboardButton("Aytdim", callback_data=f"slv|{kun}|1")]
    if SALOVAT_SONI - soni >= 10:
        qator.append(InlineKeyboardButton("+10", callback_data=f"slv|{kun}|10"))
    return InlineKeyboardMarkup([qator])


async def on_salovat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """«Aytdim» bosilishi.

    100 marta bosish = 100 ta xabar tahriri bo'lardi; Telegram buni
    cheklaydi va tez bosganda xatolik beradi. Shuning uchun sanoq
    DARHOL javob oynachasida (toast) ko'rsatiladi, xabar esa faqat
    chiziq o'zgarganda — ya'ni har 10 tada — yangilanadi."""
    query = update.callback_query
    uid = query.from_user.id
    bolak = (query.data or "").split("|")
    kun = bolak[1] if len(bolak) > 1 and bolak[1] else _bugun()
    try:
        qadam = int(bolak[2])
    except (IndexError, ValueError):
        qadam = 1

    try:
        n = await asyncio.to_thread(_salovat_bazada, uid, kun, qadam)
    except Exception as e:
        log.warning("Salovat bosilishi saqlanmadi: %s", e)
        await query.answer("Qayta bosing")
        return
    if n is None:
        await query.answer("Salovat matni hali qo'yilmagan.", show_alert=True)
        return
    matn, avval, soni, qoshildi, jami = n

    if not qoshildi:
        await query.answer(f"{soni}/{SALOVAT_SONI} — to'ldi")
        return
    await query.answer(f"{soni}/{SALOVAT_SONI}")

    if soni >= SALOVAT_SONI:
        _tahrirla(query, f"Juma salovati to'ldi: {SALOVAT_SONI} marta.\n"
                         f"Hammamiz bugun: {raqam(jami)} marta.")
        return
    if salovat_chiziq(avval) != salovat_chiziq(soni):
        _tahrirla(query, salovat_matni(matn, soni), salovat_tugma(kun, soni))


def _salovat_bazada(uid, kun, qadam):
    """Salovat bosilishi — bazadagi ish (thread ichida, qulf bilan).
    Qaytadi: (matn, avval, soni, qo'shildi, hammasi) yoki None."""
    conn = db()
    try:
        conn.execute("BEGIN IMMEDIATE")
        matn = salovat_matn_ol(conn)
        if matn is None:
            conn.commit()
            return None
        avval = salovat_soni(conn, uid, kun)
        soni, qoshildi = salovat_oshir(conn, uid, kun, qadam)
        jami = salovat_hammasi(conn, qoshildi)
        conn.commit()
        return matn, avval, soni, qoshildi, jami
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


async def cmd_salovat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/salovat — salovat kartasini ochadi (istalgan kuni)."""
    if await _yangi_botga_yonalt(update):
        return
    uid = update.effective_user.id
    conn = db()
    matn = salovat_matn_ol(conn)
    if matn is None:
        conn.close()
        if uid == ADMIN_ID:
            await update.message.reply_text(
                "Salovat matni hali qo'yilmagan.\n\n" + SALOVAT_KORSATMA)
        else:
            await update.message.reply_text(
                "Juma salovati hozircha tayyorlanmoqda.")
        return
    kun = _bugun()
    soni = salovat_soni(conn, uid, kun)
    conn.close()
    await update.message.reply_text(salovat_matni(matn, soni),
                                    reply_markup=salovat_tugma(kun, soni))


# --- Matnni qo'yish (faqat admin) --------------------------------------
SALOVAT_KORSATMA = (
    "Salovat matnini qo'yish — islom.uz'dan nusxa oling.\n\n"
    "Bitta xabarda yuboring, bo'laklarni --- bilan ajrating:\n\n"
    "/salovat_matn\n"
    "<arabcha>\n"
    "---\n"
    "<lotincha o'qilishi>\n"
    "---\n"
    "<ma'nosi>\n"
    "---\n"
    "<hadis>\n\n"
    "Kamida 2 bo'lak kerak (arabcha + lotincha). Ma'no va hadis "
    "ixtiyoriy — hadis yozilmasa, kitobdagi rivoyat ishlatiladi.\n"
    "Kirill alifbosida yuborsangiz, lotinga jadval bilan o'giriladi."
)

# Tasdiqlashni kutayotgan matn: {admin_id: {...}}
_salovat_kutilmoqda = {}


def _lotinga(matn):
    """Kirill bo'lsa lotinga o'giradi. Qator tuzilishi saqlanadi —
    kirill.py bo'sh joylarni siqib yuboradi, shuning uchun satrma-satr."""
    if not matn or not kirill.kirill_bormi(matn):
        return matn
    return "\n".join(kirill.kirill_lotin(q) for q in matn.split("\n"))


async def cmd_salovat_matn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/salovat_matn — salovat matnini qo'yadi (faqat admin)."""
    if update.effective_user is None or update.effective_user.id != ADMIN_ID:
        return
    xom = (update.message.text or "")
    # buyruqning o'zini kesib tashlaymiz
    xom = xom.split(None, 1)[1] if len(xom.split(None, 1)) > 1 else ""
    bolaklar = [b.strip() for b in re.split(r"^\s*-{3,}\s*$", xom,
                                            flags=re.M)]
    bolaklar = [b for b in bolaklar if b]
    if len(bolaklar) < 2:
        conn = db()
        joriy = salovat_matn_ol(conn)
        conn.close()
        holat = ("Hozirgi matn:\n\n" + salovat_matni(joriy, 0)
                 if joriy else "Hozir matn qo'yilmagan.")
        await update.message.reply_text(holat + "\n\n" + SALOVAT_KORSATMA)
        return

    yangi = {"arab": bolaklar[0],
             "lotin": _lotinga(bolaklar[1]),
             "mano": _lotinga(bolaklar[2]) if len(bolaklar) > 2 else "",
             "hadis": _lotinga(bolaklar[3]) if len(bolaklar) > 3
                      else HADIS_MATNI}
    _salovat_kutilmoqda[update.effective_user.id] = yangi
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("Saqlash", callback_data="slvmatn|saqla"),
        InlineKeyboardButton("Bekor", callback_data="slvmatn|bekor")]])
    await update.message.reply_text(
        "Obunachilar shunday ko'radi:\n\n" + salovat_matni(yangi, 0)
        + "\n\nTo'g'rimi?", reply_markup=kb)


async def on_salovat_matn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query.from_user.id != ADMIN_ID:
        await query.answer("Bu tugma faqat admin uchun.", show_alert=True)
        return
    amal = (query.data or "").split("|")[-1]
    yangi = _salovat_kutilmoqda.pop(query.from_user.id, None)
    if amal != "saqla" or not yangi:
        await query.answer("Bekor qilindi")
        await query.edit_message_text("Matn saqlanmadi.")
        return
    conn = db()
    meta_set(conn, "salovat_arab", yangi["arab"])
    meta_set(conn, "salovat_lotin", yangi["lotin"])
    meta_set(conn, "salovat_mano", yangi["mano"])
    meta_set(conn, "salovat_hadis", yangi["hadis"])
    conn.commit()
    conn.close()
    await query.answer("Saqlandi")
    await query.edit_message_text(
        "Salovat matni saqlandi. Juma kuni "
        f"{SALOVAT_SOAT:02d}:{SALOVAT_DAQIQA:02d} da yuboriladi.\n"
        "Sinash: /salovat")


async def job_salovat(context: ContextTypes.DEFAULT_TYPE):
    """Har kuni belgilangan soatda ishlaydi, ammo faqat JUMA kuni
    xabar yuboradi. Kun tekshiruvi shu yerda: PTB ning hafta kuni
    raqamlash tartibi versiyalarda farq qilgan, ichkarida tekshirish
    esa har doim bir xil ishlaydi."""
    if datetime.now(TZ).weekday() != SALOVAT_KUN:
        return
    conn = db()
    matn = salovat_matn_ol(conn)
    if matn is None:
        conn.close()
        if ADMIN_ID:
            try:
                await context.bot.send_message(
                    ADMIN_ID,
                    "Bugun juma, lekin salovat matni qo'yilmagan — "
                    "obunachilarga hech narsa yuborilmadi.\n\n"
                    + SALOVAT_KORSATMA)
            except Exception:
                pass
        log.warning("Salovat matni yo'q — juma xabari yuborilmadi.")
        return

    kun = _bugun()
    users = conn.execute(
        "SELECT uid FROM zikr_users WHERE active=1").fetchall()
    yuborildi = 0
    for (uid,) in users:
        soni = salovat_soni(conn, uid, kun)
        try:
            await context.bot.send_message(
                chat_id=uid, text=salovat_matni(matn, soni),
                reply_markup=salovat_tugma(kun, soni))
            yuborildi += 1
        except Forbidden:
            conn.execute("UPDATE zikr_users SET active=0 WHERE uid=?", (uid,))
            conn.commit()      # baza keyingi yuborishlar davomida band turmasin
        except Exception as e:
            log.warning("Salovat yuborishda xato (%s): %s", uid, e)
    conn.commit()
    conn.close()
    log.info("Juma salovati %d kishiga yuborildi", yuborildi)


def salovat_holat(uid):
    """Mini App uchun — faqat o'qiydi."""
    conn = db()
    try:
        matn = salovat_matn_ol(conn)
        kun = _bugun()
        return {
            "bor": matn is not None,
            "juma": datetime.now(TZ).weekday() == SALOVAT_KUN,
            "arab": (matn or {}).get("arab", ""),
            "lotin": (matn or {}).get("lotin", ""),
            "mano": (matn or {}).get("mano", ""),
            "hadis": (matn or {}).get("hadis", HADIS_MATNI),
            "soni": salovat_soni(conn, uid, kun),
            "jami": SALOVAT_SONI,
            "hammasi": salovat_hammasi(conn),
        }
    finally:
        conn.commit()
        conn.close()


def salovat_qadam(uid, qadam=1):
    """Mini App'dan sanoqni oshirish. Qaytadi: holat dict."""
    conn = db()
    try:
        conn.execute("BEGIN IMMEDIATE")      # umumiy hisob yo'qolmasin
        if salovat_matn_ol(conn) is None:
            return None
        kun = _bugun()
        soni, qoshildi = salovat_oshir(conn, uid, kun, qadam)
        hammasi = salovat_hammasi(conn, qoshildi)
        return {"soni": soni, "jami": SALOVAT_SONI, "hammasi": hammasi}
    finally:
        conn.commit()
        conn.close()


# ======================================================================
# YANGI BOTGA KO'CHISH (@zikr_halqasi_bot)
# ======================================================================
# Zikr va juma salovati alohida botga ko'chdi. Tartib:
#   1. /zikr_export  — zikr.db nusxasi adminga hujjat bo'lib keladi.
#      Uni yangi botga /zikr_import bilan yuklaysiz: ketma-ketlik
#      (streak), salovat sanog'i va umumiy hisoblar saqlanadi.
#   2. /zikr_kochish — barcha faol obunachilarga BIR MARTA e'lon
#      (rasm + "Yangi botga o'tish" tugmasi) ketadi. Shu zahoti bu
#      botdagi zikr va salovat ishlari to'xtaydi — aks holda ko'chganlar
#      ikki marta eslatma olardi.
#   3. Shundan keyin /zikr va /salovat yangi botga yo'naltiradi.
# Bir necha haftadan keyin zikr kodi bu botdan butunlay olib tashlanadi.
#
# Yangi bot obunachiga birinchi bo'lib yoza olmaydi (Telegram qoidasi),
# shuning uchun har kim tugmani bosib, o'zi o'tadi.
YANGI_BOT = os.environ.get("ZIKR_YANGI_BOT", "zikr_halqasi_bot").lstrip("@")
KOCHISH_HAVOLA = f"https://t.me/{YANGI_BOT}?start=kochish"
KOCHISH_RASM = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "rasmlar", "zikr_kochish.jpg")
# Soniyasiga nechta xabar. Telegram chegarasi ~30 — zaxira bilan 20.
KOCHISH_TEZLIK = 20
# Ko'chishdan keyin to'xtaydigan ishlar (nomlari register'dagidek)
ZIKR_ISHLARI = ("zikr_reja", "zikr_tekshir", "zikr_salovat")

KOCHISH_MATNI = (
    f"Zikr eslatmalari endi alohida botda: @{YANGI_BOT}\n\n"
    "Shu paytgacha bu botda kelgan kunlik zikr eslatmalari va juma "
    "salovati yangi, faqat zikr uchun qurilgan botga ko'chdi.\n\n"
    "Yangi botda:\n"
    "• kuniga 5 ta qisqa zikr eslatmasi — har birini 11 marta aytasiz;\n"
    "• tasbeh ilovasi: bosib sanaysiz, telefon yengil tebranib turadi;\n"
    "• internet uzilsa ham sanoq yo'qolmaydi;\n"
    "• juma kuni salovat — 100 talik halqa bilan;\n"
    "• «Hammamiz bugun» — barchaning umumiy zikri;\n"
    "• kunduzgi va tungi ko'rinish.\n\n"
    "O'tish uchun pastdagi «Yangi botga o'tish» tugmasini, keyin "
    "«Start»ni bosing — eslatmalar darhol yoqiladi.\n\n"
    "Bu botdagi zikr eslatmalari va juma salovati bugundan to'xtatildi."
)

YONALTIRISH_MATNI = (
    f"Zikr eslatmalari va juma salovati endi alohida botda: @{YANGI_BOT}\n\n"
    "Pastdagi tugmani, keyin «Start»ni bosing — eslatmalar darhol "
    "yoqiladi."
)

# Zikrga hech obuna bo'lmagan bot foydalanuvchilariga (/zikr_hammaga).
# Ular yangi botga boshqa start parametri bilan keladi — yangi bot Admin
# panelida alohida manba bo'lib ko'rinadi.
TAKLIF_HAVOLA = f"https://t.me/{YANGI_BOT}?start=taklif"
TAKLIF_HAMMAGA_MATNI = (
    "Kun davomida zikr qilishni odat qilmoqchimisiz?\n\n"
    f"@{YANGI_BOT} — faqat zikr uchun qurilgan yangi bot:\n"
    "• kuniga 5 ta qisqa zikr eslatmasi — har birini 11 marta aytasiz;\n"
    "• tasbeh ilovasi: bosib sanaysiz, telefon yengil tebranib turadi;\n"
    "• internet uzilsa ham sanoq yo'qolmaydi;\n"
    "• juma kuni salovat — 100 talik halqa bilan;\n"
    "• «Hammamiz bugun» — barchaning umumiy zikri.\n\n"
    "Qo'shilish uchun pastdagi «Qo'shilish» tugmasini, keyin «Start»ni "
    "bosing. Eslatmalarni istagan paytda to'xtatishingiz mumkin."
)
# Bot foydalanuvchilari ro'yxati (bot.py: USERS_FILE)
USERS_FILE = os.path.join(os.environ.get("DATA_DIR", "."), "users.json")

# Fon vazifalari (asyncio.Task): {"kochish": ..., "taklif": ...}.
# Har turdan bir vaqtda faqat bittasi ishlaydi.
_vazifalar = {}


def _kochish_tugma():
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        "Yangi botga o'tish", url=KOCHISH_HAVOLA)]])


def _taklif_tugma():
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        "Qo'shilish", url=TAKLIF_HAVOLA)]])


def _kochish_holati(conn):
    """None — boshlanmagan, "jarayonda" — yuborilmoqda, "tugadi"."""
    return meta_get(conn, "kochish_holat")


def kochganmi():
    """/zikr_kochish tasdiqlanganmi (yuborish hali tugamagan bo'lsa ham)."""
    conn = db()
    try:
        return _kochish_holati(conn) is not None
    finally:
        conn.close()


async def _yangi_botga_yonalt(update):
    """Ko'chishdan keyin /zikr va /salovat o'rniga yo'naltiruvchi xabar.
    Yo'naltirgan bo'lsa True qaytaradi."""
    if not kochganmi():
        return False
    xabar = update.effective_message
    if xabar is not None:
        await xabar.reply_text(YONALTIRISH_MATNI,
                               reply_markup=_kochish_tugma())
    return True


def _ochir(yol):
    try:
        os.remove(yol)
    except OSError:
        pass


def _daqiqa(nechta):
    """Yuborish taxminan necha daqiqa oladi (kamida 1)."""
    return max(1, -(-int(nechta) // (KOCHISH_TEZLIK * 60)))


# --- /zikr_export --------------------------------------------------------
def _zikr_nusxa():
    """zikr.db ning butun nusxasi — sqlite3 backup API bilan. Bot ishlab
    turganda ham xavfsiz: boshqa yozuvlar to'xtamaydi, nusxa izchil
    bo'ladi. Qaytadi: (fayl yo'li, obunachilar, faollar)."""
    papka = os.path.dirname(os.path.abspath(DB_PATH))
    fd, yol = tempfile.mkstemp(prefix="zikr-nusxa-", suffix=".db", dir=papka)
    os.close(fd)
    try:
        with closing(sqlite3.connect(DB_PATH, timeout=30)) as manba, \
                closing(sqlite3.connect(yol)) as nusxa:
            manba.backup(nusxa)
            # Nusxa yolg'iz bitta fayl bo'lsin (-wal/-shm siz)
            nusxa.execute("PRAGMA journal_mode=DELETE")
            nusxa.execute("VACUUM")
            jami, faol = nusxa.execute(
                "SELECT COUNT(*), COALESCE(SUM(active=1), 0) "
                "FROM zikr_users").fetchone()
    except BaseException:
        _ochir(yol)
        raise
    return yol, int(jami), int(faol)


async def cmd_zikr_export(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/zikr_export — zikr.db nusxasini adminga hujjat qilib yuboradi."""
    if update.effective_user is None or update.effective_user.id != ADMIN_ID:
        return
    xabar = update.effective_message
    try:
        yol, jami, faol = await asyncio.to_thread(_zikr_nusxa)
    except Exception:
        # Tafsilot (fayl yo'li, SQL) faqat jurnalga yoziladi
        log.exception("Zikr: baza nusxasi olinmadi")
        await xabar.reply_text("Nusxa olinmadi. Tafsilot jurnalda.")
        return
    try:
        with open(yol, "rb") as f:
            await context.bot.send_document(
                chat_id=ADMIN_ID, document=f,
                filename=f"zikr-{_bugun()}.db",
                caption=(f"zikr.db nusxasi: {raqam(jami)} obunachi, "
                         f"{raqam(faol)} tasi faol.\n\n"
                         f"Endi @{YANGI_BOT} ga o'ting, /zikr_import "
                         f"yozing va shu faylni o'sha botga uzating."))
    except Exception:
        log.exception("Zikr: baza nusxasi yuborilmadi")
        await xabar.reply_text("Faylni yuborib bo'lmadi. Tafsilot jurnalda.")
        return
    finally:
        _ochir(yol)
    conn = db()
    try:
        meta_set(conn, "eksport_at",
                 datetime.now(TZ).isoformat(timespec="minutes"))
        conn.commit()
    finally:
        conn.close()


# --- Tarqatish: /zikr_kochish va /zikr_hammaga ---------------------------
# Ikkalasi bitta mexanizm: namuna + tasdiq, fon vazifasi, soniyasiga
# KOCHISH_TEZLIK ta, holat zikr_meta da "<tur>_*" kalitlarida.
#   kochish — zikrga faol obunachilar: "eslatmalaringiz ko'chdi";
#   taklif  — botda bor, lekin zikrga hech obuna bo'lmaganlar.
def _hisob(conn, tur):
    return {k: int(meta_get(conn, f"{tur}_{k}", "0") or 0)
            for k in ("yuborildi", "bloklagan", "xato")}


def _hisoboti(hisob):
    return (f"Yetib bordi: {raqam(hisob['yuborildi'])}\n"
            f"Botni bloklagan: {raqam(hisob['bloklagan'])}\n"
            f"Yetmadi (xato): {raqam(hisob['xato'])}")


def _kochish_rasmi():
    try:
        with open(KOCHISH_RASM, "rb") as f:
            return f.read()
    except OSError:
        log.warning("Zikr: ko'chish rasmi topilmadi — e'lon matnning "
                    "o'zi bilan ketadi")
        return None


def _soniya(qiymat):
    """RetryAfter.retry_after — PTB versiyasiga qarab son yoki timedelta."""
    if hasattr(qiymat, "total_seconds"):
        return qiymat.total_seconds()
    return float(qiymat)


async def _adminga(bot, matn):
    if not ADMIN_ID:
        return
    try:
        await bot.send_message(chat_id=ADMIN_ID, text=matn)
    except Exception:
        log.warning("Zikr: adminga xabar yuborilmadi", exc_info=True)


def _kochish_royxati(conn, oxirgi):
    return [r[0] for r in conn.execute(
        "SELECT uid FROM zikr_users WHERE active=1 AND uid>? ORDER BY uid",
        (oxirgi,))]


def _taklif_royxati(conn, oxirgi=0):
    """Bot foydalanuvchilari (users.json) ichidan: botni bloklamagan
    (oxirgi /tekshir bo'yicha) va zikr_users da umuman yo'qlar. Zikrni
    o'zi o'chirganlar ham shu jadvalda — ularga taklif bormaydi.
    users.json o'qilmasa xato ko'tariladi: bo'sh ro'yxat "hammaga
    yuborildi" bo'lib qolmasin."""
    with open(USERS_FILE, encoding="utf-8") as f:
        users = json.load(f)
    zikrdagilar = {r[0] for r in conn.execute("SELECT uid FROM zikr_users")}
    uidlar = []
    for kalit, u in users.items():
        try:
            uid = int(kalit)
        except (TypeError, ValueError):
            continue
        if uid <= oxirgi or uid == ADMIN_ID or uid in zikrdagilar:
            continue
        if isinstance(u, dict) and u.get("blocked"):
            continue
        uidlar.append(uid)
    return sorted(uidlar)


TARQATMA = {
    "kochish": {
        "matn": KOCHISH_MATNI, "tugma": _kochish_tugma,
        "royxat": _kochish_royxati, "nomi": "Ko'chish e'loni",
        "kuzat": "«eski botdan»",
    },
    "taklif": {
        "matn": TAKLIF_HAMMAGA_MATNI, "tugma": _taklif_tugma,
        "royxat": _taklif_royxati, "nomi": "Taklif",
        "kuzat": "«taklif»",
    },
}


async def _bittaga(bot, uid, rasm, matn, tugma):
    """Bitta odamga xabar. Qaytadi: (natija, rasm).
    natija — "yuborildi" / "bloklagan" / "xato".
    rasm — birinchi yuklashdan keyin Telegram'dagi file_id bo'ladi,
    ya'ni qolganlarga fayl qayta yuklanmaydi."""
    for _ in range(3):
        try:
            if rasm is None:
                await bot.send_message(chat_id=uid, text=matn,
                                       reply_markup=tugma())
            else:
                xabar = await bot.send_photo(
                    chat_id=uid, photo=rasm, caption=matn,
                    reply_markup=tugma())
                if xabar.photo:
                    rasm = xabar.photo[-1].file_id
            return "yuborildi", rasm
        except RetryAfter as e:
            # Telegram "sekinroq" dedi — aytgan vaqticha kutib, qaytamiz
            await asyncio.sleep(_soniya(e.retry_after) + 1)
        except Forbidden:
            return "bloklagan", rasm
        except TimedOut as e:
            # Javob kelmadi, lekin xabar yetib borgan bo'lishi mumkin —
            # qayta yuborsak, ikki marta tushib qolardi
            log.warning("Zikr tarqatish (%s): javob kelmadi: %s", uid, e)
            return "xato", rasm
        except BadRequest as e:
            log.warning("Zikr tarqatish (%s): %s", uid, e)
            return "xato", rasm
        except NetworkError as e:
            log.warning("Zikr tarqatish (%s): tarmoq: %s", uid, e)
            await asyncio.sleep(3)
        except Exception:
            log.exception("Zikr tarqatish (%s): kutilmagan xato", uid)
            return "xato", rasm
    return "xato", rasm


async def _tarqat(bot, tur):
    """Fon vazifasi: xabarni ro'yxatdagilarga uid tartibida yuboradi.
    Har yuborishdan keyin oxirgi uid zikr_meta ga yoziladi — bot qayta
    ishga tushsa, qolgan joyidan davom etadi."""
    t = TARQATMA[tur]
    conn = db()
    try:
        oxirgi = int(meta_get(conn, f"{tur}_oxirgi_uid", "0") or 0)
        uidlar = t["royxat"](conn, oxirgi)
        hisob = _hisob(conn, tur)
        rasm = _kochish_rasmi()
        oraliq = 1 / KOCHISH_TEZLIK
        loop = asyncio.get_running_loop()
        log.info("Zikr %s: %d kishiga yuboriladi", tur, len(uidlar))
        for uid in uidlar:
            boshi = loop.time()
            natija, rasm = await _bittaga(bot, uid, rasm, t["matn"], t["tugma"])
            hisob[natija] += 1
            if natija == "bloklagan" and tur == "kochish":
                conn.execute("UPDATE zikr_users SET active=0 WHERE uid=?",
                             (uid,))
            meta_set(conn, f"{tur}_{natija}", hisob[natija])
            meta_set(conn, f"{tur}_oxirgi_uid", uid)
            conn.commit()
            kut = oraliq - (loop.time() - boshi)
            if kut > 0:
                await asyncio.sleep(kut)
        meta_set(conn, f"{tur}_holat", "tugadi")
        meta_set(conn, f"{tur}_tugadi",
                 datetime.now(TZ).isoformat(timespec="minutes"))
        conn.commit()
    except Exception:
        log.exception("Zikr %s to'xtab qoldi", tur)
        buyruq = "/zikr_kochish" if tur == "kochish" else "/zikr_hammaga"
        await _adminga(bot, f"{t['nomi']} yuborilayotganda to'xtab qoldi. "
                            f"{buyruq} — qolgan joyidan davom ettiradi.")
        return
    finally:
        conn.close()
    log.info("Zikr %s tugadi: %s", tur, hisob)
    await _adminga(bot, f"{t['nomi']} yuborildi.\n\n" + _hisoboti(hisob)
                        + f"\n\nO'tganlarni @{YANGI_BOT} Admin panelida "
                          f"{t['kuzat']} manbasi bo'yicha kuzating.")


def _boshlat(app, tur):
    """Fon vazifasini ishga tushiradi. Shu turdan biri allaqachon
    ishlayotgan bo'lsa, ikkinchisi ochilmaydi — False qaytadi."""
    vazifa = _vazifalar.get(tur)
    if vazifa is not None and not vazifa.done():
        return False
    _vazifalar[tur] = app.create_task(_tarqat(app.bot, tur),
                                      name=f"zikr_{tur}")
    return True


def _ishlarni_toxtat(app):
    """Eslatma, kunlik reja va juma salovati ishlarini navbatdan oladi."""
    jq = getattr(app, "job_queue", None)
    if jq is None:
        return
    for nom in ZIKR_ISHLARI:
        for ish in jq.get_jobs_by_name(nom):
            ish.schedule_removal()


async def _davom(context: ContextTypes.DEFAULT_TYPE):
    """Bot yuborish o'rtasida qayta ishga tushgan bo'lsa — davom etadi."""
    _boshlat(context.application, context.job.data)


async def _namuna(context, tur):
    """Adminga xabar qanday ko'rinishini ko'rsatadi."""
    t = TARQATMA[tur]
    rasm = _kochish_rasmi()
    if rasm is None:
        await context.bot.send_message(chat_id=ADMIN_ID, text=t["matn"],
                                       reply_markup=t["tugma"]())
    else:
        await context.bot.send_photo(chat_id=ADMIN_ID, photo=rasm,
                                     caption=t["matn"],
                                     reply_markup=t["tugma"]())


async def _holat_javobi(update, context, conn, tur):
    """Tarqatish boshlangan bo'lsa — holatini aytadi (va to'xtab qolgan
    bo'lsa davom ettiradi). Boshlanmagan bo'lsa False."""
    holat = meta_get(conn, f"{tur}_holat")
    hisob = _hisob(conn, tur)
    nomi = TARQATMA[tur]["nomi"]
    xabar = update.effective_message
    if holat == "tugadi":
        tugadi = meta_get(conn, f"{tur}_tugadi", "")
        await xabar.reply_text(
            f"{nomi} {tugadi} da yuborilgan — qayta yuborilmaydi.\n\n"
            + _hisoboti(hisob))
        return True
    if holat == "jarayonda":
        if _boshlat(context.application, tur):
            boshi = ("Yuborish to'xtab qolgan edi — qolgan joyidan davom "
                     "etyapti.")
        else:
            boshi = f"{nomi} yuborilmoqda."
        await xabar.reply_text(f"{boshi}\n\n" + _hisoboti(hisob))
        return True
    return False


async def cmd_zikr_kochish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/zikr_kochish — obunachilarni yangi botga chaqiruvchi e'lon (faqat
    admin). Avval e'lon namunasi va necha kishiga ketishi ko'rsatiladi;
    yuborish faqat tasdiqdan keyin boshlanadi va bir marta bo'ladi."""
    if update.effective_user is None or update.effective_user.id != ADMIN_ID:
        return
    conn = db()
    try:
        if await _holat_javobi(update, context, conn, "kochish"):
            return
        eksport = meta_get(conn, "eksport_at")
        faol = conn.execute(
            "SELECT COUNT(*) FROM zikr_users WHERE active=1").fetchone()[0]
    finally:
        conn.close()

    await _namuna(context, "kochish")
    if eksport:
        nusxa = f"Baza nusxasi olingan: {eksport}."
    else:
        nusxa = ("DIQQAT: hali /zikr_export qilinmagan. Avval nusxa olib, "
                 f"@{YANGI_BOT} ga /zikr_import qiling — aks holda "
                 "ketma-ketlik va sanoqlar ko'chmaydi.")
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("Yuborish", callback_data="zkoch|ha"),
        InlineKeyboardButton("Bekor", callback_data="zkoch|yoq")]])
    await context.bot.send_message(
        chat_id=ADMIN_ID,
        text=(f"Yuqoridagi e'lon {raqam(faol)} ta faol obunachiga bir marta "
              f"yuboriladi (taxminan {_daqiqa(faol)} daqiqa).\n\n"
              "Tasdiqlashingiz bilan bu botdagi zikr eslatmalari va juma "
              "salovati to'xtaydi, /zikr va /salovat esa yangi botga "
              f"yo'naltiradi.\n\n{nusxa}\n\nYuborilsinmi?"),
        reply_markup=kb)


async def cmd_zikr_hammaga(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/zikr_hammaga — botda bor, lekin zikrga hech obuna bo'lmaganlarga
    yangi botga bir martalik taklif (faqat admin). Namuna + tasdiq."""
    if update.effective_user is None or update.effective_user.id != ADMIN_ID:
        return
    xabar = update.effective_message
    conn = db()
    try:
        if await _holat_javobi(update, context, conn, "taklif"):
            return
        try:
            nechta = len(_taklif_royxati(conn))
        except (OSError, ValueError):
            log.exception("Zikr taklif: users.json o'qilmadi")
            await xabar.reply_text(
                "Foydalanuvchilar ro'yxatini o'qib bo'lmadi. Birozdan keyin "
                "qayta urinib ko'ring.")
            return
    finally:
        conn.close()

    if nechta == 0:
        await xabar.reply_text("Taklif yuboriladigan odam qolmadi.")
        return
    await _namuna(context, "taklif")
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("Yuborish", callback_data="ztak|ha"),
        InlineKeyboardButton("Bekor", callback_data="ztak|yoq")]])
    await context.bot.send_message(
        chat_id=ADMIN_ID,
        text=(f"Yuqoridagi taklif {raqam(nechta)} kishiga bir marta "
              f"yuboriladi (taxminan {_daqiqa(nechta)} daqiqa).\n\n"
              "Ular — botda bor, botni bloklamagan, lekin zikrga hech obuna "
              "bo'lmaganlar. Ko'chish e'lonini olganlarga va zikrni o'zi "
              "o'chirganlarga bormaydi. Bloklaganlar oxirgi /tekshir "
              "natijasidan olinadi.\n\nYuborilsinmi?"),
        reply_markup=kb)


async def _tasdiq(update, context, tur):
    """Namunadagi «Yuborish» / «Bekor». Yangi boshlangan bo'lsa True."""
    query = update.callback_query
    if query.from_user.id != ADMIN_ID:
        await query.answer("Bu tugma faqat admin uchun.", show_alert=True)
        return False
    nomi = TARQATMA[tur]["nomi"]
    if (query.data or "").split("|")[-1] != "ha":
        await query.answer("Bekor qilindi")
        await query.edit_message_text(f"{nomi} yuborilmadi.")
        return False

    conn = db()
    try:
        yangi = meta_get(conn, f"{tur}_holat") is None
        if yangi:
            meta_set(conn, f"{tur}_holat", "jarayonda")
            meta_set(conn, f"{tur}_boshlandi",
                     datetime.now(TZ).isoformat(timespec="minutes"))
            conn.commit()
    finally:
        conn.close()
    await query.answer()
    if not yangi:
        buyruq = "/zikr_kochish" if tur == "kochish" else "/zikr_hammaga"
        await query.edit_message_text(
            f"{nomi} allaqachon boshlangan. Holati: {buyruq}")
        return False
    _boshlat(context.application, tur)
    return True


async def on_kochish_tasdiq(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _tasdiq(update, context, "kochish"):
        return
    _ishlarni_toxtat(context.application)
    conn = db()
    try:
        faol = conn.execute(
            "SELECT COUNT(*) FROM zikr_users WHERE active=1").fetchone()[0]
    finally:
        conn.close()
    log.info("Zikr: ko'chish boshlandi, eslatma va salovat ishlari to'xtatildi")
    await update.callback_query.edit_message_text(
        f"Yuborish boshlandi: {raqam(faol)} kishi, taxminan "
        f"{_daqiqa(faol)} daqiqa. Tugagach hisobot keladi.\n\n"
        "Bu botdagi zikr eslatmalari va juma salovati to'xtatildi.")


async def on_taklif_tasdiq(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _tasdiq(update, context, "taklif"):
        return
    await update.callback_query.edit_message_text(
        "Taklif yuborish boshlandi. Tugagach hisobot keladi.")


# ======================================================================
# RO'YXATGA OLISH
# ======================================================================
def register(app: Application):
    """bot.py dan chaqiriladi: zikr.register(app)"""
    init_db()
    app.add_handler(CommandHandler("zikr", cmd_zikr))
    app.add_handler(CommandHandler("zikr_off", cmd_zikr_off))
    app.add_handler(CommandHandler("zikr_elon", cmd_zikr_elon))
    app.add_handler(CommandHandler("zikr_sinov", cmd_zikr_sinov))
    app.add_handler(CommandHandler("zikr_yakun", cmd_zikr_yakun))
    app.add_handler(CommandHandler("salovat", cmd_salovat))
    app.add_handler(CommandHandler("salovat_matn", cmd_salovat_matn))
    app.add_handler(CommandHandler("zikr_export", cmd_zikr_export))
    app.add_handler(CommandHandler("zikr_kochish", cmd_zikr_kochish))
    app.add_handler(CommandHandler("zikr_hammaga", cmd_zikr_hammaga))
    # eski "zikr_ok" ham, yangi "zikr_ok|kun|vaqt" ham shu handlerga tushadi
    app.add_handler(CallbackQueryHandler(on_aytdim, pattern=r"^zikr_ok"))
    app.add_handler(CallbackQueryHandler(on_taklif, pattern=r"^zikr_taklif$"))
    app.add_handler(CallbackQueryHandler(on_salovat, pattern=r"^slv\|"))
    app.add_handler(CallbackQueryHandler(on_salovat_matn,
                                         pattern=r"^slvmatn\|"))
    app.add_handler(CallbackQueryHandler(on_kochish_tasdiq,
                                         pattern=r"^zkoch\|"))
    app.add_handler(CallbackQueryHandler(on_taklif_tasdiq,
                                         pattern=r"^ztak\|"))
    if TAKLIF_USUL == "inline":
        # Botdagi yagona inline funksiya — zikr taklifi.
        # BotFather: /setinline yoqilmagan bo'lsa tugma javob bermaydi.
        app.add_handler(InlineQueryHandler(on_inline))

    jq = getattr(app, "job_queue", None)
    if jq is None:
        log.warning("job_queue yo'q — zikr eslatmalari ishlamaydi.")
        return

    conn = db()
    try:
        holatlar = {tur: meta_get(conn, f"{tur}_holat") for tur in TARQATMA}
    finally:
        conn.close()
    # Yuborish o'rtasida qayta ishga tushgan bo'lsa — davom etadi
    for tur, holat in holatlar.items():
        if holat == "jarayonda":
            jq.run_once(_davom, when=30, data=tur, name=f"zikr_{tur}")
    kochish = holatlar["kochish"]
    if kochish is not None:
        # Obunachilar yangi botga ko'chgan — eslatma va salovat ishlari
        # qayta yoqilmaydi (aks holda ikki marta eslatma olishardi)
        log.info("Zikr: obunachilar @%s ga ko'chgan — eslatma va salovat "
                 "ishlari yoqilmadi (ko'chish: %s)", YANGI_BOT, kochish)
        return
    jq.run_daily(job_kunlik_reja, time=dtime(0, 5, tzinfo=TZ),
                 name="zikr_reja")
    jq.run_repeating(job_tekshir, interval=60, first=20, name="zikr_tekshir")
    jq.run_daily(job_salovat,
                 time=dtime(SALOVAT_SOAT, SALOVAT_DAQIQA, tzinfo=TZ),
                 name="zikr_salovat")
    log.info("Zikr moduli yoqildi (kuniga %d ta x %d takror, %02d:00-%02d:00, "
             "taklif: %s, juma salovati: %d ta %02d:%02d da)",
             PER_DAY, TAKROR, HOUR_FROM, HOUR_TO, TAKLIF_USUL,
             SALOVAT_SONI, SALOVAT_SOAT, SALOVAT_DAQIQA)
