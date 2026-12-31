# -*- coding: utf-8 -*-
"""
"MENI QANCHALIK BILASIZ?" — alohida bot
======================================
Botda bitta xizmat bor: o'z testingizni yaratasiz, do'stlaringiz uni
yechadi, kim sizni eng yaxshi bilishini ko'rasiz. Hamma narsa Mini App
ichida (index.html); chatda faqat kirish eshigi va bildirishnomalar.

TUZILISH
  bot.py       — Telegram: /start, havolalar, inline ulashish, admin buyruqlari
  server.py    — Mini App sahifasi va API (alohida jarayonda)
  olchov.py    — Telegram ulanishlari sozlamasi va tezlik jurnali
  baza.py      — SQLite; javoblar faqat serverda tekshiriladi
  savollar.py  — savollar banki
  kartalar.py  — ulashiladigan rasmlar
  zakovat.py   — kanal adminlari uchun viktorina: kanalga joylash, reyting
  gifkarta.py  — taklif kartasining GIF varianti
  eski.py      — @safarovblog_bot'dagi eski testlarni ko'chirish

Railway: bu papka ALOHIDA servis (Settings → Root Directory: bilasizmi),
o'z Volume'i bilan. Sozlamalar — sozlama.py tepasida.

ADMIN BUYRUQLARI (ADMIN_ID va QOSHIMCHA_ADMINLAR):
  /stats            — foydalanuvchilar, testlar, yechilganlar
  /reklama          — kanalga forward qilinadigan reklama kartochkasi
  /admin_reklama    — kanal adminlariga qaratilgan reklama kartochkasi
  /juftlar_reklama  — juftlar uchun reklama kartochkasi
  /oila_reklama     — oila va qarindoshlar uchun reklama kartochkasi
  /dost_reklama     — "do'stingizmi yoki podpischik?" reklama kartochkasi
                      (hamma uchun ishlaydi; inline: @bot yozilsa ham chiqadi)
  /xabar matn       — hammaga xabar (yoki biror xabarga reply qilib /xabar)
  /toxtat           — ketayotgan tarqatmani to'xtatish (keyin davom ettirsa bo'ladi)
  /tugma_qosh       — eski, tugmasiz ketgan tarqatmaga "Test tuzish" qo'shish
                      (o'sha xabarga reply qilib)
  /zaxira           — bazaning nusxasi fayl bo'lib keladi
  /memlar           — javob memlari soni. Mem qo'shish: botga stiker yoki
                      GIF yuboring va guruhini tugma bilan tanlang
  /import           — eski botdan olingan quizzes.json'ni shu buyruq bilan
                      caption qilib yuboring
"""

import asyncio
import json
import logging
import os
import tempfile
import weakref

from telegram import (BotCommand, BotCommandScopeChat, BotCommandScopeDefault,
                      InlineKeyboardButton, InlineKeyboardMarkup,
                      InlineQueryResultPhoto, MenuButtonWebApp, Update,
                      WebAppInfo)
from telegram.ext import (Application, BaseUpdateProcessor, CallbackQueryHandler,
                          ChatMemberHandler,
                          CommandHandler,
                          ContextTypes, InlineQueryHandler, MessageHandler,
                          filters)

import baza
import eski
import kanal
import gifkarta
import kartalar
import memlar
import olchov
import server
import sozlama
import tarqatma
import tugma_qosh
import zakovat

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                    level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bilasizmi")


# ======================================================================
# YORDAMCHILAR
# ======================================================================
def _admin(update):
    return update.effective_user is not None \
        and sozlama.admin_mi(update.effective_user.id)


def _ism(user):
    return (user.first_name or user.username or "Do'st").strip()


def _ilova_tugma(matn, yol=""):
    url = sozlama.webapp_url()
    if not url:
        return None
    return InlineKeyboardButton(matn, web_app=WebAppInfo(url + yol))


def _klaviatura(*qatorlar):
    qatorlar = [[t for t in q if t] for q in qatorlar]
    qatorlar = [q for q in qatorlar if q]
    return InlineKeyboardMarkup(qatorlar) if qatorlar else None


async def _baza(fn, *a):
    return await asyncio.to_thread(fn, *a)


XUSH = (
    "Salom, {ism}!\n\n"
    "Bu yerda savollarni siz tuzasiz, boshqalar javob beradi, kim ko'proq "
    "bilishini reyting ko'rsatadi.\n\n"
    "Do'stlik testi: yaqinlaringiz sizni qanchalik bilishini sinab ko'ring.\n"
    + ("Zakovat: kanalingizda istalgan mavzuda viktorina o'tkazing.\n\n"
       "Bo'limni tanlang:" if sozlama.ZAKOVAT_OCHIQ else
       "\nBoshlash uchun tugmani bosing:")
)


def _bolim_tugmalari():
    """Botning odamlarga ochiq bo'limlari (har biri alohida qator)."""
    qatorlar = [[_ilova_tugma("Do'stlik testi", "#yarat")]]
    if sozlama.ZAKOVAT_OCHIQ:
        qatorlar.append([_ilova_tugma("Zakovat", "#zakovat")])
    return qatorlar


# ======================================================================
# /start
# ======================================================================
async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    arg = context.args[0] if context.args else ""
    await _baza(baza.foydalanuvchi_yoz, user.id, _ism(user), user.username,
                arg or "start")
    if arg.startswith("q_"):
        await _test_taklifi(update, arg[2:].upper()[:16])
        return
    if arg == "yarat":
        await update.message.reply_text(
            f"Salom, {sozlama.ism_b(_ism(user))}! Testingizni tuzamiz: 10 ta savolga "
            "o'zingiz haqingizda javob berasiz, keyin do'stlaringizga yuborasiz.\n\n"
            "Boshlash uchun pastdagi tugmani bosing.",
            reply_markup=_klaviatura([_ilova_tugma("Test tuzishni boshlash", "#yarat")]))
        return
    if arg == "zakovat":
        await cmd_zakovat(update, context)
        return
    await _xush(update)


async def _xush(update):
    await update.message.reply_text(
        XUSH.format(ism=sozlama.ism_b(_ism(update.effective_user))),
        reply_markup=_klaviatura(
            *_bolim_tugmalari(),
            [_ilova_tugma("Mening testlarim", "#mening")]))


async def cmd_zakovat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not sozlama.zakovat_mumkin(update.effective_user.id):
        await _xush(update)
        return
    await update.message.reply_text(
        "Zakovat: kanalingiz uchun viktorina.\n\n"
        "1. Mavzuni tanlaysiz va savollarni o'zingiz yozasiz (kamida 5 ta)\n"
        "2. Zakovatni kanalingizga joylaysiz\n"
        "3. Obunachilar qatnashadi, reyting jonli yangilanadi",
        reply_markup=_klaviatura([_ilova_tugma("Zakovat tuzish", "#zakovat")]))


async def _zakovat_taklifi(update, test):
    """Kanaldagi "Qatnashish" tugmasidan kelgan odam."""
    kod = test["kod"]
    ur = await _baza(baza.urinish_ol, kod, update.effective_user.id)
    if ur and ur["tugadi"]:
        yozuv, izoh = "Natija va reyting", "Siz bu zakovatda qatnashgansiz."
    else:
        yozuv = "Boshlash"
        izoh = (f"{zakovat.sarlavha(test)}\n\n{len(test['savollar'])} ta savol, "
                "har biriga bitta javob. Natijangiz reytingga kiradi.")
    tugmalar = _klaviatura([_ilova_tugma(yozuv, f"#t/{kod}")])
    if await gifkarta.yubor(update.message, test, caption=izoh, reply_markup=tugmalar):
        return
    rasm = await asyncio.to_thread(server.taklif_rasmi, test)
    await update.message.reply_photo(rasm, caption=izoh, reply_markup=tugmalar)


async def _test_taklifi(update, kod):
    user = update.effective_user
    test = await _baza(baza.test_ol, kod)
    if not test or not test["faol"]:
        await update.message.reply_text(
            "Bu test topilmadi yoki muallif uni o'chirgan.\n\n"
            "O'zingiz test yaratib, do'stlaringizni sinab ko'ring!",
            reply_markup=_klaviatura([_ilova_tugma("Test tuzish", "#yarat")]))
        return
    if test["egasi"] == user.id:
        await update.message.reply_text(
            "Bu sizning testingiz. Natijalarni shu yerda ko'rasiz:",
            reply_markup=_klaviatura(
                [_ilova_tugma("Natijalar", f"#m/{kod}")]))
        return
    if zakovat.zakovatmi(test):
        return await _zakovat_taklifi(update, test)
    ur = await _baza(baza.urinish_ol, kod, user.id)
    if ur and ur["tugadi"]:
        tugma = _ilova_tugma("Natijamni ko'rish", f"#t/{kod}")
        izoh = "Siz bu testni yechgansiz — natijangiz va reyting shu yerda."
        if await gifkarta.yubor(update.message, test, caption=izoh,
                                reply_markup=_klaviatura([tugma])):
            await server.chaqiriq_yubor(update.get_bot(), user.id)
            return
        rasm = await asyncio.to_thread(kartalar.taklif_karta, test["ism"],
                                       sozlama.BOT_NOMI, len(test["savollar"]))
        await update.message.reply_photo(rasm, caption=izoh,
                                         reply_markup=_klaviatura([tugma]))
        await server.chaqiriq_yubor(update.get_bot(), user.id)
        return
    else:
        tugma = _ilova_tugma("Testni boshlash", f"#t/{kod}")
        ism = sozlama.ism_b(test["ism"])
        izoh = (f"{ism} sizni sinovga chaqirdi!\n\n"
                f"«{ism}ni qanchalik bilasiz?» — "
                f"{len(test['savollar'])} ta savol, bir daqiqa vaqt.")
    tugmalar = _klaviatura([tugma], [_ilova_tugma("O'z testimni tuzish", "#yarat")])
    if await gifkarta.yubor(update.message, test, caption=izoh,
                            reply_markup=tugmalar):
        return
    rasm = await asyncio.to_thread(kartalar.taklif_karta, test["ism"],
                                   sozlama.BOT_NOMI, len(test["savollar"]))
    await update.message.reply_photo(rasm, caption=izoh, reply_markup=tugmalar)


async def cmd_mening(update: Update, context: ContextTypes.DEFAULT_TYPE):
    testlar = await _baza(baza.mening_testlarim, update.effective_user.id)
    if not testlar:
        matn = "Hali test yaratmagansiz. Boshlaymizmi?"
    else:
        qatorlar = [f"• {'Zakovat: ' + sozlama.ism_b(t['ism']) if t['tur'] == 'zakovat' else t['kod']} — {t['oynadi']} kishi yechdi"
                    + (f", o'rtacha {t['ortacha']}" if t["ortacha"] is not None else "")
                    for t in testlar[:10]]
        matn = "Testlaringiz:\n\n" + "\n".join(qatorlar)
    await update.message.reply_text(matn, reply_markup=_klaviatura(
        [_ilova_tugma("Batafsil", "#mening")],
        [_ilova_tugma("Yangi test tuzish", "#yarat")]))


async def cmd_yordam(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Qanday ishlaydi?\n\n"
        "Do'stlik testi\n"
        "• 10 ta savolga o'zingiz haqingizda javob bering. Savolni "
        "almashtirish yoki o'zingiz yozish mumkin.\n"
        "• Tayyor testni do'stlaringizga yuboring. Kim yechsa, sizga xabar keladi.\n\n"
        + ("Zakovat\n"
           "• Mavzuni tanlang va savollarni o'zingiz yozing (kamida 5 ta).\n"
           "• Zakovatni kanalingizga joylang yoki istalgan chatga yuboring.\n\n"
           if sozlama.ZAKOVAT_OCHIQ else "")
        + "Har kim bir marta yechadi, reyting o'zi yangilanadi.",
        reply_markup=_klaviatura(*_bolim_tugmalari()))


# ======================================================================
# INLINE: "@bot" yozilsa — o'z testingizni istalgan chatga yuborish
# ======================================================================
async def on_inline(update: Update, context: ContextTypes.DEFAULT_TYPE):
    iq = update.inline_query
    soz = (iq.query or "").strip()
    kodlar = []
    if soz.lower().startswith("q_"):
        kodlar = [soz[2:].upper()[:16]]
    else:
        kodlar = [t["kod"] for t in (await _baza(baza.mening_testlarim, iq.from_user.id))[:5]]
    natijalar = []
    asos = sozlama.webapp_url()
    if asos and not soz.lower().startswith("q_"):
        # kanal adminlari uchun: "@bot" yozib, reklama kartochkasini joylash
        rasm = f"{asos}karta/reklama.jpg"
        natijalar.append(InlineQueryResultPhoto(
            id="reklama", photo_url=rasm, thumbnail_url=rasm,
            title="Reklama: yaqinlaringiz sizni qanchalik biladi?",
            caption=server.REKLAMA_MATN, reply_markup=server.reklama_tugmasi()))
    for kod in kodlar:
        test = await _baza(baza.test_ol, kod)
        if not test or not test["faol"] or not asos:
            continue
        rasm = f"{asos}karta/t/{kod}.jpg"
        umumiy = dict(
            title=f"{sozlama.ism_b(test['ism'])}ni qanchalik bilasiz?",
            caption=f"{sozlama.ism_b(test['ism'])}ni qanchalik bilasiz?\n"
                    f"{len(test['savollar'])} ta savol — sinab ko'ring!\n\n"
                    "Yechib bo'lgach, o'zingiz ham test tuzing: do'stlaringiz sizni qanchalik bilishini sinab ko'ring!",
            reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton("Testni yechish", url=sozlama.test_havolasi(kod))],
                [InlineKeyboardButton("O'z testimni tuzish",
                                      url=f"https://t.me/{sozlama.BOT_NOMI}?start=yarat")]]))
        if zakovat.zakovatmi(test):
            umumiy = dict(title=zakovat.sarlavha(test), caption=zakovat.matn(test),
                          reply_markup=zakovat.tugma(test))
        # birinchi test uchun GIF'ni ozgina kutamiz, qolganlari tayyor bo'lsa
        if await gifkarta.kut(test, 4 if kod == kodlar[0] else 0.01):
            natijalar.append(gifkarta.inline_natija(
                f"g_{kod}", test, asos + gifkarta.manzil(test), rasm, **umumiy))
        else:
            natijalar.append(InlineQueryResultPhoto(
                id=f"t_{kod}", photo_url=rasm, thumbnail_url=rasm, **umumiy))
    try:
        await iq.answer(natijalar, cache_time=30, is_personal=True)
    except Exception as e:
        log.warning("Inline javob ketmadi: %s", e)


# ======================================================================
# ADMIN
# ======================================================================
_kutish = {}    # "xabar": tasdiq kutayotgan tarqatma


# Reklama kartochkalari: (rasm yasovchi, matn) — buyruq va tugmalar uchun
def _reklamalar():
    return {
        "umumiy": ("Umumiy", kartalar.reklama_karta, server.REKLAMA_MATN),
        "admin": ("Kanal adminlari", kartalar.admin_reklama_karta, server.ADMIN_REKLAMA_MATN),
        "juftlar": ("Juftlar", kartalar.juftlar_karta, server.JUFTLAR_REKLAMA_MATN),
        "oila": ("Oila", kartalar.oila_karta, server.OILA_REKLAMA_MATN),
        "dost": ("Do'st yoki podpischik", kartalar.dost_karta, server.DOST_REKLAMA_MATN),
    }


async def _reklama_yubor(bot, chat_id, tur, admin):
    """Kartochkani yuboradi. Adminga ostidan "Hammaga yuborish" tugmasi ham
    keladi: shunda tarqatmani yozmasdan, faqat bosib boshlash mumkin."""
    _, yasovchi, matn = _reklamalar()[tur]
    rasm = await asyncio.to_thread(yasovchi, sozlama.BOT_NOMI)
    xabar = await bot.send_photo(chat_id, rasm, caption=matn,
                                 reply_markup=server.reklama_tugmasi())
    if admin:
        await bot.send_message(
            chat_id, "Admin: yuqoridagi kartochkani barcha bot foydalanuvchilariga "
            "yuborish uchun tugmani bosing (avval soni ko'rsatilib, tasdiq so'raladi).",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(
                "Hammaga yuborish", callback_data=f"rx:{xabar.message_id}")]]))


async def cmd_reklama(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Kanalga joylash uchun reklama kartochkasi: shu xabarni kanalga
    forward qilsa bo'ladi (tugmasi bilan ketadi)."""
    await _reklama_yubor(context.bot, update.effective_chat.id, "umumiy", _admin(update))


async def cmd_admin_reklama(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Kanal adminlariga qaratilgan reklama kartochkasi."""
    await _reklama_yubor(context.bot, update.effective_chat.id, "admin", _admin(update))


async def cmd_juftlar_reklama(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Juftlar uchun reklama kartochkasi."""
    await _reklama_yubor(context.bot, update.effective_chat.id, "juftlar", _admin(update))


async def cmd_oila_reklama(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Oila va qarindoshlar uchun reklama kartochkasi."""
    await _reklama_yubor(context.bot, update.effective_chat.id, "oila", _admin(update))


async def cmd_dost_reklama(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Do'st yoki podpischik reklama kartochkasi."""
    await _reklama_yubor(context.bot, update.effective_chat.id, "dost", _admin(update))


def _reklama_paneli():
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        f"Reklama: {nom}", callback_data=f"rk:{tur}")]
        for tur, (nom, _, _) in _reklamalar().items()])


async def on_reklama_tugma(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """rk:<tur> — kartochkani chiqarish; rx:<msg_id> — hammaga yuborishni
    tasdiqlashga tayyorlash (faqat admin)."""
    q = update.callback_query
    if not sozlama.admin_mi(q.from_user.id):
        return await q.answer()
    await q.answer()
    tur, _, qiymat = q.data.partition(":")
    if tur == "rk":
        if qiymat in _reklamalar():
            await _reklama_yubor(context.bot, q.message.chat_id, qiymat, True)
        return
    try:
        msg_id = int(qiymat)
    except ValueError:
        return
    if tarqatma.band():
        await q.message.reply_text(tarqatma.BAND_MATNI)
        return
    royxat = await _baza(baza.tarqatma_royxati)
    _kutish.pop("korinish", None)       # eski /xabar paneli bunga tegmasin
    _kutish["xabar"] = {"matn": "", "from_chat": q.message.chat_id,
                        "msg_id": msg_id, "tugma": server.reklama_tugmasi()}
    await q.edit_message_text(
        f"Kartochka {len(royxat)} kishiga yuboriladi (botni bloklaganlar "
        "hisobga olinmagan). «Test tuzish» tugmasi ham birga ketadi.\n\nYuboraymi?",
        reply_markup=InlineKeyboardMarkup([[
            InlineKeyboardButton("Ha, yuborish", callback_data="xb:ha"),
            InlineKeyboardButton("Bekor qilish", callback_data="xb:yoq")]]))


async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin(update):
        return
    s = await _baza(baza.statistika)
    ortacha = s["ortacha_ball"] if s["ortacha_ball"] is not None else "—"
    await update.message.reply_text(
        "Statistika (faqat shu bot)\n\n"
        "Foydalanuvchilar\n"
        f"Jami: {s['foydalanuvchi']}\n"
        f"Yangi: 24 soatda +{s['foydalanuvchi_24s']}, 7 kunda +{s['foydalanuvchi_7k']}\n"
        f"24 soatda faol: {s['faol_24s']}\n"
        f"Botni bloklagan: {s['bloklagan']}\n\n"
        "Testlar\n"
        f"Jami: {s['test']}\n"
        f"Yangi: 24 soatda +{s['test_24s']}, 7 kunda +{s['test_7k']}\n"
        f"O'z testini tuzgan odamlar: {s['test_tuzgan']}\n\n"
        "Yechishlar\n"
        f"Jami: {s['yechilgan']}\n"
        f"Yangi: 24 soatda +{s['yechilgan_24s']}, 7 kunda +{s['yechilgan_7k']}\n"
        f"Kamida bitta test yechgan odamlar: {s['yechgan_odam']}\n"
        f"O'rtacha ball: {ortacha}\n\n"
        "Zakovat\n"
        f"Tuzilgan: {s['zakovat']}, 24 soatda +{s['zakovat_24s']}\n"
        f"Qatnashishlar: {s['zakovat_yechilgan']}\n\n"
        f"Eski botdan ko'chirilgan {s['eski_test']} test va {s['eski_natija']} natija "
        "bu raqamlarga kirmagan.",
        reply_markup=_reklama_paneli())


def _xabar_paneli(tanlov=False, hamkorlik=False):
    """Tarqatmani tasdiqlash tugmalari. tanlov — xabarning o'z tugmasi yo'q,
    qaysi tugma bilan ketishini admin tanlaydi."""
    tugmalar = [[InlineKeyboardButton("Ha, yuborish", callback_data="xb:ha")]]
    if tanlov:
        if hamkorlik:
            tugmalar.append([InlineKeyboardButton(
                "Tugmani almashtirish: Test tuzish", callback_data="xb:test")])
        elif server.hamkorlik_tugmasi():
            tugmalar.append([InlineKeyboardButton(
                "Tugmani almashtirish: Hamkorlik", callback_data="xb:hamkorlik")])
        tugmalar.append([InlineKeyboardButton("Tugmasiz yuborish",
                                              callback_data="xb:tugmasiz")])
    tugmalar.append([InlineKeyboardButton("Bekor qilish", callback_data="xb:yoq")])
    return InlineKeyboardMarkup(tugmalar)


async def _tugma_almashtir(bot, q, hamkorlik):
    """Hali yuborilmaydi: ko'rinishdagi tugma ham, ketadigani ham almashadi."""
    kutish, korinish = _kutish.get("xabar"), _kutish.get("korinish")
    if not kutish or not korinish or korinish["panel"] != q.message.message_id:
        return await q.edit_message_text(
            "Bu tasdiq eskirgan. Qaytadan /xabar yozing.")
    tugma = server.hamkorlik_tugmasi() if hamkorlik else server.reklama_tugmasi()
    if not tugma or tugma == kutish["tugma"]:
        return
    await bot.edit_message_reply_markup(q.message.chat_id, korinish["msg_id"],
                                        reply_markup=tugma)
    kutish["tugma"] = tugma
    await q.edit_message_reply_markup(_xabar_paneli(True, hamkorlik))


async def cmd_xabar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Hammaga xabar. Matn bilan: /xabar Salom!  Yoki istalgan xabarga
    (rasm, video ham) reply qilib: /xabar"""
    if not _admin(update):
        return
    if tarqatma.band():
        await update.message.reply_text(tarqatma.BAND_MATNI)
        return
    reply = update.message.reply_to_message
    matn = (update.message.text or "").partition(" ")[2].strip()
    if not reply and not matn:
        await update.message.reply_text(
            "Shunday yozing:  /xabar matn\n"
            "Yoki rasm/video xabarga reply qilib /xabar yozing.")
        return
    kutish = {"matn": matn, "from_chat": None, "msg_id": None, "tugma": None}
    korinish, boshi = None, "Bu xabar"
    if reply:
        # tugmasiz xabarga (masalan, qo'lda yuborilgan video) "Test tuzish"
        # qo'shiladi (panelda hamkorlik tugmasiga almashtirsa bo'ladi); odamlarga boradigan ko'rinishi avval adminga chiqadi
        kutish.update(from_chat=reply.chat_id, msg_id=reply.message_id,
                      tugma=reply.reply_markup or server.reklama_tugmasi())
        korinish = await context.bot.copy_message(
            update.effective_chat.id, reply.chat_id, reply.message_id,
            reply_markup=kutish["tugma"])
        boshi = "Odamlarga aynan yuqoridagidek ko'rinadi. Xabar"
    royxat = await _baza(baza.tarqatma_royxati)
    _kutish["xabar"] = kutish
    panel = await update.message.reply_text(
        f"{boshi} {len(royxat)} kishiga yuboriladi (botni bloklaganlar "
        "hisobga olinmagan).\n\nYuboraymi?",
        reply_markup=_xabar_paneli(bool(reply and not reply.reply_markup)))
    _kutish["korinish"] = korinish and {"msg_id": korinish.message_id,
                                        "panel": panel.message_id}


async def on_xabar_tasdiq(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not sozlama.admin_mi(q.from_user.id):
        return await q.answer()
    await q.answer()
    if q.data in ("xb:hamkorlik", "xb:test"):
        return await _tugma_almashtir(context.bot, q, q.data == "xb:hamkorlik")
    kutish = _kutish.pop("xabar", None)
    if q.data == "xb:yoq":
        return await q.edit_message_text("Tarqatma bekor qilindi.")
    if not kutish:
        return await q.edit_message_text(
            "Tasdiqlanadigan xabar topilmadi. Qaytadan /xabar yozing.")
    if tarqatma.band():
        return await q.edit_message_text(tarqatma.BAND_MATNI)
    if q.data == "xb:tugmasiz":
        kutish["tugma"] = None
    await tarqatma.boshla(context.bot, q.message, **kutish)


async def cmd_toxtat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ketayotgan tarqatmani to'xtatish."""
    if _admin(update) and not tarqatma.toxtat():
        await update.message.reply_text("Hozir hech qanday tarqatma ketmayapti.")


async def on_tarqatma_tugma(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """tt: — to'xtatish; td:<id> — qolganlariga davom ettirish."""
    q = update.callback_query
    if not sozlama.admin_mi(q.from_user.id):
        return await q.answer()
    if q.data.startswith("tt:"):
        return await q.answer("To'xtatilmoqda..." if tarqatma.toxtat()
                              else "Tarqatma ketmayapti.")
    if tarqatma.band():
        return await q.answer(tarqatma.BAND_MATNI, show_alert=True)
    await q.answer()
    await tarqatma.davom(context.bot, q.message, int(q.data[3:]))


async def cmd_tugma_qosh(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Eski (kimga yetgani saqlanmagan) tarqatmaga keyin tugma qo'shish:
    tarqatilgan xabarga reply qilib /tugma_qosh"""
    if not _admin(update):
        return
    reply = update.message.reply_to_message
    if not reply:
        return await update.message.reply_text(
            "Tarqatilgan xabarga reply qilib /tugma_qosh yozing.")
    if tarqatma.band():
        return await update.message.reply_text(tarqatma.BAND_MATNI)
    await tugma_qosh.boshla(context.bot, reply)


async def on_tugma_qosh(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """tq:<id> — sinovdan keyin davom ettirish."""
    q = update.callback_query
    if not sozlama.admin_mi(q.from_user.id):
        return await q.answer()
    if tarqatma.band():
        return await q.answer(tarqatma.BAND_MATNI, show_alert=True)
    await q.answer()
    await tugma_qosh.davom(context.bot, q.message, int(q.data[3:]))


async def cmd_zaxira(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin(update):
        return
    papka = tempfile.mkdtemp(prefix="zaxira_")
    yol = os.path.join(papka, "bilasizmi.db")
    try:
        await _baza(baza.zaxira_nusxa, yol)
        with open(yol, "rb") as f:
            await update.message.reply_document(f, filename="bilasizmi.db",
                                                caption="Baza nusxasi")
    finally:
        try:
            os.remove(yol)
            os.rmdir(papka)
        except OSError:
            pass


async def on_import(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Eski botning quizzes.json fayli, caption: /import"""
    if not _admin(update):
        return
    hujjat = update.message.document
    if (update.message.caption or "").strip().split()[0:1] != ["/import"]:
        return
    if hujjat.file_size and hujjat.file_size > 20 * 1024 * 1024:
        await update.message.reply_text("Fayl juda katta.")
        return
    fayl = await hujjat.get_file()
    try:
        data = json.loads(bytes(await fayl.download_as_bytearray()).decode("utf-8"))
        natija = await _baza(eski.eski_import, data)
    except baza.Xato as e:
        await update.message.reply_text(e.matn)
        return
    except (ValueError, UnicodeDecodeError):
        await update.message.reply_text(
            "Fayl o'qilmadi: bu eski botning quizzes.json fayli emas yoki u buzilgan.")
        return
    except Exception as e:
        log.exception("Import xatosi")
        await update.message.reply_text(f"Fayl o'qilmadi: {e}")
        return
    await update.message.reply_text(
        "Ko'chirildi\n\n"
        f"Testlar: {natija['testlar']}\n"
        f"Natijalar: {natija['urinishlar']}\n"
        f"Oldin ko'chgan: {natija['bor_edi']}\n"
        f"Buzuq yozuvlar: {natija['buzuq']}")


async def cmd_import(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if _admin(update):
        await update.message.reply_text(
            "Eski botdagi quizzes.json faylini shu chatga yuboring va "
            "faylning izohiga (caption) /import deb yozing.")


# ======================================================================
# ISHGA TUSHIRISH
# ======================================================================
class FoydalanuvchiNavbati(BaseUpdateProcessor):
    """Turli foydalanuvchilar PARALLEL, bitta foydalanuvchi — KETMA-KET."""

    def __init__(self, max_concurrent_updates=128):
        super().__init__(max_concurrent_updates)
        self._qulflar = weakref.WeakValueDictionary()

    async def do_process_update(self, update, coroutine):
        user = update.effective_user if isinstance(update, Update) else None
        if user is None:
            await coroutine
            return
        qulf = self._qulflar.get(user.id)
        if qulf is None:
            qulf = asyncio.Lock()
            self._qulflar[user.id] = qulf
        async with qulf:
            await coroutine

    async def initialize(self):
        pass

    async def shutdown(self):
        pass


BUYRUQLAR = [
    BotCommand("start", "Bosh sahifa"),
    *([BotCommand("zakovat", "Kanal uchun zakovat")] if sozlama.ZAKOVAT_OCHIQ else []),
    BotCommand("mening", "Mening testlarim"),
    BotCommand("yordam", "Qanday ishlaydi?"),
]
ADMIN_BUYRUQLAR = BUYRUQLAR + [
    BotCommand("stats", "Statistika"),
    BotCommand("reklama", "Kanal uchun reklama kartochkasi"),
    BotCommand("admin_reklama", "Kanal adminlari uchun reklama"),
    BotCommand("juftlar_reklama", "Juftlar uchun reklama"),
    BotCommand("oila_reklama", "Oila va qarindoshlar uchun reklama"),
    BotCommand("dost_reklama", "Do'st yoki podpischik reklamasi"),
    BotCommand("kanallar", "Majburiy kanallar"),
    BotCommand("memlar", "Javob memlari va stikerlar"),
    BotCommand("xabar", "Hammaga xabar"),
    BotCommand("toxtat", "Tarqatmani to'xtatish"),
    BotCommand("zaxira", "Baza nusxasi"),
    BotCommand("import", "Eski testlarni ko'chirish"),
]


_fonda = []      # server va o'lchov: bot to'xtaganda birga to'xtaydi


async def post_shutdown(app: Application):
    for ish in _fonda:
        ish.cancel()
    await asyncio.gather(*_fonda, return_exceptions=True)


async def post_init(app: Application):
    await asyncio.to_thread(baza.init)
    men = await app.bot.get_me()
    sozlama.BOT_NOMI = men.username
    _fonda.append(asyncio.create_task(server.boqish(men.username)))
    _fonda.append(asyncio.create_task(olchov.kuzat(
        "bot", lambda: f"navbatda {app.update_queue.qsize()} ta xabar")))
    memlar.fonda_yengillat()
    url = sozlama.webapp_url()
    try:
        if url:
            await app.bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp("Ochish", WebAppInfo(url)))
        await app.bot.set_my_commands(BUYRUQLAR, scope=BotCommandScopeDefault())
        for aid in sozlama.ADMINLAR:
            try:
                await app.bot.set_my_commands(
                    ADMIN_BUYRUQLAR, scope=BotCommandScopeChat(aid))
            except Exception as e:  # admin botni hali ochmagan bo'lishi mumkin
                log.warning("Admin %s menyusi o'rnatilmadi: %s", aid, e)
    except Exception as e:
        log.warning("Menyu/buyruqlar o'rnatilmadi: %s", e)
    await _kanallarni_tekshir(app, men.id)
    await tarqatma.uzilganini_ayt(app.bot)
    if not url:
        log.error("WEBAPP_URL ham, RAILWAY_PUBLIC_DOMAIN ham yo'q — "
                  "Mini App ochilmaydi. Railway'da domen yarating.")
    log.info("@%s ishga tushdi. Mini App: %s", men.username, url or "-")


# ======================================================================
# MAJBURIY KANALLAR (admin) — test tuzishdan oldin
# ======================================================================
KANAL_QOSHISH_YORDAMI = (
    "Qo'shish:\n"
    "1. Botni kanalga ADMIN qiling (alohida huquq shart emas; yopiq kanal "
    "bo'lsa — «Havola orqali taklif qilish»).\n"
    "2. /kanal_qosh @kanal — yoki kanaldan istalgan postni shu yerga forward qiling."
)


async def cmd_kanallar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin(update):
        return
    await _kanallar_royxati(update.effective_message)


async def _kanallar_royxati(xabar, tahrir=False):
    royxat = await _baza(baza.kanallar)
    if royxat:
        matn = ("Majburiy kanallar — test tuzish uchun "
                "shularga obuna so'raladi:\n\n"
                + "\n".join(f"• {k['nomi']} — {k['havola']}" for k in royxat)
                + "\n\nO'chirish uchun pastdagi tugmani bosing.\n\n" + KANAL_QOSHISH_YORDAMI)
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(f"O'chirish: {k['nomi']}",
                                                         callback_data=f"kch:{k['chat_id']}")]
                                   for k in royxat])
    else:
        matn = ("Majburiy kanal yo'q — hozir obuna so'ralmaydi.\n\n"
                + KANAL_QOSHISH_YORDAMI)
        kb = None
    if tahrir:
        await xabar.edit_text(matn, reply_markup=kb, disable_web_page_preview=True)
    else:
        await xabar.reply_text(matn, reply_markup=kb, disable_web_page_preview=True)


async def _majburiy_qosh(xabar, bot, ref):
    try:
        k = await kanal.kanal_malumoti(bot, ref)
    except baza.Xato as e:
        await xabar.reply_text(e.matn)
        return
    await _baza(baza.kanal_qosh, k["chat_id"], k["username"], k["nomi"], k["havola"])
    await xabar.reply_text(
        f"«{k['nomi']}» majburiy kanallarga qo'shildi.\n"
        "Endi test tuzish uchun shu kanalga obuna so'raladi.\n\n"
        "Ro'yxat: /kanallar")


async def cmd_kanal_qosh(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin(update):
        return
    ref = kanal.ref_ajrat(" ".join(context.args))
    if not ref:
        await update.message.reply_text("Shunday yozing:  /kanal_qosh @kanal\n\n"
                                        + KANAL_QOSHISH_YORDAMI)
        return
    await _majburiy_qosh(update.message, context.bot, ref)


async def on_kanal_tugma(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """kch:<id> — majburiy kanalni o'chirish; kfw:o:<id> — qo'shish."""
    q = update.callback_query
    if not sozlama.admin_mi(q.from_user.id):
        return await q.answer()
    qism = q.data.split(":")
    try:
        chat_id = int(qism[-1])
    except ValueError:
        return await q.answer()
    if qism[0] == "kch":
        await _baza(baza.kanal_ochir, chat_id)
        await q.answer("O'chirildi")
        return await _kanallar_royxati(q.message, tahrir=True)
    await q.answer()
    await _majburiy_qosh(q.message, context.bot, chat_id)


async def on_forward(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Kanaldan forward qilingan post (faqat admin): majburiy kanal qilish."""
    chat = kanal.forward_kanali(update.message)
    if chat is None or not _admin(update):
        return
    await update.message.reply_text(
        f"«{chat.title}» — majburiy obuna kanali qilinsinmi?",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("Majburiy obuna kanali qilish",
                                  callback_data=f"kfw:o:{chat.id}")]]))


async def _kanallarni_tekshir(app, bot_id):
    """Ishga tushganda: bot har bir majburiy kanalda admin ekanini tekshiradi."""
    muammolar = []
    for k in await _baza(baza.kanallar):
        try:
            a = await app.bot.get_chat_member(k["chat_id"], bot_id)
            if a.status in kanal.ADMINLAR:
                continue
            muammolar.append(f"• {k['nomi']}: bot admin emas")
        except Exception as e:
            muammolar.append(f"• {k['nomi']}: {e}")
    if muammolar and sozlama.ADMIN_ID:
        log.error("Majburiy kanallar: %s", muammolar)
        try:
            await app.bot.send_message(
                sozlama.ADMIN_ID,
                "Bu kanallarda obunani tekshirib bo'lmaydi (bot admin emas). "
                "Ular uchun obuna so'ralmayapti:\n\n" + "\n".join(muammolar)
                + "\n\nRo'yxat: /kanallar")
        except Exception:
            pass


async def on_xato(update, context: ContextTypes.DEFAULT_TYPE):
    log.error("Xatolik: %s", context.error, exc_info=context.error)


# ======================================================================
# MEMLAR (admin): botga stiker yoki GIF yuboriladi, guruhi tugma bilan
# tanlanadi (to'g'ri javob / xato javob / yaxshi natija 9-10)
# ======================================================================
MEM_YORDAM = ("Mem qo'shish: botga stiker yoki GIF yuboring, keyin tugma bilan "
              "qayerda chiqishini tanlang. Video bo'lsa, izohiga /mem deb yozing.\n\n"
              "Xuddi shu stikerni qayta yuborsangiz, guruhini almashtirish yoki "
              "o'chirish mumkin.")


def _mem_tugmalar(fid, hozir=None):
    qator = [InlineKeyboardButton(("* " if hozir == t else "") + memlar.TUR_NOMI[t],
                                  callback_data=f"mm:{t}:{fid}")
             for t in memlar.TURLAR]
    pastki = [InlineKeyboardButton("O'chirish", callback_data=f"mm:och:{fid}")] if hozir \
        else [InlineKeyboardButton("Bekor", callback_data=f"mm:yoq:{fid}")]
    return InlineKeyboardMarkup([qator[:2], qator[2:] + pastki])


def _memlar_menyu(n):
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        f"{memlar.TUR_NOMI[t]} ({n[t]} ta)", callback_data=f"mv:n:{t}:0")]
        for t in memlar.TURLAR])


async def cmd_memlar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin(update):
        return
    n = await asyncio.to_thread(memlar.sonlar)
    await update.message.reply_text(
        "Memlar. Guruhni bosing: memlar birma-bir chiqadi, keraksizini o'chirish "
        "yoki boshqa guruhga o'tkazish mumkin.\n\n" + MEM_YORDAM,
        reply_markup=_memlar_menyu(n))


def _mem_korish_tugmalar(tur, i, n, key):
    qator = [InlineKeyboardButton("<", callback_data=f"mv:n:{tur}:{(i - 1) % n}"),
             InlineKeyboardButton(f"{i + 1} / {n}", callback_data="mv:x"),
             InlineKeyboardButton(">", callback_data=f"mv:n:{tur}:{(i + 1) % n}")]
    kochir = [InlineKeyboardButton("-> " + memlar.TUR_NOMI[t], callback_data=f"mv:k:{t}:{key}")
              for t in memlar.TURLAR if t != tur]
    return InlineKeyboardMarkup([
        qator,
        [InlineKeyboardButton("O'chirish", callback_data=f"mv:o:{tur}:{key}")],
        kochir,
        [InlineKeyboardButton("Guruhlar", callback_data="mv:m")],
    ])


async def _mem_korsat(bot, chat_id, tur, i, oldingi=""):
    """Guruhdagi i-memni (stiker yoki GIF) tugmalari bilan yuboradi."""
    els = await asyncio.to_thread(memlar.elementlar, tur)
    nomi = memlar.TUR_NOMI[tur]
    if not els:
        n = await asyncio.to_thread(memlar.sonlar)
        return await bot.send_message(chat_id, (oldingi + "\n\n" if oldingi else "")
                                      + f"{nomi}: bu guruhda mem qolmadi.",
                                      reply_markup=_memlar_menyu(n))
    i %= len(els)
    e = els[i]
    tugmalar = _mem_korish_tugmalar(tur, i, len(els), e["key"])
    izoh = (oldingi + "\n" if oldingi else "") + f"{nomi}: {i + 1} / {len(els)}"
    with open(e["fayl"], "rb") as f:
        if e["k"] == "stiker":
            return await bot.send_sticker(chat_id, f, reply_markup=tugmalar)
        if e["k"] == "rasm":
            return await bot.send_photo(chat_id, f, caption=izoh, reply_markup=tugmalar)
        return await bot.send_animation(chat_id, f, caption=izoh, reply_markup=tugmalar)


async def on_mem_korish(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """mv:n:<tur>:<i> — ko'rish; mv:o:<tur>:<key> — o'chirish;
    mv:k:<yangi_tur>:<key> — boshqa guruhga o'tkazish; mv:m — guruhlar."""
    q = update.callback_query
    if not sozlama.admin_mi(q.from_user.id):
        return await q.answer()
    qism = q.data.split(":", 3)
    amal = qism[1]
    if amal == "x":
        return await q.answer()
    chat_id = q.message.chat_id
    mem_xabari = bool(q.message.sticker or q.message.animation or q.message.photo)

    async def eskisini_ochir():
        if mem_xabari:
            try:
                await q.message.delete()
            except Exception:
                pass

    if amal == "m":
        await q.answer()
        await eskisini_ochir()
        n = await asyncio.to_thread(memlar.sonlar)
        return await context.bot.send_message(chat_id, "Qaysi guruhni ko'ramiz?",
                                              reply_markup=_memlar_menyu(n))
    if len(qism) < 4 or qism[2] not in memlar.TURLAR:
        return await q.answer()
    tur, qiymat = qism[2], qism[3]
    if amal == "n":
        await q.answer()
        await eskisini_ochir()
        try:
            i = int(qiymat)
        except ValueError:
            i = 0
        return await _mem_korsat(context.bot, chat_id, tur, i)
    if amal not in ("o", "k"):
        return await q.answer()
    eski_tur = await asyncio.to_thread(memlar.qayerda, qiymat)
    if eski_tur is None:
        await q.answer("Bu mem allaqachon yo'q.")
        await eskisini_ochir()
        return await _mem_korsat(context.bot, chat_id, tur if amal == "o" else memlar.TURLAR[0], 0)
    keys = [e["key"] for e in await asyncio.to_thread(memlar.elementlar, eski_tur)]
    i = keys.index(qiymat) if qiymat in keys else 0
    if amal == "o":
        await asyncio.to_thread(memlar.ochir, qiymat)
        izoh = "O'chirildi."
    else:
        await asyncio.to_thread(memlar.kochir, qiymat, tur)
        izoh = f"O'tkazildi: {memlar.TUR_NOMI[tur]}."
    await q.answer(izoh)
    await eskisini_ochir()
    # o'sha guruhning keyingi memi (ro'yxat bittaga qisqardi, shuning uchun o'sha indeks)
    await _mem_korsat(context.bot, chat_id, eski_tur, i, oldingi=izoh)


async def on_mem_fayl(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin botga stiker/GIF (yoki /mem izohli video) yubordi."""
    if not _admin(update):
        return
    msg = update.message
    m = memlar.xabardan(msg)
    if m is None:
        return
    if isinstance(m, str):
        return await msg.reply_text(m)
    context.bot_data.setdefault("mem_kutish", {})[m["id"]] = m
    hozir = await asyncio.to_thread(memlar.qayerda, m["id"])
    matn = (f"Bu mem hozir: {memlar.TUR_NOMI[hozir]}. Almashtirish yoki o'chirish:"
            if hozir else "Bu mem qayerda chiqsin?")
    await msg.reply_text(matn, reply_markup=_mem_tugmalar(m["id"], hozir))


async def on_mem_tugma(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """mm:<togri|xato|zor|och|yoq>:<file_unique_id>"""
    q = update.callback_query
    if not sozlama.admin_mi(q.from_user.id):
        return await q.answer()
    _, amal, fid = q.data.split(":", 2)
    kutish = context.bot_data.setdefault("mem_kutish", {})
    if amal == "yoq":
        kutish.pop(fid, None)
        await q.answer()
        return await q.message.edit_text("Bekor qilindi.")
    if amal == "och":
        ok = await asyncio.to_thread(memlar.ochir, fid)
        await q.answer()
        return await q.message.edit_text("O'chirildi." if ok else "Bu mem allaqachon yo'q.")
    if amal not in memlar.TURLAR:
        return await q.answer()
    m = kutish.get(fid)
    if m is None:
        if await asyncio.to_thread(memlar.qayerda, fid) is None:
            await q.answer()
            return await q.message.edit_text("Bot qayta ishga tushgan. Memni yana bir marta yuboring.")
        m = {"id": fid}   # fayl allaqachon diskda: faqat guruhi almashadi
    await q.answer("Saqlanmoqda...")
    try:
        await memlar.qosh(context.bot, m, amal)
    except Exception as e:
        log.warning("Mem saqlanmadi (%s): %s", fid, e)
        return await q.message.edit_text(f"Saqlanmadi: {e}")
    n = await asyncio.to_thread(memlar.sonlar)
    await q.message.edit_text(f"Qo'shildi: {memlar.TUR_NOMI[amal]} (jami {n[amal]} ta).",
                              reply_markup=_mem_tugmalar(fid, amal))


def main():
    if not sozlama.TOKEN:
        raise SystemExit("BOT_TOKEN berilmagan (Railway → Variables).")
    app = (Application.builder().token(sozlama.TOKEN)
           .concurrent_updates(FoydalanuvchiNavbati())
           .request(olchov.sorov())
           .post_init(post_init).post_shutdown(post_shutdown).build())
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("mening", cmd_mening))
    app.add_handler(CommandHandler("zakovat", cmd_zakovat))
    app.add_handler(ChatMemberHandler(zakovat.on_azolik, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CommandHandler("yordam", cmd_yordam))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("reklama", cmd_reklama))
    app.add_handler(CommandHandler("admin_reklama", cmd_admin_reklama))
    app.add_handler(CommandHandler("juftlar_reklama", cmd_juftlar_reklama))
    app.add_handler(CommandHandler("oila_reklama", cmd_oila_reklama))
    app.add_handler(CommandHandler("dost_reklama", cmd_dost_reklama))
    app.add_handler(CommandHandler("xabar", cmd_xabar))
    app.add_handler(CommandHandler("toxtat", cmd_toxtat))
    app.add_handler(CommandHandler("tugma_qosh", cmd_tugma_qosh))
    app.add_handler(CommandHandler("zaxira", cmd_zaxira))
    app.add_handler(CommandHandler("import", cmd_import))
    app.add_handler(MessageHandler(filters.Document.ALL & filters.CaptionRegex(r"^/import"),
                                   on_import))
    app.add_handler(CommandHandler("kanallar", cmd_kanallar))
    app.add_handler(CommandHandler("kanal_qosh", cmd_kanal_qosh))
    app.add_handler(CommandHandler("memlar", cmd_memlar))
    app.add_handler(CallbackQueryHandler(on_mem_tugma, pattern=r"^mm:"))
    app.add_handler(CallbackQueryHandler(on_mem_korish, pattern=r"^mv:"))
    app.add_handler(MessageHandler(
        filters.ChatType.PRIVATE & (filters.Sticker.ALL | filters.ANIMATION
                                    | (filters.VIDEO & filters.CaptionRegex(r"^/mem"))),
        on_mem_fayl))
    app.add_handler(CallbackQueryHandler(on_kanal_tugma, pattern=r"^(kch|kfw):"))
    app.add_handler(CallbackQueryHandler(on_xabar_tasdiq, pattern=r"^xb:"))
    app.add_handler(CallbackQueryHandler(on_tarqatma_tugma, pattern=r"^(tt:|td:\d+$)"))
    app.add_handler(CallbackQueryHandler(on_tugma_qosh, pattern=r"^tq:\d+$"))
    app.add_handler(CallbackQueryHandler(on_reklama_tugma, pattern=r"^(rk|rx):"))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.FORWARDED, on_forward))
    app.add_handler(InlineQueryHandler(on_inline))
    app.add_error_handler(on_xato)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=False)


if __name__ == "__main__":
    main()
