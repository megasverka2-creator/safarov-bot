# -*- coding: utf-8 -*-
"""
MEMLAR — test yechayotganda to'g'ri/noto'g'ri javobdan keyin chiqadigan
kulgili qisqa videolar (GIF) va stikerlar.

Ikki manba:
  1) Repodagi bilasizmi/memlar/togri/*.mp4 va memlar/xato/*.mp4
     (ovozsiz, kichik mp4 — Telegram ichidagi brauzer GIF'dan ko'ra
     mp4'ni tezroq va yengilroq o'ynatadi).
  2) Telegram stikerpaketlari. Admin botga  /mem_stiker <havola>  yozadi,
     bot paketni o'z tokeni bilan yuklab, DATA_DIR/memlar/ ga saqlaydi
     (volume'da — deploy'dan keyin ham qoladi). Har stiker emojisiga
     qarab "to'g'ri" yoki "xato" guruhiga tushadi; emoji aniq bo'lmasa —
     ikkalasiga ham.

Mini App ro'yxatni /api/test javobidagi "memlar" maydonidan oladi,
fayllarni esa /mem/... manzilidan.
"""

import json
import logging
import os
import re
import threading

log = logging.getLogger(__name__)

ILDIZ = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.join(ILDIZ, "memlar")
DATA_DIR = os.environ.get("DATA_DIR", ".")
STIKER_DIR = os.path.join(DATA_DIR, "memlar")
ROYXAT = os.path.join(STIKER_DIR, "stikerlar.json")

TURLAR = ("togri", "xato")
TUR_MIME = {".mp4": "video/mp4", ".webm": "video/webm", ".webp": "image/webp",
            ".gif": "image/gif", ".png": "image/png", ".jpg": "image/jpeg"}

# Stiker emojisiga qarab guruh. Ro'yxatda yo'q emoji — ikkala guruhga.
TOGRI_EMOJI = set("😀😃😄😁😆😊🙂😎🤩🥳😍🥰😘😏🤗👍👏🙌💪🔥🎉🎊✨⭐🌟💯🏆🥇👌✅❤💖😇🤝😋😜😝🕺💃")
XATO_EMOJI = set("😢😭😞😔😟😕🙁☹😣😖😫😩😤😠😡🤬🤦🤷😱😨😰😳🙄😒😐😑🤨🧐💀☠👎❌🚫😬🥲🤡🙈😓😪🤯😵🫠🫤🤢")

_qulf = threading.Lock()


# ----------------------------------------------------------------------
# Ro'yxat
# ----------------------------------------------------------------------
def _stikerlar():
    try:
        with open(ROYXAT, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        log.warning("stikerlar.json o'qilmadi: %s", e)
        return {}


def _saqla(data):
    os.makedirs(STIKER_DIR, exist_ok=True)
    vaqtincha = ROYXAT + ".tmp"
    with open(vaqtincha, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(vaqtincha, ROYXAT)


def _element(yol):
    ken = os.path.splitext(yol)[1].lower()
    return {"u": "mem/" + yol, "v": ken in (".mp4", ".webm"),
            "w": ken == ".webm"}


def royxat():
    """{"togri": [{u, v, w}], "xato": [...]}  — u: manzil, v: video mi,
    w: webm mi (iPhone webm'ni o'ynata olmasa, mijoz uni tashlab ketadi)."""
    natija = {t: [] for t in TURLAR}
    for tur in TURLAR:
        papka = os.path.join(REPO_DIR, tur)
        if os.path.isdir(papka):
            for nom in sorted(os.listdir(papka)):
                if os.path.splitext(nom)[1].lower() in TUR_MIME:
                    natija[tur].append(_element(f"{tur}/{nom}"))
    for paket, ichi in _stikerlar().items():
        for s in ichi.get("stikerlar", []):
            el = _element(f"s/{paket}/{s['f']}")
            for tur in (TURLAR if s["tur"] == "ikki" else (s["tur"],)):
                natija[tur].append(el)
    return natija


def fayl_yoli(yol):
    """/mem/<yol> → diskdagi fayl (yoki None). Faqat ruxsat etilgan
    papkalar va kengaytmalar; '..' bilan tashqariga chiqib bo'lmaydi."""
    if not re.fullmatch(r"[A-Za-z0-9_./-]{1,160}", yol) or ".." in yol:
        return None, None
    ken = os.path.splitext(yol)[1].lower()
    if ken not in TUR_MIME:
        return None, None
    if yol.startswith("s/"):
        asos, ichki = STIKER_DIR, yol
    else:
        asos, ichki = REPO_DIR, yol
        if ichki.split("/")[0] not in TURLAR:
            return None, None
    toliq = os.path.realpath(os.path.join(asos, ichki))
    if not toliq.startswith(os.path.realpath(asos) + os.sep) or not os.path.isfile(toliq):
        return None, None
    return toliq, TUR_MIME[ken]


# ----------------------------------------------------------------------
# Stikerpaket
# ----------------------------------------------------------------------
def paket_nomi(matn):
    """'https://t.me/addstickers/Abc_by_fStikBot' yoki 'Abc_by_fStikBot' → nom."""
    matn = (matn or "").strip()
    m = re.search(r"addstickers/([A-Za-z0-9_]+)", matn)
    if m:
        return m.group(1)
    return matn if re.fullmatch(r"[A-Za-z0-9_]{1,64}", matn) else None


def emoji_turi(emoji):
    belgilar = set(emoji or "")
    if belgilar & TOGRI_EMOJI and not belgilar & XATO_EMOJI:
        return "togri"
    if belgilar & XATO_EMOJI and not belgilar & TOGRI_EMOJI:
        return "xato"
    return "ikki"


async def paket_yukla(bot, nom):
    """Paketni yuklab oladi. Qaytaradi: {"togri": n, "xato": n, "ikki": n,
    "otkazildi": n, "nom": ..., "sarlavha": ...}. Animatsion (.tgs)
    stikerlar brauzerda o'ynamaydi — ular o'tkazib yuboriladi."""
    toplam = await bot.get_sticker_set(nom)
    papka = os.path.join(STIKER_DIR, "s", toplam.name)
    os.makedirs(papka, exist_ok=True)
    stikerlar, hisob = [], {"togri": 0, "xato": 0, "ikki": 0, "otkazildi": 0}
    for st in toplam.stickers:
        if st.is_animated:
            hisob["otkazildi"] += 1
            continue
        ken = ".webm" if st.is_video else ".webp"
        fnom = st.file_unique_id + ken
        manzil = os.path.join(papka, fnom)
        if not os.path.isfile(manzil):
            try:
                f = await bot.get_file(st.file_id)
                await f.download_to_drive(manzil)
            except Exception as e:
                log.warning("Stiker yuklanmadi (%s): %s", st.file_unique_id, e)
                hisob["otkazildi"] += 1
                continue
        tur = emoji_turi(st.emoji)
        hisob[tur] += 1
        stikerlar.append({"f": fnom, "tur": tur, "e": st.emoji or ""})
    with _qulf:
        data = _stikerlar()
        data[toplam.name] = {"sarlavha": toplam.title, "stikerlar": stikerlar}
        _saqla(data)
    hisob.update(nom=toplam.name, sarlavha=toplam.title)
    return hisob


def paket_ochir(nom):
    with _qulf:
        data = _stikerlar()
        topildi = data.pop(nom, None) is not None
        if topildi:
            _saqla(data)
    return topildi


def paketlar():
    return {n: {"sarlavha": p.get("sarlavha", n),
                "soni": len(p.get("stikerlar", []))}
            for n, p in _stikerlar().items()}
