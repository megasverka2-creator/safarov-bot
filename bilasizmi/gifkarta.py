# -*- coding: utf-8 -*-
"""
GIFKARTA — "Muslimni qanchalik bilasiz?" taklif kartasining harakatli varianti
=============================================================================
Telegram "GIF" deb ovozsiz MP4 ni ko'rsatadi, shuning uchun MP4 yasaymiz
(640x640, 6,4 soniya, uzluksiz aylanadi, 1 MB dan kichik).

Og'ir qismi (fon, stikerlar, konfetti, tugma) oldindan tayyorlangan:
rasmlar/gif_asos.mp4. Bu yerda uning ustiga faqat ism va "qanchalik
bilasiz?" yozuvi harakati bilan qo'yiladi — har ism uchun bir necha soniya.

GIF orqa fonda, navbat bilan (bir vaqtda bitta) yasaladi va vaqtinchalik
papkada turadi: volume'dagi baza joyini egallamaydi. Tayyor bo'lmasa yoki
xato chiqsa, chaqiruvchi odatdagi rasm-kartani ishlatadi.
"""

import asyncio
import hashlib
import logging
import math
import os
import subprocess
import tempfile
import threading

from PIL import Image, ImageDraw
from telegram import InlineQueryResultMpeg4Gif

import kartalar
from kartalar import QALIN, _shrift, toza_ism

log = logging.getLogger(__name__)

ASOS = os.path.join(kartalar.RASMLAR, "gif_asos.mp4")
KESH = os.path.join(tempfile.gettempdir(), "bilasizmi_gif")
VERSIYA = "1"            # dizayn o'zgarsa oshiring: eski kesh ishlatilmaydi
SAVOL_SONI = 10          # asos videoda "10 TA SAVOL" deb yozilgan
OLCHAM = 640
FPS, KADRLAR, DAVOMIYLIK = 25, 160, 7
MAKS_FAYL = 400          # keshda shuncha GIF qoladi (har biri ~0,35 MB)
MAKS_NAVBAT = 40
VAQT_CHEGARASI = 60

# Matn joyi 1080 lik dizayn koordinatalarida
_X0, _Y0, _X1, _Y1 = 60, 210, 1068, 885
_CHAP = 96
_KREM = (255, 236, 220)
_OQ = (255, 255, 255)

_navbat = {}             # kalit -> asyncio.Task
_qulf = None
_file_id = {}            # kalit -> Telegram file_id (qayta yuklamaslik uchun)


# ======================================================================
# MATN HARAKATI
# ======================================================================
def _sigadi(matn, eni, katta, kichik):
    """Bir qatorga sig'adigan eng katta o'lcham yoki None."""
    for s in range(katta, kichik - 1, -2):
        if _shrift(QALIN, s).getlength(matn) <= eni:
            return s
    return None


def _joylash(ism):
    """Qatorlar: (matn, o'lcham, asos chizig'i y, rang).

    Stikerlar tepada o'ngda (x 600 dan, y 550 gacha) turadi. Qisqa ismlar
    ularning chap yoniga, uzunlari pastiga, butun enga joylashadi."""
    matn = f"{toza_ism(ism)}ni"
    sozlar = matn.split()
    if len(sozlar) == 2:
        s = min(_sigadi(q, 470, 140, 110) or 0 for q in sozlar)
        if s:
            return [(sozlar[0], s, 396, _OQ), (sozlar[1], s, 542, _OQ),
                    ("qanchalik", 100, 674, _KREM), ("bilasiz?", 100, 782, _KREM)]
    s = _sigadi(matn, 470, 140, 84)
    if s:
        return [(matn, s, 500, _OQ),
                ("qanchalik", 100, 632, _KREM), ("bilasiz?", 100, 740, _KREM)]
    oxiri = "qanchalik bilasiz?"
    s = _sigadi(matn, 888, 124, 72)
    if s:
        return [(matn, s, 672, _OQ), (oxiri, 84, 784, _KREM)]
    # juda uzun ism: ikki qatorga eng teng bo'linadigan joydan bo'lamiz
    if len(sozlar) > 1:
        i = min(range(1, len(sozlar)), key=lambda i: abs(
            len(" ".join(sozlar[:i])) - len(" ".join(sozlar[i:]))))
        a, b = " ".join(sozlar[:i]), " ".join(sozlar[i:])
        s = min(_sigadi(a, 888, 76, 24) or 24, _sigadi(b, 888, 76, 24) or 24)
        return [(a, s, 624, _OQ), (b, s, 708, _OQ), (oxiri, 84, 806, _KREM)]
    s = _sigadi(matn, 888, 72, 24) or 24
    return [(matn, s, 672, _OQ), (oxiri, 84, 784, _KREM)]


def _ulush(t, boshi, davom):
    return max(0.0, min(1.0, (t - boshi) / davom))


class _Matn:
    """Har harfni alohida chizadi: sakrash to'lqini va "?" silkinishi uchun.
    2x kattalikda chizib kichraytiramiz — harakat silliq chiqadi."""

    def __init__(self, ism):
        k = self.k = OLCHAM / 1080
        self.joy = (round(_X0 * k) // 2 * 2, round(_Y0 * k) // 2 * 2)
        self.olcham = (round((_X1 - _X0) * k) // 2 * 2,
                       round((_Y1 - _Y0) * k) // 2 * 2)
        self.m = 2 * k
        self.harflar = []
        n = 0
        for matn, s, y, rang in _joylash(ism):
            sh = _shrift(QALIN, s)
            katta = _shrift(QALIN, max(8, round(s * self.m)))
            for j, ch in enumerate(matn):
                en = sh.getlength(ch)
                x = _CHAP + sh.getlength(matn[:j + 1]) - en
                if ch.strip():
                    self.harflar.append((self._belgi(ch, katta, rang),
                                         x + en / 2, y, s, n, ch == "?"))
                n += 1
        # uzun ismda ham to'lqin sikl tugamasdan bitsin
        self.qadam = min(0.028, 1.1 / max(n, 1))
        self.jim = None

    @staticmethod
    def _belgi(ch, sh, rang):
        """Harf rasmi; markazi (en/2, asos chizig'i)."""
        c = int(sh.size * 1.6)
        r = Image.new("RGBA", (c * 2, c * 2), rang + (0,))
        ImageDraw.Draw(r).text((c, c), ch, font=sh, fill=rang + (255,), anchor="ms")
        return r

    def kadr(self, t):
        silkinish = _ulush(t, 2.35, 1.1)
        tolqin = 4.6 <= t <= 4.6 + self.qadam * (self.harflar[-1][4] + 1) + .46
        harakat = 0 < silkinish < 1 or tolqin
        if not harakat and self.jim is not None:
            return self.jim
        w, h = self.olcham
        r = Image.new("RGBA", (w * 2, h * 2), (255, 255, 255, 0))
        for belgi, x, y, s, n, soroq in self.harflar:
            p = _ulush(t, 4.6 + n * self.qadam, .46)
            y -= math.sin(math.pi * p) * s * .2
            if soroq and 0 < silkinish < 1:
                q = silkinish
                burchak = math.sin(q * math.tau * 2.5) * (1 - q) * .32
                kat = 1 + math.sin(math.pi * q) * .16
                c = belgi.width // 2
                yangi = round(belgi.width * kat)
                b = belgi.resize((yangi, yangi), Image.BICUBIC)
                oq = (yangi * .5, yangi * .5 - s * .35 * self.m * kat)
                b = b.rotate(-math.degrees(burchak), Image.BICUBIC, center=oq)
                dx = x * self.m - self.joy[0] * 2 - oq[0]
                dy = (y - s * .35) * self.m - self.joy[1] * 2 - oq[1]
            else:
                b, c = belgi, belgi.width // 2
                dx = x * self.m - self.joy[0] * 2 - c
                dy = y * self.m - self.joy[1] * 2 - c
            _ustiga(r, b, round(dx), round(dy))
        # RGBA kichraytirishda PIL alfani hisobga oladi, chetlari qoraymaydi
        baytlar = r.resize((w, h), Image.BOX).tobytes()
        if not harakat:
            self.jim = baytlar
        return baytlar


def _ustiga(asos, rasm, x, y):
    """alpha_composite manfiy joyni qabul qilmaydi — chetini kesamiz."""
    kx, ky = max(0, -x), max(0, -y)
    if kx < rasm.width and ky < rasm.height and x < asos.width and y < asos.height:
        asos.alpha_composite(rasm, (max(0, x), max(0, y)), (kx, ky))


# ======================================================================
# VIDEO
# ======================================================================
def _ffmpeg():
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def yasa(ism, chiqish):
    """GIF (MP4) ni yasab, chiqish fayliga yozadi. Xato bo'lsa — istisno."""
    matn = _Matn(ism)
    w, h = matn.olcham
    vaqtincha = chiqish + ".tmp.mp4"
    jarayon = subprocess.Popen(
        [_ffmpeg(), "-v", "error", "-y", "-i", ASOS,
         "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}",
         "-r", str(FPS), "-i", "-",
         "-filter_complex",
         f"[0:v][1:v]overlay={matn.joy[0]}:{matn.joy[1]},format=yuv420p",
         "-frames:v", str(KADRLAR), "-an",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-maxrate", "1050k", "-bufsize", "1050k", "-threads", "2",
         "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
         "-movflags", "+faststart", vaqtincha],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    soat = threading.Timer(VAQT_CHEGARASI, jarayon.kill)
    soat.start()
    try:
        for i in range(KADRLAR):
            jarayon.stdin.write(matn.kadr(i / FPS))
        jarayon.stdin.close()
        if jarayon.wait() != 0:
            raise RuntimeError(f"ffmpeg kodi {jarayon.returncode}")
        os.replace(vaqtincha, chiqish)
    finally:
        soat.cancel()
        if jarayon.poll() is None:
            jarayon.kill()
            jarayon.wait()
        if os.path.exists(vaqtincha):
            os.remove(vaqtincha)


def _tozala():
    """Eng uzoq ishlatilmagan GIFlarni o'chiradi."""
    fayllar = [e for e in os.scandir(KESH) if e.name.endswith(".mp4")]
    fayllar.sort(key=lambda e: e.stat().st_mtime, reverse=True)
    for e in fayllar[MAKS_FAYL:]:
        os.remove(e.path)


# ======================================================================
# NAVBAT va KESH
# ======================================================================
def kalit(ism):
    return hashlib.sha256(f"{VERSIYA}|{toza_ism(ism)}".encode()).hexdigest()[:20]


def _yol(k):
    return os.path.join(KESH, k + ".mp4")


def tayyor(test):
    """Tayyor GIF faylining yo'li yoki None."""
    if not _dost(test):
        return None
    yol = _yol(kalit(test["ism"]))
    try:
        os.utime(yol)        # yaqinda ishlatildi: keshda uzoqroq qolsin
        return yol
    except OSError:
        return None


async def _ishla(k, ism):
    global _qulf
    if _qulf is None:
        _qulf = asyncio.Lock()
    try:
        async with _qulf:
            os.makedirs(KESH, exist_ok=True)
            await asyncio.to_thread(yasa, ism, _yol(k))
            await asyncio.to_thread(_tozala)
    except Exception as e:
        log.warning("GIF yasalmadi: %s", e)
    finally:
        _navbat.pop(k, None)


def _dost(test):
    """Asos videodagi yozuvlar faqat 10 savollik do'stlik testiga mos."""
    return test.get("tur", "dost") == "dost" and len(test["savollar"]) == SAVOL_SONI


def tayyorla(test):
    """GIF ni orqa fonda yasashni boshlaydi (kerak bo'lsa). Qaytadi: Task."""
    if not _dost(test) or tayyor(test):
        return None
    k = kalit(test["ism"])
    if k not in _navbat:
        if len(_navbat) >= MAKS_NAVBAT:
            return None
        _navbat[k] = asyncio.create_task(_ishla(k, test["ism"]))
    return _navbat[k]


async def kut(test, soniya):
    """GIF tayyor bo'lguncha ko'pi bilan shuncha kutadi. Yo'l yoki None."""
    ish = tayyorla(test)
    if ish is not None:
        await asyncio.wait({ish}, timeout=soniya)
    return tayyor(test)


def manzil(test):
    """Inline xabarlar uchun nisbiy manzil. v — dizayn/ism o'zgarsa Telegram
    eski nusxasini ishlatmasin."""
    return f"karta/t/{test['kod']}.mp4?v={kalit(test['ism'])}"


def inline_natija(id_, test, gif_url, rasm_url, **kw):
    return InlineQueryResultMpeg4Gif(
        id=id_, mpeg4_url=gif_url, thumbnail_url=rasm_url,
        thumbnail_mime_type="image/jpeg", mpeg4_width=OLCHAM,
        mpeg4_height=OLCHAM, mpeg4_duration=DAVOMIYLIK, **kw)


async def yubor(xabar, test, **kw):
    """Xabarga javoban GIF yuboradi. Bo'lmasa False — rasm yuborilsin."""
    yol = tayyor(test)
    if not yol:
        tayyorla(test)
        return False
    k = kalit(test["ism"])
    olchamlar = dict(width=OLCHAM, height=OLCHAM, duration=DAVOMIYLIK)
    try:
        if k in _file_id:
            await xabar.reply_animation(_file_id[k], **olchamlar, **kw)
            return True
        with open(yol, "rb") as f:
            javob = await xabar.reply_animation(
                f.read(), filename="bilasizmi.mp4", **olchamlar, **kw)
        if javob.animation:
            if len(_file_id) > 2000:
                _file_id.clear()
            _file_id[k] = javob.animation.file_id
        return True
    except Exception as e:
        _file_id.pop(k, None)
        log.warning("GIF yuborilmadi, rasm yuboriladi: %s", e)
        return False
