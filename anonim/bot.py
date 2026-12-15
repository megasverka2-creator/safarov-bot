# -*- coding: utf-8 -*-
"""
"ANONIM SAVOL | SIRLI QUTI" — alohida bot
=======================================
Har kim o'z havolasini oladi va uni do'stlariga, Instagram yoki Telegram
profiliga qo'yadi. Havola orqali kirgan odam savol, fikr yoki tilak yozadi:
quti egasiga kim yozgani ko'rinmaydi.

ANONIM SUHBAT
  Bot har bir xabarni copy_message bilan yetkazadi va "shu xabarga reply
  qilinsa, qayerga borsin" degan bog'lanishni bazaga yozadi (ulanishlar).
  Shuning uchun egasi savolga reply qilsa — javob savol bergan odamga uning
  o'z savoliga javob bo'lib boradi. U ham javobga reply qilsa — suhbat
  davom etadi. Reply o'rniga "Javob yozish" tugmasini bossa ham bo'ladi.

KANAL REJIMI
  Botni kanalga admin qilsangiz, bot o'zi taklif qiladi. Obunachilar anonim
  savol yuboradi, egasi javob yozib tasdiqlaydi, savol va javob kanalga
  o'zi chiqadi, savol bergan odamga ham xabar boradi.

TUZILISH
  bot.py     — Telegram: buyruqlar, savol-javob, kanal, admin
  baza.py    — SQLite
  kanal.py   — kanalni topish va huquqlarni tekshirish
  stiker.py  — muhim joylardagi stikerlar
  sozlama.py — Railway o'zgaruvchilari

ADMIN BUYRUQLARI (faqat ADMIN_ID):
  /stats   — statistika
  /xabar   — biror xabarga reply qilib yozilsa, o'sha xabar hammaga boradi
  /stiker  — qaysi joyda qaysi stiker chiqishini tanlash
  /zaxira  — baza nusxasi fayl bo'lib keladi
"""

import asyncio
import html
import logging
import os
import tempfile
import time
import weakref
from urllib.parse import quote

from telegram import (BotCommand, BotCommandScopeChat, BotCommandScopeDefault,
                      InlineKeyboardButton, InlineKeyboardMarkup,
                      ReplyKeyboardMarkup, ReplyParameters, Update)
from telegram.constants import ChatMemberStatus, ParseMode
from telegram.error import BadRequest, Forbidden, RetryAfter
from telegram.ext import (Application, BaseUpdateProcessor, CallbackQueryHandler,
                          ChatMemberHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

import baza
import kanal
import sozlama
import stiker

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                    level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("anonim")

HOLAT_MUDDATI = 30 * 60        # kutish holatlari shuncha vaqtdan keyin tugaydi
MATN_MAKS = 3500
SARLAVHA_MAKS = 1000           # rasm izohi chegarasi 1024

TUGMA_HAVOLA = "Mening havolam"
TUGMA_KANAL = "Kanalimga ulash"
TUGMA_YORDAM = "Yordam"
KLAVIATURA = ReplyKeyboardMarkup([[TUGMA_HAVOLA], [TUGMA_KANAL, TUGMA_YORDAM]],
                                 resize_keyboard=True, is_persistent=True)


# ======================================================================
# MATNLAR
# ======================================================================
SALOM = (
    "Assalomu alaykum, {ism}!\n\n"
    "Bu yerda sizga istalgan odam anonim savol, fikr yoki tilak yozishi mumkin. "
    "Kim yozgani sizga ko'rinmaydi.\n\n"
    "Pastda shaxsiy havolangiz. Uni do'stlaringizga yuboring yoki Instagram, "
    "Telegram profilingizga qo'ying."
)

YORDAM = (
    "Bot qanday ishlaydi?\n\n"
    "1. «Mening havolam» tugmasini bosib, havolangizni oling.\n"
    "2. Havolani do'stlaringizga yuboring yoki Instagram, Telegram "
    "profilingizga qo'ying.\n"
    "3. Havola orqali kirgan odam sizga ismsiz yozadi: savol, fikr, tilak, "
    "rasm, ovozli xabar yoki stiker.\n"
    "4. Javob berish uchun kelgan xabarni chapga suring (reply) yoki "
    "«Javob yozish» tugmasini bosing. Javobingiz ham o'sha odamga yetib boradi.\n"
    "5. U ham sizning javobingizga yozishi mumkin. Shunday qilib anonim "
    "suhbat davom etadi.\n\n"
    "Kim yozgani sizga ko'rsatilmaydi. Sizni bezovta qilgan odamni "
    "«Bloklash» tugmasi bilan to'xtatasiz.\n\n"
    "Kanalingiz bormi? «Kanalimga ulash» tugmasini bosing: obunachilar "
    "anonim savol beradi, savol va javob kanalga o'zi chiqadi.\n\n"
    "Biror ishni bekor qilish: /bekor"
)

KANAL_YORDAM = (
    "Kanalingizda anonim savol-javob o'tkazing.\n\n"
    "1. Meni kanalingizga admin qiling, «Xabar joylash» huquqi bilan. "
    "Shundan keyin o'zim sizga yozaman.\n"
    "2. Yoki kanal username'ini shu yerga yozing (masalan @kanalim), "
    "yoki kanaldan biror postni forward qiling.\n\n"
    "Keyin kanalga «Anonim savol berish» tugmali e'lon chiqarasiz. Savollar "
    "sizga keladi. Javob yozib tasdiqlasangiz, savol va javob kanalga o'zi chiqadi."
)

ULASH_MATNI = "Menga anonim savol yoki fikr yozing. Kimligingizni bilmayman:"
ELON_MATNI = (
    "<b>Anonim savol-javob</b>\n\n"
    "Savolingiz bormi? Bemalol so'rang, ismingiz hech kimga ko'rinmaydi.\n"
    "Eng qiziq savollarga shu kanalda javob beramiz."
)


# ======================================================================
# YORDAMCHILAR
# ======================================================================
async def _b(fn, *a):
    return await asyncio.to_thread(fn, *a)


def _kb(*qatorlar):
    qatorlar = [[t for t in q if t] for q in qatorlar]
    qatorlar = [q for q in qatorlar if q]
    return InlineKeyboardMarkup(qatorlar) if qatorlar else None


def _t(matn, data):
    return InlineKeyboardButton(matn, callback_data=data)


def _ism(user):
    return (user.first_name or user.username or "do'stim").strip()


def _admin(update):
    u = update.effective_user
    return bool(sozlama.ADMIN_ID) and u is not None and u.id == sozlama.ADMIN_ID


def _yangi(holat):
    return bool(holat) and time.time() - holat.get("vaqt", 0) < HOLAT_MUDDATI


def _ulash_url(havola):
    return f"https://t.me/share/url?url={quote(havola)}&text={quote(ULASH_MATNI)}"


def _ruxsatli(m):
    """Yetkazsa bo'ladigan xabar turlari. Kontakt, joylashuv va hokazo — yo'q,
    ular yozuvchining kimligini oshkor qilishi mumkin."""
    return bool(m.text or m.photo or m.video or m.voice or m.video_note or m.sticker
                or m.animation or m.audio or m.document)


def _izohli(m):
    return bool(m.photo or m.video or m.animation or m.audio or m.document or m.voice)


def _qisqa(m):
    """Bazaga yoziladigan qisqa ko'rinish (statistika va kanal uchun)."""
    if m.text:
        return m.text
    for nom, bor in (("rasm", m.photo), ("video", m.video), ("ovozli xabar", m.voice),
                     ("video xabar", m.video_note), ("stiker", m.sticker),
                     ("gif", m.animation), ("audio", m.audio), ("fayl", m.document)):
        if bor:
            return f"[{nom}]" + (f" {m.caption}" if m.caption else "")
    return ""


async def _belgila(bot, chat_id, msg_id, zaxira_xabar):
    """Xabar yetib borganini bildirish: reaksiya, bo'lmasa qisqa matn."""
    try:
        await bot.set_message_reaction(chat_id, msg_id, "👍")
    except Exception:
        await zaxira_xabar.reply_text("Yuborildi.")


def _savol_tugmalari(kanal_qutisi=False):
    if kanal_qutisi:
        return _kb([_t("Javob yozish", "j")], [_t("Rad etish", "r"), _t("Bloklash", "b")])
    return _kb([_t("Javob yozish", "j")], [_t("Bloklash", "b")])


JAVOB_TUGMASI = _kb([_t("Javob yozish", "j")])


# ======================================================================
# BOSHLASH, HAVOLA, YORDAM
# ======================================================================
async def _havola_kartasi(xabar, user):
    q = await _b(baza.shaxsiy_quti, user.id, _ism(user))
    jami, javob = await _b(baza.quti_soni, q["kod"])
    havola = sozlama.havola(q["kod"])
    hisob = (f"\n\nSizga hozirgacha {jami} ta xabar keldi, {javob} tasiga javob berdingiz."
             if jami else "")
    await xabar.reply_text(
        f"Sizning anonim havolangiz:\n{havola}\n\n"
        "Uni nusxalab, do'stlaringizga yuboring yoki profilingizga qo'ying." + hisob,
        disable_web_page_preview=True,
        reply_markup=_kb([InlineKeyboardButton("Do'stlarga yuborish", url=_ulash_url(havola))]))


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    xabar = update.effective_message
    await _b(baza.foydalanuvchi, user.id, user.first_name, user.username)
    for k in ("javob", "kanal", "stiker"):
        context.user_data.pop(k, None)
    kod = context.args[0] if context.args else ""
    if not kod:
        context.user_data.pop("savol", None)
    if kod:
        return await _quti_ochildi(update, context, kod)
    await stiker.yubor(context.bot, xabar.chat_id, "salom")
    await xabar.reply_text(SALOM.format(ism=_ism(user)), reply_markup=KLAVIATURA)
    await _havola_kartasi(xabar, user)


async def _quti_ochildi(update, context, kod):
    """Kimdir birovning havolasi orqali kirdi: savol yozishga tayyorlaymiz."""
    user = update.effective_user
    xabar = update.effective_message
    q = await _b(baza.quti, kod)
    if not q or not q["faol"]:
        await xabar.reply_text("Bu havola eskirgan yoki yopilgan.", reply_markup=KLAVIATURA)
        return await _havola_kartasi(xabar, user)
    if q["egasi"] == user.id and not q["kanal_id"]:
        await xabar.reply_text(
            "Bu o'zingizning havolangiz. Uni do'stlaringizga yuboring, ular sizga "
            "anonim yozadi.", reply_markup=KLAVIATURA)
        return await _havola_kartasi(xabar, user)
    context.user_data["savol"] = {"kod": q["kod"], "vaqt": time.time()}
    if q["kanal_id"]:
        matn = (f"Siz «{q['nomi']}» kanaliga anonim savol yozyapsiz.\n\n"
                "Savolingizni bitta xabarda, matn bilan yozing. Ismingiz hech "
                "kimga ko'rinmaydi.")
    else:
        matn = (f"Siz {q['nomi']}ga anonim xabar yozyapsiz.\n\n"
                "Savol, fikr yoki tilagingizni yozing. Rasm, ovozli xabar yoki "
                "stiker ham yuborsangiz bo'ladi. Ismingiz ko'rinmaydi.")
    await xabar.reply_text(matn + "\n\nBekor qilish: /bekor", reply_markup=KLAVIATURA)


async def cmd_havola(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _b(baza.foydalanuvchi, update.effective_user.id, update.effective_user.first_name,
             update.effective_user.username)
    await _havola_kartasi(update.effective_message, update.effective_user)


async def cmd_yordam(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(YORDAM, reply_markup=KLAVIATURA)


async def cmd_bekor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bor = any(context.user_data.pop(k, None) for k in ("savol", "javob", "kanal", "stiker"))
    await update.effective_message.reply_text(
        "Bekor qilindi." if bor else "Hozir bekor qiladigan narsa yo'q.",
        reply_markup=KLAVIATURA)


# ======================================================================
# YANGI SAVOL (havola orqali kirgan odamdan)
# ======================================================================
async def _egaga_yetkaz(bot, q, m):
    """Birinchi xabarni quti egasiga yetkazadi. Qaytadi: egasidagi message_id
    yoki None (egasi botni o'chirib qo'ygan)."""
    egasi = q["egasi"]
    sarlavha = f"«{q['nomi']}» kanaliga anonim savol" if q["kanal_id"] else "Yangi anonim xabar"
    kb = _savol_tugmalari(bool(q["kanal_id"]))
    try:
        if m.text:
            r = await bot.send_message(egasi, f"{sarlavha}:\n\n{m.text}", reply_markup=kb)
            return r.message_id
        if _izohli(m):
            izoh = sarlavha + (f":\n\n{m.caption}" if m.caption else "")
            r = await bot.copy_message(egasi, m.chat_id, m.message_id,
                                       caption=izoh[:SARLAVHA_MAKS], reply_markup=kb)
            return r.message_id
        await bot.send_message(egasi, sarlavha + ":")
        r = await bot.copy_message(egasi, m.chat_id, m.message_id, reply_markup=kb)
        return r.message_id
    except Forbidden:
        await _b(baza.bloklagan, egasi)
    except Exception as e:
        log.warning("Xabar egasiga yetmadi: %s", e)
    return None


async def _yozish_mumkinmi(m, q, uid):
    """Blok va soatlik chegara. Mumkin bo'lmasa — sababini aytadi va False."""
    if await _b(baza.blokdami, q["kod"], uid):
        await m.reply_text("Afsuski, bu odamga xabar yubora olmaysiz.")
        return False
    if await _b(baza.soatlik_soni, q["kod"], uid) >= sozlama.SOATLIK_CHEGARA:
        await m.reply_text("Juda ko'p xabar yubordingiz. Biroz dam oling va "
                           "bir soatdan keyin yana urinib ko'ring.")
        return False
    return True


async def _savol_qabul(update, context, holat):
    m = update.message
    user = update.effective_user
    q = await _b(baza.quti, holat["kod"])
    if not q or not q["faol"]:
        context.user_data.pop("savol", None)
        await m.reply_text("Bu quti yopilgan.")
        return
    if q["kanal_id"] and not m.text:
        await m.reply_text("Kanal uchun savolni matn bilan yozing.")
        return
    if not _ruxsatli(m):
        await m.reply_text("Bunday xabarni yuborib bo'lmaydi. Matn, rasm, video, "
                           "ovozli xabar yoki stiker yuboring.")
        return
    if m.text and len(m.text) > MATN_MAKS:
        await m.reply_text(f"Xabar juda uzun. {MATN_MAKS} belgidan oshmasin.")
        return
    if not await _yozish_mumkinmi(m, q, user.id):
        context.user_data.pop("savol", None)
        return
    await _b(baza.foydalanuvchi, user.id, user.first_name, user.username)
    sid = await _b(baza.savol_qosh, q["kod"], user.id, m.message_id, _qisqa(m))
    yetdi = await _egaga_yetkaz(context.bot, q, m)
    context.user_data.pop("savol", None)
    if not yetdi:
        await m.reply_text("Afsuski, xabar yetib bormadi: bu odam botni o'chirib qo'ygan.")
        return
    await _b(baza.ulanish_qosh, q["egasi"], yetdi, m.chat_id, m.message_id, sid,
             q["kod"], user.id, True)
    await stiker.yubor(context.bot, m.chat_id, "yuborildi")
    await m.reply_text(
        "Xabaringiz yuborildi. Javob kelsa, shu yerda ko'rasiz.",
        reply_markup=_kb([_t("Yana yozish", f"yana:{q['kod']}")],
                         [_t("O'zimga ham shunday havola", "men")]))


# ======================================================================
# ANONIM SUHBAT: reply yoki "Javob yozish" orqali
# ======================================================================
async def _uzat(update, context, link):
    """Foydalanuvchi bot yetkazgan xabarga javob yozdi — qarshi tomonga
    uning o'z xabariga reply qilib yetkazamiz."""
    m = update.message
    user = update.effective_user
    bot = context.bot
    context.user_data.pop("javob", None)
    q = await _b(baza.quti, link["kod"])
    if not q or not q["faol"]:
        await m.reply_text("Bu suhbat yopilgan.")
        return
    egasi_yozyapti = link["egaga"]        # xabar egasiga kelgan edi -> endi egasi javob beryapti

    if egasi_yozyapti and q["kanal_id"]:
        return await _kanal_qoralama(update, context, link)
    if not _ruxsatli(m):
        await m.reply_text("Bunday xabarni yuborib bo'lmaydi. Matn, rasm, video, "
                           "ovozli xabar yoki stiker yuboring.")
        return
    if m.text and len(m.text) > MATN_MAKS:
        await m.reply_text(f"Xabar juda uzun. {MATN_MAKS} belgidan oshmasin.")
        return
    if not egasi_yozyapti and not await _yozish_mumkinmi(m, q, user.id):
        return

    birinchi_javob = False
    if egasi_yozyapti and link["savol_id"]:
        oldingi = await _b(baza.savol_holat, link["savol_id"], "javob")
        birinchi_javob = oldingi == "yangi"
    try:
        if birinchi_javob:
            await stiker.yubor(bot, link["qarshi_chat"], "javob")
        r = await bot.copy_message(
            link["qarshi_chat"], m.chat_id, m.message_id,
            reply_parameters=ReplyParameters(link["qarshi_msg"], allow_sending_without_reply=True),
            reply_markup=JAVOB_TUGMASI if egasi_yozyapti else _savol_tugmalari())
    except Forbidden:
        await _b(baza.bloklagan, link["qarshi_chat"])
        await m.reply_text("Xabar yetib bormadi: suhbatdoshingiz botni o'chirib qo'ygan.")
        return
    except Exception as e:
        log.warning("Uzatib bo'lmadi: %s", e)
        await m.reply_text("Xabarni yetkazib bo'lmadi. Birozdan keyin qayta urinib ko'ring.")
        return
    await _b(baza.ulanish_qosh, link["qarshi_chat"], r.message_id, m.chat_id, m.message_id,
             link["savol_id"], link["kod"], user.id, not egasi_yozyapti)
    await _belgila(bot, m.chat_id, m.message_id, m)


# ======================================================================
# KANAL REJIMI
# ======================================================================
def _post_matni(savol, javob):
    return (f"<b>Anonim savol</b>\n{html.escape(savol)}\n\n"
            f"<b>Javob</b>\n{html.escape(javob)}")


async def _kanal_qoralama(update, context, link):
    """Kanal savoliga egasi javob yozdi: avval ko'rsatamiz, tasdiqlasa chiqaramiz."""
    m = update.message
    if not m.text:
        await m.reply_text("Kanal uchun javobni matn bilan yozing.")
        return
    if len(m.text) > MATN_MAKS:
        await m.reply_text(f"Javob juda uzun. {MATN_MAKS} belgidan oshmasin.")
        return
    s = await _b(baza.savol, link["savol_id"])
    if not s:
        return
    if s["holat"] == "javob":
        await m.reply_text("Bu savolga allaqachon javob berilgan.")
        return
    context.user_data.setdefault("qoralama", {})[s["id"]] = {"matn": m.text,
                                                            "msg": link["msg_id"]}
    await m.reply_text(
        "Kanalga shunday chiqadi:\n\n" + _post_matni(s["matn"], m.text),
        parse_mode=ParseMode.HTML,
        reply_markup=_kb([_t("Kanalga chiqarish", f"p:{s['id']}")],
                         [_t("Qayta yozish", f"qj:{s['id']}"), _t("Bekor", "x")]))


async def _kanalga_chiqar(query, context, sid):
    user = query.from_user
    bot = context.bot
    s = await _b(baza.savol, sid)
    q = await _b(baza.quti, s["kod"]) if s else None
    if not s or not q or q["egasi"] != user.id or not q["kanal_id"]:
        return await query.answer("Bu savol topilmadi", show_alert=True)
    if s["holat"] == "javob":
        return await query.answer("Bu savolga allaqachon javob berilgan")
    qoralama = context.user_data.get("qoralama", {}).get(sid)
    if not qoralama:
        return await query.answer("Javob topilmadi, qaytadan yozing", show_alert=True)
    javob = qoralama["matn"]
    try:
        post = await bot.send_message(
            q["kanal_id"], _post_matni(s["matn"], javob)[:4096], parse_mode=ParseMode.HTML,
            reply_markup=_kb([InlineKeyboardButton("Anonim savol berish",
                                                   url=sozlama.havola(q["kod"]))]))
    except Exception as e:
        await query.answer()
        return await query.message.reply_text(
            f"Kanalga chiqarib bo'lmadi: {e}\n\nMen kanalda admin ekanimni va "
            "«Xabar joylash» huquqim borligini tekshiring.")
    await _b(baza.savol_holat, sid, "javob", javob)
    context.user_data.get("qoralama", {}).pop(sid, None)
    post_url = kanal.post_havolasi(q["kanal_id"], q["kanal_username"], post.message_id)
    await query.answer("Kanalga chiqdi")
    await query.edit_message_reply_markup(
        _kb([InlineKeyboardButton("Kanalga chiqdi. Ko'rish", url=post_url)]))
    try:
        await stiker.yubor(bot, s["kimdan"], "javob")
        await bot.send_message(
            s["kimdan"], f"«{q['nomi']}» kanalida savolingizga javob berildi.",
            reply_parameters=ReplyParameters(s["kimdan_msg"], allow_sending_without_reply=True),
            reply_markup=_kb([InlineKeyboardButton("Kanalda ko'rish", url=post_url)]))
    except Exception:
        pass                       # savol bergan odam botni o'chirgan bo'lishi mumkin


async def _kanal_menyusi(xabar, user, context):
    context.user_data["kanal"] = time.time()
    royxat = await _b(baza.kanal_qutilari, user.id)
    if not royxat:
        return await xabar.reply_text(KANAL_YORDAM)
    qatorlar = []
    for q in royxat:
        qatorlar.append([_t(f"E'lon chiqarish: {q['nomi']}", f"elon:{q['kod']}")])
        qatorlar.append([_t(f"Uzish: {q['nomi']}", f"yop:{q['kod']}")])
    await xabar.reply_text(
        "Ulangan kanallaringiz:\n"
        + "\n".join(f"• {q['nomi']}" for q in royxat)
        + "\n\nYana kanal ulash uchun:\n\n" + KANAL_YORDAM,
        reply_markup=InlineKeyboardMarkup(qatorlar))


async def cmd_kanal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _kanal_menyusi(update.effective_message, update.effective_user, context)


async def _kanal_ulash(xabar, user, context, ref):
    bot = context.bot
    try:
        k = await kanal.malumot(bot, ref)
    except kanal.Xato as e:
        return await xabar.reply_text(e.matn)
    if not await kanal.adminmi(bot, k["chat_id"], user.id):
        return await xabar.reply_text(f"Siz «{k['nomi']}» kanalida admin emassiz. "
                                      "Faqat kanal adminlari ulay oladi.")
    await _b(baza.foydalanuvchi, user.id, user.first_name, user.username)
    q = await _b(baza.kanal_qutisi, user.id, k["chat_id"], k["username"], k["nomi"])
    context.user_data.pop("kanal", None)
    await stiker.yubor(bot, xabar.chat_id, "kanal")
    await xabar.reply_text(
        f"«{k['nomi']}» ulandi.\n\n"
        "Endi kanalga e'lon chiqaring. Obunachilar tugmani bosib anonim savol "
        "yuboradi. Savollar shu yerga keladi, javobni tasdiqlasangiz kanalga o'zi chiqadi.\n\n"
        "Savol havolasi: " + sozlama.havola(q["kod"]),
        disable_web_page_preview=True,
        reply_markup=_kb([_t("Kanalga e'lon chiqarish", f"elon:{q['kod']}")]))


async def _elon(xabar, user, context, kod):
    q = await _b(baza.quti, kod)
    if not q or q["egasi"] != user.id or not q["kanal_id"] or not q["faol"]:
        return await xabar.reply_text("Bu kanal topilmadi.")
    try:
        post = await context.bot.send_message(
            q["kanal_id"], ELON_MATNI, parse_mode=ParseMode.HTML,
            reply_markup=_kb([InlineKeyboardButton("Anonim savol berish",
                                                   url=sozlama.havola(kod))]))
    except Exception as e:
        return await xabar.reply_text(f"Kanalga chiqarib bo'lmadi: {e}\n\n"
                                      "«Xabar joylash» huquqim borligini tekshiring.")
    await xabar.reply_text(
        "E'lon kanalga chiqdi. Uni kanalda yuqoriga qadab (pin) qo'ysangiz, "
        "obunachilar doim ko'rib turadi.",
        reply_markup=_kb([InlineKeyboardButton(
            "Postni ko'rish",
            url=kanal.post_havolasi(q["kanal_id"], q["kanal_username"], post.message_id))]))


async def on_bot_qoshildi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Botni kanalga admin qilishganda — qo'shgan odamga o'zi yozadi."""
    o = update.my_chat_member
    if o is None or o.chat.type != "channel":
        return
    eski, yangi = o.old_chat_member.status, o.new_chat_member.status
    if yangi != ChatMemberStatus.ADMINISTRATOR or eski == ChatMemberStatus.ADMINISTRATOR:
        return
    kim = o.from_user
    if kim is None or kim.is_bot:
        return
    try:
        await context.bot.send_message(
            kim.id,
            f"Meni «{o.chat.title}» kanaliga admin qildingiz.\n\n"
            "Kanalda anonim savol-javob o'tkazamizmi? Obunachilar ismsiz savol "
            "yuboradi, siz javob yozib tasdiqlaysiz, savol-javob kanalga o'zi chiqadi.",
            reply_markup=_kb([_t("Ha, yoqish", f"ulash:{o.chat.id}")]))
    except Exception:
        pass                       # qo'shgan odam botni hali ochmagan


# ======================================================================
# TUGMALAR
# ======================================================================
async def on_tugma(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    xabar = query.message
    qism = (query.data or "").split(":")
    amal = qism[0]
    ud = context.user_data

    if amal == "men":
        await query.answer()
        return await _havola_kartasi(xabar, user)
    if amal == "yana" and len(qism) > 1:
        q = await _b(baza.quti, qism[1])
        if not q or not q["faol"]:
            return await query.answer("Bu quti yopilgan", show_alert=True)
        ud["savol"] = {"kod": q["kod"], "vaqt": time.time()}
        await query.answer()
        return await xabar.reply_text("Yozing, kutyapman. Bekor qilish: /bekor")

    if amal in ("j", "b", "ub", "r"):
        link = await _b(baza.ulanish, xabar.chat_id, xabar.message_id)
        if not link:
            return await query.answer("Bu xabar eskirgan", show_alert=True)
        q = await _b(baza.quti, link["kod"])
        if amal == "j":
            ud["javob"] = {"msg": xabar.message_id, "vaqt": time.time()}
            ud.pop("savol", None)
            await query.answer()
            if link["egaga"] and q and q["kanal_id"]:
                matn = "Javobingizni matn bilan yozing. Kanalga chiqishidan oldin ko'rsataman."
            else:
                matn = ("Javobingizni yozing. Matn, rasm, ovozli xabar yoki stiker "
                        "bo'lishi mumkin.")
            return await xabar.reply_text(matn + "\n\nBekor qilish: /bekor",
                                          reply_parameters=ReplyParameters(xabar.message_id))
        if not link["egaga"]:                 # bloklash va rad etish — faqat egasiga
            return await query.answer()
        if amal == "b":
            await _b(baza.blokla, link["kod"], link["kimdan"], True)
            await query.answer("Bloklandi. Bu odam endi sizga yoza olmaydi.", show_alert=True)
            return await query.edit_message_reply_markup(_kb([_t("Blokdan chiqarish", "ub")]))
        if amal == "ub":
            await _b(baza.blokla, link["kod"], link["kimdan"], False)
            await query.answer("Blokdan chiqarildi")
            return await query.edit_message_reply_markup(
                _savol_tugmalari(bool(q and q["kanal_id"])))
        if amal == "r":
            if link["savol_id"]:
                await _b(baza.savol_holat, link["savol_id"], "rad")
            await query.answer("Rad etildi")
            return await query.edit_message_reply_markup(_kb([_t("Bloklash", "b")]))

    if amal == "p" and len(qism) > 1:
        return await _kanalga_chiqar(query, context, int(qism[1]))
    if amal == "qj" and len(qism) > 1:
        qoralama = ud.get("qoralama", {}).get(int(qism[1]))
        if not qoralama:
            return await query.answer("Savolga qaytadan reply qilib yozing", show_alert=True)
        ud["javob"] = {"msg": qoralama["msg"], "vaqt": time.time()}
        await query.answer()
        return await xabar.reply_text("Javobni qaytadan yozing:")
    if amal == "x":
        ud.pop("javob", None)
        await query.answer("Bekor qilindi")
        return await query.edit_message_reply_markup(None)

    if amal == "ulash" and len(qism) > 1:
        await query.answer()
        return await _kanal_ulash(xabar, user, context, int(qism[1]))
    if amal == "elon" and len(qism) > 1:
        await query.answer()
        return await _elon(xabar, user, context, qism[1])
    if amal == "yop" and len(qism) > 1:
        ok = await _b(baza.quti_yop, qism[1], user.id)
        await query.answer("Kanal uzildi" if ok else "Topilmadi")
        if ok:
            return await xabar.reply_text("Kanal uzildi. Endi u yerdan savol kelmaydi. "
                                          "Kanaldagi e'lonni o'chirib qo'yishingiz mumkin.")
        return

    if amal in ("st", "stx") and _admin(update) and len(qism) > 1:
        joy = qism[1]
        if joy not in stiker.JOYLAR:
            return await query.answer()
        if amal == "stx":
            await stiker.saqla(context.bot, joy, None)
            await query.answer("Standart stikerga qaytdi")
            return await _stiker_menyusi(xabar, tahrir=True)
        ud["stiker"] = joy
        await query.answer()
        return await xabar.reply_text(
            f"«{stiker.JOYLAR[joy][0]}» uchun stiker yuboring. Bekor qilish: /bekor")
    await query.answer()


# ======================================================================
# ODDIY XABARLAR — kutilayotgan holatga qarab
# ======================================================================
async def on_xabar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    m = update.message
    if m is None:
        return
    user = update.effective_user
    ud = context.user_data

    # 1. Admin stiker tanlayapti
    if ud.get("stiker") and m.sticker and _admin(update):
        joy = ud.pop("stiker")
        await stiker.saqla(context.bot, joy, m.sticker.file_id)
        return await m.reply_text(f"Saqlandi. «{stiker.JOYLAR[joy][0]}» uchun endi shu stiker chiqadi.")

    # 2. Bot yetkazgan xabarga reply — anonim suhbat
    if m.reply_to_message is not None:
        link = await _b(baza.ulanish, m.chat_id, m.reply_to_message.message_id)
        if link:
            return await _uzat(update, context, link)

    # 3. Pastdagi tugmalar
    if m.text == TUGMA_HAVOLA:
        return await cmd_havola(update, context)
    if m.text == TUGMA_KANAL:
        return await cmd_kanal(update, context)
    if m.text == TUGMA_YORDAM:
        return await cmd_yordam(update, context)

    # 4. "Javob yozish" bosilgan
    if _yangi(ud.get("javob")):
        link = await _b(baza.ulanish, m.chat_id, ud["javob"]["msg"])
        if link:
            return await _uzat(update, context, link)
        ud.pop("javob", None)

    # 5. Kanal ulash kutilmoqda (yoki kanaldan forward)
    fkanal = kanal.forward_kanali(m)
    kanal_kutish = ud.get("kanal")
    if kanal_kutish and time.time() - kanal_kutish < HOLAT_MUDDATI:
        if fkanal is not None:
            return await _kanal_ulash(m, user, context, fkanal.id)
        ref = kanal.ref_ajrat(m.text)
        if ref:
            return await _kanal_ulash(m, user, context, ref)

    # 6. Havola orqali kirgan odam savol yozyapti
    if _yangi(ud.get("savol")):
        return await _savol_qabul(update, context, ud["savol"])

    # 7. Kanal posti forward qilingan — ulashni taklif qilamiz
    if fkanal is not None:
        return await m.reply_text(f"«{fkanal.title}» kanalida anonim savol-javobni yoqaymi?",
                                  reply_markup=_kb([_t("Ha, yoqish", f"ulash:{fkanal.id}")]))

    await m.reply_text(
        "Havolangizni olish uchun «Mening havolam» tugmasini bosing.\n\n"
        "Kelgan xabarga javob berish uchun o'sha xabarni chapga suring (reply) "
        "yoki «Javob yozish» tugmasini bosing.",
        reply_markup=KLAVIATURA)


# ======================================================================
# ADMIN
# ======================================================================
async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin(update):
        return
    s = await _b(baza.statistika)
    await update.message.reply_text(
        "Statistika\n\n"
        f"Foydalanuvchilar: {s['odamlar']} (faol: {s['faol']}, oxirgi 24 soatda: +{s['yangi_24']})\n"
        f"Ulangan kanallar: {s['kanallar']}\n"
        f"Anonim savollar: {s['savollar']} (24 soatda: {s['savollar_24']})\n"
        f"Javob berilgan: {s['javoblar']}")


async def cmd_xabar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin(update):
        return
    asl = update.message.reply_to_message
    if asl is None:
        return await update.message.reply_text(
            "Hammaga yuboriladigan xabarni yozing, keyin unga reply qilib /xabar deng.")
    uidlar = await _b(baza.hamma_uidlar)
    await update.message.reply_text(f"{len(uidlar)} kishiga yuborilyapti...")
    context.application.create_task(_tarqat(context.bot, update.message.chat_id,
                                            asl.message_id, uidlar))


async def _tarqat(bot, chat_id, msg_id, uidlar):
    yetdi = 0
    for uid in uidlar:
        for _ in range(2):
            try:
                await bot.copy_message(uid, chat_id, msg_id)
                yetdi += 1
                break
            except RetryAfter as e:
                await asyncio.sleep(e.retry_after + 1)
            except Forbidden:
                await _b(baza.bloklagan, uid)
                break
            except Exception:
                break
        await asyncio.sleep(0.05)
    try:
        await bot.send_message(chat_id, f"Tarqatma tugadi: {yetdi} / {len(uidlar)}")
    except Exception:
        pass


async def cmd_zaxira(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin(update):
        return
    yol = os.path.join(tempfile.mkdtemp(), "anonim.db")
    await _b(baza.zaxira, yol)
    with open(yol, "rb") as f:
        await update.message.reply_document(f, filename="anonim.db")


async def _stiker_menyusi(xabar, tahrir=False):
    qatorlar = []
    for joy, (nomi, _) in stiker.JOYLAR.items():
        qatorlar.append([_t(f"{nomi}: " + ("bor" if stiker.bor(joy) else "yo'q"), f"st:{joy}"),
                         _t("Standart", f"stx:{joy}")])
    matn = ("Stikerlar. Joyni tanlang va unga qo'yiladigan stikerni yuboring.\n"
            "«Standart» — tanlovni o'chiradi, standart to'plamdagi stiker qaytadi.")
    kb = InlineKeyboardMarkup(qatorlar)
    if tahrir:
        try:
            return await xabar.edit_text(matn, reply_markup=kb)
        except BadRequest:
            return
    await xabar.reply_text(matn, reply_markup=kb)


async def cmd_stiker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _admin(update):
        return
    await _stiker_menyusi(update.message)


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
    BotCommand("start", "Boshlash"),
    BotCommand("havola", "Mening anonim havolam"),
    BotCommand("kanal", "Kanalimga ulash"),
    BotCommand("yordam", "Qanday ishlaydi?"),
    BotCommand("bekor", "Bekor qilish"),
]
ADMIN_BUYRUQLAR = BUYRUQLAR + [
    BotCommand("stats", "Statistika"),
    BotCommand("xabar", "Hammaga xabar (reply bilan)"),
    BotCommand("stiker", "Stikerlarni tanlash"),
    BotCommand("zaxira", "Baza nusxasi"),
]
TAVSIF = (
    "Anonim savol-javob boti.\n\n"
    "O'z havolangizni oling va do'stlaringizga ulashing. Ular sizga ismsiz savol, "
    "fikr yoki tilak yozadi, siz esa javob berasiz.\n\n"
    "Kanalingiz bo'lsa, obunachilardan anonim savollar yig'ib, javoblarni kanalga chiqaring."
)
QISQA_TAVSIF = "Ismsiz savol va javoblar. O'z havolangizni oling, do'stlaringiz sizga anonim yozsin."


async def post_init(app: Application):
    await asyncio.to_thread(baza.init)
    men = await app.bot.get_me()
    sozlama.BOT_NOMI = men.username
    bot = app.bot
    try:
        await bot.set_my_commands(BUYRUQLAR, scope=BotCommandScopeDefault())
        if sozlama.ADMIN_ID:
            await bot.set_my_commands(ADMIN_BUYRUQLAR, scope=BotCommandScopeChat(sozlama.ADMIN_ID))
        if (await bot.get_my_description()).description != TAVSIF:
            await bot.set_my_description(TAVSIF)
        if (await bot.get_my_short_description()).short_description != QISQA_TAVSIF:
            await bot.set_my_short_description(QISQA_TAVSIF)
    except Exception as e:
        log.warning("Buyruqlar/tavsif o'rnatilmadi: %s", e)
    await stiker.yukla(bot)
    log.info("@%s ishga tushdi", men.username)


async def on_xato(update, context: ContextTypes.DEFAULT_TYPE):
    log.error("Xatolik: %s", context.error, exc_info=context.error)


def main():
    if not sozlama.TOKEN:
        raise SystemExit("BOT_TOKEN berilmagan (Railway → Variables).")
    app = (Application.builder().token(sozlama.TOKEN)
           .concurrent_updates(FoydalanuvchiNavbati())
           .post_init(post_init).build())
    shaxsiy = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("start", cmd_start, filters=shaxsiy))
    app.add_handler(CommandHandler("havola", cmd_havola, filters=shaxsiy))
    app.add_handler(CommandHandler("kanal", cmd_kanal, filters=shaxsiy))
    app.add_handler(CommandHandler("yordam", cmd_yordam, filters=shaxsiy))
    app.add_handler(CommandHandler("help", cmd_yordam, filters=shaxsiy))
    app.add_handler(CommandHandler("bekor", cmd_bekor, filters=shaxsiy))
    app.add_handler(CommandHandler("stats", cmd_stats, filters=shaxsiy))
    app.add_handler(CommandHandler("xabar", cmd_xabar, filters=shaxsiy))
    app.add_handler(CommandHandler("stiker", cmd_stiker, filters=shaxsiy))
    app.add_handler(CommandHandler("zaxira", cmd_zaxira, filters=shaxsiy))
    app.add_handler(CallbackQueryHandler(on_tugma))
    app.add_handler(ChatMemberHandler(on_bot_qoshildi, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(shaxsiy & ~filters.COMMAND, on_xabar))
    app.add_error_handler(on_xato)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=False)


if __name__ == "__main__":
    main()
