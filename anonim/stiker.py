# -*- coding: utf-8 -*-
"""
STIKERLAR — bot muhim joylarda bitta stiker yuboradi:

  salom      — /start bosilganda
  yuborildi  — anonim savol yuborilganda
  javob      — savolga birinchi javob kelganda
  kanal      — kanal ulanganda

Qaysi stiker chiqishi:
  1. Admin /stiker bilan tanlagan bo'lsa — o'sha.
  2. Aks holda STIKER_TOPLAM'dagi to'plamdan mos emojili stiker olinadi.
  3. To'plam topilmasa — stiker yuborilmaydi (bot baribir ishlayveradi).
"""

import asyncio
import logging

import baza
import sozlama

log = logging.getLogger(__name__)

JOYLAR = {
    # joy: (admin uchun nomi, to'plamdan qidiriladigan emojilar)
    "salom": ("Salomlashuv (/start)", ["👋", "😊", "🤗", "😃"]),
    "yuborildi": ("Savol yuborilganda", ["👍", "✅", "😎", "🤫", "✉️"]),
    "javob": ("Javob kelganda", ["🎉", "🥳", "😍", "❤️", "🔥"]),
    "kanal": ("Kanal ulanganda", ["🚀", "🎉", "💪", "👏", "👍"]),
}

_kesh = {}          # joy -> file_id


def _tanla(toplam, emojilar, band):
    for e in emojilar:
        for s in toplam.stickers:
            if s.emoji and e in s.emoji and s.file_id not in band:
                return s.file_id
    return None


async def yukla(bot):
    """Ishga tushganda: admin tanlaganlar + standart to'plamdan to'ldirish."""
    _kesh.clear()
    _kesh.update(await asyncio.to_thread(baza.stikerlar))
    yetishmaydi = [j for j in JOYLAR if j not in _kesh]
    for nom in sozlama.STIKER_TOPLAM:
        if not yetishmaydi:
            break
        try:
            toplam = await bot.get_sticker_set(nom)
        except Exception as e:
            log.warning("Stiker to'plami '%s' olinmadi: %s", nom, e)
            continue
        band = set(_kesh.values())
        for joy in list(yetishmaydi):
            fid = _tanla(toplam, JOYLAR[joy][1], band)
            if fid:
                _kesh[joy] = fid
                band.add(fid)
                yetishmaydi.remove(joy)
    log.info("Stikerlar: %s", ", ".join(_kesh) or "yo'q")


async def saqla(bot, joy, file_id):
    await asyncio.to_thread(baza.stiker_saqla, joy, file_id)
    await yukla(bot)


def bor(joy):
    return joy in _kesh


async def yubor(bot, chat_id, joy, **kw):
    fid = _kesh.get(joy)
    if not fid:
        return None
    try:
        return await bot.send_sticker(chat_id, fid, **kw)
    except Exception as e:
        log.info("Stiker (%s) yuborilmadi: %s", joy, e)
        return None
