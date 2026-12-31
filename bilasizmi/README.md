# «Meni qanchalik bilasiz?» — alohida bot

Botning asosiy bo'limi do'stlik testi: o'z testingizni tuzasiz, do'stlaringiz uni yechadi, kim
sizni eng yaxshi bilishini reytingda ko'rasiz. Hammasi Mini App ichida bo'ladi.
Anonim savol-javob alohida botga ko'chiriladi.

## Fayllar

| Fayl | Vazifasi |
|---|---|
| `bot.py` | Telegram: `/start`, test havolalari, inline ulashish, admin buyruqlari |
| `kanal.py` | Kanalni topish, botning huquqlarini tekshirish (umumiy yordamchi) |
| `server.py` | Mini App sahifasi, API va ulashiladigan rasmlar (alohida jarayonda, uni `bot.py` ochadi) |
| `olchov.py` | Telegram ulanishlari va daqiqalik tezlik jurnali ("Tezlik (bot)", "Tezlik (Mini App)") |
| `baza.py` | SQLite. To'g'ri javoblar faqat serverda tekshiriladi |
| `savollar.py` | 50 ta savoldan iborat bank |
| `kartalar.py` | Taklif va natija rasmlari (chat va Stories uchun) |
| `zakovat.py` | Zakovat: kanal adminlari uchun viktorina, kanalga joylash |
| `eski.py` | @safarovblog_bot'dagi eski testlarni ko'chirish |
| `index.html` | Mini App |
| `memlar.py`, `memlar/` | Javobdan keyin va yaxshi natijada (9-10) chiqadigan memlar |

## Railway'ga joylash

1. **New → GitHub Repo → safarov-bot.** Shu repodan alohida servis yaratiladi.
2. **Settings → Source → Root Directory:** `bilasizmi`
3. **Volume qo'shing.** Mount path: `/data`
4. **Variables:**
   - `BOT_TOKEN` — yangi botning tokeni
   - `ADMIN_ID` — sizning Telegram ID'ingiz
   - `DATA_DIR` = `/data`
   - `HOMIY_KANAL` — ixtiyoriy, masalan `safaroov_blog`
   - `REKLAMA_BOT` — ixtiyoriy: reklama uchun murojaat boti, berilmasa `Sutuur_bot`. Bosh sahifada
     suriladigan ikkinchi karta shu botni ochadi, bo'sh qiymat kartani yashiradi
5. **Settings → Networking → Generate Domain.** Mini App manzili shu domendan
   o'zi olinadi (`RAILWAY_PUBLIC_DOMAIN`).
6. **@BotFather → /setinline** — ixtiyoriy. Yoqilsa, chatda `@bot` deb yozib,
   testni istalgan chatga yuborish mumkin bo'ladi.

## Eski testlarni ko'chirish

1. Eski botda: `/quiz_export` buyrug'i `quizzes.json` faylini yuboradi.
2. Yangi botga shu faylni yuboring, izohiga (caption) `/import` deb yozing.
3. Eski bot servisida `YANGI_TEST_BOT` = yangi botning username'ini qo'ying.
   Shundan keyin eski havolalar va eski botdagi "test tuzish" yangi botga
   yo'naltiriladi.

## Majburiy kanallar (test tuzishdan oldin)

Kanallarni Railway'da emas, botning o'zida boshqarasiz:

1. Botni kanalga **admin** qiling. Alohida huquq shart emas; yopiq kanal
   bo'lsa — «Havola orqali taklif qilish» huquqi kerak.
2. `/kanal_qosh @kanal` yozing yoki kanaldan postni botga forward qiling.
3. `/kanallar` — ro'yxat va o'chirish tugmalari.

Testni **yechish** uchun obuna so'ralmaydi.

## Zakovat (kanal adminlari uchun viktorina)

**Hozircha yashirin.** Menyu, matnlar va bosh sahifada ko'rinmaydi, faqat
adminlar `/zakovat` bilan ocha oladi. Avval tuzilgan zakovatlar havolasi
ishlayveradi. Hammaga ochish: Railway → Variables → `ZAKOVAT_OCHIQ=1`.

Ochiq paytda har kim tuza oladi: `/zakovat`, `/start zakovat` yoki Mini App bosh sahifasi.
Mavzu tanlanadi, 5 tadan 30 tagacha savol yoziladi (2-4 variant), keyin
zakovat kanalga joylanadi. Buning uchun bot o'sha kanalda admin bo'lib,
«Xabar joylash» huquqiga ega bo'lishi, joylayotgan odam ham admin bo'lishi
kerak. Post tugmasidagi qatnashchilar soni 15 soniyada bir yangilanadi,
reyting sahifasi ochiq turganda 8 soniyada bir. Har kim bir marta yechadi;
teng ballda oldinroq tugatgan yuqorida turadi. Tuzuvchiga har qatnashchi
emas, faqat 1, 10, 50, 100... -qatnashchi haqida xabar boradi.

## Admin buyruqlari

| Buyruq | Vazifasi |
|---|---|
| `/stats` | Foydalanuvchilar, testlar, yechilganlar |
| `/kanallar` | Majburiy kanallar ro'yxati va o'chirish |
| `/kanal_qosh @kanal` | Majburiy kanal qo'shish |
| `/xabar matn` | Hammaga xabar. Rasm yoki videoga reply qilinsa, "Test tuzish" tugmasi qo'shiladi va avval ko'rinishi chiqadi. "Tugmani almashtirish: Hamkorlik" bosilsa, o'rniga `REKLAMA_BOT` ga olib boradigan "Hamkorlik uchun yozish" tugmasi ketadi |
| `/toxtat` | Ketayotgan tarqatmani to'xtatish. "Davom ettirish" tugmasi faqat yetmaganlarga yuboradi |
| `/tugma_qosh` | Eski, tugmasiz ketgan tarqatma xabarlariga keyin tugma qo'shish (o'sha xabarga reply qilib) |
| `/zaxira` | Bazaning nusxasi fayl bo'lib keladi |
| `/import` | Eski testlarni ko'chirish |
| `/memlar` | Memlarni guruh bo'yicha birma-bir ko'rish, o'chirish, boshqa guruhga o'tkazish |

## Taklif kartasi (GIF)

Do'stlarga ketadigan "Muslimni qanchalik bilasiz?" kartasi harakatli
(`gifkarta.py`): tayyor asos `rasmlar/gif_asos.mp4` ustiga ism yoziladi.
GIF orqa fonda 1-2 soniyada yasaladi, vaqtinchalik papkada turadi (volume
ishlatilmaydi). Tayyor bo'lmasa yoki xato chiqsa, odatdagi rasm yuboriladi.
ffmpeg `imageio-ffmpeg` paketi bilan birga o'rnatiladi.

Zakovat kartasi ham harakatli: g'ildirak aylanib, mavzuga mos belgida
to'xtaydi (kitob, oy, nota, ustun, to'p, globus, kino, harf). Belgi mavzu
so'zidan topiladi (`gifkarta.py`, `_BELGILAR`), topilmasa "?" chiqadi.
Asoslari: `rasmlar/zakovat_*.mp4`.

## Javob memlari

Test yechayotgan odam javob bergach, pastda 2 soniyalik kulgili mem chiqadi
(bosilsa darhol o'tadi). To'g'ri javobga `memlar/togri/`, xatoga `memlar/xato/`
papkasidagi videolar ishlatiladi: ovozsiz, eni 360px gacha bo'lgan kichik mp4.

    ffmpeg -i gif.mp4 -an -vf "scale='min(360,iw)':-2,fps=24,format=yuv420p" \
      -c:v libx264 -crf 27 -movflags +faststart memlar/togri/nom.mp4

9 yoki 10 ta topgan odamning natija sahifasi tepasida `memlar/zor/` dagi
video chiqadi (ovozsiz boshlanadi, "Ovozni yoqish" tugmasi bor).

Adminlar memni botning o'zidan qo'shadi: botga stiker yoki GIF yuboradi, bot
"To'g'ri javob / Xato javob / Yaxshi natija (9-10)" tugmalarini chiqaradi. Video
bo'lsa izohiga `/mem` deb yoziladi. Shu stikerni qayta yuborsa, guruhini
almashtirish yoki o'chirish mumkin. `/memlar` da guruhni bosib, hamma memlarni
(repodagilarini ham) birma-bir ko'rib, keraksizini o'chirish mumkin. Fayllar `DATA_DIR/memlar/` ga (volume)
saqlanadi. Animatsion `.tgs` stikerlar brauzerda o'ynamaydi; video (`.webm`)
stikerlar webm'ni o'ynata olmaydigan telefonlarda ko'rsatilmaydi, shuning
uchun GIF yoki oddiy stiker ishonchliroq.

Admin qo'shgan video va GIFlarning yengil nusxasi (288px, bir necha baravar kichik)
orqa fonda yasaladi va `DATA_DIR/memlar/y/` da turadi: Mini App shuni yuklaydi,
Railway trafigi kamayadi. Asl fayl o'zgarmaydi.
