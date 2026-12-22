# -*- coding: utf-8 -*-
"""
TARQATMA — hammaga xabar yuborish (fonda, bot bu paytda ham javob beradi).

Kimga yetgani bazaga yozib boriladi (tarqatma_yetgan), shuning uchun
to'xtatilsa yoki bot qayta ishga tushsa, faqat QOLGANLARGA davom ettiriladi:
hech kimga ikki marta bormaydi. Bir vaqtda bitta tarqatma ketadi.
"""

import asyncio
import json
import logging
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter, TimedOut

import baza

log = logging.getLogger("bilasizmi")

BAND_MATNI = "Oldingi tarqatma hali tugamagan. To'xtatish: /toxtat"
ORALIQ = 0.05            # soniyasiga 20 ta xabar (Telegram chegarasi ~30)
PARALLEL = 10            # Telegram javobini kutmasdan shuncha xabar birga ketadi
HOLAT_ORALIGI = 15       # har necha soniyada holat xabari yangilanadi

_ish = {"vazifa": None, "toxta": False, "pauza": 0}


class ManbaYoq(Exception):
    """Tarqatilayotgan xabar o'chirib yuborilgan."""


def band():
    return bool(_ish["vazifa"] and not _ish["vazifa"].done())


def toxtat():
    """Ketayotgan ishni to'xtatadi. False — hech narsa ketmayapti."""
    if not band():
        return False
    _ish["toxta"] = True
    return True


def toxtash_kerak():
    return _ish["toxta"]


def ishga_tushir(koro):
    _ish["toxta"], _ish["pauza"] = False, 0
    _ish["vazifa"] = asyncio.create_task(koro)


def toxtat_tugmasi():
    return InlineKeyboardMarkup([[InlineKeyboardButton("To'xtatish", callback_data="tt:")]])


def davom_tugmasi(tid, matn="Davom ettirish"):
    return InlineKeyboardMarkup([[InlineKeyboardButton(matn, callback_data=f"td:{tid}")]])


def kutish_vaqti(e):
    k = e.retry_after
    return (k.total_seconds() if hasattr(k, "total_seconds") else float(k)) + 1


async def tahrirla(xabar, matn, tugma=None):
    """Holat xabari — yangilanmasa ham ish to'xtamasin."""
    try:
        await xabar.edit_text(matn, reply_markup=tugma)
    except Exception as e:
        log.info("Holat xabari yangilanmadi: %s", e)


async def boshla(bot, xabar, matn, from_chat, msg_id, tugma):
    """xabar — tasdiq xabari: endi holat shu yerda ko'rinadi."""
    tid = await asyncio.to_thread(
        baza.tarqatma_yarat, xabar.chat_id, from_chat, msg_id, matn,
        tugma.to_json() if tugma else None)
    ishga_tushir(_yubor(bot, xabar, tid))


async def davom(bot, xabar, tid):
    t = await asyncio.to_thread(baza.tarqatma_ol, tid)
    if not t or t["holat"] == "tugadi":
        return await tahrirla(xabar, "Bu tarqatma allaqachon tugagan.")
    await asyncio.to_thread(baza.tarqatma_holati, tid, "ketyapti")
    ishga_tushir(_yubor(bot, xabar, tid))


async def _pauza():
    while (qoldi := _ish["pauza"] - time.monotonic()) > 0:
        await asyncio.sleep(qoldi)


async def _bittaga(bot, uid, t, tugma):
    """Qaytadi: xabar raqami, 0 — yetmadi, None — tarmoq xatosi (yozilmaydi,
    "Davom ettirish"da yana urinib ko'riladi)."""
    urinish = 0
    while urinish < 3:
        try:
            if t["msg_id"]:
                m = await bot.copy_message(uid, t["from_chat"], t["msg_id"],
                                           reply_markup=tugma)
            else:
                m = await bot.send_message(uid, t["matn"], reply_markup=tugma,
                                           disable_web_page_preview=True)
            return m.message_id
        except RetryAfter as e:         # hamma birga kutadi
            _ish["pauza"] = max(_ish["pauza"], time.monotonic() + kutish_vaqti(e))
            await _pauza()
        except Forbidden:
            await asyncio.to_thread(baza.bloklagan, uid)
            return 0
        except BadRequest as e:
            if "to copy not found" in str(e).lower():
                raise ManbaYoq from e
            log.warning("Tarqatma (%s): %s", uid, e)
            return 0
        except TimedOut as e:           # yetgan bo'lishi mumkin: takrorlamaymiz
            log.warning("Tarqatma (%s): %s", uid, e)
            return 0
        except NetworkError as e:
            log.warning("Tarqatma (%s), qayta urinish: %s", uid, e)
            urinish += 1
            await asyncio.sleep(2)
        except Exception as e:
            log.warning("Tarqatma (%s): %s", uid, e)
            return 0
    return None


async def _yubor(bot, xabar, tid):
    t = await asyncio.to_thread(baza.tarqatma_ol, tid)
    tugma = (InlineKeyboardMarkup.de_json(json.loads(t["tugma"]), bot)
             if t["tugma"] else None)
    royxat = await asyncio.to_thread(baza.tarqatma_qolgan, tid)
    await tahrirla(xabar, f"{len(royxat)} kishiga yuborilmoqda...", toxtat_tugmasi())
    oxirgi, sabab, tashlangan = time.monotonic(), "", 0
    navbat, ishlar = asyncio.Semaphore(PARALLEL), set()

    async def bitta(uid):
        nonlocal sabab, tashlangan
        try:
            raqam = await _bittaga(bot, uid, t, tugma)
            if raqam is None:
                tashlangan += 1
            else:
                await asyncio.to_thread(baza.tarqatma_yetdi, tid, uid, raqam)
        except ManbaYoq:
            sabab = "Tarqatilayotgan xabar o'chirilgan, yuborish to'xtadi."
        finally:
            navbat.release()

    for i, uid in enumerate(royxat):
        await navbat.acquire()
        await _pauza()
        if toxtash_kerak():
            sabab = sabab or "To'xtatildi."
        if sabab:
            break
        ish = asyncio.create_task(bitta(uid))
        ishlar.add(ish)
        ish.add_done_callback(ishlar.discard)
        if time.monotonic() - oxirgi > HOLAT_ORALIGI:
            oxirgi = time.monotonic()
            await tahrirla(xabar, f"Yuborilmoqda: {i + 1} / {len(royxat)}", toxtat_tugmasi())
        await asyncio.sleep(ORALIQ)
    await asyncio.gather(*ishlar, return_exceptions=True)
    if tashlangan and not sabab:
        sabab = f"Tarmoq xatosi sabab {tashlangan} kishiga yuborilmadi."
    yetdi, yetmadi = await asyncio.to_thread(baza.tarqatma_hisobi, tid)
    qolgan = len(await asyncio.to_thread(baza.tarqatma_qolgan, tid))
    await asyncio.to_thread(baza.tarqatma_holati, tid, "toxtadi" if sabab else "tugadi")
    await tahrirla(xabar, sabab or "Tarqatma tugadi.")
    hisob = f"Yetdi: {yetdi}\nYetmadi: {yetmadi}"
    if sabab:
        hisob = f"{sabab}\n{hisob}\nQolgan: {qolgan}"
    try:
        await bot.send_message(t["admin_chat"], hisob,
                               reply_markup=davom_tugmasi(tid) if sabab else None)
    except Exception as e:
        log.warning("Tarqatma hisoboti ketmadi: %s", e)


async def uzilganini_ayt(bot):
    """Bot ishga tushganda: yarim yo'lda uzilgan tarqatma bo'lsa, adminga."""
    for tid in await asyncio.to_thread(baza.tarqatma_uzilganlar):
        t = await asyncio.to_thread(baza.tarqatma_ol, tid)
        yetdi, _ = await asyncio.to_thread(baza.tarqatma_hisobi, tid)
        qolgan = len(await asyncio.to_thread(baza.tarqatma_qolgan, tid))
        try:
            await bot.send_message(
                t["admin_chat"], "Bot qayta ishga tushdi, tarqatma uzilib qoldi.\n"
                f"Yetdi: {yetdi}\nQolgan: {qolgan}", reply_markup=davom_tugmasi(tid))
        except Exception as e:
            log.warning("Uzilgan tarqatma xabari ketmadi: %s", e)
