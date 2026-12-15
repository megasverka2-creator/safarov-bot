# -*- coding: utf-8 -*-
"""
KANAL yordamchilari: kanalni topish va botning huquqlarini tekshirish.

Kanalni uch xil ko'rsatish mumkin:
  @kanal  ·  https://t.me/kanal  ·  kanaldan biror postni botga forward qilish
"""

import re

from telegram import Chat
from telegram.constants import ChatMemberStatus

ADMINLAR = (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER)


class Xato(Exception):
    """Foydalanuvchiga ko'rsatsa bo'ladigan xato."""

    def __init__(self, matn):
        super().__init__(matn)
        self.matn = matn


def ref_ajrat(matn):
    """'@kanal', 'kanal', 't.me/kanal', '-100123' -> get_chat uchun qiymat."""
    matn = (matn or "").strip()
    m = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/([A-Za-z0-9_]{4,64})/?$", matn)
    if m:
        return "@" + m.group(1)
    if re.fullmatch(r"-100\d{5,}", matn):
        return int(matn)
    if re.fullmatch(r"@[A-Za-z][A-Za-z0-9_]{3,63}", matn):
        return matn
    return None


def forward_kanali(xabar):
    """Kanaldan forward qilingan xabar bo'lsa — o'sha Chat, aks holda None."""
    kelib = getattr(xabar, "forward_origin", None)
    chat = getattr(kelib, "chat", None) if kelib is not None else None
    if chat is not None and chat.type == Chat.CHANNEL:
        return chat
    return None


async def malumot(bot, ref):
    """Kanalni topadi, bot admin va post yoza olishini tekshiradi.
    Qaytadi: {chat_id, username, nomi}. Muammo bo'lsa — Xato."""
    try:
        chat = await bot.get_chat(ref)
    except Exception:
        raise Xato("Kanal topilmadi. Username to'g'ri yozilganini tekshiring "
                   "yoki kanaldan biror postni shu yerga forward qiling.")
    if chat.type != Chat.CHANNEL:
        raise Xato("Bu kanal emas. Hozircha faqat kanallar bilan ishlayman.")
    nomi = chat.title or (f"@{chat.username}" if chat.username else "Kanal")
    men = await bot.get_me()
    try:
        a = await bot.get_chat_member(chat.id, men.id)
    except Exception:
        a = None
    if a is None or a.status not in ADMINLAR:
        raise Xato(f"Avval meni «{nomi}» kanaliga admin qilib qo'shing, "
                   "keyin qayta urinib ko'ring.")
    if not getattr(a, "can_post_messages", False):
        raise Xato(f"«{nomi}» kanalida menga «Xabar joylash» huquqini bering.")
    return {"chat_id": chat.id, "username": chat.username, "nomi": nomi}


async def adminmi(bot, chat_id, uid):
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
