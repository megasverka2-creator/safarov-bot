# -*- coding: utf-8 -*-
"""
BAZA — SQLite (WAL). Hamma funksiyalar SINXRON: bot ularni asyncio.to_thread
orqali chaqiradi, shuning uchun baza kutsa ham bot qotmaydi.

JADVALLAR
  foydalanuvchilar — botni ochgan har kim
  qutilar          — savol qutilari. Har kimda bitta SHAXSIY quti (kanal_id
                     bo'sh), kanal egalarida KANAL qutisi ham bo'ladi.
  savollar         — qutiga kelgan har bir birinchi xabar (statistika, kanal
                     uchun javob holati)
  ulanishlar       — bot yetkazgan har bir xabar: "shu chatdagi shu xabarga
                     reply qilinsa — qayerga, qaysi xabarga javob bo'lib
                     borsin". Anonim suhbat shu jadval orqali ishlaydi.
  blok             — quti egasi bloklagan yozuvchilar
  stikerlar        — admin tanlagan stikerlar (joy -> file_id)

ANONIMLIK: yozuvchining ID'si faqat shu bazada turadi, quti egasiga hech
qachon ko'rsatilmaydi. Bot xabarni copy_message bilan yetkazadi, "kimdan
forward qilingan" degan yozuv chiqmaydi.
"""

import os
import secrets
import sqlite3
import time
from contextlib import closing

import sozlama

_KOD_ALIFBO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # O/0, I/1 yo'q


def hozir():
    return int(time.time())


def ulan():
    conn = sqlite3.connect(sozlama.DB_PATH, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init():
    os.makedirs(os.path.dirname(os.path.abspath(sozlama.DB_PATH)), exist_ok=True)
    with closing(ulan()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS foydalanuvchilar (
            uid INTEGER PRIMARY KEY,
            ism TEXT, username TEXT,
            birinchi INTEGER, oxirgi INTEGER,
            bloklagan INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS qutilar (
            kod TEXT PRIMARY KEY,
            egasi INTEGER NOT NULL,
            nomi TEXT,
            kanal_id INTEGER UNIQUE,
            kanal_username TEXT,
            faol INTEGER DEFAULT 1,
            yaratildi INTEGER
        );
        CREATE INDEX IF NOT EXISTS qutilar_egasi ON qutilar(egasi);
        CREATE TABLE IF NOT EXISTS savollar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kod TEXT NOT NULL,
            kimdan INTEGER NOT NULL,
            kimdan_msg INTEGER,
            matn TEXT,
            holat TEXT DEFAULT 'yangi',
            javob TEXT,
            yaratildi INTEGER
        );
        CREATE INDEX IF NOT EXISTS savollar_kod ON savollar(kod);
        CREATE TABLE IF NOT EXISTS ulanishlar (
            chat_id INTEGER NOT NULL,
            msg_id INTEGER NOT NULL,
            qarshi_chat INTEGER NOT NULL,
            qarshi_msg INTEGER NOT NULL,
            savol_id INTEGER,
            kod TEXT,
            kimdan INTEGER,
            egaga INTEGER,
            vaqt INTEGER,
            PRIMARY KEY (chat_id, msg_id)
        );
        CREATE INDEX IF NOT EXISTS ulanishlar_chegara ON ulanishlar(kod, kimdan, vaqt);
        CREATE TABLE IF NOT EXISTS blok (
            kod TEXT NOT NULL,
            uid INTEGER NOT NULL,
            PRIMARY KEY (kod, uid)
        );
        CREATE TABLE IF NOT EXISTS stikerlar (
            joy TEXT PRIMARY KEY,
            file_id TEXT NOT NULL
        );
        """)
        c.commit()


def toza(matn, n):
    return " ".join((matn or "").split())[:n]


# ======================================================================
# FOYDALANUVCHILAR
# ======================================================================
def foydalanuvchi(uid, ism, username):
    t = hozir()
    with closing(ulan()) as c:
        c.execute("""INSERT INTO foydalanuvchilar (uid, ism, username, birinchi, oxirgi)
                     VALUES (?,?,?,?,?)
                     ON CONFLICT(uid) DO UPDATE SET ism=excluded.ism,
                       username=excluded.username, oxirgi=excluded.oxirgi, bloklagan=0""",
                  (uid, toza(ism, 64), username, t, t))
        c.commit()


def bloklagan(uid):
    with closing(ulan()) as c:
        c.execute("UPDATE foydalanuvchilar SET bloklagan=1 WHERE uid=?", (uid,))
        c.commit()


def hamma_uidlar():
    with closing(ulan()) as c:
        return [r[0] for r in c.execute(
            "SELECT uid FROM foydalanuvchilar WHERE bloklagan=0")]


def statistika():
    kun = hozir() - 86400
    with closing(ulan()) as c:
        bir = lambda sql, *a: c.execute(sql, a).fetchone()[0] or 0  # noqa: E731
        return {
            "odamlar": bir("SELECT COUNT(*) FROM foydalanuvchilar"),
            "faol": bir("SELECT COUNT(*) FROM foydalanuvchilar WHERE bloklagan=0"),
            "yangi_24": bir("SELECT COUNT(*) FROM foydalanuvchilar WHERE birinchi>?", kun),
            "kanallar": bir("SELECT COUNT(*) FROM qutilar WHERE kanal_id IS NOT NULL AND faol=1"),
            "savollar": bir("SELECT COUNT(*) FROM savollar"),
            "savollar_24": bir("SELECT COUNT(*) FROM savollar WHERE yaratildi>?", kun),
            "javoblar": bir("SELECT COUNT(*) FROM savollar WHERE holat='javob'"),
        }


# ======================================================================
# QUTILAR
# ======================================================================
_Q = "kod, egasi, nomi, kanal_id, kanal_username, faol"


def _quti(r):
    if not r:
        return None
    return {"kod": r[0], "egasi": r[1], "nomi": r[2], "kanal_id": r[3],
            "kanal_username": r[4], "faol": bool(r[5])}


def _yangi_kod(c):
    while True:
        kod = "".join(secrets.choice(_KOD_ALIFBO) for _ in range(7))
        if not c.execute("SELECT 1 FROM qutilar WHERE kod=?", (kod,)).fetchone():
            return kod


def quti(kod):
    kod = (kod or "").strip().upper()[:16]
    with closing(ulan()) as c:
        return _quti(c.execute(f"SELECT {_Q} FROM qutilar WHERE kod=?", (kod,)).fetchone())


def shaxsiy_quti(egasi, nomi):
    """Egasining shaxsiy qutisi. Bo'lmasa ochiladi."""
    with closing(ulan()) as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute(f"SELECT {_Q} FROM qutilar WHERE egasi=? AND kanal_id IS NULL",
                      (egasi,)).fetchone()
        if r:
            c.execute("UPDATE qutilar SET nomi=? WHERE kod=?", (toza(nomi, 64), r[0]))
            c.commit()
            return _quti(r)
        kod = _yangi_kod(c)
        c.execute("INSERT INTO qutilar (kod, egasi, nomi, yaratildi) VALUES (?,?,?,?)",
                  (kod, egasi, toza(nomi, 64) or "Do'stingiz", hozir()))
        c.commit()
    return quti(kod)


def kanal_qutisi(egasi, kanal_id, username, nomi):
    """Kanalga ulangan quti. Bir kanalda bitta quti: boshqa admin qayta ulasa,
    savollar endi unga keladi."""
    with closing(ulan()) as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT kod FROM qutilar WHERE kanal_id=?", (kanal_id,)).fetchone()
        if r:
            kod = r[0]
            c.execute("UPDATE qutilar SET egasi=?, nomi=?, kanal_username=?, faol=1 WHERE kod=?",
                      (egasi, toza(nomi, 64), username, kod))
        else:
            kod = _yangi_kod(c)
            c.execute("INSERT INTO qutilar (kod, egasi, nomi, kanal_id, kanal_username, yaratildi)"
                      " VALUES (?,?,?,?,?,?)",
                      (kod, egasi, toza(nomi, 64), kanal_id, username, hozir()))
        c.commit()
    return quti(kod)


def kanal_qutilari(egasi):
    with closing(ulan()) as c:
        return [_quti(r) for r in c.execute(
            f"SELECT {_Q} FROM qutilar WHERE egasi=? AND kanal_id IS NOT NULL AND faol=1 "
            "ORDER BY yaratildi", (egasi,))]


def quti_yop(kod, egasi):
    with closing(ulan()) as c:
        n = c.execute("UPDATE qutilar SET faol=0 WHERE kod=? AND egasi=?", (kod, egasi)).rowcount
        c.commit()
        return n > 0


def quti_soni(kod):
    """(jami savollar, javob berilganlar)"""
    with closing(ulan()) as c:
        r = c.execute("SELECT COUNT(*), SUM(CASE WHEN holat='javob' THEN 1 ELSE 0 END) "
                      "FROM savollar WHERE kod=?", (kod,)).fetchone()
        return r[0] or 0, r[1] or 0


# ======================================================================
# SAVOLLAR va ULANISHLAR
# ======================================================================
def blokdami(kod, uid):
    with closing(ulan()) as c:
        return c.execute("SELECT 1 FROM blok WHERE kod=? AND uid=?", (kod, uid)).fetchone() is not None


def blokla(kod, uid, ha=True):
    with closing(ulan()) as c:
        if ha:
            c.execute("INSERT OR IGNORE INTO blok (kod, uid) VALUES (?,?)", (kod, uid))
        else:
            c.execute("DELETE FROM blok WHERE kod=? AND uid=?", (kod, uid))
        c.commit()


def soatlik_soni(kod, uid):
    """Shu odam shu qutiga oxirgi bir soatda nechta xabar yubordi."""
    with closing(ulan()) as c:
        return c.execute("SELECT COUNT(*) FROM ulanishlar WHERE kod=? AND kimdan=? "
                         "AND egaga=1 AND vaqt>?", (kod, uid, hozir() - 3600)).fetchone()[0]


def savol_qosh(kod, kimdan, kimdan_msg, matn):
    with closing(ulan()) as c:
        sid = c.execute("INSERT INTO savollar (kod, kimdan, kimdan_msg, matn, yaratildi) "
                        "VALUES (?,?,?,?,?)",
                        (kod, kimdan, kimdan_msg, (matn or "")[:4000], hozir())).lastrowid
        c.commit()
        return sid


def savol(sid):
    with closing(ulan()) as c:
        r = c.execute("SELECT id, kod, kimdan, kimdan_msg, matn, holat, javob "
                      "FROM savollar WHERE id=?", (sid,)).fetchone()
    if not r:
        return None
    return {"id": r[0], "kod": r[1], "kimdan": r[2], "kimdan_msg": r[3], "matn": r[4],
            "holat": r[5], "javob": r[6]}


def savol_holat(sid, holat, javob=None):
    """Qaytadi: oldingi holat."""
    with closing(ulan()) as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT holat FROM savollar WHERE id=?", (sid,)).fetchone()
        c.execute("UPDATE savollar SET holat=?, javob=COALESCE(?, javob) WHERE id=?",
                  (holat, javob, sid))
        c.commit()
        return r[0] if r else None


def ulanish_qosh(chat_id, msg_id, qarshi_chat, qarshi_msg, savol_id, kod, kimdan, egaga):
    with closing(ulan()) as c:
        c.execute("INSERT OR REPLACE INTO ulanishlar (chat_id, msg_id, qarshi_chat, qarshi_msg,"
                  " savol_id, kod, kimdan, egaga, vaqt) VALUES (?,?,?,?,?,?,?,?,?)",
                  (chat_id, msg_id, qarshi_chat, qarshi_msg, savol_id, kod, kimdan,
                   int(bool(egaga)), hozir()))
        c.commit()


def ulanish(chat_id, msg_id):
    with closing(ulan()) as c:
        r = c.execute("SELECT qarshi_chat, qarshi_msg, savol_id, kod, kimdan, egaga "
                      "FROM ulanishlar WHERE chat_id=? AND msg_id=?",
                      (chat_id, msg_id)).fetchone()
    if not r:
        return None
    return {"chat_id": chat_id, "msg_id": msg_id, "qarshi_chat": r[0], "qarshi_msg": r[1],
            "savol_id": r[2], "kod": r[3], "kimdan": r[4], "egaga": bool(r[5])}


# ======================================================================
# STIKERLAR
# ======================================================================
def stikerlar():
    with closing(ulan()) as c:
        return dict(c.execute("SELECT joy, file_id FROM stikerlar"))


def stiker_saqla(joy, file_id):
    with closing(ulan()) as c:
        if file_id:
            c.execute("INSERT OR REPLACE INTO stikerlar (joy, file_id) VALUES (?,?)",
                      (joy, file_id))
        else:
            c.execute("DELETE FROM stikerlar WHERE joy=?", (joy,))
        c.commit()


def zaxira(yol):
    """Bazaning izchil nusxasi (WAL bo'lsa ham)."""
    with closing(ulan()) as c, closing(sqlite3.connect(yol)) as d:
        c.backup(d)
