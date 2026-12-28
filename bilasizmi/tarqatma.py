# -*- coding: utf-8 -*-
"""
TARQATMA — hammaga xabar yuborish (fonda, bot bu paytda ham javob beradi).

Kimga yetgani bazaga yozib boriladi (tarqatma_yetgan), shuning uchun
to'xtatilsa yoki bot qayta ishga tushsa, faqat QOLGANLARGA davom ettiriladi:
hech kimga ikki marta bormaydi. Bir vaqtda bitta tarqatma ketadi.

Yuborish ALOHIDA JARAYONDA ishlaydi (python tarqatma.py tid chat xabar):
o'z sikli va Telegram ulanishlari bor, shuning uchun Mini App va kartochka
yasash uni sekinlashtirmaydi. Bot jarayoni uni faqat ishga tushiradi va
to'xtatadi.
"""

import asyncio
import json
import logging
import os
import signal
import sys
import time

import httpx
from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter, TimedOut
from telegram.request import HTTPXRequest

import baza
import sozlama

log = logging.getLogger("bilasizmi")

BAND_MATNI = "Oldingi tarqatma hali tugamagan. To'xtatish: /toxtat"
ORALIQ = 0.05            # soniyasiga 20 ta xabar (Telegram chegarasi ~30)
PARALLEL = 40            # Telegram javobini kutmasdan shuncha xabar birga ketadi
HOLAT_ORALIGI = 15       # har necha soniyada holat xabari yangilanadi
HISOBOT_ORALIGI = 60     # har necha soniyada tezlik jurnalga yoziladi
YOZISH_ORALIGI = 1       # yetganlar bazaga to'plab, soniyada bir marta yoziladi

_ish = {"vazifa": None, "toxta": False, "pauza": 0}
_yetgan, _bloklagan = [], []     # hali bazaga yozilmaganlar: (uid, raqam) va uid
_olchov = {"soni": 0, "yuborish": 0.0, "baza": 0.0, "cheklov": 0, "kechikdi": 0}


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
    ishga_tushir(_jarayon(bot, xabar, tid))


async def davom(bot, xabar, tid):
    t = await asyncio.to_thread(baza.tarqatma_ol, tid)
    if not t or t["holat"] == "tugadi":
        return await tahrirla(xabar, "Bu tarqatma allaqachon tugagan.")
    await asyncio.to_thread(baza.tarqatma_holati, tid, "ketyapti")
    ishga_tushir(_jarayon(bot, xabar, tid))


async def _jarayon(bot, xabar, tid):
    """Yuboruvchi jarayonni ochadi, "To'xtatish" bosilsa unga aytadi."""
    kod = None
    try:
        jarayon = await asyncio.create_subprocess_exec(
            sys.executable, os.path.abspath(__file__),
            str(tid), str(xabar.chat_id), str(xabar.message_id))
        kutish, aytildi = asyncio.create_task(jarayon.wait()), False
        while not kutish.done():
            await asyncio.wait({kutish}, timeout=1)
            if _ish["toxta"] and not aytildi and not kutish.done():
                jarayon.send_signal(signal.SIGTERM)
                aytildi = True
        kod = kutish.result()
    except Exception as e:
        log.error("Tarqatma jarayoni ochilmadi: %s", e)
    if kod == 0:
        return
    # Hisobot bermay yopilgan: yetganlari bazada, davom ettirsa bo'ladi
    log.error("Tarqatma jarayoni uzildi (kod %s)", kod)
    await asyncio.to_thread(baza.tarqatma_holati, tid, "toxtadi")
    await tahrirla(xabar, "Tarqatma uzilib qoldi.", davom_tugmasi(tid))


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
            _olchov["cheklov"] += 1
            log.warning("Tarqatma: Telegram %.0f soniya kutishni so'radi", kutish_vaqti(e))
            _ish["pauza"] = max(_ish["pauza"], time.monotonic() + kutish_vaqti(e))
            await _pauza()
        except Forbidden:
            _bloklagan.append(uid)
            return 0
        except BadRequest as e:
            if "to copy not found" in str(e).lower():
                raise ManbaYoq from e
            log.warning("Tarqatma (%s): %s", uid, e)
            return 0
        except TimedOut as e:
            if isinstance(e.__cause__, (httpx.ConnectTimeout, httpx.PoolTimeout)):
                urinish += 1            # so'rov ketmagan: takrorlash xavfsiz
                await asyncio.sleep(2)
                continue
            _olchov["kechikdi"] += 1    # yetgan bo'lishi mumkin: takrorlamaymiz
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


async def _bazaga_yoz(tid):
    """To'planganlarni bitta tranzaksiyada yozadi. Baza band bo'lsa ular
    ro'yxatda qoladi va keyingi safar yoziladi. Qaytadi: hammasi yozildimi."""
    yetgan, bloklagan = _yetgan[:], _bloklagan[:]
    if not yetgan and not bloklagan:
        return True
    t = time.monotonic()
    try:
        await asyncio.to_thread(baza.tarqatma_yetdi, tid, yetgan, bloklagan)
    except Exception as e:
        log.warning("Tarqatma: bazaga yozilmadi, qayta urinamiz: %s", e)
        return False
    finally:
        _olchov["baza"] = max(_olchov["baza"], time.monotonic() - t)
    del _yetgan[:len(yetgan)], _bloklagan[:len(bloklagan)]
    return True


async def _yozib_tur(tid):
    while True:
        await asyncio.sleep(YOZISH_ORALIGI)
        await _bazaga_yoz(tid)


def _tezlik_yoz(otdi):
    n = max(_olchov["soni"], 1)
    log.info("Tarqatma tezligi: %.1f/s, Telegram javobi %.2f s, bazaga yozish ko'pi bilan %.2f s, "
             "cheklov %d, kechikdi %d", _olchov["soni"] / otdi, _olchov["yuborish"] / n,
             _olchov["baza"], _olchov["cheklov"], _olchov["kechikdi"])
    _olchov.update(soni=0, yuborish=0.0, baza=0.0, cheklov=0, kechikdi=0)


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
            t0 = time.monotonic()
            raqam = await _bittaga(bot, uid, t, tugma)
            t1 = time.monotonic()
            if raqam is None:
                tashlangan += 1
            else:
                _yetgan.append((uid, raqam))
            _olchov["soni"] += 1
            _olchov["yuborish"] += t1 - t0
        except ManbaYoq:
            sabab = "Tarqatilayotgan xabar o'chirilgan, yuborish to'xtadi."
        finally:
            navbat.release()

    def fonda(koro):
        ish = asyncio.create_task(koro)
        ishlar.add(ish)
        ish.add_done_callback(ishlar.discard)

    yozuvchi = asyncio.create_task(_yozib_tur(tid))
    hisobot = time.monotonic()
    for i, uid in enumerate(royxat):
        await navbat.acquire()
        await _pauza()
        if toxtash_kerak():
            sabab = sabab or "To'xtatildi."
        if sabab:
            break
        fonda(bitta(uid))
        if time.monotonic() - oxirgi > HOLAT_ORALIGI:
            oxirgi = time.monotonic()
            fonda(tahrirla(xabar, f"Yuborilmoqda: {i + 1} / {len(royxat)}", toxtat_tugmasi()))
        if (otdi := time.monotonic() - hisobot) > HISOBOT_ORALIGI:
            hisobot = time.monotonic()
            _tezlik_yoz(otdi)
        await asyncio.sleep(ORALIQ)
    await asyncio.gather(*ishlar, return_exceptions=True)
    # qolganlarini yozamiz (yarim yozilgani ikki marta yozilsa ham zarar yo'q)
    yozuvchi.cancel()
    await asyncio.gather(yozuvchi, return_exceptions=True)
    for _ in range(20):
        if await _bazaga_yoz(tid):
            break
        await asyncio.sleep(2)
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


# ======================================================================
# ALOHIDA JARAYON
# ======================================================================
class _Xabar:
    """Holat xabari (tahrirla uchun): bu jarayonda faqat raqami ma'lum."""

    def __init__(self, bot, chat_id, message_id):
        self.bot, self.chat_id, self.message_id = bot, chat_id, message_id

    async def edit_text(self, matn, reply_markup=None):
        await self.bot.edit_message_text(matn, self.chat_id, self.message_id,
                                         reply_markup=reply_markup)


async def _asosiy(tid, chat_id, message_id):
    def toxta():
        _ish["toxta"] = True

    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, toxta)
    ota = os.getppid()

    async def otani_kuzat():
        """Bot jarayoni o'chsa, yuborish ham to'xtaydi (ikkitalab ketmasin)."""
        while os.getppid() == ota:
            await asyncio.sleep(1)
        toxta()

    kuzatuv = asyncio.create_task(otani_kuzat())
    sorov = HTTPXRequest(connection_pool_size=PARALLEL + 10, connect_timeout=10,
                         read_timeout=30, write_timeout=10, pool_timeout=10)
    async with Bot(sozlama.TOKEN, request=sorov) as bot:
        await _yubor(bot, _Xabar(bot, chat_id, message_id), tid)
    kuzatuv.cancel()


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(_asosiy(*map(int, sys.argv[1:4])))
