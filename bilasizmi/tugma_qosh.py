# -*- coding: utf-8 -*-
"""
ESKI TARQATMAGA KEYIN TUGMA QO'SHISH (/tugma_qosh)

Eski tarqatmalarda xabar raqamlari saqlanmagan. Lekin botning shaxsiy
chatlardagi hamma xabarlari bitta umumiy sanoqda raqamlanadi, tarqatma esa
uid tartibida ketma-ket yuborilgan. Shuning uchun raqamlar ham o'sib boradi:
har bir odamning xabari oldingi odamnikidan sal keyin turadi (orada botning
boshqa yozishmalari bo'ladi). Shu tartib bo'yicha yurib, tugmani qo'yib
boramiz. Boshqa chatning raqamiga urinish xato qaytaradi, xolos.

Avval SINOV ta odamda tekshiriladi, admin tasdiqlasa davom etadi. Oxirida
topilganlar "yetgan" deb yoziladi va qolganlarga yuborish taklif qilinadi.
"""

import asyncio
import json
import logging
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter

import baza
import server
import tarqatma

log = logging.getLogger("bilasizmi")

SINOV = 20
OYNA = 40                # keyingi xabar oldingisidan odatda shuncha ichida
KETMA_KET = 8            # shuncha odam ketma-ket topilmasa — keng qidiruv
LANGAR_ODAM = 4          # keng qidiruv: shuncha odam bo'yicha birdaniga
BOSH_OYNA = 3000         # birinchi xabar manbadan ko'pi bilan shuncha keyin
UZILISH_OYNA = 600       # tarqatma sekinlashgan (RetryAfter) joydan o'tish uchun
ORALIQ = 0.03

_holat = {}              # tid -> {"royxat", "i", "raqam", "topildi", "manba"}


async def boshla(bot, manba):
    """manba — tarqatilgan xabarning admin chatidagi asli."""
    tugma = server.reklama_tugmasi()
    tid = await asyncio.to_thread(
        baza.tarqatma_yarat, manba.chat_id, manba.chat_id, manba.message_id, "",
        tugma.to_json(), "toxtadi")
    _holat[tid] = {"royxat": await asyncio.to_thread(baza.tarqatma_royxati),
                   "i": 0, "raqam": manba.message_id, "topildi": 0,
                   "manba": _belgi(manba)}
    xabar = await bot.send_message(manba.chat_id, "Yetgan xabarlar qidirilmoqda...",
                                   reply_markup=tarqatma.toxtat_tugmasi())
    tarqatma.ishga_tushir(_yur(bot, xabar, tid, SINOV))


async def davom(bot, xabar, tid):
    if tid not in _holat:
        return await tarqatma.tahrirla(
            xabar, "Bot qayta ishga tushgan. Xabarga reply qilib yana /tugma_qosh yozing.")
    tarqatma.ishga_tushir(_yur(bot, xabar, tid, None))


def _belgi(m):
    """Xabar aynan o'sha tarqatma nusxasi ekanini tanish uchun."""
    fayl = m.video or m.animation or m.document or (m.photo[-1] if m.photo else None)
    return (fayl.file_unique_id if fayl else None, m.caption or m.text or "")


async def _urin(bot, uid, raqam, tugma, belgi):
    """True — shu xabar, tugma qo'yildi; False — bu emas; None — odam bloklagan."""
    while True:
        try:
            m = await bot.edit_message_reply_markup(uid, raqam, reply_markup=tugma)
            return m.chat_id == uid and _belgi(m) == belgi
        except RetryAfter as e:
            await asyncio.sleep(tarqatma.kutish_vaqti(e))
        except Forbidden:
            return None
        except BadRequest as e:
            matn = str(e).lower()
            if "not modified" in matn:      # oldingi urinishda qo'yilgan
                return True
            return None if "chat not found" in matn else False
        except NetworkError as e:
            log.warning("Tugma qo'shish (%s): %s", uid, e)
            await asyncio.sleep(2)


async def _langar(bot, h, tugma, oyna):
    """Keng qidiruv: navbatdagi bir necha odamning birinchi topilgan xabari.
    Topilsa h["i"], h["raqam"] shu yerga suriladi. Qaytadi: uid yoki None."""
    odamlar = dict(enumerate(h["royxat"][h["i"]:h["i"] + LANGAR_ODAM], h["i"]))
    for raqam in range(h["raqam"] + 1, h["raqam"] + 1 + oyna):
        for i, uid in list(odamlar.items()):
            if tarqatma.toxtash_kerak():
                return None
            javob = await _urin(bot, uid, raqam, tugma, h["manba"])
            await asyncio.sleep(ORALIQ)
            if javob:
                h["i"], h["raqam"] = i, raqam
                return uid
            if javob is None:
                del odamlar[i]
        if not odamlar:
            return None
    return None


async def _keyingi(bot, h, tugma):
    """Navbatdagi odamlardan xabari topilgan birinchisi (uid) yoki None —
    tarqatma shu yergacha yetgan. Orada topilmaganlar "yetmagan" hisoblanadi."""
    if not h["topildi"]:
        return await _langar(bot, h, tugma, BOSH_OYNA)
    for i in range(h["i"], min(h["i"] + KETMA_KET, len(h["royxat"]))):
        uid = h["royxat"][i]
        for raqam in range(h["raqam"] + 1, h["raqam"] + 1 + OYNA):
            if tarqatma.toxtash_kerak():
                return None
            javob = await _urin(bot, uid, raqam, tugma, h["manba"])
            await asyncio.sleep(ORALIQ)
            if javob:
                h["i"], h["raqam"] = i, raqam
                return uid
            if javob is None:
                break
    return await _langar(bot, h, tugma, UZILISH_OYNA)


async def _yur(bot, xabar, tid, chegara):
    h = _holat[tid]
    t = await asyncio.to_thread(baza.tarqatma_ol, tid)
    tugma = InlineKeyboardMarkup.de_json(json.loads(t["tugma"]), bot)
    oxirgi, boshi = time.monotonic(), h["topildi"]
    while chegara is None or h["topildi"] - boshi < chegara:
        uid = await _keyingi(bot, h, tugma)
        if uid is None:
            break
        await asyncio.to_thread(baza.tarqatma_yetdi, tid, [(uid, h["raqam"])])
        h["topildi"] += 1
        h["i"] += 1
        if time.monotonic() - oxirgi > tarqatma.HOLAT_ORALIGI:
            oxirgi = time.monotonic()
            await tarqatma.tahrirla(xabar, f"Tugma qo'yildi: {h['topildi']} ta xabar",
                                    tarqatma.toxtat_tugmasi())
    else:
        uid = 0             # sinov chegarasi: hali tugamagan
    if uid is None and not tarqatma.toxtash_kerak():
        _holat.pop(tid, None)
        qolgan = len(await asyncio.to_thread(baza.tarqatma_qolgan, tid))
        if not h["topildi"]:
            return await tarqatma.tahrirla(xabar, "Yetgan xabarlar topilmadi, tugma qo'yilmadi.")
        return await tarqatma.tahrirla(
            xabar, f"Tugma qo'yildi: {h['topildi']} ta xabar.\n"
            f"Hali yetmaganlar: {qolgan} kishi. Ularga xabar tugmasi bilan yuborilsinmi?",
            tarqatma.davom_tugmasi(tid, "Ha, qolganlarga yuborish"))
    await tarqatma.tahrirla(
        xabar, f"Tugma qo'yildi: {h['topildi']} ta xabar "
        f"({h['i']} kishi tekshirildi).\nDavom etaymi?",
        InlineKeyboardMarkup([[InlineKeyboardButton(
            "Davom ettirish", callback_data=f"tq:{tid}")]]))
