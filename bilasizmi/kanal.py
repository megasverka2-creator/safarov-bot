# -*- coding: utf-8 -*-
"""
KANAL yordamchilari — majburiy obuna (admin) va anonim savollar uchun umumiy.

Kanalni uch xil ko'rsatish mumkin:
  @kanal  ·  https://t.me/kanal  ·  kanaldan biror postni botga forward qilish
Oxirgisi YOPIQ (username'siz) kanallar uchun ham ishlaydi: bot taklif
havolasini o'zi oladi (buning uchun botda "havola orqali taklif" huquqi kerak).
"""

import re

from telegram import Chat
from telegram.constants import ChatMemberStatus

import baza

ADMINLAR = (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)


def ref_ajrat(matn):
    """'@kanal', 'kanal', 't.me/kanal', '-100123' -> get_chat uchun qiymat."""
    matn = (matn or "").strip()
    m = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]{4,64})/?$", matn)
    if m:
        return "@" + m.group(1)
    if re.fullmatch(r"-100\d{5,}", matn):
        return int(matn)
    if re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{3,63}", matn):
        return "@" + matn.lstrip("@")
    return None


def forward_kanali(xabar):
    """Kanaldan forward qilingan xabar bo'lsa — o'sha Chat, aks holda None."""
    kelib = getattr(xabar, "forward_origin", None)
    if kelib is not None and getattr(kelib, "chat", None) is not None:
        chat = kelib.chat
        if chat.type in (Chat.CHANNEL, Chat.SUPERGROUP):
            return chat
    return None


async def kanal_malumoti(bot, ref, post_kerak=False):
    """Kanalni topadi va botning huquqlarini tekshiradi.
    Qaytadi: {chat_id, username, nomi, havola, turi}. Muammo bo'lsa — baza.Xato."""
    try:
        chat = await bot.get_chat(ref)
    except Exception:
        raise baza.Xato("topilmadi",
                        "Kanal topilmadi. @username to'g'ri yozilganini tekshiring "
                        "yoki kanaldan biror postni shu yerga forward qiling.")
    if chat.type not in (Chat.CHANNEL, Chat.SUPERGROUP, Chat.GROUP):
        raise baza.Xato("turi", "Bu kanal yoki guruh emas.")
    nomi = chat.title or (f"@{chat.username}" if chat.username else "Kanal")
    men = await bot.get_me()
    try:
        a = await bot.get_chat_member(chat.id, men.id)
    except Exception:
        a = None
    if a is None or a.status not in ADMINLAR:
        raise baza.Xato("admin_emas",
                        f"Avval botni «{nomi}» kanaliga ADMIN qilib qo'shing, "
                        "keyin qayta urinib ko'ring.")
    if post_kerak and chat.type == Chat.CHANNEL and not getattr(a, "can_post_messages", False):
        raise baza.Xato("post_huquqi",
                        f"«{nomi}» kanalida botga «Xabar joylash» huquqini bering.")
    if chat.username:
        havola = f"https://t.me/{chat.username}"
    else:
        havola = chat.invite_link
        if not havola:
            try:
                havola = await bot.export_chat_invite_link(chat.id)
            except Exception:
                raise baza.Xato("havola",
                                f"«{nomi}» yopiq kanal: botga «Havola orqali taklif "
                                "qilish» huquqini bering.")
    return {"chat_id": chat.id, "username": chat.username, "nomi": nomi,
            "havola": havola, "turi": chat.type}


async def adminmi(bot, chat_id, uid):
    """Foydalanuvchi shu kanalda admin yoki egami."""
    try:
        a = await bot.get_chat_member(chat_id, uid)
        return a.status in ADMINLAR
    except Exception:
        return False


def post_havolasi(chat_id, username, msg_id):
    if username:
        return f"https://t.me/{username}/{msg_id}"
    ichki = str(chat_id).removeprefix("-100")
    return f"https://t.me/c/{ichki}/{msg_id}"
