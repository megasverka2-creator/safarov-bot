# -*- coding: utf-8 -*-
"""
GIFKARTA — "Muslimni qanchalik bilasiz?" taklif kartasining harakatli varianti
=============================================================================
Telegram "GIF" deb ovozsiz MP4 ni ko'rsatadi, shuning uchun MP4 yasaymiz
(640x640, 6,4 soniya, uzluksiz aylanadi, 1 MB dan kichik).

Og'ir qismi (fon, stikerlar, konfetti, tugma) oldindan tayyorlangan:
rasmlar/gif_asos.mp4. Bu yerda uning ustiga faqat ism va "qanchalik
bilasiz?" yozuvi harakati bilan qo'yiladi — har ism uchun bir necha soniya.

Zakovat ("Adabiyotni qanchalik bilasiz?") ning asoslari alohida:
rasmlar/zakovat_*.mp4. G'ildirak aylanib, mavzuga mos belgida to'xtaydi
(kitob, oy, nota...), keyin shohsupa chiqadi. Belgi mavzu so'zidan
topiladi (_BELGILAR), topilmasa "?" (zakovat_soroq.mp4). Savollar soni
turlicha bo'lgani uchun tepadagi yozuv ham shu yerda chiziladi.

GIF orqa fonda, navbat bilan (PARALLEL tadan), ALOHIDA JARAYONLARDA yasaladi:
kadr chizish botni sekinlashtirmaydi. Fayllar vaqtinchalik papkada turadi,
volume'dagi baza joyini egallamaydi. Tayyor bo'lmasa yoki
xato chiqsa, chaqiruvchi odatdagi rasm-kartani ishlatadi.
"""

import asyncio
import contextlib
import functools
import hashlib
import logging
import math
import multiprocessing
import os
import re
import subprocess
import tempfile
import threading
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from PIL import Image, ImageDraw
from telegram import InlineQueryResultMpeg4Gif
from telegram.error import BadRequest

import kartalar
from kartalar import ORTA, QALIN, _shrift, toza_ism

log = logging.getLogger(__name__)

ASOS = os.path.join(kartalar.RASMLAR, "gif_asos.mp4")
KESH = os.path.join(tempfile.gettempdir(), "bilasizmi_gif")
VERSIYA = "1"            # dizayn o'zgarsa oshiring: eski kesh ishlatilmaydi
VERSIYA_ZAKOVAT = "1"
SAVOL_SONI = 10          # asos videoda "10 TA SAVOL" deb yozilgan
OLCHAM = 640
FPS, KADRLAR, DAVOMIYLIK = 25, 160, 7
# Keshda shuncha GIF qoladi (har biri ~0,55 MB). Kam bo'lsa, odam ko'p paytda
# bir xil ismlar qayta-qayta yasalib, protsessorni band qiladi.
MAKS_FAYL = 3000
MAKS_NAVBAT = 40
PARALLEL = 4             # bir vaqtda shuncha GIF (har biri ~2 soniya, 1-2 yadro)
VAQT_CHEGARASI = 60

# Matn joyi 1080 lik dizayn koordinatalarida
_X0, _Y0, _X1, _Y1 = 60, 210, 1068, 885
_Y0_ZAKOVAT = 90         # zakovatda tepadagi "ZAKOVAT · N TA SAVOL" ham kiradi
_CHAP = 96
_KREM = (255, 236, 220)
_OQ = (255, 255, 255)

# Zakovat mavzusidagi so'z boshi -> belgi. Birinchi mos kelgani olinadi:
# "islom tarixi" oy bo'lsin, ustun emas.
_BELGILAR = [
    ("oy", "islom din quron qur'on hadis siyrat siyra payg'ambar sahoba namoz "
           "ramazon fiqh aqida ислом дин қуръон ҳадис сийрат пайғамбар"),
    ("kitob", "adabiyot kitob she'r shoir yozuvchi roman hikoya navoiy "
              "адабиёт китоб шеър шоир ёзувчи"),
    ("nota", "musiqa qo'shiq ashula xonanda maqom rep мусиқа қўшиқ хонанда"),
    ("kino", "kino film serial multfilm aktyor anime кино фильм сериал"),
    ("top", "futbol sport olimpiada barselona real chempion футбол спорт"),
    ("globus", "geografiya jug'rofiya davlat dunyo poytaxt sayohat mamlakat "
               "география жуғрофия давлат дунё пойтахт"),
    ("harf", "ingliz rus arab turk koreys til tili grammatika alifbo so'z "
             "инглиз рус араб тил тили грамматика"),
    ("ustun", "tarix temur jadid arxeologiya me'mor san'at falsafa "
              "тарих темур жадид санъат фалсафа"),
]
# qisqa so'zlar faqat to'liq mos kelsa: "til" bor, "tilla" yo'q
_BELGI_QISQA = 4

_navbat = {}             # kalit -> asyncio.Task
yasaldi = 0              # ishga tushgandan beri yasalgan GIFlar (jurnal uchun)
_qulf = None
_yasovchi = None         # GIF chizadigan alohida jarayonlar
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


def _zakovatmi(test):
    return test.get("tur") == "zakovat"


def _belgi_nomi(mavzu):
    """Mavzuga mos belgi: "Islom tarixi" -> oy. Topilmasa — soroq."""
    toza = re.sub("[ʻʼ‘’`´]", "'", str(mavzu or "").lower())
    sozlar = re.findall(r"[\w']+", toza)
    for belgi, kalitlar in _BELGILAR:
        for k in kalitlar.split():
            if any(s == k or (len(k) > _BELGI_QISQA and s.startswith(k))
                   for s in sozlar):
                return belgi
    return "soroq"


def _asos(test):
    if _zakovatmi(test):
        return os.path.join(kartalar.RASMLAR,
                            f"zakovat_{_belgi_nomi(test['ism'])}.mp4")
    return ASOS


def _ulush(t, boshi, davom):
    return max(0.0, min(1.0, (t - boshi) / davom))


class _Matn:
    """Har harfni alohida chizadi: sakrash to'lqini va "?" silkinishi uchun.
    2x kattalikda chizib kichraytiramiz — harakat silliq chiqadi."""

    def __init__(self, ism, yorliq=None):
        k = self.k = OLCHAM / 1080
        y0 = _Y0_ZAKOVAT if yorliq else _Y0
        self.joy = (round(_X0 * k) // 2 * 2, round(y0 * k) // 2 * 2)
        self.olcham = (round((_X1 - _X0) * k) // 2 * 2,
                       round((_Y1 - y0) * k) // 2 * 2)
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
        self.asos = self._yorliq(yorliq) if yorliq else None

    def _yorliq(self, matn):
        """Tepadagi yarim shaffof yozuv — zakovat_karta dagi bilan bir xil."""
        m, sh = self.m, _shrift(ORTA, round(30 * self.m))
        r = Image.new("RGBA", (self.olcham[0] * 2, self.olcham[1] * 2),
                      (255, 255, 255, 0))
        yozuv = r.copy()
        x, y = _CHAP * m - self.joy[0] * 2, 110 * m - self.joy[1] * 2
        en, boy = sh.getlength(matn) + 56 * m, 58 * m
        ImageDraw.Draw(r).rounded_rectangle(
            [x, y, x + en, y + boy], radius=boy / 2, fill=(255, 255, 255, 46))
        ImageDraw.Draw(yozuv).text((x + en / 2, y + boy / 2), matn, font=sh,
                                   fill=_OQ + (255,), anchor="mm")
        r.alpha_composite(yozuv)
        return r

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
        r = (self.asos.copy() if self.asos else
             Image.new("RGBA", (w * 2, h * 2), (255, 255, 255, 0)))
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


def yasa(test, chiqish):
    """GIF (MP4) ni yasab, chiqish fayliga yozadi. Xato bo'lsa — istisno."""
    if _zakovatmi(test):
        matn = _Matn(toza_ism(test["ism"], "Zakovat"),
                     f"ZAKOVAT · {len(test['savollar'])} TA SAVOL")
    else:
        matn = _Matn(test["ism"])
    w, h = matn.olcham
    # bot va server bir xil GIF'ni birga yasab qolsa, fayllari aralashmasin
    vaqtincha = f"{chiqish}.{os.getpid()}.tmp.mp4"
    jarayon = subprocess.Popen(
        [_ffmpeg(), "-v", "error", "-y", "-i", _asos(test),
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
    fayllar = []
    for e in os.scandir(KESH):
        if e.name.endswith(".mp4") and not e.name.endswith(".tmp.mp4"):
            with contextlib.suppress(FileNotFoundError):    # boshqa jarayon o'chirgan
                fayllar.append((e.stat().st_mtime, e.path))
    for _, yol in sorted(fayllar, reverse=True)[MAKS_FAYL:]:
        with contextlib.suppress(FileNotFoundError):
            os.remove(yol)


# ======================================================================
# NAVBAT va KESH
# ======================================================================
def kalit(test):
    asos = f"{VERSIYA}|{toza_ism(test['ism'])}"
    if _zakovatmi(test):
        asos = f"z{VERSIYA_ZAKOVAT}|{len(test['savollar'])}|{test['ism']}"
    return hashlib.sha256(asos.encode()).hexdigest()[:20]


def _yol(k):
    return os.path.join(KESH, k + ".mp4")


def tayyor(test):
    """Tayyor GIF faylining yo'li yoki None."""
    if not _mos(test):
        return None
    yol = _yol(kalit(test))
    try:
        os.utime(yol)        # yaqinda ishlatildi: keshda uzoqroq qolsin
        return yol
    except OSError:
        return None


async def _alohida_yasa(test, yol):
    global _yasovchi
    if _yasovchi is None:
        _yasovchi = ProcessPoolExecutor(
            PARALLEL, mp_context=multiprocessing.get_context("spawn"))
    hovuz = _yasovchi
    try:
        await asyncio.get_running_loop().run_in_executor(hovuz, yasa, test, yol)
    except BrokenProcessPool:
        if _yasovchi is hovuz:
            _yasovchi = None        # jarayon o'lgan: keyingi GIF yangisini ochadi
        raise


async def _ishla(k, test):
    global _qulf, yasaldi
    if _qulf is None:
        _qulf = asyncio.Semaphore(PARALLEL)
    try:
        async with _qulf:
            os.makedirs(KESH, exist_ok=True)
            await _alohida_yasa(test, _yol(k))
            yasaldi += 1
            await asyncio.to_thread(_tozala)
    except Exception as e:
        log.warning("GIF yasalmadi: %s", e)
    finally:
        _navbat.pop(k, None)


def _mos(test):
    """Do'stlik asosidagi yozuvlar faqat 10 savollik testga mos.
    Zakovatda savollar soni yozuv bilan birga chiziladi."""
    return _zakovatmi(test) or len(test["savollar"]) == SAVOL_SONI


def tayyorla(test):
    """GIF ni orqa fonda yasashni boshlaydi (kerak bo'lsa). Qaytadi: Task."""
    if not _mos(test) or tayyor(test):
        return None
    k = kalit(test)
    if k not in _navbat:
        if len(_navbat) >= MAKS_NAVBAT:
            return None
        _navbat[k] = asyncio.create_task(_ishla(k, test))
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
    return f"karta/t/{test['kod']}.mp4?v={kalit(test)}"


def inline_natija(id_, test, gif_url, rasm_url, **kw):
    return InlineQueryResultMpeg4Gif(
        id=id_, mpeg4_url=gif_url, thumbnail_url=rasm_url,
        thumbnail_mime_type="image/jpeg", mpeg4_width=OLCHAM,
        mpeg4_height=OLCHAM, mpeg4_duration=DAVOMIYLIK, **kw)


async def _jonat(usul, test, **kw):
    """usul — reply_animation yoki send_animation. Qaytadi: Message yoki
    None (GIF hali tayyor emas). Telegram xatosi — istisno."""
    yol = tayyor(test)
    if not yol:
        tayyorla(test)
        return None
    k = kalit(test)
    kw.update(width=OLCHAM, height=OLCHAM, duration=DAVOMIYLIK)
    if k in _file_id:
        try:
            return await usul(animation=_file_id[k], **kw)
        except BadRequest:
            _file_id.pop(k, None)      # eskirgan bo'lsa, fayldan yuboramiz
    with open(yol, "rb") as f:
        xabar = await usul(animation=f.read(), filename="bilasizmi.mp4", **kw)
    if xabar.animation:
        if len(_file_id) > 2000:
            _file_id.clear()
        _file_id[k] = xabar.animation.file_id
    return xabar


async def yubor(xabar, test, **kw):
    """Xabarga javoban GIF yuboradi. Bo'lmasa False — rasm yuborilsin."""
    try:
        return await _jonat(xabar.reply_animation, test, **kw) is not None
    except Exception as e:
        log.warning("GIF yuborilmadi, rasm yuboriladi: %s", e)
        return False


async def joyla(bot, chat_id, test, **kw):
    """Kanalga GIF joylaydi. Qaytadi: Message yoki None — rasm joylansin.
    Tarmoq xatosida None emas, istisno: post allaqachon chiqqan bo'lishi
    mumkin, rasm ham ketsa kanalda ikkita post bo'lib qoladi."""
    await kut(test, 8)
    try:
        return await _jonat(functools.partial(bot.send_animation, chat_id), test, **kw)
    except BadRequest as e:
        log.warning("GIF kanalga joylanmadi, rasm joylanadi: %s", e)
        return None
