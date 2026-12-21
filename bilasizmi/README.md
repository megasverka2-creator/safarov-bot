# «Meni qanchalik bilasiz?» — alohida bot

Bu faqat test boti: o'z testingizni tuzasiz, do'stlaringiz uni yechadi, kim
sizni eng yaxshi bilishini reytingda ko'rasiz. Hammasi Mini App ichida bo'ladi.
Anonim savol-javob alohida botga ko'chiriladi.

## Fayllar

| Fayl | Vazifasi |
|---|---|
| `bot.py` | Telegram: `/start`, test havolalari, inline ulashish, admin buyruqlari |
| `kanal.py` | Kanalni topish, botning huquqlarini tekshirish (umumiy yordamchi) |
| `server.py` | Mini App sahifasi, API va ulashiladigan rasmlar (bot bilan bitta jarayonda) |
| `baza.py` | SQLite. To'g'ri javoblar faqat serverda tekshiriladi |
| `savollar.py` | 50 ta savoldan iborat bank |
| `kartalar.py` | Taklif va natija rasmlari (chat va Stories uchun) |
| `eski.py` | @safarovblog_bot'dagi eski testlarni ko'chirish |
| `index.html` | Mini App |
| `memlar.py`, `memlar/` | Javobdan keyin chiqadigan kulgili memlar va stikerpaketlar |

## Railway'ga joylash

1. **New → GitHub Repo → safarov-bot.** Shu repodan alohida servis yaratiladi.
2. **Settings → Source → Root Directory:** `bilasizmi`
3. **Volume qo'shing.** Mount path: `/data`
4. **Variables:**
   - `BOT_TOKEN` — yangi botning tokeni
   - `ADMIN_ID` — sizning Telegram ID'ingiz
   - `DATA_DIR` = `/data`
   - `HOMIY_KANAL` — ixtiyoriy, masalan `safaroov_blog`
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

## Admin buyruqlari

| Buyruq | Vazifasi |
|---|---|
| `/stats` | Foydalanuvchilar, testlar, yechilganlar |
| `/kanallar` | Majburiy kanallar ro'yxati va o'chirish |
| `/kanal_qosh @kanal` | Majburiy kanal qo'shish |
| `/xabar matn` | Hammaga xabar. Rasm yoki video xabarga reply qilib ham yuborish mumkin |
| `/zaxira` | Bazaning nusxasi fayl bo'lib keladi |
| `/import` | Eski testlarni ko'chirish |
| `/memlar` | Javob memlari va qo'shilgan stikerpaketlar ro'yxati |
| `/mem_stiker havola` | Telegram stikerpaketini memlarga qo'shish |
| `/mem_ochir nom` | Stikerpaketni olib tashlash |

## Javob memlari

Test yechayotgan odam javob bergach, pastda 2 soniyalik kulgili mem chiqadi
(bosilsa darhol o'tadi). To'g'ri javobga `memlar/togri/`, xatoga `memlar/xato/`
papkasidagi videolar ishlatiladi: ovozsiz, eni 360px gacha bo'lgan kichik mp4.

    ffmpeg -i gif.mp4 -an -vf "scale='min(360,iw)':-2,fps=24,format=yuv420p" \
      -c:v libx264 -crf 27 -movflags +faststart memlar/togri/nom.mp4

Stikerpaketni bot o'zi yuklab oladi: `/mem_stiker https://t.me/addstickers/Nomi`.
Fayllar `DATA_DIR/memlar/` ga (volume) saqlanadi. Stiker emojisiga qarab
to'g'ri yoki xato guruhiga tushadi, emoji aniq bo'lmasa ikkalasiga ham.
Animatsion `.tgs` stikerlar brauzerda o'ynamaydi, ular o'tkaziladi; video
(`.webm`) stikerlar webm'ni o'ynata olmaydigan telefonlarda ko'rsatilmaydi.
