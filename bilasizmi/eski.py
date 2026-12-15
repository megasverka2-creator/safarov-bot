# -*- coding: utf-8 -*-
"""
ESKI BOTDAN KO'CHIRISH — @safarovblog_bot'dagi quizzes.json
==========================================================
Eski botda test shunday saqlanardi:
    {"KOD": {"creator_id": 123, "creator_name": "Ali",
             "answers": ["Bahor", ...10 ta matn],
             "date": "2025-03-01 12:00",
             "attempts": [{"id": 456, "name": "Vali", "score": 7,
                           "date": "2025-03-01 13:00"}]}}

Savollar eski botda qotib turgan 10 ta savol edi (pastdagi ESKI_SAVOLLAR —
eski bot.py dagi QUIZ_QUESTIONS'ning aynan nusxasi). Javob tayyor
variantlardan biri bo'lsa — o'sha 4 variant olinadi; muallif o'z javobini
yozgan bo'lsa — uning javobi + 3 ta tayyor variant.

KOD o'zgarmaydi: eski havola (t.me/eski_bot?start=q_KOD) eski botga
boradi, eski bot esa uni AYNAN shu kod bilan yangi botga yo'naltiradi.
Takroriy import xavfsiz: bazada bor kod o'tkazib yuboriladi.
"""

import json
import random
import time
from contextlib import closing
from datetime import datetime

import baza
from savollar import VARIANT_MAKS

ESKI_SAVOLLAR = [
    ("Bo'sh vaqtimda nima qilishni yoqtiraman?",
     ["Film/serial", "Do'stlar bilan", "Dam olish", "O'yin/telefon"]),
    ("Men qanday insonman?",
     ["Ekstravert", "Introvert", "O'rtasi", "Vaziyatga qarab"]),
    ("Sevimli taom turim?",
     ["Milliy taom", "Fast food", "Shirinlik", "Sog'lom ovqat"]),
    ("Dam olish kunimni qanday o'tkazaman?",
     ["Uyda", "Sayohat/sayr", "Do'stlar bilan", "Ish/o'qish bilan"]),
    ("Jahlimni nima chiqaradi?",
     ["Yolg'on", "Kechikish", "E'tiborsizlik", "Buyruqbozlik"]),
    ("Sevimli faslim?",
     ["Bahor", "Yoz", "Kuz", "Qish"]),
    ("Qanday musiqa tinglayman?",
     ["Zamonaviy/pop", "Milliy", "Rep", "Tinch/klassik"]),
    ("Stressda nima qilaman?",
     ["Yolg'iz qolaman", "Gaplashaman", "Mashg'ulot bilan", "Uxlayman"]),
    ("Pul topsam birinchi nima?",
     ["Sayohat", "Jamg'araman", "Sovg'a qilaman", "O'zimga"]),
    ("Eng katta orzuim?",
     ["Mashina/uy", "O'z biznesim", "Chet el", "Mashhurlik"]),
]


def _vaqt(matn):
    try:
        return int(datetime.strptime(matn, "%Y-%m-%d %H:%M").timestamp())
    except Exception:
        return int(time.time())


def _savol(kod, i, javob):
    savol, tayyor = ESKI_SAVOLLAR[i]
    javob = baza.toza_matn(javob, VARIANT_MAKS) or tayyor[0]
    pastda = [v.lower() for v in tayyor]
    if javob.lower() in pastda:
        return {"s": savol, "v": list(tayyor), "t": pastda.index(javob.lower())}
    # o'z javobi: + 3 ta tayyor variant, tartib har safar bir xil (kod bo'yicha)
    tasodif = random.Random(f"{kod}:{i}")
    variantlar = tayyor[:]
    tasodif.shuffle(variantlar)
    variantlar = variantlar[:3] + [javob]
    tasodif.shuffle(variantlar)
    return {"s": savol, "v": variantlar, "t": variantlar.index(javob)}


def eski_import(data):
    """quizzes.json mazmunini bazaga ko'chiradi.
    Qaytadi: {"testlar", "urinishlar", "bor_edi", "buzuq"}."""
    if not isinstance(data, dict):
        raise baza.Xato("format", "Fayl eski bot formatida emas.")
    natija = {"testlar": 0, "urinishlar": 0, "bor_edi": 0, "buzuq": 0}
    with closing(baza.ulan()) as c:
        c.execute("BEGIN IMMEDIATE")
        for kod, t in data.items():
            kod = str(kod).strip().upper()
            try:
                javoblar = t["answers"]
                egasi = int(t["creator_id"])
                if not kod or len(javoblar) != len(ESKI_SAVOLLAR):
                    raise ValueError
            except Exception:
                natija["buzuq"] += 1
                continue
            if c.execute("SELECT 1 FROM testlar WHERE kod=?", (kod,)).fetchone():
                natija["bor_edi"] += 1
                continue
            savollar = [_savol(kod, i, j) for i, j in enumerate(javoblar)]
            c.execute("INSERT INTO testlar (kod, egasi, ism, savollar, yaratildi, manba) "
                      "VALUES (?,?,?,?,?, 'eski')",
                      (kod, egasi,
                       baza.toza_matn(t.get("creator_name"), baza.ISM_MAKS) or "Do'stingiz",
                       json.dumps(savollar, ensure_ascii=False), _vaqt(t.get("date"))))
            natija["testlar"] += 1
            yechganlar = set()
            for u in t.get("attempts") or []:
                try:
                    uid, ball = int(u["id"]), int(u["score"])
                except Exception:
                    continue
                if uid == egasi:
                    continue
                vaqt = _vaqt(u.get("date"))
                # Eski bot bir odamning bir nechta urinishini saqlagan bo'lishi
                # mumkin — eng yaxshisi qoladi.
                c.execute("""INSERT INTO urinishlar
                    (kod, uid, ism, javoblar, ball, tugadi, boshlandi, tugatildi)
                    VALUES (?,?,?,NULL,?,1,?,?)
                    ON CONFLICT(kod, uid) DO UPDATE SET
                        ball=MAX(ball, excluded.ball)""",
                          (kod, uid, baza.toza_matn(u.get("name"), baza.ISM_MAKS),
                           max(0, min(ball, len(savollar))), vaqt, vaqt))
                yechganlar.add(uid)
            natija["urinishlar"] += len(yechganlar)
        c.commit()
    return natija
