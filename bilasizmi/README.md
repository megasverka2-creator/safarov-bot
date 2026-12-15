# «Meni qanchalik bilasiz?» — alohida bot

Botda ikki xizmat bor:

1. **Test** — o'z testingizni tuzasiz, do'stlaringiz uni yechadi, kim sizni eng
   yaxshi bilishini reytingda ko'rasiz. Hammasi Mini App ichida bo'ladi.
2. **Anonim savol-javob** — shaxsiy savol qutisi yoki kanal uchun. Kanalda
   savol va javob tasdiqlangach avtomatik chiqadi.

## Fayllar

| Fayl | Vazifasi |
|---|---|
| `bot.py` | Telegram: `/start`, test havolalari, inline ulashish, admin buyruqlari |
| `anonim.py` | Anonim savol-javob: qutilar, savol berish, javob, kanalga chiqarish |
| `kanal.py` | Kanalni topish, botning huquqlarini tekshirish (umumiy yordamchi) |
| `server.py` | Mini App sahifasi, API va ulashiladigan rasmlar (bot bilan bitta jarayonda) |
| `baza.py` | SQLite. To'g'ri javoblar faqat serverda tekshiriladi |
| `savollar.py` | 50 ta savoldan iborat bank |
| `kartalar.py` | Taklif va natija rasmlari (chat va Stories uchun) |
| `eski.py` | @safarovblog_bot'dagi eski testlarni ko'chirish |
| `index.html` | Mini App |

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
   Shundan keyin eski havolalar va eski botdagi "test yaratish" yangi botga
   yo'naltiriladi.

## Majburiy kanallar (test tuzish va savol qutisi ochishdan oldin)

Kanallarni Railway'da emas, botning o'zida boshqarasiz:

1. Botni kanalga **admin** qiling. Alohida huquq shart emas; yopiq kanal
   bo'lsa — «Havola orqali taklif qilish» huquqi kerak.
2. `/kanal_qosh @kanal` yozing yoki kanaldan postni botga forward qiling.
3. `/kanallar` — ro'yxat va o'chirish tugmalari.

Testni **yechish** va anonim savol **yuborish** uchun obuna so'ralmaydi.

## Anonim savol-javob

- **Shaxsiy quti:** `/anonim` → «Shaxsiy savol qutim».
- **Kanal:** botni kanalga admin qilasiz («Xabar joylash» huquqi bilan). Bot
  o'zi "Anonim savollarni yoqaymi?" deb yozadi → «Kanalga e'lon chiqarish».
  Savol kelganda: «Javob berish» → javobni yozasiz → «Tasdiqlash». Savol va
  javob kanalga chiqadi, savol bergan odamga havola boradi.
- Savol bergan odam egasiga hech qachon ko'rsatilmaydi. «Bloklash» uni
  kimligini bilmagan holda to'xtatadi. Bir odam bir qutiga soatiga 6 tadan
  ortiq savol yubora olmaydi.

## Admin buyruqlari

| Buyruq | Vazifasi |
|---|---|
| `/stats` | Foydalanuvchilar, testlar, yechilganlar, anonim savollar |
| `/kanallar` | Majburiy kanallar ro'yxati va o'chirish |
| `/kanal_qosh @kanal` | Majburiy kanal qo'shish |
| `/xabar matn` | Hammaga xabar. Rasm yoki video xabarga reply qilib ham yuborish mumkin |
| `/zaxira` | Bazaning nusxasi fayl bo'lib keladi |
| `/import` | Eski testlarni ko'chirish |
