# -*- coding: utf-8 -*-
"""
SERVER — Mini App (index.html), uning API'si va ulashish rasmlari.

ALOHIDA JARAYONDA ishlaydi (python server.py): bot.py uni boqish() bilan
ochadi va o'chib qolsa qayta ishga tushiradi. O'z asyncio halqasi va Telegram
ulanishlari bor, shuning uchun Mini App'dagi yuklama botning javoblarini
sekinlashtirmaydi. Baza ishlari asyncio.to_thread orqali.
bot.py bu moduldagi matn va rasm yordamchilarini ham ishlatadi.

XAVFSIZLIK
  * Har /api/ so'rovida Telegram initData imzosi tekshiriladi (bot tokeni
    bilan HMAC) — foydalanuvchi ID'sini soxtalashtirib bo'lmaydi.
  * To'g'ri javoblar mijozga oldindan berilmaydi (baza.javob_ber).
  * Har foydalanuvchiga so'rov chegarasi.
  * Natija rasmi manzilida imzo bor — birovning natijasini taxmin qilib
    ochib bo'lmaydi. Taklif rasmi ochiq: u baribir do'stlarga yuboriladi.
"""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import signal
import sys
import time
import uuid
from collections import OrderedDict, defaultdict, deque
from urllib.parse import parse_qsl, quote

from aiohttp import web
from telegram import (Bot, InlineKeyboardButton, InlineKeyboardMarkup,
                      InlineQueryResultPhoto, WebAppInfo)
from telegram.error import BadRequest, Forbidden, NetworkError, TimedOut

import baza
import gifkarta
import kanal
import kartalar
import memlar
import olchov
import sozlama
import zakovat
from savollar import SAVOL_SONI, bank_json

log = logging.getLogger("server")

ILDIZ = os.path.dirname(os.path.abspath(__file__))
INDEX = os.path.join(ILDIZ, "index.html")

_app = None            # _Ilova: .bot shu jarayonning Telegram mijozi
SEKIN_SONIYA = 3       # shundan uzoq so'rovlar jurnalga yoziladi
_http = {"soni": 0, "sekin": 0, "eng_kop": 0.0, "gif": 0}


# ======================================================================
# IMZO
# ======================================================================
def initdata_tekshir(init_data):
    """Telegram Mini App imzosi. Qaytadi: (user dict, start_param) yoki None."""
    if not init_data or not sozlama.TOKEN:
        return None
    try:
        juftlar = dict(parse_qsl(init_data, keep_blank_values=True))
    except Exception:
        return None
    imzo = juftlar.pop("hash", None)
    if not imzo:
        return None
    satr = "\n".join(f"{k}={juftlar[k]}" for k in sorted(juftlar))
    maxfiy = hmac.new(b"WebAppData", sozlama.TOKEN.encode(), hashlib.sha256).digest()
    kutilgan = hmac.new(maxfiy, satr.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(kutilgan, imzo):
        return None
    try:
        if time.time() - int(juftlar.get("auth_date", "0")) > sozlama.IMZO_MUDDATI:
            return None
        user = json.loads(juftlar.get("user") or "{}")
    except Exception:
        return None
    if not user.get("id"):
        return None
    return user, juftlar.get("start_param", "")


def _kim(request):
    natija = initdata_tekshir(request.headers.get("X-Init-Data", ""))
    return natija[0] if natija else None


def _ism(user):
    return (user.get("first_name") or user.get("username") or "Do'st").strip()


def _karta_imzo(kod, uid):
    xom = f"natija:{kod}:{uid}".encode()
    return hmac.new(sozlama.TOKEN.encode(), xom, hashlib.sha256).hexdigest()[:20]


def _javob(data, status=200):
    return web.json_response(data, status=status,
                             dumps=lambda d: json.dumps(d, ensure_ascii=False))


def _xato(matn, status=400, kod="xato"):
    return _javob({"xato": matn, "kod": kod}, status)


# ======================================================================
# SO'ROV CHEGARASI (xotirada, har foydalanuvchiga)
# ======================================================================
_sorovlar = defaultdict(deque)
CHEGARALAR = {          # tur: (necha, soniya)
    "umumiy": (240, 60),
    "yarat": (8, 60),
    "javob": (60, 60),
    "ulash": (20, 60),
    "joyla": (6, 60),
}


def _chegara_ok(uid, tur):
    necha, oyna = CHEGARALAR[tur]
    q = _sorovlar[(uid, tur)]
    hozir = time.monotonic()
    while q and hozir - q[0] > oyna:
        q.popleft()
    if len(q) >= necha:
        return False
    q.append(hozir)
    return True


def _eskilarni_tozala():
    """Bir daqiqadan beri so'rov yubormaganlarni unutamiz (daqiqada bir
    marta, har so'rovda emas: ro'yxat katta bo'lsa halqani ushlab qolardi)."""
    hozir = time.monotonic()
    for (uid, tur), q in list(_sorovlar.items()):
        if not q or hozir - q[-1] > CHEGARALAR[tur][1]:
            del _sorovlar[(uid, tur)]
    for lugat in (_obuna_kesh, _obuna_vaqti):
        for k in [k for k, v in lugat.items() if v < hozir]:
            del lugat[k]


def _sekin():
    return _xato("Juda tez! Bir oz kutib, qayta urinib ko'ring.", 429, "chegara")


# ======================================================================
# YORDAMCHI
# ======================================================================
async def _baza(fn, *a, **kw):
    return await asyncio.to_thread(fn, *a, **kw)


def _ochiq_url(yol):
    """Telegram serveri yuklab oladigan to'liq manzil (rasmlar uchun)."""
    asos = sozlama.webapp_url()
    return asos + yol.lstrip("/") if asos else ""


async def _natija_bloki(test, uid, egasimi):
    """Natija sahifasi uchun: reyting, ko'rib chiqish, ball."""
    limit = 200 if egasimi else 10
    royxat, orin, jami = await _baza(baza.reyting, test["kod"], limit, uid)
    blok = {
        "reyting": [{"ism": r["ism"], "ball": r["ball"], "men": r["uid"] == uid}
                    for r in royxat],
        "oynadi": jami,
        "jami": len(test["savollar"]),
    }
    if egasimi:
        balllar = [r["ball"] for r in royxat]
        blok["ortacha"] = round(sum(balllar) / len(balllar), 1) if balllar else None
        return blok
    ur = await _baza(baza.urinish_ol, test["kod"], uid)
    if not ur or not ur["tugadi"]:
        return None
    blok.update({
        "ball": ur["ball"], "orin": orin,
        "baho": baza.baho(ur["ball"], len(test["savollar"]), test["tur"]),
        "karta": f"karta/n/{test['kod']}/{uid}/{_karta_imzo(test['kod'], uid)}.jpg",
    })
    # To'g'ri javoblar natija sahifasida ko'rsatilmaydi: yechgan odam ularni
    # boshqalarga tarqatib yubormasligi uchun. Faqat reyting va ball.
    return blok


# ======================================================================
# MAJBURIY KANALLAR — test TUZISHdan oldin (yechish uchun shart emas)
# Kanallarni admin botning o'zida boshqaradi: /kanallar, /kanal_qosh
# ======================================================================
OBUNA_KESH_SEK = 600            # obuna bo'lganni 10 daqiqa qayta so'ramaymiz
OBUNA_YANGI_SEK = 60            # "yangila" bo'lsa ham shu ichida qayta so'ramaymiz
OBUNA_KUTISH_SEK = 10           # Telegram javobini ko'pi bilan shuncha kutamiz
KANAL_KESH_SEK = 15             # kanallarni bot jarayoni o'zgartiradi
_obuna_kesh = {}                # (uid, chat_id) -> muddat (faqat obunachilar)
_obuna_vaqti = {}               # shu kesh, lekin "yangila" uchun qisqa muddat
_kanal_kesh = {"royxat": None, "muddat": 0}
_ogohlantirilgan = set()        # xatosi adminga aytilgan kanallar
AZO_HOLATLARI = ("member", "administrator", "creator")


async def kanallar():
    if _kanal_kesh["muddat"] < time.monotonic():
        _kanal_kesh["muddat"] = time.monotonic() + KANAL_KESH_SEK
        yangi = await _baza(baza.kanallar)
        if yangi != _kanal_kesh["royxat"]:
            _obuna_kesh.clear()
            _obuna_vaqti.clear()
            _ogohlantirilgan.clear()
        _kanal_kesh["royxat"] = yangi
    return _kanal_kesh["royxat"] or []


async def _adminni_ogohlantir(k, xato):
    if k["chat_id"] in _ogohlantirilgan or _app is None or not sozlama.ADMIN_ID:
        return
    _ogohlantirilgan.add(k["chat_id"])
    try:
        await _app.bot.send_message(
            sozlama.ADMIN_ID,
            f"«{k['nomi']}» kanaliga obunani tekshirib bo'lmadi: {xato}\n\n"
            "Bot shu kanalda ADMIN ekanini tekshiring. Ungacha bu kanal "
            "uchun obuna so'ralmaydi. Ro'yxat: /kanallar")
    except Exception:
        pass


# Foydalanuvchiga tegishli xatolar (kanal sozlamasiga emas)
FOYDALANUVCHI_XATOLARI = ("participant_id_invalid", "user not found",
                          "user_id_invalid")


async def _azomi(k, uid, yangila):
    hozir = time.monotonic()
    kalit = (uid, k["chat_id"])
    if (_obuna_vaqti if yangila else _obuna_kesh).get(kalit, 0) > hozir:
        return True
    a = xato = None
    for urinish in range(2):
        try:
            a = await _app.bot.get_chat_member(k["chat_id"], uid)
            break
        except (BadRequest, Forbidden) as e:
            if any(t in str(e).lower() for t in FOYDALANUVCHI_XATOLARI):
                # Xato kanalda emas, shu foydalanuvchida: Telegram uni kanal
                # nuqtai nazaridan "tanimaydi" (kanalga hech qo'shilmagan,
                # akkaunti o'chirilgan va h.k.). Demak obuna emas, admin
                # ogohlantirilmaydi.
                log.info("Obuna emas (%s, %s): %s", k["nomi"], uid, e)
                _obuna_kesh.pop(kalit, None)
                return False
            # Haqiqiy sozlama xatosi: bot kanalda admin emas, kanal topilmadi.
            xato = e
            break
        except (TimedOut, NetworkError) as e:
            # Telegram bilan aloqa bir lahzaga uzildi (masalan httpx.ConnectError).
            # Bu kanal sozlamasi xatosi emas: bir marta qayta urinamiz,
            # bo'lmasa o'tkazib yuboramiz va adminni bezovta qilmaymiz.
            if urinish == 0:
                await asyncio.sleep(1)
                continue
            log.warning("Obunani tekshirishda tarmoq xatosi (%s): %s", k["nomi"], e)
            return True
        except Exception as e:
            xato = e
            break
    if a is None:
        # Tekshirib bo'lmasa (bot admin emas) — o'tkazamiz: sozlama xatosi
        # tufayli hech kim test tuza olmay qolmasin. Admin ogohlantiriladi.
        log.error("Obunani tekshirib bo'lmadi (%s): %s", k["nomi"], xato)
        await _adminni_ogohlantir(k, xato)
        return True
    ok = a.status in AZO_HOLATLARI or (a.status == "restricted"
                                       and getattr(a, "is_member", False))
    if ok:
        _obuna_kesh[kalit] = hozir + OBUNA_KESH_SEK
        _obuna_vaqti[kalit] = hozir + OBUNA_YANGI_SEK
    else:
        _obuna_kesh.pop(kalit, None)
        _obuna_vaqti.pop(kalit, None)
    return ok


async def _azomi_tez(k, uid, yangila):
    """Telegram sekin bo'lsa odam kutib qolmasin: tarmoq xatosidagi kabi
    o'tkazamiz (keshga yozilmaydi)."""
    try:
        return await asyncio.wait_for(_azomi(k, uid, yangila), OBUNA_KUTISH_SEK)
    except asyncio.TimeoutError:
        log.warning("Obuna tekshiruvi %d soniyada tugamadi (%s)", OBUNA_KUTISH_SEK, k["nomi"])
        return True


async def obuna_holati(uid, yangila=False):
    """[{nomi, havola, obuna}] — har majburiy kanal bo'yicha."""
    royxat = await kanallar()
    if not royxat or _app is None:
        return []
    natija = await asyncio.gather(*(_azomi_tez(k, uid, yangila) for k in royxat))
    return [{"nomi": k["nomi"], "havola": k["havola"], "obuna": ok}
            for k, ok in zip(royxat, natija)]


async def obuna_bormi(uid, yangila=False):
    return all(k["obuna"] for k in await obuna_holati(uid, yangila))


async def api_obuna(request):
    user = _kim(request)
    if not user:
        return _xato("Imzo tekshiruvidan o'tmadi", 401, "imzo")
    holat = await obuna_holati(int(user["id"]), request.query.get("yangila") == "1")
    return _javob({"kerak": bool(holat), "obuna": all(k["obuna"] for k in holat),
                   "kanallar": holat})


# ======================================================================
# API
# ======================================================================
async def api_men(request):
    user = _kim(request)
    if not user:
        return _xato("Imzo tekshiruvidan o'tmadi", 401, "imzo")
    uid = int(user["id"])
    await _baza(baza.foydalanuvchi_yoz, uid, _ism(user), user.get("username"),
                "miniapp")
    testlar = await _baza(baza.mening_testlarim, uid)
    return _javob({
        "ism": _ism(user),
        "testlar": testlar,
        "bot": sozlama.BOT_NOMI,
        "savol_soni": SAVOL_SONI,
        "homiy": sozlama.HOMIY_KANAL,
        "reklama_bot": sozlama.REKLAMA_BOT,
        "zakovat_ochiq": sozlama.ZAKOVAT_OCHIQ,
        "zakovat_mumkin": sozlama.zakovat_mumkin(uid),
    })


async def api_bank(request):
    if not _kim(request):
        return _xato("Imzo tekshiruvidan o'tmadi", 401, "imzo")
    return _javob({"bank": bank_json()})


async def api_yarat(request):
    user = _kim(request)
    if not user:
        return _xato("Imzo tekshiruvidan o'tmadi", 401, "imzo")
    uid = int(user["id"])
    if not _chegara_ok(uid, "yarat"):
        return _sekin()
    try:
        data = await request.json()
    except Exception:
        return _xato("So'rov noto'g'ri")
    # Test saqlanayotgan paytda obuna qayta tekshiriladi (ko'pi bilan bir
    # daqiqalik natija bilan): kanaldan chiqib ketgan odam test tuza olmaydi.
    if not await obuna_bormi(uid, yangila=True):
        return _xato("Test tuzish uchun avval kanallarga obuna bo'ling.", 403, "obuna")
    try:
        if data.get("tur") == "zakovat":
            if not sozlama.zakovat_mumkin(uid):
                raise baza.Xato("yopiq", zakovat.YOPIQ)
            kod = await _baza(baza.test_yarat, uid, data.get("ism"),
                              data.get("savollar"), tur="zakovat")
        else:
            kod = await _baza(baza.test_yarat, uid, data.get("ism") or _ism(user),
                              data.get("savollar"))
    except baza.Xato as e:
        return _xato(e.matn, 400, e.kod)
    log.info("Yangi test %s (egasi %s)", kod, uid)
    # egasi "Ulashish"ni bosguncha GIF tayyor bo'lib tursin
    yangi = await _baza(baza.test_ol, kod)
    if yangi:
        gifkarta.tayyorla(yangi)
    return _javob({"kod": kod, "havola": sozlama.test_havolasi(kod)})


async def api_test(request):
    user = _kim(request)
    if not user:
        return _xato("Imzo tekshiruvidan o'tmadi", 401, "imzo")
    uid = int(user["id"])
    test = await _baza(baza.test_ol, request.match_info["kod"])
    if not test or not test["faol"]:
        return _xato("Bu test topilmadi yoki o'chirilgan.", 404, "topilmadi")
    egasimi = test["egasi"] == uid
    javob = {
        "kod": test["kod"], "ism": test["ism"], "tur": test["tur"], "egasimi": egasimi,
        "soni": len(test["savollar"]),
        "havola": sozlama.test_havolasi(test["kod"]),
        "karta": f"karta/t/{test['kod']}.jpg",
        "homiy": sozlama.HOMIY_KANAL,
    }
    if egasimi:
        javob["joylash"] = sozlama.zakovat_mumkin(uid)
        gifkarta.tayyorla(test)
        javob["natija"] = await _natija_bloki(test, uid, True)
        return _javob(javob)
    javob["savollar"] = [{"s": sv["s"], "v": sv["v"]} for sv in test["savollar"]]
    javob["memlar"] = memlar.royxat()
    ur = await _baza(baza.urinish_ol, test["kod"], uid)
    javob["urinish"] = ({"javoblar": len(ur["javoblar"] or []), "tugadi": ur["tugadi"]}
                        if ur else None)
    if ur and ur["tugadi"]:
        javob["natija"] = await _natija_bloki(test, uid, False)
    return _javob(javob)


async def api_javob(request):
    user = _kim(request)
    if not user:
        return _xato("Imzo tekshiruvidan o'tmadi", 401, "imzo")
    uid = int(user["id"])
    if not _chegara_ok(uid, "javob"):
        return _sekin()
    try:
        data = await request.json()
        kod = str(data.get("kod", ""))[:16].upper()
    except Exception:
        return _xato("So'rov noto'g'ri")
    try:
        natija = await _baza(baza.javob_ber, kod, uid, _ism(user),
                             data.get("i"), data.get("tanlov"))
    except baza.Xato as e:
        return _xato(e.matn, 409 if e.kod in ("tartib", "tugagan") else 400, e.kod)
    if natija["tugadi"]:
        test = await _baza(baza.test_ol, kod)
        natija["natija"] = await _natija_bloki(test, uid, False)
        if zakovat.zakovatmi(test):
            zakovat.yangilash(_app.bot if _app else None, kod)
        if not zakovat.zakovatmi(test) \
                or natija["natija"]["oynadi"] in zakovat.XABAR_SONLARI:
            asyncio.create_task(_egasiga_xabar(test, user, natija["natija"]))
        asyncio.create_task(chaqiriq_yubor(_app.bot if _app else None, uid))
    return _javob(natija)


async def api_zkanallar(request):
    user = _kim(request)
    if not user:
        return _xato("Imzo tekshiruvidan o'tmadi", 401, "imzo")
    return _javob({"kanallar": await _baza(baza.zkanallar, int(user["id"])),
                   "ulash": zakovat.ulash_havolasi()})


async def api_zjoyla(request):
    """Zakovatni kanalga joylash: {kod, kanal: chat_id yoki "@kanal"}"""
    user = _kim(request)
    if not user:
        return _xato("Imzo tekshiruvidan o'tmadi", 401, "imzo")
    uid = int(user["id"])
    if not _chegara_ok(uid, "joyla"):
        return _sekin()
    try:
        data = await request.json()
        kod = str(data.get("kod", ""))[:16].upper()
        ref = kanal.ref_ajrat(str(data.get("kanal", "")))
    except Exception:
        return _xato("So'rov noto'g'ri")
    if ref is None:
        return _xato("Kanalni @kanal ko'rinishida yozing.", 400, "kanal")
    if _app is None:
        return _xato("Bot hali tayyor emas.", 503, "server")
    try:
        havola = await zakovat.joyla(_app.bot, kod, uid, ref)
    except baza.Xato as e:
        return _xato(e.matn, 400, e.kod)
    return _javob({"havola": havola})


async def api_natija(request):
    user = _kim(request)
    if not user:
        return _xato("Imzo tekshiruvidan o'tmadi", 401, "imzo")
    uid = int(user["id"])
    test = await _baza(baza.test_ol, request.match_info["kod"])
    if not test:
        return _xato("Bu test topilmadi.", 404, "topilmadi")
    blok = await _natija_bloki(test, uid, test["egasi"] == uid)
    if blok is None:
        return _xato("Avval testni yeching.", 403, "yechilmagan")
    return _javob(blok)


async def api_ochir(request):
    user = _kim(request)
    if not user:
        return _xato("Imzo tekshiruvidan o'tmadi", 401, "imzo")
    try:
        kod = str((await request.json()).get("kod", ""))[:16].upper()
    except Exception:
        return _xato("So'rov noto'g'ri")
    ok = await _baza(baza.test_ochir, kod, int(user["id"]))
    return _javob({"ok": ok}) if ok else _xato("Test topilmadi.", 404, "topilmadi")


async def api_ulash(request):
    """Mini App'dan ulashish uchun tayyor xabar (Telegram.WebApp.shareMessage).

    Rasm + tugmali chiroyli xabar. Telegram eski bo'lsa yoki xabar
    tayyorlanmasa — mijoz oddiy havola bilan ulashadi (zaxira yo'l)."""
    user = _kim(request)
    if not user:
        return _xato("Imzo tekshiruvidan o'tmadi", 401, "imzo")
    uid = int(user["id"])
    if not _chegara_ok(uid, "ulash"):
        return _sekin()
    try:
        data = await request.json()
        kod = str(data.get("kod", ""))[:16].upper()
        tur = data.get("tur")
    except Exception:
        return _xato("So'rov noto'g'ri")
    test = await _baza(baza.test_ol, kod)
    if not test or not test["faol"]:
        return _xato("Bu test topilmadi.", 404, "topilmadi")
    havola = sozlama.test_havolasi(kod)
    ism = sozlama.ism_b(test["ism"])
    gif = None

    if tur == "natija":
        ur = await _baza(baza.urinish_ol, kod, uid)
        if not ur or not ur["tugadi"]:
            return _xato("Avval testni yeching.", 403, "yechilmagan")
        jami = len(test["savollar"])
        matn = (f"Men {ism}ni {ur['ball']}/{jami} bilar ekanman!\n"
                f"Siz-chi? Sinab ko'ring:")
        if zakovat.zakovatmi(test):
            matn = (f"{zakovat.sarlavha(test)}\n\nMening natijam: {ur['ball']}/{jami}. "
                    "Siz-chi? Qatnashib ko'ring!")
        rasm = f"karta/n/{kod}/{uid}/{_karta_imzo(kod, uid)}.jpg"
        tugmalar = [[InlineKeyboardButton(f"{ism}ni bilasizmi?", url=havola)],
                    [InlineKeyboardButton("O'z testimni tuzish",
                                          url=f"https://t.me/{sozlama.BOT_NOMI}?start=yarat")]]
        if zakovat.zakovatmi(test):
            tugmalar = zakovat.tugma(test).inline_keyboard
    elif zakovat.zakovatmi(test):
        matn = zakovat.matn(test)
        rasm = f"karta/t/{kod}.jpg"
        if await gifkarta.kut(test, 6):
            gif = gifkarta.manzil(test)
        tugmalar = zakovat.tugma(test).inline_keyboard
    else:
        matn = (f"{ism}ni qanchalik bilasiz?\n"
                f"{len(test['savollar'])} ta savol — sinab ko'ring!\n\n"
                "Yechib bo'lgach, o'zingiz ham test tuzing: do'stlaringiz sizni qanchalik bilishini sinab ko'ring!")
        rasm = f"karta/t/{kod}.jpg"
        if await gifkarta.kut(test, 6):
            gif = gifkarta.manzil(test)
        tugmalar = [[InlineKeyboardButton("Testni yechish", url=havola)],
                    [InlineKeyboardButton("O'z testimni tuzish",
                                          url=f"https://t.me/{sozlama.BOT_NOMI}?start=yarat")]]

    zaxira = {"matn": matn, "havola": havola,
              "ulash_url": f"https://t.me/share/url?url={quote(havola)}&text={quote(matn)}"}
    rasm_url = _ochiq_url(rasm)
    if _app is None or not rasm_url:
        return _javob(zaxira)
    umumiy = dict(caption=matn, reply_markup=InlineKeyboardMarkup(tugmalar))
    natijalar = [InlineQueryResultPhoto(
        id=uuid.uuid4().hex, photo_url=rasm_url, thumbnail_url=rasm_url, **umumiy)]
    if gif:
        # avval GIF; Telegram uni qabul qilmasa, odatdagi rasm ketadi
        natijalar.insert(0, gifkarta.inline_natija(
            uuid.uuid4().hex, test, _ochiq_url(gif), rasm_url, **umumiy))
    for natija in natijalar:
        try:
            tayyor = await _app.bot.save_prepared_inline_message(
                user_id=uid, result=natija,
                allow_user_chats=True, allow_group_chats=True,
                allow_channel_chats=True)
            zaxira["id"] = tayyor.id
            break
        except Exception as e:
            log.warning("Tayyor xabar saqlanmadi (%s): %s", natija.type, e)
    return _javob(zaxira)


# ======================================================================
# EGASIGA XABAR — kimdir testni yechib bo'lganda
# ======================================================================
async def _egasiga_xabar(test, user, blok):
    if _app is None:
        return
    url = sozlama.webapp_url()
    tugma = (InlineKeyboardMarkup([[InlineKeyboardButton(
        "Natijalarni ko'rish", web_app=WebAppInfo(f"{url}#m/{test['kod']}"))]])
        if url else None)
    orin = f" — reytingda {blok['orin']}-o'rin" if blok.get("orin") else ""
    matn = (f"{sozlama.ism_b(_ism(user))} sizni {blok['ball']}/{blok['jami']} bildi{orin}!\n"
            f"Testingizni jami {blok['oynadi']} kishi yechdi.")
    if zakovat.zakovatmi(test):
        matn = (f"{zakovat.sarlavha(test)}\n\n"
                f"Qatnashganlar soni: {blok['oynadi']}. Reytingni ko'rishingiz mumkin.")
    try:
        await _app.bot.send_message(test["egasi"], matn, reply_markup=tugma)
    except Forbidden:
        await _baza(baza.bloklagan, test["egasi"])
    except Exception as e:
        log.warning("Egasiga xabar ketmadi (%s): %s", test["egasi"], e)


# ======================================================================
# CHAQIRIQ — test yechilgach alohida xabar: "o'z testingizni tuzing"
# ======================================================================
CHAQIRIQ_MATN = ("Endi sizning navbatingiz!\n\n"
                 "Siz ham o'z testingizni tuzing va do'stlaringizga yuboring: "
                 "ular sizni qanchalik bilishini ko'ring. Bir daqiqa vaqt oladi.")
_chaqiriq_rasm = None


async def chaqiriq_yubor(bot, uid):
    """Natijadan keyin alohida rasmli xabar. bot.py ham shuni ishlatadi."""
    global _chaqiriq_rasm
    url = sozlama.webapp_url()
    if bot is None or not url:
        return
    if _chaqiriq_rasm is None:
        _chaqiriq_rasm = await asyncio.to_thread(kartalar.chaqiriq_karta,
                                                 sozlama.BOT_NOMI)
    tugma = InlineKeyboardMarkup([[InlineKeyboardButton(
        "O'z testimni tuzish", web_app=WebAppInfo(f"{url}#yarat"))]])
    try:
        xabar = await bot.send_photo(uid, _chaqiriq_rasm, caption=CHAQIRIQ_MATN,
                                     reply_markup=tugma)
        if xabar.photo:         # keyingi safar rasm qayta yuklanmaydi
            _chaqiriq_rasm = xabar.photo[-1].file_id
    except Exception as e:
        # foydalanuvchi botni ishga tushirmagan yoki bloklagan bo'lishi mumkin
        log.info("Chaqiriq ketmadi (%s): %s", uid, e)


# ======================================================================
# RASMLAR
# ======================================================================
_rasm_kesh = OrderedDict()
RASM_KESH_SONI = 300


def _keshdan(kalit, yasash):
    if kalit in _rasm_kesh:
        _rasm_kesh.move_to_end(kalit)
        return _rasm_kesh[kalit]
    rasm = yasash()
    _rasm_kesh[kalit] = rasm
    while len(_rasm_kesh) > RASM_KESH_SONI:
        _rasm_kesh.popitem(last=False)
    return rasm


def _rasm_javobi(baytlar):
    return web.Response(body=baytlar, content_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=86400"})


REKLAMA_MATN = ("Yaqinlaringiz sizni qanchalik biladi?\n\n"
                "O'zingiz haqingizda 10 ta savolga javob bering, testni "
                "do'stlaringizga yuboring va kim sizni eng yaxshi bilishini "
                "ko'ring. Bir daqiqa vaqt oladi.")


ADMIN_REKLAMA_MATN = (
    "Kanal adminlari, obunachilaringiz sizni qanchalik yaxshi bilishini "
    "sinab ko\u2018ring! \U0001F601\n"
    "O\u2018zingiz haqingizda 10 ta savoldan iborat test tuzing-da, "
    "kanalingizga joylang.\n"
    "Obunachilaringiz testni yechishadi, siz esa kim sizni eng yaxshi "
    "bilishini reytingda ko\u2018rasiz.\n"
    "Ham qiziqarli, ham obunachilar bilan yaqinlashish, ham kanalni "
    "jonlantirish uchun yaxshi imkoniyat. Buning uchun atigi bir daqiqa "
    "kifoya! \U0001F609")


JUFTLAR_REKLAMA_MATN = (
    "Juftingiz sizni qanchalik yaxshi biladi? \U0001F49E\n\n"
    "O'zingiz haqingizda 10 ta savoldan iborat test tuzing va turmush "
    "o'rtog'ingizga yuboring. U ham o'z testini tuzib, sizga jo'natsin. "
    "Kim kimni yaxshiroq bilar ekan, birga bilib olasiz!\n\n"
    "Ham qiziqarli, ham kulgili, ham bir-biringizni yanada yaqinroq bilish "
    "uchun ajoyib imkoniyat. Atigi bir daqiqa kifoya \U0001F609")

DOST_REKLAMA_MATN = (
    "Sizni kim ko'proq biladi \u2014 do'stingizmi yoki \u201cpodpischik\u201d?\n\n"
    "O'zingiz haqingizda 10 ta savollik test tuzing va uni ham eng yaqin "
    "do'stingizga, ham sizni faqat storilardan biladigan podpischikka "
    "yuboring. Kim ko'proq topadi, reyting ko'rsatadi \U0001F605\n\n"
    "Atigi bir daqiqa kifoya \U0001F609")

OILA_REKLAMA_MATN = (
    "Uzkiy family gruppalardagi qarindoshlaringiz sizni qanchalik biladi?)\n\n"
    "Gruppada faqat \"Xayrli tong\" otkritkalari aylanib yuribdimi? "
    "Keling, biroz jonlantiramiz!\n\n"
    "O'zingiz haqingizda 10 ta savollik test tuzing-da, family gruppaga "
    "tashlang. Kim sizni eng yaxshi bilishini reyting ko'rsatadi. Balki "
    "xolangiz birinchi chiqar, balki aka-ukangiz oxirida qolar \U0001F605\n\n"
    "Atigi bir daqiqa kifoya \U0001F609")


def reklama_tugmasi():
    """Bosilganda bot ochiladi va darhol test tuzishga o'tiladi."""
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        "Test tuzish", url=f"https://t.me/{sozlama.BOT_NOMI}?start=yarat")]])


def hamkorlik_tugmasi():
    """Reklama beruvchilar uchun: bosilganda murojaat boti ochiladi.
    REKLAMA_BOT bo'sh bo'lsa None."""
    if not sozlama.REKLAMA_BOT:
        return None
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        "Hamkorlik uchun yozish", url=f"https://t.me/{sozlama.REKLAMA_BOT}")]])


async def karta_reklama(request):
    baytlar = await asyncio.to_thread(
        _keshdan, ("reklama",), lambda: kartalar.reklama_karta(sozlama.BOT_NOMI))
    return _rasm_javobi(baytlar)


def taklif_rasmi(test):
    yasovchi = kartalar.zakovat_karta if zakovat.zakovatmi(test) else kartalar.taklif_karta
    return yasovchi(test["ism"], sozlama.BOT_NOMI, len(test["savollar"]))


async def karta_taklif(request):
    kod = request.match_info["kod"].upper()[:16]
    test = await _baza(baza.test_ol, kod)
    if not test:
        raise web.HTTPNotFound()
    baytlar = await asyncio.to_thread(
        _keshdan, ("t", kod, test["ism"]),
        lambda: taklif_rasmi(test))
    return _rasm_javobi(baytlar)


async def karta_gif(request):
    """Taklif kartasining GIF (ovozsiz MP4) varianti."""
    test = await _baza(baza.test_ol, request.match_info["kod"].upper()[:16])
    yol = await gifkarta.kut(test, 8) if test else None
    if not yol:
        raise web.HTTPNotFound()
    return web.FileResponse(yol, headers={"Content-Type": "video/mp4",
                                          "Cache-Control": "public, max-age=86400"})


async def karta_natija(request):
    kod = request.match_info["kod"].upper()[:16]
    try:
        uid = int(request.match_info["uid"])
    except ValueError:
        raise web.HTTPNotFound()
    if not hmac.compare_digest(request.match_info["imzo"], _karta_imzo(kod, uid)):
        raise web.HTTPNotFound()
    story = request.query.get("s") == "1"
    test = await _baza(baza.test_ol, kod)
    ur = await _baza(baza.urinish_ol, kod, uid)
    if not test or not ur or not ur["tugadi"]:
        raise web.HTTPNotFound()
    _, orin, _ = await _baza(baza.reyting, kod, 1, uid)
    ism_q = await _baza(baza.urinuvchi_ismi, kod, uid)
    jami = len(test["savollar"])
    qoshimcha = ({"chaqiriq": "Siz-chi? Qatnashib ko'ring"}
                 if zakovat.zakovatmi(test) else {})
    baytlar = await asyncio.to_thread(
        _keshdan, ("n", kod, uid, ur["ball"], orin, story),
        lambda: kartalar.natija_karta(test["ism"], ism_q, ur["ball"], jami,
                                      baza.baho_karta(ur["ball"], jami, test["tur"]), orin,
                                      sozlama.BOT_NOMI, story=story, **qoshimcha))
    return _rasm_javobi(baytlar)


# ======================================================================
# SAHIFA va HIMOYA
# ======================================================================
CSP = (
    "default-src 'self'; "
    "script-src 'self' https://telegram.org 'unsafe-inline'; "
    "style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; "
    "font-src https://fonts.gstatic.com; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; "
    "frame-ancestors https://web.telegram.org https://*.telegram.org"
)


async def sahifa(request):
    return web.FileResponse(INDEX, headers={"Cache-Control": "no-cache"})


async def mem_fayl(request):
    yol, mime = memlar.fayl_yoli(request.match_info["yol"])
    if not yol:
        raise web.HTTPNotFound()
    return web.FileResponse(yol, headers={"Content-Type": mime,
                                          "Cache-Control": "public, max-age=604800"})


async def mem_royxat(request):
    """Hamma memlar ro'yxati (reklama roliklari va tekshiruv uchun). Maxfiy
    emas: bu memlarni testni yechgan har kim ko'radi."""
    r = await asyncio.to_thread(memlar.royxat)
    return web.json_response(r, headers={"Cache-Control": "no-cache"})


async def salomatlik(request):
    return web.Response(text="ok")


@web.middleware
async def olchagich(request, handler):
    """Har so'rov emas, faqat sekinlari jurnalga chiqadi."""
    t = time.monotonic()
    try:
        return await handler(request)
    finally:
        otdi = time.monotonic() - t
        _http["soni"] += 1
        _http["eng_kop"] = max(_http["eng_kop"], otdi)
        if otdi > SEKIN_SONIYA:
            _http["sekin"] += 1
            log.info("Sekin so'rov: %s %.1f s", "/".join(request.path.split("/")[:3]), otdi)


def _http_hisobi():
    matn = (f"Mini App {_http['soni']} ta so'rov, sekini {_http['sekin']}, "
            f"eng ko'p {_http['eng_kop']:.1f} s; GIF {gifkarta.yasaldi - _http['gif']} ta yasaldi")
    _http.update(soni=0, sekin=0, eng_kop=0.0, gif=gifkarta.yasaldi)
    return matn


@web.middleware
async def himoya(request, handler):
    if request.path.startswith("/api/"):
        kim = _kim(request)
        if kim and not _chegara_ok(int(kim["id"]), "umumiy"):
            javob = _sekin()
            javob.headers["Cache-Control"] = "no-store"
            return javob
    try:
        javob = await handler(request)
    except web.HTTPException:
        raise
    except Exception:
        log.exception("Server xatosi: %s", request.path)
        javob = _xato("Serverda xatolik. Birozdan keyin urinib ko'ring.", 500, "server")
    javob.headers.setdefault("X-Content-Type-Options", "nosniff")
    javob.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.path.startswith("/api/"):
        javob.headers["Cache-Control"] = "no-store"
    elif not request.path.startswith("/karta/"):
        javob.headers.setdefault("Content-Security-Policy", CSP)
    return javob


def ilova():
    s = web.Application(middlewares=[olchagich, himoya], client_max_size=256 * 1024)
    s.router.add_get("/", sahifa)
    s.router.add_get("/index.html", sahifa)
    s.router.add_get("/salomatlik", salomatlik)
    s.router.add_get("/karta/reklama.jpg", karta_reklama)
    s.router.add_get("/mem/royxat.json", mem_royxat)
    s.router.add_get("/mem/{yol:.+}", mem_fayl)
    s.router.add_get("/api/men", api_men)
    s.router.add_get("/api/bank", api_bank)
    s.router.add_get("/api/obuna", api_obuna)
    s.router.add_post("/api/yarat", api_yarat)
    s.router.add_get("/api/test/{kod}", api_test)
    s.router.add_post("/api/javob", api_javob)
    s.router.add_get("/api/natija/{kod}", api_natija)
    s.router.add_post("/api/ochir", api_ochir)
    s.router.add_post("/api/ulash", api_ulash)
    s.router.add_get("/api/zakovat/kanallar", api_zkanallar)
    s.router.add_post("/api/zakovat/joyla", api_zjoyla)
    s.router.add_get("/karta/t/{kod}.jpg", karta_taklif)
    s.router.add_get("/karta/t/{kod}.mp4", karta_gif)
    s.router.add_get("/karta/n/{kod}/{uid}/{imzo}.jpg", karta_natija)
    return s


# ======================================================================
# ALOHIDA JARAYON
# ======================================================================
async def boqish(bot_nomi):
    """bot.py da fonda ishlaydi: serverni ochadi, o'chib qolsa qayta ochadi."""
    muhit = {**os.environ, "BOT_USERNAME": bot_nomi}
    while True:
        jarayon = None
        try:
            jarayon = await asyncio.create_subprocess_exec(
                sys.executable, os.path.abspath(__file__), env=muhit)
            kod = await jarayon.wait()
            log.error("Mini App serveri o'chib qoldi (kod %s), qayta ochilmoqda", kod)
        except asyncio.CancelledError:
            if jarayon is not None and jarayon.returncode is None:
                jarayon.terminate()
                await jarayon.wait()
            raise
        except Exception as e:
            log.error("Mini App serveri ochilmadi: %s", e)
        await asyncio.sleep(2)


class _Ilova:
    def __init__(self, bot):
        self.bot = bot


async def _tozalab_tur():
    while True:
        await asyncio.sleep(60)
        _eskilarni_tozala()


async def _asosiy():
    global _app
    toxta = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, toxta.set)
    ota = os.getppid()
    bot = Bot(sozlama.TOKEN, request=olchov.sorov())
    while True:
        try:
            await bot.initialize()
            break
        except NetworkError as e:
            log.warning("Telegram'ga ulanib bo'lmadi, qayta urinamiz: %s", e)
            await asyncio.sleep(2)
    _app = _Ilova(bot)
    fonda = [asyncio.create_task(_tozalab_tur()),
             asyncio.create_task(olchov.kuzat("Mini App", _http_hisobi))]
    runner = web.AppRunner(ilova(), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", sozlama.PORT).start()
    log.info("Mini App serveri: port %s, manzil %s", sozlama.PORT,
             sozlama.webapp_url() or "(WEBAPP_URL yo'q!)")
    # Bot jarayoni o'chsa, server ham to'xtaydi (port band bo'lib qolmasin)
    while not toxta.is_set() and os.getppid() == ota:
        try:
            await asyncio.wait_for(toxta.wait(), 1)
        except asyncio.TimeoutError:
            pass
    for ish in fonda:
        ish.cancel()
    await runner.cleanup()
    await bot.shutdown()


if __name__ == "__main__":
    logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(_asosiy())
