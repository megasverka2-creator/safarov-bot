# -*- coding: utf-8 -*-
"""
BAZA — SQLite (WAL). Hamma funksiyalar SINXRON: server va bot ularni
asyncio.to_thread orqali chaqiradi, shuning uchun baza kutsa ham bot
qotmaydi.

Har chaqiruv o'z ulanishini ochadi va yopadi (SQLite'da arzon). Yozuv
tranzaksiyalari qisqa: ichida tarmoq yoki boshqa kutish yo'q.

JADVALLAR
  foydalanuvchilar — botni ochgan yoki testni o'ynagan har kim
  testlar         — savollar JSON'da: [{"s": savol, "v": [4 variant], "t": to'g'ri}]
                    tur: 'dost' yoki 'zakovat' (zakovatda ism — mavzu nomi)
  urinishlar      — kim qaysi testni qanday yechdi. (test, uid) — YAGONA:
                    har kim bitta testni bir marta yechadi.

TO'G'RI JAVOB mijozga (Mini App'ga) oldindan BERILMAYDI: har javob
serverda tekshiriladi, to'g'risi faqat javob berilgandan keyin aytiladi.
Shuning uchun brauzer kodini ochib, javobni oldindan bilib bo'lmaydi.
"""

import json
import os
import secrets
import sqlite3
import time
from contextlib import closing

from savollar import SAVOL_MAKS, SAVOL_SONI, VARIANT_MAKS, VARIANT_SONI

DATA_DIR = os.environ.get("DATA_DIR", ".")
DB_PATH = os.environ.get("BILASIZMI_DB", os.path.join(DATA_DIR, "bilasizmi.db"))
ISM_MAKS = 32
FAOLLIK_ORALIGI = 600            # "oxirgi" shundan tez-tez yangilanmaydi
ZAKOVAT_KAM, ZAKOVAT_KOP = 5, 30        # zakovatdagi savollar soni

# Kodda chalkash belgilar yo'q (O/0, I/1) — og'zaki aytilsa ham adashmaydi
_KOD_ALIFBO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
KOD_UZUNLIK = 6


class Xato(Exception):
    """Foydalanuvchiga ko'rsatsa bo'ladigan xato (kod + matn)."""

    def __init__(self, kod, matn):
        super().__init__(matn)
        self.kod = kod
        self.matn = matn


def ulan():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    # WAL'da baza buzilmaydi; har yozuvda diskni kutmaymiz (faqat server
    # birdan o'chsa, oxirgi bir necha yozuv yo'qolishi mumkin)
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def init():
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    with closing(ulan()) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS foydalanuvchilar (
            uid INTEGER PRIMARY KEY,
            ism TEXT, username TEXT,
            birinchi INTEGER, oxirgi INTEGER,
            manba TEXT,
            bloklagan INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS testlar (
            kod TEXT PRIMARY KEY,
            egasi INTEGER NOT NULL,
            ism TEXT NOT NULL,
            savollar TEXT NOT NULL,
            yaratildi INTEGER NOT NULL,
            faol INTEGER DEFAULT 1,
            manba TEXT DEFAULT 'yangi'
        );
        CREATE INDEX IF NOT EXISTS testlar_egasi ON testlar(egasi);
        CREATE TABLE IF NOT EXISTS urinishlar (
            kod TEXT NOT NULL REFERENCES testlar(kod),
            uid INTEGER NOT NULL,
            ism TEXT,
            javoblar TEXT,
            ball INTEGER DEFAULT 0,
            tugadi INTEGER DEFAULT 0,
            boshlandi INTEGER,
            tugatildi INTEGER,
            PRIMARY KEY (kod, uid)
        );
        CREATE INDEX IF NOT EXISTS urinishlar_reyting
            ON urinishlar(kod, tugadi, ball DESC, tugatildi);
        CREATE TABLE IF NOT EXISTS kanallar (
            chat_id INTEGER PRIMARY KEY,
            username TEXT,
            nomi TEXT,
            havola TEXT NOT NULL,
            qoshildi INTEGER
        );
        -- ANONIM SAVOLLAR: quti — shaxsiy (kanal_id NULL) yoki kanalga ulangan
        CREATE TABLE IF NOT EXISTS qutilar (
            kod TEXT PRIMARY KEY,
            egasi INTEGER NOT NULL,
            nomi TEXT NOT NULL,
            kanal_id INTEGER,
            kanal_username TEXT,
            yaratildi INTEGER,
            faol INTEGER DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS qutilar_egasi ON qutilar(egasi);
        CREATE UNIQUE INDEX IF NOT EXISTS qutilar_kanal ON qutilar(kanal_id)
            WHERE kanal_id IS NOT NULL;
        CREATE TABLE IF NOT EXISTS anon_savollar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            kod TEXT NOT NULL,
            yuboruvchi INTEGER NOT NULL,
            matn TEXT NOT NULL,
            holat TEXT DEFAULT 'yangi',
            javob TEXT,
            yaratildi INTEGER,
            javob_vaqti INTEGER,
            post_id INTEGER
        );
        CREATE INDEX IF NOT EXISTS anon_kod ON anon_savollar(kod, holat);
        CREATE INDEX IF NOT EXISTS anon_yuboruvchi ON anon_savollar(yuboruvchi, yaratildi);
        CREATE TABLE IF NOT EXISTS anon_blok (
            kod TEXT NOT NULL,
            uid INTEGER NOT NULL,
            PRIMARY KEY (kod, uid)
        );
        -- TARQATMALAR: kimga yetgani saqlanadi, uzilsa qolganidan davom etadi
        CREATE TABLE IF NOT EXISTS tarqatmalar (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_chat INTEGER NOT NULL,
            from_chat INTEGER,          -- NULL: oddiy matn
            msg_id INTEGER,
            matn TEXT,
            tugma TEXT,                 -- InlineKeyboardMarkup JSON'i
            holat TEXT NOT NULL,        -- ketyapti | toxtadi | tugadi
            boshlandi INTEGER
        );
        CREATE TABLE IF NOT EXISTS tarqatma_yetgan (
            tid INTEGER NOT NULL,
            uid INTEGER NOT NULL,
            msg_id INTEGER NOT NULL,    -- 0: yetmadi
            PRIMARY KEY (tid, uid)
        ) WITHOUT ROWID;
        -- ZAKOVAT: adminlar ulagan kanallar va kanaldagi postlar
        CREATE TABLE IF NOT EXISTS zakovat_kanallar (
            uid INTEGER NOT NULL,
            chat_id INTEGER NOT NULL,
            username TEXT,
            nomi TEXT,
            PRIMARY KEY (uid, chat_id)
        );
        CREATE TABLE IF NOT EXISTS zakovat_postlar (
            kod TEXT NOT NULL,
            chat_id INTEGER NOT NULL,
            msg_id INTEGER NOT NULL,
            PRIMARY KEY (chat_id, msg_id)
        );
        CREATE INDEX IF NOT EXISTS zakovat_postlar_kod ON zakovat_postlar(kod);
        """)
        ustunlar = {r[1] for r in c.execute("PRAGMA table_info(testlar)")}
        if "tur" not in ustunlar:
            c.execute("ALTER TABLE testlar ADD COLUMN tur TEXT NOT NULL DEFAULT 'dost'")
        c.commit()


def _hozir():
    return int(time.time())


def toza_matn(matn, maks):
    """Bir qatorli, boshqaruv belgilarisiz, qisqartirilgan matn."""
    matn = "".join(ch for ch in str(matn or "") if ch >= " " or ch == "\t")
    return " ".join(matn.split())[:maks]


# ======================================================================
# FOYDALANUVCHILAR
# ======================================================================
def foydalanuvchi_yoz(uid, ism, username=None, manba=None):
    """Kim kirdi — yangisi bo'lsa qo'shadi, eskisini yangilaydi.
    Qaytadi: True — yangi foydalanuvchi."""
    hozir = _hozir()
    with closing(ulan()) as c:
        bor = c.execute("SELECT ism, username, bloklagan, oxirgi "
                        "FROM foydalanuvchilar WHERE uid=?", (uid,)).fetchone()
        if bor and bor[:3] == (toza_matn(ism, 64), username, 0) \
                and hozir - (bor[3] or 0) < FAOLLIK_ORALIGI:
            return False            # o'zgarish yo'q: bazani band qilmaymiz
        if bor:
            c.execute("UPDATE foydalanuvchilar SET ism=?, username=?, oxirgi=?, "
                      "bloklagan=0 WHERE uid=?",
                      (toza_matn(ism, 64), username, hozir, uid))
        else:
            c.execute("INSERT INTO foydalanuvchilar "
                      "(uid, ism, username, birinchi, oxirgi, manba) "
                      "VALUES (?,?,?,?,?,?)",
                      (uid, toza_matn(ism, 64), username, hozir, hozir,
                       toza_matn(manba, 32) or None))
        c.commit()
        return not bor


def bloklagan(uid):
    with closing(ulan()) as c:
        c.execute("UPDATE foydalanuvchilar SET bloklagan=1 WHERE uid=?", (uid,))
        c.commit()


def tarqatma_royxati():
    with closing(ulan()) as c:
        return [r[0] for r in c.execute(
            "SELECT uid FROM foydalanuvchilar WHERE bloklagan=0 ORDER BY uid")]


def tarqatma_yarat(admin_chat, from_chat, msg_id, matn, tugma, holat="ketyapti"):
    with closing(ulan()) as c:
        tid = c.execute(
            "INSERT INTO tarqatmalar (admin_chat, from_chat, msg_id, matn, tugma, "
            "holat, boshlandi) VALUES (?,?,?,?,?,?,?)",
            (admin_chat, from_chat, msg_id, matn, tugma, holat, _hozir())).lastrowid
        c.commit()
        return tid


def tarqatma_ol(tid):
    with closing(ulan()) as c:
        c.row_factory = sqlite3.Row
        r = c.execute("SELECT * FROM tarqatmalar WHERE id=?", (tid,)).fetchone()
        return dict(r) if r else None


def tarqatma_holati(tid, holat):
    with closing(ulan()) as c:
        c.execute("UPDATE tarqatmalar SET holat=? WHERE id=?", (holat, tid))
        c.commit()


def tarqatma_yetdi(tid, yetganlar, bloklaganlar=()):
    """yetganlar: [(uid, msg_id)], hammasi bitta tranzaksiyada.
    msg_id=0 — yetmadi (qayta urinilmaydi)."""
    with closing(ulan()) as c:
        c.executemany("INSERT OR REPLACE INTO tarqatma_yetgan VALUES (?,?,?)",
                      [(tid, uid, msg_id) for uid, msg_id in yetganlar])
        c.executemany("UPDATE foydalanuvchilar SET bloklagan=1 WHERE uid=?",
                      [(uid,) for uid in bloklaganlar])
        c.commit()


def tarqatma_qolgan(tid):
    with closing(ulan()) as c:
        return [r[0] for r in c.execute(
            "SELECT uid FROM foydalanuvchilar f WHERE bloklagan=0 AND NOT EXISTS "
            "(SELECT 1 FROM tarqatma_yetgan y WHERE y.tid=? AND y.uid=f.uid) "
            "ORDER BY uid", (tid,))]


def tarqatma_hisobi(tid):
    """(yetdi, yetmadi)"""
    with closing(ulan()) as c:
        return c.execute(
            "SELECT COALESCE(SUM(msg_id>0),0), COALESCE(SUM(msg_id=0),0) "
            "FROM tarqatma_yetgan WHERE tid=?", (tid,)).fetchone()


def tarqatma_uzilganlar():
    """Bot o'chganda ketayotgan bo'lganlari: 'toxtadi' qilib qaytaradi."""
    with closing(ulan()) as c:
        idlar = [r[0] for r in c.execute(
            "SELECT id FROM tarqatmalar WHERE holat='ketyapti'")]
        c.execute("UPDATE tarqatmalar SET holat='toxtadi' WHERE holat='ketyapti'")
        c.commit()
        return idlar


# ======================================================================
# TESTLAR
# ======================================================================
def savollarni_tekshir(savollar, tur="dost"):
    """Mini App yuborgan savollarni tekshiradi va tozalaydi.
    Noto'g'ri bo'lsa Xato ko'taradi."""
    if tur == "zakovat":
        if not isinstance(savollar, list) \
                or not ZAKOVAT_KAM <= len(savollar) <= ZAKOVAT_KOP:
            raise Xato("savollar", f"{ZAKOVAT_KAM} tadan {ZAKOVAT_KOP} tagacha "
                                   "savol bo'lishi kerak.")
    elif not isinstance(savollar, list) or len(savollar) != SAVOL_SONI:
        raise Xato("savollar", f"Aynan {SAVOL_SONI} ta savol bo'lishi kerak.")
    toza = []
    korilgan = set()
    for n, sv in enumerate(savollar, 1):
        if not isinstance(sv, dict):
            raise Xato("savollar", f"{n}-savol noto'g'ri.")
        s = toza_matn(sv.get("s"), SAVOL_MAKS)
        v = sv.get("v")
        if not s:
            raise Xato("savollar", f"{n}-savol bo'sh.")
        if s.lower() in korilgan:
            raise Xato("savollar", f"{n}-savol takrorlangan.")
        korilgan.add(s.lower())
        # zakovatda "ha / yo'q" kabi savollar ham bo'ladi: 2 tadan boshlab
        kam = 2 if tur == "zakovat" else VARIANT_SONI
        if not isinstance(v, list) or not kam <= len(v) <= VARIANT_SONI:
            raise Xato("savollar", f"{n}-savolda {kam if kam == VARIANT_SONI else '2-4'} "
                                   "ta variant bo'lishi kerak.")
        v = [toza_matn(x, VARIANT_MAKS) for x in v]
        if not all(v):
            raise Xato("savollar", f"{n}-savolda bo'sh variant bor.")
        if len({x.lower() for x in v}) != len(v):
            raise Xato("savollar", f"{n}-savolda bir xil variantlar bor.")
        try:
            t = int(sv.get("t"))
        except (TypeError, ValueError):
            raise Xato("savollar", f"{n}-savolda javobingiz belgilanmagan.")
        if not 0 <= t < len(v):
            raise Xato("savollar", f"{n}-savolda javobingiz belgilanmagan.")
        toza.append({"s": s, "v": v, "t": t})
    return toza


def _yangi_kod(c):
    while True:
        kod = "".join(secrets.choice(_KOD_ALIFBO) for _ in range(KOD_UZUNLIK))
        if not c.execute("SELECT 1 FROM testlar WHERE kod=?", (kod,)).fetchone():
            return kod


def test_yarat(egasi, ism, savollar, kunlik_chegara=20, tur="dost"):
    """Yangi test yoki zakovat. Qaytadi: kod."""
    savollar = savollarni_tekshir(savollar, tur)
    ism = toza_matn(ism, ISM_MAKS)
    if not ism:
        raise Xato("ism", "Mavzuni yozing." if tur == "zakovat" else "Ismingizni yozing.")
    with closing(ulan()) as c:
        c.execute("BEGIN IMMEDIATE")
        bugun = c.execute(
            "SELECT COUNT(*) FROM testlar WHERE egasi=? AND yaratildi>?",
            (egasi, _hozir() - 86400)).fetchone()[0]
        if bugun >= kunlik_chegara:
            c.rollback()
            raise Xato("chegara", "Bugun juda ko'p test tuzdingiz. Ertaga urinib ko'ring.")
        kod = _yangi_kod(c)
        c.execute("INSERT INTO testlar (kod, egasi, ism, savollar, yaratildi, tur) "
                  "VALUES (?,?,?,?,?,?)",
                  (kod, egasi, ism, json.dumps(savollar, ensure_ascii=False),
                   _hozir(), tur))
        c.commit()
        return kod


def _test_qatori(c, kod):
    q = c.execute("SELECT kod, egasi, ism, savollar, yaratildi, faol, tur "
                  "FROM testlar WHERE kod=?", (kod,)).fetchone()
    if not q:
        return None
    return {"kod": q[0], "egasi": q[1], "ism": q[2],
            "savollar": json.loads(q[3]), "yaratildi": q[4], "faol": bool(q[5]),
            "tur": q[6]}


def test_ol(kod):
    kod = (kod or "").strip().upper()[:16]
    with closing(ulan()) as c:
        return _test_qatori(c, kod)


def test_ochir(kod, uid):
    """Egasi testni o'chiradi (havola ishlamay qoladi, natijalar saqlanadi)."""
    with closing(ulan()) as c:
        n = c.execute("UPDATE testlar SET faol=0 WHERE kod=? AND egasi=?",
                      (kod, uid)).rowcount
        c.commit()
        return n > 0


def mening_testlarim(uid):
    with closing(ulan()) as c:
        qatorlar = c.execute("""
            SELECT t.kod, t.ism, t.yaratildi, t.tur, json_array_length(t.savollar),
                   COUNT(u.uid), AVG(u.ball), MAX(u.tugatildi)
            FROM testlar t
            LEFT JOIN urinishlar u ON u.kod = t.kod AND u.tugadi = 1
            WHERE t.egasi = ? AND t.faol = 1
            GROUP BY t.kod ORDER BY t.yaratildi DESC LIMIT 50""", (uid,)).fetchall()
    return [{"kod": k, "ism": i, "yaratildi": y, "tur": tur, "soni": s, "oynadi": n,
             "ortacha": round(o, 1) if o is not None else None,
             "oxirgi": ox}
            for k, i, y, tur, s, n, o, ox in qatorlar]


# ======================================================================
# URINISHLAR — javoblar faqat shu yerda tekshiriladi
# ======================================================================
def urinish_ol(kod, uid):
    with closing(ulan()) as c:
        q = c.execute("SELECT javoblar, ball, tugadi, tugatildi FROM urinishlar "
                      "WHERE kod=? AND uid=?", (kod, uid)).fetchone()
    if not q:
        return None
    return {"javoblar": json.loads(q[0]) if q[0] else None,
            "ball": q[1], "tugadi": bool(q[2]), "tugatildi": q[3]}


def urinuvchi_ismi(kod, uid):
    with closing(ulan()) as c:
        q = c.execute("SELECT ism FROM urinishlar WHERE kod=? AND uid=?",
                      (kod, uid)).fetchone()
    return q[0] if q and q[0] else "Men"


def javob_ber(kod, uid, ism, i, tanlov):
    """Bitta javob. Qaytadi: {togri, togri_idx, ball, tugadi, i}.

    Tartib qat'iy: i-savolga faqat oldingilari javoblangandan keyin javob
    beriladi va har savolga BIR marta. Sahifani yangilab, qayta yechib
    bo'lmaydi."""
    try:
        i, tanlov = int(i), int(tanlov)
    except (TypeError, ValueError):
        raise Xato("format", "Javob noto'g'ri yuborildi.")
    with closing(ulan()) as c:
        c.execute("BEGIN IMMEDIATE")
        test = _test_qatori(c, kod)
        if not test or not test["faol"]:
            c.rollback()
            raise Xato("topilmadi", "Bu test topilmadi yoki o'chirilgan.")
        if test["egasi"] == uid:
            c.rollback()
            raise Xato("egasi", "O'z testingizni yecha olmaysiz.")
        savollar = test["savollar"]
        q = c.execute("SELECT javoblar, tugadi FROM urinishlar WHERE kod=? AND uid=?",
                      (kod, uid)).fetchone()
        if q is None:
            c.execute("INSERT INTO urinishlar (kod, uid, ism, javoblar, boshlandi) "
                      "VALUES (?,?,?,?,?)",
                      (kod, uid, toza_matn(ism, ISM_MAKS), "[]", _hozir()))
            javoblar, tugadi = [], False
        else:
            javoblar, tugadi = json.loads(q[0] or "[]"), bool(q[1])
        if tugadi or len(javoblar) >= len(savollar):
            c.rollback()
            raise Xato("tugagan", "Siz bu testni allaqachon yechgansiz.")
        if i != len(javoblar):
            c.rollback()
            raise Xato("tartib", "Savollar tartibi buzildi — sahifa yangilanadi.")
        if not 0 <= tanlov < len(savollar[i]["v"]):
            c.rollback()
            raise Xato("format", "Javob noto'g'ri yuborildi.")
        javoblar.append(tanlov)
        ball = sum(1 for n, j in enumerate(javoblar) if savollar[n]["t"] == j)
        tugadi = len(javoblar) == len(savollar)
        c.execute("UPDATE urinishlar SET javoblar=?, ball=?, tugadi=?, tugatildi=? "
                  "WHERE kod=? AND uid=?",
                  (json.dumps(javoblar), ball, int(tugadi),
                   _hozir() if tugadi else None, kod, uid))
        c.commit()
    togri_idx = savollar[i]["t"]
    return {"i": i, "togri": tanlov == togri_idx, "togri_idx": togri_idx,
            "ball": ball, "tugadi": tugadi, "jami": len(savollar)}


def reyting(kod, limit=10, uid=None):
    """Testni eng yaxshi bilganlar. Teng ballda — kim oldin yechgan.
    Qaytadi: (ro'yxat, uid'ning o'rni yoki None, jami o'ynaganlar)."""
    with closing(ulan()) as c:
        royxat = [{"uid": u, "ism": i or "Do'st", "ball": b}
                  for u, i, b in c.execute(
                      "SELECT uid, ism, ball FROM urinishlar "
                      "WHERE kod=? AND tugadi=1 "
                      "ORDER BY ball DESC, tugatildi ASC LIMIT ?", (kod, limit))]
        jami = c.execute("SELECT COUNT(*) FROM urinishlar WHERE kod=? AND tugadi=1",
                         (kod,)).fetchone()[0]
        orin = None
        if uid is not None:
            men = c.execute("SELECT ball, tugatildi FROM urinishlar "
                            "WHERE kod=? AND uid=? AND tugadi=1", (kod, uid)).fetchone()
            if men:
                orin = 1 + c.execute(
                    "SELECT COUNT(*) FROM urinishlar WHERE kod=? AND tugadi=1 "
                    "AND (ball > ? OR (ball = ? AND tugatildi < ?))",
                    (kod, men[0], men[0], men[1] or 0)).fetchone()[0]
    return royxat, orin, jami


ZAKOVAT_BAHO = ((1, "Mukammal natija!"), (0.8, "Zo'r natija!"), (0.6, "Yaxshi natija"),
                (0.4, "Yomon emas"), (0, "Keyingi safar albatta chiqadi"))


def _zakovat_baho(ulush):
    return next(b for chegara, b in ZAKOVAT_BAHO if ulush >= chegara)


def baho(ball, jami=SAVOL_SONI, tur="dost"):
    """Natija yorlig'i."""
    ulush = ball / jami if jami else 0
    if tur == "zakovat":
        return _zakovat_baho(ulush)
    if ulush >= 1:
        return "Siz uni o'zidan ham yaxshi bilasiz!"
    if ulush >= 0.8:
        return "Eng yaqin insonlaridan birisiz"
    if ulush >= 0.6:
        return "Yaxshi bilar ekansiz"
    if ulush >= 0.4:
        return "Yomon emas, lekin hali tanishish kerak"
    return "Ko'proq suhbatlashish vaqti keldi"


def baho_karta(ball, jami=SAVOL_SONI, tur="dost"):
    """Ulashiladigan rasm uchun yorliq — uchinchi shaxsda, chunki rasmda
    "Ali Muslimni qanchalik biladi?" turadi."""
    ulush = ball / jami if jami else 0
    if tur == "zakovat":
        return _zakovat_baho(ulush)
    if ulush >= 1:
        return "Mukammal natija!"
    if ulush >= 0.8:
        return "Eng yaqin do'st darajasi"
    if ulush >= 0.6:
        return "Yaxshi biladi"
    if ulush >= 0.4:
        return "O'rtacha natija"
    return "Hali tanishish kerak"


# ======================================================================
# MAJBURIY KANALLAR — test tuzishdan oldin obuna so'raladi
# ======================================================================
def kanal_qosh(chat_id, username, nomi, havola):
    with closing(ulan()) as c:
        c.execute("INSERT INTO kanallar (chat_id, username, nomi, havola, qoshildi) "
                  "VALUES (?,?,?,?,?) ON CONFLICT(chat_id) DO UPDATE SET "
                  "username=excluded.username, nomi=excluded.nomi, havola=excluded.havola",
                  # millisoniya: bir soniyada qo'shilganlar ham tartibini saqlaydi
                  (int(chat_id), username, toza_matn(nomi, 64), havola,
                   int(time.time() * 1000)))
        c.commit()


def kanal_ochir(chat_id):
    with closing(ulan()) as c:
        n = c.execute("DELETE FROM kanallar WHERE chat_id=?", (int(chat_id),)).rowcount
        c.commit()
        return n > 0


def kanallar():
    with closing(ulan()) as c:
        return [{"chat_id": i, "username": u, "nomi": n or (f"@{u}" if u else "Kanal"),
                 "havola": h}
                for i, u, n, h in c.execute(
                    "SELECT chat_id, username, nomi, havola FROM kanallar ORDER BY qoshildi")]


# ======================================================================
# ZAKOVAT — ulangan kanallar va kanaldagi postlar
# ======================================================================
def zkanal_yoz(uid, chat_id, username, nomi):
    with closing(ulan()) as c:
        c.execute("INSERT OR REPLACE INTO zakovat_kanallar VALUES (?,?,?,?)",
                  (uid, chat_id, username, toza_matn(nomi, 64)))
        c.commit()


def zkanal_ochir(chat_id):
    """Bot kanaldan chiqarildi: hech kimning ro'yxatida qolmasin."""
    with closing(ulan()) as c:
        c.execute("DELETE FROM zakovat_kanallar WHERE chat_id=?", (chat_id,))
        c.commit()


def zkanallar(uid):
    with closing(ulan()) as c:
        return [{"chat_id": i, "username": u, "nomi": n or "Kanal"}
                for i, u, n in c.execute(
                    "SELECT chat_id, username, nomi FROM zakovat_kanallar "
                    "WHERE uid=? ORDER BY nomi", (uid,))]


def zpost_yoz(kod, chat_id, msg_id):
    with closing(ulan()) as c:
        c.execute("INSERT OR REPLACE INTO zakovat_postlar VALUES (?,?,?)",
                  (kod, chat_id, msg_id))
        c.commit()


def zpostlar(kod):
    with closing(ulan()) as c:
        return c.execute("SELECT chat_id, msg_id FROM zakovat_postlar WHERE kod=?",
                         (kod,)).fetchall()


def zpost_ochir(chat_id, msg_id):
    with closing(ulan()) as c:
        c.execute("DELETE FROM zakovat_postlar WHERE chat_id=? AND msg_id=?",
                  (chat_id, msg_id))
        c.commit()


# ======================================================================
# STATISTIKA va KO'CHIRISH
# ======================================================================
def statistika():
    """Faqat yangi bot ma'lumotlari. Eski botdan ko'chgan testlar
    (manba='eski') va ko'chgan natijalar (javoblar IS NULL) hisobga
    kirmaydi, ular alohida "eski_*" kalitlarida. Zakovat ham alohida."""
    kun = _hozir() - 86400
    hafta = _hozir() - 7 * 86400
    yangi_test = "COALESCE(manba,'yangi')!='eski' AND tur='dost'"
    zakovatlar = "(SELECT kod FROM testlar WHERE tur='zakovat')"
    yangi_ur = f"tugadi=1 AND javoblar IS NOT NULL AND kod NOT IN {zakovatlar}"
    with closing(ulan()) as c:
        def bir(sql, *a):
            return c.execute(sql, a).fetchone()[0]
        return {
            "foydalanuvchi": bir("SELECT COUNT(*) FROM foydalanuvchilar"),
            "foydalanuvchi_24s": bir("SELECT COUNT(*) FROM foydalanuvchilar WHERE birinchi>?", kun),
            "foydalanuvchi_7k": bir("SELECT COUNT(*) FROM foydalanuvchilar WHERE birinchi>?", hafta),
            "faol_24s": bir("SELECT COUNT(*) FROM foydalanuvchilar WHERE oxirgi>?", kun),
            "bloklagan": bir("SELECT COUNT(*) FROM foydalanuvchilar WHERE bloklagan=1"),
            "test": bir(f"SELECT COUNT(*) FROM testlar WHERE {yangi_test}"),
            "test_24s": bir(f"SELECT COUNT(*) FROM testlar WHERE {yangi_test} AND yaratildi>?", kun),
            "test_7k": bir(f"SELECT COUNT(*) FROM testlar WHERE {yangi_test} AND yaratildi>?", hafta),
            "test_tuzgan": bir(f"SELECT COUNT(DISTINCT egasi) FROM testlar WHERE {yangi_test}"),
            "yechilgan": bir(f"SELECT COUNT(*) FROM urinishlar WHERE {yangi_ur}"),
            "yechilgan_24s": bir(f"SELECT COUNT(*) FROM urinishlar WHERE {yangi_ur} AND tugatildi>?", kun),
            "yechilgan_7k": bir(f"SELECT COUNT(*) FROM urinishlar WHERE {yangi_ur} AND tugatildi>?", hafta),
            "yechgan_odam": bir(f"SELECT COUNT(DISTINCT uid) FROM urinishlar WHERE {yangi_ur}"),
            "ortacha_ball": bir(f"SELECT ROUND(AVG(ball),1) FROM urinishlar WHERE {yangi_ur}"),
            "zakovat": bir("SELECT COUNT(*) FROM testlar WHERE tur='zakovat'"),
            "zakovat_24s": bir("SELECT COUNT(*) FROM testlar WHERE tur='zakovat' AND yaratildi>?", kun),
            "zakovat_yechilgan": bir(f"SELECT COUNT(*) FROM urinishlar WHERE tugadi=1 AND kod IN {zakovatlar}"),
            "eski_test": bir("SELECT COUNT(*) FROM testlar WHERE manba='eski'"),
            "eski_natija": bir("SELECT COUNT(*) FROM urinishlar WHERE tugadi=1 AND javoblar IS NULL"),
        }


def zaxira_nusxa(yol):
    """Ishlayotgan bazaning izchil nusxasi (sqlite backup API)."""
    with closing(ulan()) as c, closing(sqlite3.connect(yol)) as nusxa:
        c.backup(nusxa)
    return yol
