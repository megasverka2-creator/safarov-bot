# -*- coding: utf-8 -*-
"""
MEMLAR — test yechayotganda javobdan keyin chiqadigan kulgili qisqa
videolar va stikerlar, hamda yaxshi natija (9-10) olganga natija tepasidagi video.

Uch guruh:
  togri — to'g'ri javobdan keyin
  xato  — xato javobdan keyin
  zor   — 9 yoki 10 topgan odamning natija sahifasida (tepada)

Ikki manba:
  1) Repodagi bilasizmi/memlar/<guruh>/*.mp4 (kichik mp4).
  2) Adminlar botning o'ziga stiker yoki GIF yuborib, tugma bilan guruhini
     tanlaydi. Fayl DATA_DIR/memlar/q/ ga (volume) saqlanadi, ro'yxati
     DATA_DIR/memlar/memlar.json da. Xuddi o'sha stikerni qayta yuborsa —
     guruhini almashtirish yoki o'chirish mumkin.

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
QOLDA_DIR = os.path.join(DATA_DIR, "memlar")
ROYXAT = os.path.join(QOLDA_DIR, "memlar.json")

TURLAR = ("togri", "xato", "zor")
TUR_NOMI = {"togri": "To'g'ri javob", "xato": "Xato javob", "zor": "Yaxshi natija (9-10)"}
TUR_MIME = {".mp4": "video/mp4", ".webm": "video/webm", ".webp": "image/webp",
            ".gif": "image/gif", ".png": "image/png", ".jpg": "image/jpeg"}
MAKS_HAJM = 10 * 1024 * 1024

_qulf = threading.Lock()


# ----------------------------------------------------------------------
# Ro'yxat
# ----------------------------------------------------------------------
def _qolda():
    """{file_unique_id: {"f": fayl, "tur": guruh, "k": stiker|gif|video}}"""
    try:
        with open(ROYXAT, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        log.warning("memlar.json o'qilmadi: %s", e)
        return {}


def _saqla(data):
    os.makedirs(QOLDA_DIR, exist_ok=True)
    vaqtincha = ROYXAT + ".tmp"
    with open(vaqtincha, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(vaqtincha, ROYXAT)


def _element(yol, stiker=False):
    ken = os.path.splitext(yol)[1].lower()
    return {"u": "mem/" + yol, "v": ken in (".mp4", ".webm"),
            "w": ken == ".webm", "s": stiker}


def royxat():
    """{"togri": [{u, v, w, s}], "xato": [...], "zor": [...]}
    u: manzil, v: video mi, w: webm mi (iPhone o'ynata olmasa mijoz
    tashlab ketadi), s: stiker mi (shaffof fonda ko'rsatiladi)."""
    natija = {t: [] for t in TURLAR}
    for tur in TURLAR:
        papka = os.path.join(REPO_DIR, tur)
        if os.path.isdir(papka):
            for nom in sorted(os.listdir(papka)):
                if os.path.splitext(nom)[1].lower() in TUR_MIME:
                    natija[tur].append(_element(f"{tur}/{nom}"))
    for m in _qolda().values():
        if m.get("tur") in natija:
            natija[m["tur"]].append(_element("q/" + m["f"], m.get("k") == "stiker"))
    return natija


def sonlar():
    r = royxat()
    return {t: len(r[t]) for t in TURLAR}


def fayl_yoli(yol):
    """/mem/<yol> → diskdagi fayl (yoki None). Faqat ruxsat etilgan
    papkalar va kengaytmalar; '..' bilan tashqariga chiqib bo'lmaydi."""
    if not re.fullmatch(r"[A-Za-z0-9_./-]{1,160}", yol) or ".." in yol:
        return None, None
    ken = os.path.splitext(yol)[1].lower()
    if ken not in TUR_MIME:
        return None, None
    if yol.startswith("q/"):
        asos = QOLDA_DIR
    elif yol.split("/")[0] in TURLAR:
        asos = REPO_DIR
    else:
        return None, None
    toliq = os.path.realpath(os.path.join(asos, yol))
    if not toliq.startswith(os.path.realpath(asos) + os.sep) or not os.path.isfile(toliq):
        return None, None
    return toliq, TUR_MIME[ken]


# ----------------------------------------------------------------------
# Admin qo'shadigan memlar
# ----------------------------------------------------------------------
def xabardan(msg):
    """Telegram xabaridagi stiker/GIF/video. Qaytadi: dict, xato matni
    (str) yoki None. dict: {"id": file_unique_id, file_id, ken, k, hajm}"""
    if msg.sticker:
        st = msg.sticker
        if st.is_animated:
            return ("Bu animatsion (.tgs) stiker, u brauzerda o'ynamaydi. "
                    "Oddiy yoki video stiker, yoki GIF yuboring.")
        return {"id": st.file_unique_id, "file_id": st.file_id,
                "ken": ".webm" if st.is_video else ".webp", "k": "stiker",
                "hajm": st.file_size or 0}
    fayl = msg.animation or msg.video
    if fayl:
        ken = ".mp4"
        nom = (getattr(fayl, "file_name", "") or "").lower()
        if (fayl.mime_type or "") == "image/gif" or nom.endswith(".gif"):
            ken = ".gif"
        return {"id": fayl.file_unique_id, "file_id": fayl.file_id, "ken": ken,
                "k": "gif" if msg.animation else "video", "hajm": fayl.file_size or 0}
    return None


def qayerda(fid):
    m = _qolda().get(fid)
    return m["tur"] if m else None


async def qosh(bot, m, tur):
    """m — xabardan() natijasi. Faylni yuklab, guruhga qo'shadi."""
    if tur not in TURLAR:
        raise ValueError(tur)
    if m.get("hajm", 0) > MAKS_HAJM:
        raise ValueError("Fayl juda katta (10 MB dan oshmasin).")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", m["id"]):
        raise ValueError("file_unique_id")
    if "ken" not in m:   # allaqachon saqlangan: faqat guruhini almashtirish
        with _qulf:
            data = _qolda()
            if m["id"] not in data:
                raise ValueError("Mem topilmadi, qayta yuboring.")
            data[m["id"]]["tur"] = tur
            _saqla(data)
        return
    fnom = m["id"] + m["ken"]
    papka = os.path.join(QOLDA_DIR, "q")
    os.makedirs(papka, exist_ok=True)
    manzil = os.path.join(papka, fnom)
    if not os.path.isfile(manzil):
        f = await bot.get_file(m["file_id"])
        await f.download_to_drive(manzil + ".tmp")
        os.replace(manzil + ".tmp", manzil)
    with _qulf:
        data = _qolda()
        data[m["id"]] = {"f": fnom, "tur": tur, "k": m["k"]}
        _saqla(data)


def ochir(fid):
    with _qulf:
        data = _qolda()
        m = data.pop(fid, None)
        if m is None:
            return False
        _saqla(data)
    try:
        os.remove(os.path.join(QOLDA_DIR, "q", m["f"]))
    except OSError:
        pass
    return True
