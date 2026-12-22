# -*- coding: utf-8 -*-
"""
KARTALAR — ulashiladigan rasmlar (Pillow)
========================================
  taklif_karta(ism)            1080x1080 — "Muslimni qanchalik bilasiz?"
                               (test havolasi bilan birga do'stlarga ketadi)
  zakovat_karta(mavzu)         1080x1080 — kanalga joylanadigan zakovat rasmi
  reklama_karta()              1080x1080 — kanallarga joylash uchun reklama
  admin_reklama_karta()        1080x1080 — kanal adminlariga qaratilgan reklama
  juftlar_karta()              1080x1080 — juftlar uchun reklama (rasmlar/juftlar.webp)
  dost_karta()                 1080x1080 — do'st yoki podpischik reklamasi (tayyor rasm: rasmlar/dost_podpischik.jpg)
  chaqiriq_karta()             1080x1080 — test yechilgach "o'z testingizni tuzing"
  natija_karta(ism, kim, ball) 1080x1350 — chatda ulashish uchun
                               1080x1920 (story=True) — Telegram Stories uchun

Bot odamlarga aynan shu rasmlar orqali tarqaladi, shuning uchun ular
chiroyli va bir qarashda tushunarli bo'lishi kerak.

Shrift — Montserrat (SIL OFL, fonts/ ichida litsenziyasi bilan). Unda
emoji yo'q: ismdagi emoji va shriftda yo'q belgilar olib tashlanadi,
aks holda rasmda bo'sh to'rtburchak chiqardi.
"""

import math
import os
import unicodedata
from io import BytesIO

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

PAPKA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
RASMLAR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rasmlar")
QALIN = os.path.join(PAPKA, "Montserrat-ExtraBold.ttf")
ORTA = os.path.join(PAPKA, "Montserrat-SemiBold.ttf")

# Ranglar: chuqur binafsha -> pushti -> marjon
RANG_1 = (48, 20, 110)
RANG_2 = (176, 46, 140)
RANG_3 = (255, 122, 92)
OQ = (255, 255, 255)
OQ_XIRA = (255, 255, 255, 190)

_RUXSAT = set("‘’ʻʼ«»—–·№“”„…")
_shrift_kesh = {}


def _shrift(yol, olcham):
    kalit = (yol, olcham)
    if kalit not in _shrift_kesh:
        _shrift_kesh[kalit] = ImageFont.truetype(yol, olcham)
    return _shrift_kesh[kalit]


def toza_ism(ism, zaxira="Do'stingiz"):
    """Shriftda bor belgilargina qoladi (lotin, kirill, tinish belgilari)."""
    natija = []
    for ch in str(ism or ""):
        kod = ord(ch)
        tur = unicodedata.category(ch)
        if ch in _RUXSAT or (kod < 0x0530 and tur[0] in "LNPZS" and tur != "Zl"):
            natija.append(ch)
    toza = " ".join("".join(natija).split())
    return toza[:32] or zaxira


def _fon(olcham):
    """Diagonal uch rangli gradient + yumshoq nur dog'lari."""
    w, h = olcham
    # diagonal gradient: tik va yotiq gradientlarning o'rtachasi —
    # aylantirish kerak emas, burchaklarda bo'sh joy qolmaydi
    tik = Image.linear_gradient("L").resize((w, h))
    yotiq = Image.linear_gradient("L").rotate(90).resize((w, h))
    qatlam = ImageChops.add(tik, ImageOps.mirror(yotiq), scale=2.0)
    fon = ImageOps.colorize(qatlam, black=RANG_1, white=RANG_3, mid=RANG_2)
    fon = fon.convert("RGBA")

    nur = Image.new("RGBA", olcham, (0, 0, 0, 0))
    d = ImageDraw.Draw(nur)
    d.ellipse([w * 0.55, -h * 0.15, w * 1.25, h * 0.45], fill=(255, 200, 150, 90))
    d.ellipse([-w * 0.3, h * 0.6, w * 0.45, h * 1.2], fill=(120, 60, 255, 110))
    nur = nur.filter(ImageFilter.GaussianBlur(w // 8))
    fon = Image.alpha_composite(fon, nur)

    # fonda katta, shaffof so'roq belgilari — mavzuga ishora
    belgi = Image.new("RGBA", olcham, (0, 0, 0, 0))
    d = ImageDraw.Draw(belgi)
    for x, y, s, a in ((0.74, 0.08, 0.42, 26), (-0.06, 0.52, 0.34, 20),
                       (0.62, 0.62, 0.22, 16)):
        d.text((w * x, h * y), "?", font=_shrift(QALIN, int(w * s)),
               fill=(255, 255, 255, a))
    # RGB'ga o'tkazamiz: ustiga shaffof rang bilan chizilganda u fonga
    # ARALASHADI (RGBA rasmda esa pikselni almashtirib qo'yardi)
    return Image.alpha_composite(fon, belgi).convert("RGB")


def _qatorlarga(matn, shrift, eni):
    """So'zlarni enga sig'adigan qatorlarga bo'ladi."""
    qatorlar, joriy = [], ""
    for soz in matn.split():
        sinov = (joriy + " " + soz).strip()
        if shrift.getlength(sinov) <= eni or not joriy:
            joriy = sinov
        else:
            qatorlar.append(joriy)
            joriy = soz
    if joriy:
        qatorlar.append(joriy)
    return qatorlar


def _sigdir(matn, yol, eng_katta, eng_kichik, eni, maks_qator):
    """Matnni maks_qator qatorga sig'adigan eng katta o'lchamda bo'ladi."""
    olcham = eng_katta
    while True:
        sh = _shrift(yol, olcham)
        qatorlar = _qatorlarga(matn, sh, eni)
        if (len(qatorlar) <= maks_qator
                and all(sh.getlength(q) <= eni for q in qatorlar)) \
                or olcham <= eng_kichik:
            return sh, qatorlar
        olcham -= 4


def _matn_blok(d, qatorlar, sh, x, y, rang, oraliq=1.12, markaz_eni=None):
    """Qatorlarni chizadi. Qaytadi: blok ostining y koordinatasi."""
    balandlik = int(sh.size * oraliq)
    for q in qatorlar:
        if markaz_eni is not None:
            qx = x + (markaz_eni - sh.getlength(q)) / 2
        else:
            qx = x
        d.text((qx, y), q, font=sh, fill=rang)
        y += balandlik
    return y


def _tabletka(d, x, y, matn, sh, fon=(255, 255, 255, 46), rang=OQ, pad=(28, 14)):
    en = sh.getlength(matn)
    bal = sh.size
    d.rounded_rectangle([x, y, x + en + pad[0] * 2, y + bal + pad[1] * 2],
                        radius=(bal + pad[1] * 2) // 2, fill=fon)
    d.text((x + pad[0], y + pad[1] - sh.size * 0.12), matn, font=sh, fill=rang)
    return x + en + pad[0] * 2


def _jpeg(rasm):
    buf = BytesIO()
    rasm.convert("RGB").save(buf, format="JPEG", quality=88, optimize=True)
    return buf.getvalue()


def taklif_karta(ism, bot_nomi="", savol_soni=10):
    """Do'stlarga ketadigan taklif rasmi (1080x1080)."""
    w = h = 1080
    ism = toza_ism(ism)
    rasm = _fon((w, h))
    d = ImageDraw.Draw(rasm, "RGBA")   # shaffof ranglar aralashsin
    chap = 96
    eni = w - chap * 2

    _tabletka(d, chap, 110, f"{savol_soni} TA SAVOL · 1 DAQIQA", _shrift(ORTA, 30))

    sh, qatorlar = _sigdir(f"{ism}ni", QALIN, 150, 72, eni, 2)
    y = _matn_blok(d, qatorlar, sh, chap, 300, OQ)
    sh2 = _shrift(QALIN, 104)
    y = _matn_blok(d, ["qanchalik", "bilasiz?"], sh2, chap, y + 6, (255, 236, 220))

    d.text((chap, h - 210), "Testni yeching va bilib oling",
           font=_shrift(ORTA, 38), fill=OQ_XIRA)
    if bot_nomi:
        _tabletka(d, chap, h - 140, f"@{bot_nomi}", _shrift(QALIN, 34),
                  fon=(255, 255, 255, 235), rang=RANG_1)
    return _jpeg(rasm)


def zakovat_karta(mavzu, bot_nomi="", savol_soni=10):
    """Kanalga joylanadigan zakovat rasmi (1080x1080)."""
    w = h = 1080
    mavzu = toza_ism(mavzu, "Zakovat")
    rasm = _fon((w, h))
    d = ImageDraw.Draw(rasm, "RGBA")
    chap = 96
    eni = w - chap * 2

    _tabletka(d, chap, 110, f"ZAKOVAT · {savol_soni} TA SAVOL", _shrift(ORTA, 30))

    sh, qatorlar = _sigdir(f"{mavzu}ni", QALIN, 140, 64, eni, 2)
    y = _matn_blok(d, qatorlar, sh, chap, 300, OQ)
    _matn_blok(d, ["qanchalik", "bilasiz?"], _shrift(QALIN, 104), chap, y + 6,
               (255, 236, 220))

    d.text((chap, h - 210), "Qatnashing, reytingda o'rin oling",
           font=_shrift(ORTA, 38), fill=OQ_XIRA)
    if bot_nomi:
        _tabletka(d, chap, h - 140, f"@{bot_nomi}", _shrift(QALIN, 34),
                  fon=(255, 255, 255, 235), rang=RANG_1)
    return _jpeg(rasm)


def chaqiriq_karta(bot_nomi=""):
    """Test yechilgandan keyin keladigan chaqiriq rasmi (1080x1080):
    "Endi sizning navbatingiz" — o'z testini tuzishga undaydi."""
    w = h = 1080
    rasm = _fon((w, h))
    d = ImageDraw.Draw(rasm, "RGBA")
    chap = 96

    _tabletka(d, chap, 110, "ENDI SIZNING NAVBATINGIZ", _shrift(ORTA, 30))

    y = _matn_blok(d, ["Do'stlaringiz", "sizni qanchalik"], _shrift(QALIN, 104),
                   chap, 290, OQ)
    y = _matn_blok(d, ["biladi?"], _shrift(QALIN, 104), chap, y + 6,
                   (255, 236, 220))

    d.text((chap, h - 210), "O'z testingizni tuzing va yuboring",
           font=_shrift(ORTA, 38), fill=OQ_XIRA)
    if bot_nomi:
        _tabletka(d, chap, h - 140, f"@{bot_nomi}", _shrift(QALIN, 34),
                  fon=(255, 255, 255, 235), rang=RANG_1)
    return _jpeg(rasm)


def reklama_karta(bot_nomi=""):
    """Kanallarga joylanadigan reklama rasmi (1080x1080):
    "Yaqinlaringiz sizni qanchalik biladi?" — test tuzishga chaqiradi."""
    w = h = 1080
    rasm = _fon((w, h))
    d = ImageDraw.Draw(rasm, "RGBA")
    chap = 96

    _tabletka(d, chap, 110, "DO'STLIK TESTI · 10 TA SAVOL", _shrift(ORTA, 30))

    y = _matn_blok(d, ["Yaqinlaringiz", "sizni qanchalik"], _shrift(QALIN, 104),
                   chap, 290, OQ)
    _matn_blok(d, ["biladi?"], _shrift(QALIN, 104), chap, y + 6,
               (255, 236, 220))

    d.text((chap, h - 210), "Test tuzing va do'stlaringizni tekshiring",
           font=_shrift(ORTA, 36), fill=OQ_XIRA)
    if bot_nomi:
        _tabletka(d, chap, h - 140, f"@{bot_nomi}", _shrift(QALIN, 34),
                  fon=(255, 255, 255, 235), rang=RANG_1)
    return _jpeg(rasm)


def admin_reklama_karta(bot_nomi=""):
    """Kanal adminlariga qaratilgan reklama rasmi (1080x1080)."""
    w = h = 1080
    rasm = _fon((w, h))
    d = ImageDraw.Draw(rasm, "RGBA")
    chap = 96

    _tabletka(d, chap, 110, "KANAL ADMINLARI DIQQATIGA", _shrift(ORTA, 30))

    y = _matn_blok(d, ["Obunachilaringiz", "sizni qanchalik"], _shrift(QALIN, 98),
                   chap, 290, OQ)
    _matn_blok(d, ["yaxshi biladi?"], _shrift(QALIN, 98), chap, y + 6,
               (255, 236, 220))

    d.text((chap, h - 210), "O'zingiz haqingizda test tuzing, bir daqiqa kifoya",
           font=_shrift(ORTA, 34), fill=OQ_XIRA)
    if bot_nomi:
        _tabletka(d, chap, h - 140, f"@{bot_nomi}", _shrift(QALIN, 34),
                  fon=(255, 255, 255, 235), rang=RANG_1)
    return _jpeg(rasm)


def juftlar_karta(bot_nomi=""):
    """Juftlar uchun reklama (1080x1080): o'rtada xira kelin-kuyov rasmi."""
    w = h = 1080
    rasm = _fon((w, h)).convert("RGBA")
    try:
        f = Image.open(os.path.join(RASMLAR, "juftlar.webp")).convert("RGBA")
        fh = 760
        fw = int(f.width * fh / f.height)
        f = f.resize((fw, fh), Image.LANCZOS)
        f.putalpha(f.split()[3].point(lambda v: int(v * 0.28)))
        rasm.alpha_composite(f, ((w - fw) // 2 + 40, 230))
    except OSError:
        pass  # rasm bo'lmasa ham kartochka chiqsin
    rasm = rasm.convert("RGB")
    d = ImageDraw.Draw(rasm, "RGBA")
    chap = 96

    _tabletka(d, chap, 110, "JUFTLAR UCHUN · 10 TA SAVOL", _shrift(ORTA, 30))
    y = _matn_blok(d, ["Juftingiz", "sizni qanchalik"], _shrift(QALIN, 104),
                   chap, 290, OQ)
    _matn_blok(d, ["biladi?"], _shrift(QALIN, 104), chap, y + 6, (255, 236, 220))

    d.text((chap, h - 210), "O'zaro test tuzing va bir-biringizni sinang",
           font=_shrift(ORTA, 36), fill=OQ_XIRA)
    if bot_nomi:
        _tabletka(d, chap, h - 140, f"@{bot_nomi}", _shrift(QALIN, 34),
                  fon=(255, 255, 255, 235), rang=RANG_1)
    return _jpeg(rasm)


def oila_karta(bot_nomi=""):
    """O'zbek family gruppalar uchun reklama (1080x1350).

    Tepada matn, pastda dasturxon atrofidagi oila rasmi (fonga
    yumshoq qo'shilib ketadi). Rasm muallifi burchakda ko'rsatiladi.
    """
    w, h = 1080, 1350
    rasm = _fon((w, h)).convert("RGBA")
    tepa = 480   # rasm shu yerdan boshlanadi
    try:
        f = Image.open(os.path.join(RASMLAR, "oila.webp")).convert("RGBA")
        f = f.resize((w, int(f.height * w / f.width)), Image.LANCZOS)
        f = f.crop((0, 0, w, h - tepa))
        # brend rangiga ozgina bo'yaymiz, rasm fon bilan uyg'un bo'lsin
        f = Image.alpha_composite(
            f, Image.new("RGBA", f.size, RANG_1 + (60,)))
        # tepa qirrasi fonga sekin singib ketadi
        fh = f.height
        niqob = Image.new("L", (1, fh))
        for y in range(fh):
            niqob.putpixel((0, y), min(255, int(255 * y / 320)))
        f.putalpha(niqob.resize((w, fh)))
        rasm.alpha_composite(f, (0, tepa))
        # pastki yozuvlar o'qilishi uchun pastni qoraytiramiz
        sb = 440
        soya = Image.new("L", (1, sb))
        for y in range(sb):
            soya.putpixel((0, y), int(225 * min(1, y / (sb * 0.6)) ** 1.3))
        qora = Image.new("RGBA", (w, sb), (20, 8, 40, 255))
        qora.putalpha(soya.resize((w, sb)))
        rasm.alpha_composite(qora, (0, h - sb))
    except OSError:
        pass  # rasm bo'lmasa ham kartochka chiqsin
    rasm = rasm.convert("RGB")
    d = ImageDraw.Draw(rasm, "RGBA")
    chap = 96

    _tabletka(d, chap, 72, "FAMILY GRUPPALAR UCHUN · 10 TA SAVOL",
              _shrift(ORTA, 30))
    y = _matn_blok(d, ["Uzkiy family gruppalardagi"], _shrift(QALIN, 58),
                   chap, 176, (255, 236, 220))
    y = _matn_blok(d, ["qarindoshlaringiz", "sizni qanchalik"],
                   _shrift(QALIN, 88), chap, y + 8, OQ)
    _matn_blok(d, ["biladi?)"], _shrift(QALIN, 88), chap, y, OQ)

    d.text((chap, h - 282), "Gruppada \u201cXayrli tong\u201ddan boshqa gap yo'qmi?",
           font=_shrift(ORTA, 34), fill=OQ_XIRA)
    d.text((chap, h - 226), "Test tuzing va family gruppaga tashlang",
           font=_shrift(QALIN, 38), fill=OQ)
    if bot_nomi:
        _tabletka(d, chap, h - 150, f"@{bot_nomi}", _shrift(QALIN, 34),
                  fon=(255, 255, 255, 235), rang=RANG_1)
    sh = _shrift(ORTA, 22)
    muallif = "Rasm: @ayeh_designs"
    d.text((w - 40 - sh.getlength(muallif), h - 48), muallif, font=sh,
           fill=(255, 255, 255, 150))
    return _jpeg(rasm)


def dost_karta(bot_nomi=""):
    """"Sizni kim ko'proq biladi — do'stingizmi yoki podpischik?" reklamasi.

    Kartochka tayyor dizayn (rasmlar/dost_podpischik.jpg) sifatida saqlangan,
    Muslim tasdiqlagan ko'rinishi aynan shu holicha yuboriladi.
    """
    with open(os.path.join(RASMLAR, "dost_podpischik.jpg"), "rb") as f:
        return f.read()


def _halqa(d, markaz, radius, qalinlik, ulush):
    """Ball halqasi: xira to'liq doira + yorug' yoy (uchlari yumaloq)."""
    cx, cy = markaz
    quti = [cx - radius, cy - radius, cx + radius, cy + radius]
    d.ellipse(quti, outline=(255, 255, 255, 60), width=qalinlik)
    if ulush <= 0:
        return
    boshi, oxiri = -90, -90 + 360 * min(1.0, ulush)
    d.arc(quti, boshi, oxiri, fill=OQ, width=qalinlik)
    # yoy uchlariga doira — yumaloq uch
    r_orta = radius - qalinlik / 2
    for burchak in (boshi, oxiri):
        rad = math.radians(burchak)
        px, py = cx + r_orta * math.cos(rad), cy + r_orta * math.sin(rad)
        d.ellipse([px - qalinlik / 2, py - qalinlik / 2,
                   px + qalinlik / 2, py + qalinlik / 2], fill=OQ)


def natija_karta(ism, kim, ball, jami=10, yorliq="", orin=None,
                 bot_nomi="", story=False, chaqiriq="Siz-chi? O'z testingizni tuzing"):
    """Natija rasmi: "Men Muslimni 8/10 bilaman"."""
    w, h = (1080, 1920) if story else (1080, 1350)
    ism, kim = toza_ism(ism), toza_ism(kim, "Men")
    rasm = _fon((w, h))
    d = ImageDraw.Draw(rasm, "RGBA")   # shaffof ranglar aralashsin
    chap = 96
    eni = w - chap * 2
    tepa = 330 if story else 120

    sh, q = _sigdir(f"{kim} {ism}ni", QALIN, 84, 52, eni, 2)
    y = _matn_blok(d, q, sh, chap, tepa, OQ, markaz_eni=eni)
    sh = _shrift(ORTA, 46)
    _matn_blok(d, ["qanchalik biladi?"], sh, chap, y + 4, OQ_XIRA, markaz_eni=eni)

    radius = 250
    cy = int(h * (0.47 if story else 0.5))
    _halqa(d, (w // 2, cy), radius, 34, ball / jami if jami else 0)
    katta = _shrift(QALIN, 200)
    son = str(ball)
    en_son = katta.getlength(son)
    kichik = _shrift(QALIN, 72)
    en_jami = kichik.getlength(f"/{jami}")
    x0 = (w - en_son - en_jami) / 2
    d.text((x0, cy - 130), son, font=katta, fill=OQ)
    d.text((x0 + en_son + 4, cy - 8), f"/{jami}", font=kichik, fill=OQ_XIRA)

    y = cy + radius + 60
    if yorliq:
        sh, q = _sigdir(yorliq, QALIN, 56, 40, eni, 2)
        y = _matn_blok(d, q, sh, chap, y, OQ, markaz_eni=eni)
    if orin:
        sh = _shrift(ORTA, 40)
        matn = f"Reytingda {orin}-o'rin"
        _tabletka(d, (w - sh.getlength(matn) - 56) / 2, y + 24, matn, sh)

    pastki = h - (300 if story else 190)
    sh = _shrift(ORTA, 40)
    matn = chaqiriq
    d.text(((w - sh.getlength(matn)) / 2, pastki), matn, font=sh, fill=OQ_XIRA)
    if bot_nomi:
        sh = _shrift(QALIN, 36)
        matn = f"@{bot_nomi}"
        _tabletka(d, (w - sh.getlength(matn) - 56) / 2, pastki + 66, matn, sh,
                  fon=(255, 255, 255, 235), rang=RANG_1)
    return _jpeg(rasm)
