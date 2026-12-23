# -*- coding: utf-8 -*-
"""
ZAKOVAT — kanal adminlari uchun viktorina
=========================================
Admin mavzu va savollarni o'zi yozadi (5-30 ta), kanaliga joylaydi,
obunachilar o'ynaydi va umumiy reyting ochiladi.

Zakovat ham `testlar` jadvalida turadi (tur='zakovat', `ism` — mavzu nomi):
javob tekshirish, "bir marta yechish" va reyting do'stlik testi bilan bitta.
Bu faylda faqat zakovatga xos qismi bor: matnlar, kanalga joylash va post
tugmasidagi qatnashchilar sonini yangilab turish.

KANAL QANDAY ULANADI
  * Mini App'dagi "Kanal ulash" tugmasi Telegram'ning kanal tanlash oynasini
    ochadi; bot admin qilingach, on_azolik kanalni eslab qoladi.
  * Bot allaqachon admin bo'lsa — @kanal deb yozish kifoya.
Har joylashda so'ragan odam ham, bot ham o'sha kanalda admin ekani QAYTADAN
tekshiriladi.
"""

import asyncio
import logging

from telegram import Chat, InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from telegram.error import BadRequest, Forbidden

import baza
import gifkarta
import kanal
import kartalar
import sozlama

log = logging.getLogger(__name__)

YANGILASH_SEK = 15              # post tugmasi bundan tez-tez tahrirlanmaydi
_kutayotgan = {}                # kod -> asyncio.Task
# Kanalda minglab odam o'ynashi mumkin: egasiga har biri emas, shular aytiladi
YOPIQ = "Bu bo'lim hozircha yopiq."
XABAR_SONLARI = {1, 10, 50, 100, 250, 500, 1000, 2500, 5000, 10000}


def zakovatmi(test):
    return test.get("tur") == "zakovat"


def sarlavha(test):
    return f"{sozlama.ism_b(test['ism'])}: zakovat"


def matn(test):
    return (f"{sarlavha(test)}\n\n"
            f"{len(test['savollar'])} ta savol. Qatnashing va reytingda o'rin oling!")


def tugma(test, soni=0):
    yozuv = f"Qatnashish · {soni}" if soni else "Qatnashish"
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        yozuv, url=sozlama.test_havolasi(test["kod"]))]])


async def _baza(fn, *a):
    return await asyncio.to_thread(fn, *a)


async def _tekshir(bot, ref, uid):
    """Kanal bor, bot unda post joylay oladi, so'ragan odam ham admin.
    Qaytadi: Chat. Aks holda baza.Xato."""
    try:
        chat = await bot.get_chat(ref)
    except (BadRequest, Forbidden):
        raise baza.Xato("topilmadi", "Kanal topilmadi. Nomini tekshiring yoki "
                                     "«Kanal ulash» tugmasidan foydalaning.")
    if chat.type != Chat.CHANNEL:
        raise baza.Xato("turi", "Bu kanal emas.")
    # Avval odamni tekshiramiz: begona kanaldagi bot holati oshkor bo'lmasin
    if not await kanal.adminmi(bot, chat.id, uid):
        raise baza.Xato("admin_emas", "Bot bu kanalda admin emas yoki siz uning admini "
                                      "emassiz. Avval botni kanalga admin qiling.")
    try:
        men = await bot.get_chat_member(chat.id, bot.id)
    except (BadRequest, Forbidden):
        men = None
    if men is None or men.status not in kanal.ADMINLAR \
            or not getattr(men, "can_post_messages", False):
        raise baza.Xato("post_huquqi",
                        "Botga shu kanalda «Xabar joylash» huquqini bering.")
    return chat


async def joyla(bot, kod, uid, ref):
    """Zakovatni kanalga joylaydi. Qaytadi: post havolasi."""
    if not sozlama.zakovat_mumkin(uid):
        raise baza.Xato("yopiq", YOPIQ)
    test = await _baza(baza.test_ol, kod)
    if not test or not test["faol"] or not zakovatmi(test) or test["egasi"] != uid:
        raise baza.Xato("topilmadi", "Zakovat topilmadi.")
    chat = await _tekshir(bot, ref, uid)
    await _baza(baza.zkanal_yoz, uid, chat.id, chat.username, chat.title)
    _, _, soni = await _baza(baza.reyting, kod, 1)
    yozuv = dict(caption=matn(test), reply_markup=tugma(test, soni))
    try:
        post = await gifkarta.joyla(bot, chat.id, test, **yozuv)
        if post is None:
            rasm = await asyncio.to_thread(kartalar.zakovat_karta, test["ism"],
                                           sozlama.BOT_NOMI, len(test["savollar"]))
            post = await bot.send_photo(chat.id, rasm, **yozuv)
    except (BadRequest, Forbidden) as e:
        log.warning("Zakovat %s kanalga joylanmadi (%s): %s", kod, chat.id, e)
        raise baza.Xato("joylanmadi", "Kanalga joylab bo'lmadi. Botning "
                                      "«Xabar joylash» huquqini tekshiring.")
    await _baza(baza.zpost_yoz, kod, chat.id, post.message_id)
    return kanal.post_havolasi(chat.id, chat.username, post.message_id)


# ======================================================================
# POST TUGMASIDAGI SON
# ======================================================================
def yangilash(bot, kod):
    """Kimdir yechib bo'ldi. Tahrirlar to'planib, YANGILASH_SEK da bir ketadi."""
    if bot is not None and kod not in _kutayotgan:
        _kutayotgan[kod] = asyncio.create_task(_yangila(bot, kod))


async def _yangila(bot, kod):
    try:
        await asyncio.sleep(YANGILASH_SEK)
    finally:
        # shundan keyin yechganlar yangi tahrirni boshlaydi: hech kim qolib ketmaydi
        _kutayotgan.pop(kod, None)
    postlar = await _baza(baza.zpostlar, kod)
    if not postlar:
        return
    test = await _baza(baza.test_ol, kod)
    _, _, soni = await _baza(baza.reyting, kod, 1)
    for chat_id, msg_id in postlar:
        try:
            await bot.edit_message_reply_markup(chat_id, msg_id,
                                                reply_markup=tugma(test, soni))
        except (BadRequest, Forbidden) as e:
            if "not modified" in str(e).lower():
                continue
            log.info("Zakovat posti endi yangilanmaydi (%s/%s): %s", chat_id, msg_id, e)
            await _baza(baza.zpost_ochir, chat_id, msg_id)
        except Exception as e:      # tarmoq, chegara: keyingi yechishda yangilanadi
            log.warning("Zakovat posti yangilanmadi (%s/%s): %s", chat_id, msg_id, e)


# ======================================================================
# KANAL ULASH
# ======================================================================
def ulash_havolasi():
    """Telegram'ning "botni kanalga qo'shish" oynasi, kerakli huquq bilan."""
    return f"https://t.me/{sozlama.BOT_NOMI}?startchannel&admin=post_messages"


async def on_azolik(update, context):
    """Bot kanalga admin qilindi yoki chiqarildi (my_chat_member)."""
    u = update.my_chat_member
    if u.chat.type != Chat.CHANNEL:
        return
    if u.new_chat_member.status not in kanal.ADMINLAR:
        await _baza(baza.zkanal_ochir, u.chat.id)
        return
    if u.old_chat_member.status in kanal.ADMINLAR:
        return
    await _baza(baza.zkanal_yoz, u.from_user.id, u.chat.id, u.chat.username, u.chat.title)
    url = sozlama.webapp_url()
    if not url or not sozlama.zakovat_mumkin(u.from_user.id):
        return
    try:
        await context.bot.send_message(
            u.from_user.id,
            f"«{u.chat.title}» kanali ulandi. Endi zakovatingizni unga joylashingiz mumkin.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(
                "Zakovat bo'limi", web_app=WebAppInfo(url + "#zakovat"))]]))
    except (BadRequest, Forbidden) as e:
        log.info("Kanal ulangani aytilmadi (%s): %s", u.from_user.id, e)
