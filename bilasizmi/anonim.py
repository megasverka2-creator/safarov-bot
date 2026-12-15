# -*- coding: utf-8 -*-
"""
ANONIM SAVOL-JAVOB
==================
Kim xohlasa — o'z "savol qutisi"ni ochadi. Ikki xil quti bor:

  SHAXSIY  — havolani do'stlariga yoki profiliga qo'yadi. Kim savol yozsa,
             egasiga ismsiz keladi; egasi javob yozsa — javob savol
             bergan odamga (yana ismsiz) boradi.
  KANAL    — kanal egasi botni kanaliga admin qiladi. Bot o'zi so'raydi:
             "Anonim savollarni yoqaymi?" Yoqilsa, kanalga "Anonim savol
             berish" tugmali e'lon chiqadi. Obunachi savol yozadi -> egasiga
             keladi -> egasi javob yozib TASDIQLAYDI -> savol va javob
             kanalga AVTOMATIK chiqadi, savol bergan odamga ham xabar boradi.

ANONIMLIK: savol bergan odamning ID'si faqat bazada turadi — quti egasiga
hech qachon ko'rsatilmaydi. Egasi faqat "bloklash" qila oladi (kimligini
bilmagan holda).

Chatdagi holatlar (context.user_data, har foydalanuvchiniki alohida;
bot.py foydalanuvchi xabarlarini ketma-ket ishlaydi):
  "savol"  — {kod, vaqt}   savol yozish kutilmoqda
  "javob"  — {id, vaqt}    egasi javob yozishi kutilmoqda
  "qoralama" — {id: javob} tasdiqlash oldidan javob matni
  "kanal"  — vaqt          kanal nomi/forward kutilmoqda
"""

import asyncio
import logging
import secrets
import time
from contextlib import closing
from urllib.parse import quote

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update, WebAppInfo
from telegram.constants import ChatMemberStatus
from telegram.error import Forbidden
from telegram.ext import (CallbackQueryHandler, ChatMemberHandler, CommandHandler,
                          ContextTypes, MessageHandler, filters)

import baza
import kanal
import server
import sozlama

log = logging.getLogger(__name__)

SAVOL_MAKS = 1000
JAVOB_MAKS = 2500
SOATLIK_CHEGARA = 6           # bir odam bir qutiga soatiga shuncha savol
HOLAT_MUDDATI = 30 * 60       # kutish holati shuncha vaqtdan keyin tugaydi
_KOD_ALIFBO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _hozir():
    return int(time.time())


async def _b(fn, *a):
    return await asyncio.to_thread(fn, *a)


def _kb(*qatorlar):
    qatorlar = [[t for t in q if t] for q in qatorlar]
    return InlineKeyboardMarkup([q for q in qatorlar if q])


def savol_havolasi(kod):
    return f"https://t.me/{sozlama.BOT_NOMI}?start=a_{kod}"


# ======================================================================
# BAZA
# ======================================================================
def _quti(q):
    if not q:
        return None
    return {"kod": q[0], "egasi": q[1], "nomi": q[2], "kanal_id": q[3],
            "kanal_username": q[4], "faol": bool(q[5])}


_QUTI_USTUNLAR = "kod, egasi, nomi, kanal_id, kanal_username, faol"


def quti_ol(kod):
    with closing(baza.ulan()) as c:
        return _quti(c.execute(f"SELECT {_QUTI_USTUNLAR} FROM qutilar WHERE kod=?",
                               ((kod or "").upper()[:16],)).fetchone())


def _yangi_kod(c):
    while True:
        kod = "".join(secrets.choice(_KOD_ALIFBO) for _ in range(8))
        if not c.execute("SELECT 1 FROM qutilar WHERE kod=?", (kod,)).fetchone():
            return kod


def shaxsiy_quti(egasi, nomi):
    """Egasining shaxsiy qutisi — bo'lmasa ochiladi."""
    with closing(baza.ulan()) as c:
        c.execute("BEGIN IMMEDIATE")
        q = c.execute(f"SELECT {_QUTI_USTUNLAR} FROM qutilar "
                      "WHERE egasi=? AND kanal_id IS NULL AND faol=1", (egasi,)).fetchone()
        if q:
            c.commit()
            return _quti(q)
        kod = _yangi_kod(c)
        c.execute("INSERT INTO qutilar (kod, egasi, nomi, yaratildi) VALUES (?,?,?,?)",
                  (kod, egasi, baza.toza_matn(nomi, 64) or "Savol qutisi", _hozir()))
        c.commit()
    return quti_ol(kod)


def kanal_qutisi(egasi, kanal_id, username, nomi):
    """Kanalga ulangan quti. Kanalda bittadan ortiq quti bo'lmaydi: boshqa
    admin qayta ulasa — savollar endi unga keladi."""
    with closing(baza.ulan()) as c:
        c.execute("BEGIN IMMEDIATE")
        q = c.execute("SELECT kod FROM qutilar WHERE kanal_id=?", (kanal_id,)).fetchone()
        if q:
            kod = q[0]
            c.execute("UPDATE qutilar SET egasi=?, nomi=?, kanal_username=?, faol=1 "
                      "WHERE kod=?", (egasi, baza.toza_matn(nomi, 64), username, kod))
        else:
            kod = _yangi_kod(c)
            c.execute("INSERT INTO qutilar (kod, egasi, nomi, kanal_id, kanal_username, "
                      "yaratildi) VALUES (?,?,?,?,?,?)",
                      (kod, egasi, baza.toza_matn(nomi, 64), kanal_id, username, _hozir()))
        c.commit()
    return quti_ol(kod)


def qutilarim(egasi):
    with closing(baza.ulan()) as c:
        return [dict(_quti(q[:6]), yangi=q[6], javob=q[7]) for q in c.execute("""
            SELECT q.kod, q.egasi, q.nomi, q.kanal_id, q.kanal_username, q.faol,
                   SUM(CASE WHEN s.holat='yangi' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN s.holat='javob' THEN 1 ELSE 0 END)
            FROM qutilar q LEFT JOIN anon_savollar s ON s.kod = q.kod
            WHERE q.egasi=? AND q.faol=1 GROUP BY q.kod ORDER BY q.yaratildi""",
                                                                   (egasi,))]


def quti_ochir(kod, egasi):
    with closing(baza.ulan()) as c:
        n = c.execute("UPDATE qutilar SET faol=0 WHERE kod=? AND egasi=?",
                      (kod, egasi)).rowcount
        c.commit()
        return n > 0


def savol_qosh(kod, uid, matn):
    """Qaytadi: savol id. Bloklangan yoki juda tez yozsa — baza.Xato."""
    with closing(baza.ulan()) as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM anon_blok WHERE kod=? AND uid=?", (kod, uid)).fetchone():
            c.rollback()
            raise baza.Xato("blok", "Bu qutiga savol yubora olmaysiz.")
        soni = c.execute("SELECT COUNT(*) FROM anon_savollar WHERE kod=? AND yuboruvchi=? "
                         "AND yaratildi>?", (kod, uid, _hozir() - 3600)).fetchone()[0]
        if soni >= SOATLIK_CHEGARA:
            c.rollback()
            raise baza.Xato("chegara", "Juda ko'p savol yubordingiz. Bir soatdan keyin urinib ko'ring.")
        sid = c.execute("INSERT INTO anon_savollar (kod, yuboruvchi, matn, yaratildi) "
                        "VALUES (?,?,?,?)", (kod, uid, matn, _hozir())).lastrowid
        c.commit()
        return sid


def savol_ol(sid):
    with closing(baza.ulan()) as c:
        q = c.execute("SELECT s.id, s.kod, s.yuboruvchi, s.matn, s.holat, s.javob, "
                      f"q.{_QUTI_USTUNLAR.replace(', ', ', q.')} "
                      "FROM anon_savollar s JOIN qutilar q ON q.kod = s.kod WHERE s.id=?",
                      (sid,)).fetchone()
    if not q:
        return None
    return {"id": q[0], "kod": q[1], "yuboruvchi": q[2], "matn": q[3], "holat": q[4],
            "javob": q[5], "quti": _quti(q[6:])}


def savol_yangila(sid, holat, javob=None, post_id=None):
    with closing(baza.ulan()) as c:
        c.execute("UPDATE anon_savollar SET holat=?, javob=COALESCE(?, javob), "
                  "post_id=COALESCE(?, post_id), javob_vaqti=? WHERE id=?",
                  (holat, javob, post_id, _hozir(), sid))
        c.commit()


def bloklash(kod, uid):
    with closing(baza.ulan()) as c:
        c.execute("INSERT OR IGNORE INTO anon_blok (kod, uid) VALUES (?,?)", (kod, uid))
        c.commit()


def javobsizlar(kod, limit=10):
    with closing(baza.ulan()) as c:
        return [r[0] for r in c.execute(
            "SELECT id FROM anon_savollar WHERE kod=? AND holat='yangi' "
            "ORDER BY id LIMIT ?", (kod, limit))]


# ======================================================================
# MAJBURIY OBUNA (quti ochish ham "tuzish" — test tuzish kabi)
# ======================================================================
async def obuna_tosigi(xabar, uid, davomi):
    """Obuna bo'lmagan kanal bo'lsa — tugmalar bilan so'raydi va False."""
    holat = await server.obuna_holati(uid, yangila=True)
    qolgan = [k for k in holat if not k["obuna"]]
    if not qolgan:
        return True
    qatorlar = [[InlineKeyboardButton(f"📢 {k['nomi']}", url=k["havola"])] for k in qolgan]
    qatorlar.append([InlineKeyboardButton("✅ Obuna bo'ldim", callback_data=f"an:obn:{davomi}")])
    await xabar.reply_text(
        "Bir qadam qoldi 🙂\n\nDavom etish uchun quyidagi kanal"
        + ("lar" if len(qolgan) > 1 else "") + "ga obuna bo'ling, keyin «Obuna bo'ldim» ni bosing.",
        reply_markup=InlineKeyboardMarkup(qatorlar))
    return False


# ======================================================================
# MENYU
# ======================================================================
MENYU_MATNI = (
    "🤫 Anonim savol-javob\n\n"
    "📬 Shaxsiy quti — havolani do'stlaringizga yoki profilingizga qo'ying. "
    "Kim savol yozsa, ismi sizga ko'rinmaydi.\n\n"
    "📢 Kanal uchun — obunachilar anonim savol yuboradi, siz javob yozib "
    "tasdiqlaysiz, savol va javob kanalga o'zi chiqadi."
)


def menyu_tugmalari():
    return _kb([InlineKeyboardButton("📬 Shaxsiy savol qutim", callback_data="an:shaxsiy")],
               [InlineKeyboardButton("📢 Kanalimga ulash", callback_data="an:kanal")],
               [InlineKeyboardButton("📋 Qutilarim", callback_data="an:qutilar")])


async def cmd_anonim(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(MENYU_MATNI, reply_markup=menyu_tugmalari())


async def _shaxsiy(xabar, user, context):
    if not await obuna_tosigi(xabar, user.id, "shaxsiy"):
        return
    q = await _b(shaxsiy_quti, user.id, user.first_name or "Savol qutisi")
    havola = savol_havolasi(q["kod"])
    ulash = (f"https://t.me/share/url?url={quote(havola)}"
             f"&text={quote('Menga anonim savol bering 🤫 Ismingiz ko‘rinmaydi!')}")
    await xabar.reply_text(
        "📬 Anonim savol qutingiz tayyor!\n\n"
        "Havolani do'stlaringizga yuboring yoki profilingizga qo'ying — "
        "kim savol yozsa, ismi sizga ko'rinmaydi:\n\n" + havola,
        disable_web_page_preview=True,
        reply_markup=_kb([InlineKeyboardButton("📤 Do'stlarga yuborish", url=ulash)]))


KANAL_YORDAM = (
    "📢 Kanalga ulash — 2 qadam:\n\n"
    "1️⃣ Botni kanalingizga ADMIN qilib qo'shing («Xabar joylash» huquqi bilan).\n"
    "   Shundan keyin bot o'zi sizga yozadi.\n\n"
    "2️⃣ Yoki kanaldan istalgan postni shu yerga forward qiling, yoki "
    "kanal nomini yozing (masalan @kanalim)."
)


async def _kanal_ulash(xabar, user, context, ref):
    """Tekshiradi va kanal qutisini ochadi."""
    bot = context.bot
    try:
        k = await kanal.kanal_malumoti(bot, ref, post_kerak=True)
    except baza.Xato as e:
        await xabar.reply_text(e.matn)
        return
    if not await kanal.adminmi(bot, k["chat_id"], user.id):
        await xabar.reply_text(f"Siz «{k['nomi']}» kanalida admin emassiz — "
                               "faqat kanal adminlari ulay oladi.")
        return
    if not await obuna_tosigi(xabar, user.id, f"ulash:{k['chat_id']}"):
        return
    q = await _b(kanal_qutisi, user.id, k["chat_id"], k["username"], k["nomi"])
    context.user_data.pop("kanal", None)
    await xabar.reply_text(
        f"✅ «{k['nomi']}» ulandi!\n\n"
        "Endi kanalga e'lon chiqaring — obunachilar tugmani bosib anonim savol "
        "yuboradi. Savollar shu yerga keladi, javobingizni tasdiqlasangiz — "
        "kanalga o'zi chiqadi.\n\nSavol havolasi: " + savol_havolasi(q["kod"]),
        disable_web_page_preview=True,
        reply_markup=_kb([InlineKeyboardButton("📌 Kanalga e'lon chiqarish",
                                               callback_data=f"an:elon:{q['kod']}")]))


ELON_MATNI = (
    "🤫 Anonim savol-javob\n\n"
    "Savolingiz bormi? Ismingiz hech kimga ko'rinmaydi — bemalol so'rang.\n"
    "Eng qiziq savollarga shu kanalda javob beramiz 👇"
)


def savol_tugmasi(kod):
    return _kb([InlineKeyboardButton("🤫 Anonim savol berish", url=savol_havolasi(kod))])


async def _elon(xabar, user, context, kod):
    q = await _b(quti_ol, kod)
    if not q or q["egasi"] != user.id or not q["kanal_id"]:
        await xabar.reply_text("Bu quti topilmadi.")
        return
    try:
        post = await context.bot.send_message(q["kanal_id"], ELON_MATNI,
                                              reply_markup=savol_tugmasi(kod))
    except Exception as e:
        await xabar.reply_text(f"Kanalga chiqarib bo'lmadi: {e}\n\n"
                               "Botda «Xabar joylash» huquqi borligini tekshiring.")
        return
    await xabar.reply_text(
        "📌 E'lon kanalga chiqdi! Uni kanalda yuqoriga qadab (pin) qo'ysangiz, "
        "obunachilar doim ko'rib turadi.",
        reply_markup=_kb([InlineKeyboardButton(
            "👀 Postni ko'rish",
            url=kanal.post_havolasi(q["kanal_id"], q["kanal_username"], post.message_id))]))


async def _qutilar(xabar, user):
    royxat = await _b(qutilarim, user.id)
    if not royxat:
        await xabar.reply_text("Hali savol qutingiz yo'q.", reply_markup=menyu_tugmalari())
        return
    qatorlar, tugmalar = [], []
    for q in royxat:
        turi = "📢" if q["kanal_id"] else "📬"
        yangi = q["yangi"] or 0
        qatorlar.append(f"{turi} {q['nomi']} — javobsiz: {yangi}, javob berilgan: {q['javob'] or 0}\n"
                        f"   {savol_havolasi(q['kod'])}")
        if yangi:
            tugmalar.append([InlineKeyboardButton(f"📥 {q['nomi']}: javobsizlar ({yangi})",
                                                  callback_data=f"an:q:{q['kod']}")])
    await xabar.reply_text("📋 Qutilaringiz:\n\n" + "\n\n".join(qatorlar),
                           disable_web_page_preview=True,
                           reply_markup=InlineKeyboardMarkup(tugmalar) if tugmalar else None)


# ======================================================================
# SAVOL BERISH (anonim)
# ======================================================================
async def savol_boshla(update: Update, context: ContextTypes.DEFAULT_TYPE, kod):
    """/start a_KOD"""
    q = await _b(quti_ol, kod)
    if not q or not q["faol"]:
        await update.message.reply_text("😕 Bu savol qutisi topilmadi yoki yopilgan.",
                                        reply_markup=menyu_tugmalari())
        return
    context.user_data["savol"] = {"kod": q["kod"], "vaqt": time.time()}
    context.user_data.pop("javob", None)
    qayerga = f"«{q['nomi']}» kanaliga" if q["kanal_id"] else f"{q['nomi']}ga"
    await update.message.reply_text(
        f"🤫 {qayerga} anonim savol\n\n"
        "Savolingizni bitta xabarda yozing — ismingiz hech kimga ko'rinmaydi.\n"
        "Bekor qilish: /bekor")


async def _savolni_qabul(update, context, holat):
    xabar = update.message
    matn = (xabar.text or "").strip()
    if len(matn) < 3:
        await xabar.reply_text("Savol juda qisqa — biroz batafsilroq yozing.")
        return
    if len(matn) > SAVOL_MAKS:
        await xabar.reply_text(f"Savol juda uzun ({len(matn)} belgi). {SAVOL_MAKS} belgidan oshmasin.")
        return
    q = await _b(quti_ol, holat["kod"])
    if not q or not q["faol"]:
        context.user_data.pop("savol", None)
        await xabar.reply_text("😕 Bu savol qutisi yopilgan.")
        return
    try:
        sid = await _b(savol_qosh, q["kod"], update.effective_user.id, matn)
    except baza.Xato as e:
        context.user_data.pop("savol", None)
        await xabar.reply_text(e.matn)
        return
    context.user_data.pop("savol", None)
    await xabar.reply_text(
        "✅ Savolingiz anonim yuborildi!\nJavob berilsa, sizga xabar beramiz.",
        reply_markup=_kb([InlineKeyboardButton("❓ Yana savol berish", url=savol_havolasi(q["kod"]))],
                         [InlineKeyboardButton("🤫 O'zimga ham savol qutisi", callback_data="an:menu")]))
    await _egasiga_yubor(context.bot, sid)


def _savol_tugmalari(sid):
    return _kb([InlineKeyboardButton("✍️ Javob berish", callback_data=f"an:j:{sid}")],
               [InlineKeyboardButton("❌ O'chirish", callback_data=f"an:r:{sid}"),
                InlineKeyboardButton("🚫 Bloklash", callback_data=f"an:b:{sid}")])


async def _egasiga_yubor(bot, sid):
    s = await _b(savol_ol, sid)
    q = s["quti"]
    sarlavha = f"📩 Yangi anonim savol · «{q['nomi']}»" if q["kanal_id"] else "📩 Yangi anonim savol"
    try:
        await bot.send_message(q["egasi"], f"{sarlavha}\n\n{s['matn']}",
                               reply_markup=_savol_tugmalari(sid))
    except Forbidden:
        await _b(baza.bloklagan, q["egasi"])
    except Exception as e:
        log.warning("Anonim savol egasiga ketmadi (%s): %s", sid, e)


# ======================================================================
# JAVOB BERISH (egasi)
# ======================================================================
async def _egasi_savoli(query, sid):
    s = await _b(savol_ol, sid)
    if not s or s["quti"]["egasi"] != query.from_user.id:
        await query.answer("Bu savol topilmadi", show_alert=True)
        return None
    return s


def _korinish(s, javob):
    return f"❓ {s['matn']}\n\n💬 {javob}"


async def _javobni_qabul(update, context, holat):
    xabar = update.message
    javob = (xabar.text or "").strip()
    if not javob:
        await xabar.reply_text("Javobni matn bilan yozing.")
        return
    if len(javob) > JAVOB_MAKS:
        await xabar.reply_text(f"Javob juda uzun. {JAVOB_MAKS} belgidan oshmasin.")
        return
    s = await _b(savol_ol, holat["id"])
    context.user_data.pop("javob", None)
    if not s or s["quti"]["egasi"] != update.effective_user.id:
        return
    context.user_data.setdefault("qoralama", {})[s["id"]] = javob
    qayerga = "kanalga chiqadi" if s["quti"]["kanal_id"] else "savol bergan odamga boradi"
    await xabar.reply_text(
        f"Tekshiring — tasdiqlasangiz {qayerga}:\n\n" + _korinish(s, javob),
        reply_markup=_kb([InlineKeyboardButton("✅ Tasdiqlash", callback_data=f"an:p:{s['id']}")],
                         [InlineKeyboardButton("✏️ Qayta yozish", callback_data=f"an:j:{s['id']}"),
                          InlineKeyboardButton("✖️ Bekor", callback_data="an:x")]))


async def _chiqar(query, context, sid):
    s = await _egasi_savoli(query, sid)
    if not s:
        return
    if s["holat"] == "javob":
        await query.answer("Bu savolga allaqachon javob berilgan")
        return
    javob = context.user_data.get("qoralama", {}).get(sid)
    if not javob:
        await query.answer("Javob topilmadi — qayta yozing", show_alert=True)
        return
    q = s["quti"]
    bot = context.bot
    post_havola = None
    if q["kanal_id"]:
        matn = f"❓ Anonim savol:\n{s['matn']}\n\n💬 Javob:\n{javob}"
        try:
            post = await bot.send_message(q["kanal_id"], matn[:4096],
                                          reply_markup=savol_tugmasi(q["kod"]))
        except Exception as e:
            await query.answer()
            await query.message.reply_text(f"Kanalga chiqarib bo'lmadi: {e}\n\n"
                                           "Bot kanalda admin va «Xabar joylash» huquqi bor-yo'qligini tekshiring.")
            return
        post_havola = kanal.post_havolasi(q["kanal_id"], q["kanal_username"], post.message_id)
        await _b(savol_yangila, sid, "javob", javob, post.message_id)
        bildirish = ("💬 Anonim savolingizga kanalda javob berildi!\n\n" + _korinish(s, javob))
        tugma = _kb([InlineKeyboardButton("👀 Kanalda ko'rish", url=post_havola)])
    else:
        await _b(savol_yangila, sid, "javob", javob)
        bildirish = "💬 Anonim savolingizga javob keldi!\n\n" + _korinish(s, javob)
        tugma = _kb([InlineKeyboardButton("❓ Yana savol berish", url=savol_havolasi(q["kod"]))])
    context.user_data.get("qoralama", {}).pop(sid, None)
    try:
        await bot.send_message(s["yuboruvchi"], bildirish[:4096], reply_markup=tugma)
    except Exception:
        pass                       # savol bergan odam botni bloklagan bo'lishi mumkin
    await query.answer("Tayyor ✅")
    await query.edit_message_text(
        ("✅ Kanalga chiqdi!\n\n" if q["kanal_id"] else "✅ Javob yuborildi!\n\n")
        + _korinish(s, javob)[:3900],
        reply_markup=_kb([InlineKeyboardButton("👀 Postni ko'rish", url=post_havola)]) if post_havola else None)


# ======================================================================
# KANALGA QO'SHILGANDA — o'zi taklif qiladi
# ======================================================================
async def on_bot_qoshildi(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Botni kanalga admin qilishganda — qo'shgan odamga yozadi."""
    o = update.my_chat_member
    if o is None or o.chat.type not in ("channel", "supergroup"):
        return
    eski, yangi = o.old_chat_member.status, o.new_chat_member.status
    if yangi != ChatMemberStatus.ADMINISTRATOR or eski == ChatMemberStatus.ADMINISTRATOR:
        return
    kim = o.from_user
    if kim is None or kim.is_bot:
        return
    tugmalar = [[InlineKeyboardButton("✅ Anonim savollarni yoqish",
                                      callback_data=f"an:ulash:{o.chat.id}")]]
    if sozlama.ADMIN_ID and kim.id == sozlama.ADMIN_ID:
        tugmalar.append([InlineKeyboardButton("📢 Majburiy obuna kanali qilish",
                                              callback_data=f"kfw:o:{o.chat.id}")])
    try:
        await context.bot.send_message(
            kim.id,
            f"👋 Meni «{o.chat.title}» kanaliga admin qildingiz!\n\n"
            "Kanalda anonim savol-javob o'tkazamizmi? Obunachilar ismsiz savol "
            "yuboradi, siz javob yozib tasdiqlaysiz — kanalga o'zi chiqadi.",
            reply_markup=InlineKeyboardMarkup(tugmalar))
    except Exception:
        pass                       # qo'shgan odam botni hali ochmagan


async def kanal_forward(update, context, chat):
    """Oddiy foydalanuvchi kanal postini forward qildi — ulashni taklif."""
    await update.message.reply_text(
        f"«{chat.title}» kanalida anonim savol-javobni yoqaymi?",
        reply_markup=_kb([InlineKeyboardButton("✅ Ha, yoqish", callback_data=f"an:ulash:{chat.id}")]))


# ======================================================================
# CALLBACK va MATN yo'naltirgich
# ======================================================================
async def on_tugma(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = query.from_user
    qism = (query.data or "").split(":")
    amal = qism[1] if len(qism) > 1 else ""
    xabar = query.message

    if amal == "obn":                    # obunadan keyin — davom
        davomi = qism[2:]
        if davomi[:1] == ["shaxsiy"]:
            await query.answer()
            return await _shaxsiy(xabar, user, context)
        if davomi[:1] == ["ulash"] and len(davomi) > 1:
            await query.answer()
            return await _kanal_ulash(xabar, user, context, int(davomi[1]))
        return await query.answer()
    if amal == "menu":
        await query.answer()
        return await xabar.reply_text(MENYU_MATNI, reply_markup=menyu_tugmalari())
    if amal == "shaxsiy":
        await query.answer()
        return await _shaxsiy(xabar, user, context)
    if amal == "kanal":
        await query.answer()
        context.user_data["kanal"] = time.time()
        return await xabar.reply_text(KANAL_YORDAM)
    if amal == "qutilar":
        await query.answer()
        return await _qutilar(xabar, user)
    if amal == "ulash" and len(qism) > 2:
        await query.answer()
        return await _kanal_ulash(xabar, user, context, int(qism[2]))
    if amal == "elon" and len(qism) > 2:
        await query.answer()
        return await _elon(xabar, user, context, qism[2])
    if amal == "x":
        context.user_data.pop("javob", None)
        await query.answer("Bekor qilindi")
        return await query.edit_message_reply_markup(None)
    if amal == "q" and len(qism) > 2:     # javobsiz savollarni qayta ko'rsatish
        q = await _b(quti_ol, qism[2])
        if not q or q["egasi"] != user.id:
            return await query.answer("Topilmadi", show_alert=True)
        await query.answer()
        for sid in await _b(javobsizlar, q["kod"]):
            await _egasiga_yubor(context.bot, sid)
        return

    try:
        sid = int(qism[2])
    except (IndexError, ValueError):
        return await query.answer()
    if amal == "j":
        s = await _egasi_savoli(query, sid)
        if not s:
            return
        if s["holat"] != "yangi":
            return await query.answer("Bu savol allaqachon ko'rilgan")
        context.user_data["javob"] = {"id": sid, "vaqt": time.time()}
        context.user_data.pop("savol", None)
        await query.answer()
        return await xabar.reply_text(f"✍️ Javobingizni yozing:\n\n❓ {s['matn'][:500]}\n\nBekor qilish: /bekor")
    if amal == "p":
        return await _chiqar(query, context, sid)
    if amal in ("r", "b"):
        s = await _egasi_savoli(query, sid)
        if not s:
            return
        await _b(savol_yangila, sid, "rad")
        if amal == "b":
            await _b(bloklash, s["kod"], s["yuboruvchi"])
        await query.answer("Bajarildi")
        izoh = "🚫 Bloklandi — bu odam endi sizga savol yubora olmaydi." if amal == "b" \
            else "❌ O'chirildi."
        return await query.edit_message_text(f"{izoh}\n\n{s['matn'][:3500]}")
    await query.answer()


def _yangi(holat):
    return holat and time.time() - holat.get("vaqt", 0) < HOLAT_MUDDATI


async def on_matn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Shaxsiy chatdagi oddiy matn — kutilayotgan holatga qarab."""
    ud = context.user_data
    if _yangi(ud.get("javob")):
        return await _javobni_qabul(update, context, ud["javob"])
    kanal_kutish = ud.get("kanal")
    if kanal_kutish and time.time() - kanal_kutish < HOLAT_MUDDATI:
        ref = kanal.ref_ajrat(update.message.text)
        if ref:
            return await _kanal_ulash(update.message, update.effective_user, context, ref)
    if _yangi(ud.get("savol")):
        return await _savolni_qabul(update, context, ud["savol"])
    await update.message.reply_text(
        "Nima qilamiz? 🙂",
        reply_markup=_kb(
            [InlineKeyboardButton("🧩 Test tuzish", web_app=_webapp("#yarat"))] if sozlama.webapp_url() else [],
            [InlineKeyboardButton("🤫 Anonim savollar", callback_data="an:menu")]))


def _webapp(yol):
    return WebAppInfo(sozlama.webapp_url() + yol)


async def cmd_bekor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bor = any(context.user_data.pop(k, None) for k in ("savol", "javob", "kanal"))
    await update.message.reply_text("Bekor qilindi." if bor else "Bekor qiladigan narsa yo'q.")


def register(app):
    app.add_handler(CommandHandler("anonim", cmd_anonim))
    app.add_handler(CommandHandler("bekor", cmd_bekor))
    app.add_handler(CallbackQueryHandler(on_tugma, pattern=r"^an:"))
    app.add_handler(ChatMemberHandler(on_bot_qoshildi, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(
        filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND & ~filters.FORWARDED,
        on_matn))
