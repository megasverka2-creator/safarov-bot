# -*- coding: utf-8 -*-
"""
OLCHOV — Telegram so'rovlari sozlamasi va tezlik jurnali.

Bot va Mini App serveri alohida jarayonlarda ishlaydi, har birining o'z
Telegram ulanishlari bor (sorov()). Har daqiqada jurnalga bitta qator
yoziladi: Telegram necha soniyada javob berdi, nechtasi kechikdi, asyncio
halqasi qancha ushlanib qoldi. Bot sekinlashsa, sababi shu qatordan ko'rinadi.
"""

import asyncio
import logging
import time
from collections import Counter

import httpx
from telegram.request import HTTPXRequest

log = logging.getLogger("olchov")

ORALIQ = 60              # har necha soniyada jurnalga yoziladi
HALQA_QADAMI = 0.5

_holat = {"soni": 0, "jami": 0.0, "eng_kop": 0.0, "eng_sekin": "-", "ochiq": 0,
          "halqa": 0.0}
_xatolar = Counter()


class _Sorov(HTTPXRequest):
    async def do_request(self, url, method, *a, **kw):
        # url ichida token bor: jurnalga faqat metod nomi chiqadi
        nom, t = url.rsplit("/", 1)[-1], time.monotonic()
        _holat["ochiq"] += 1
        try:
            return await super().do_request(url, method, *a, **kw)
        except Exception as e:
            _xatolar[type(e.__cause__ or e).__name__] += 1
            raise
        finally:
            otdi = time.monotonic() - t
            _holat["ochiq"] -= 1
            _holat["soni"] += 1
            _holat["jami"] += otdi
            if otdi > _holat["eng_kop"]:
                _holat["eng_kop"], _holat["eng_sekin"] = otdi, nom


def sorov():
    """Telegram mijozi: ulanishlar uzoqroq ochiq turadi (har safar qayta
    ulanmaslik uchun) va kutish vaqti sekin javobga yetadi."""
    return _Sorov(
        connection_pool_size=256, connect_timeout=10, read_timeout=15,
        write_timeout=15, pool_timeout=10,
        httpx_kwargs={"limits": httpx.Limits(
            max_connections=256, max_keepalive_connections=256, keepalive_expiry=30)})


async def kuzat(nomi, qoshimcha=None):
    """Fonda ishlaydi. qoshimcha() — qatorga qo'shiladigan matn."""
    oxirgi = time.monotonic()
    while True:
        t = time.monotonic()
        await asyncio.sleep(HALQA_QADAMI)
        hozir = time.monotonic()
        _holat["halqa"] = max(_holat["halqa"], hozir - t - HALQA_QADAMI)
        if hozir - oxirgi < ORALIQ:
            continue
        oxirgi = hozir
        log.info("Tezlik (%s): Telegram %d ta, o'rtacha %.2f s, eng ko'p %.1f s (%s), "
                 "ochiq %d, xatolar %s; halqa %.2f s%s", nomi, _holat["soni"],
                 _holat["jami"] / max(_holat["soni"], 1), _holat["eng_kop"],
                 _holat["eng_sekin"], _holat["ochiq"], dict(_xatolar) or "yo'q",
                 _holat["halqa"], "; " + qoshimcha() if qoshimcha else "")
        _holat.update(soni=0, jami=0.0, eng_kop=0.0, eng_sekin="-", halqa=0.0)
        _xatolar.clear()
