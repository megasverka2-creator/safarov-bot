# «Anonim savol | Sirli quti» — @anonim_savol_uzbot

Alohida bot. Har kim o'z havolasini oladi, do'stlari unga ismsiz savol,
fikr yoki tilak yozadi. Egasi javob beradi, javob ham anonim yetib boradi.

## Qanday ishlaydi

1. `/start` — salomlashuv stikeri, qisqa tushuntirish va shaxsiy havola
   («Do'stlarga yuborish» tugmasi bilan). Pastda doimiy tugmalar:
   «Mening havolam», «Kanalimga ulash», «Yordam».
2. Havola orqali kirgan odam xabar yozadi: matn, rasm, video, ovozli xabar,
   stiker. Kontakt yoki joylashuv kabi kimlikni oshkor qiluvchi narsalar
   qabul qilinmaydi.
3. Egasiga «Yangi anonim xabar» keladi, tagida «Javob yozish» va «Bloklash».
4. Egasi xabarga **reply** qiladi (yoki tugmani bosadi). Javob savol bergan
   odamga **uning o'z savoliga reply** bo'lib boradi.
5. U ham javobga reply qilsa, egasiga boradi. Shunday anonim suhbat davom
   etadi. Bot xabarlarni `copy_message` bilan yetkazadi, «forward» yozuvi
   chiqmaydi.
6. Himoya: «Bloklash» / «Blokdan chiqarish», bir odam bir qutiga soatiga
   10 tadan ko'p yoza olmaydi (`SOATLIK_CHEGARA`).

## Kanal rejimi

Botni kanalga admin qilsangiz («Xabar joylash» huquqi), bot o'zi yozadi:
«Ha, yoqish». Yoki «Kanalimga ulash» → `@kanal` yozing / postni forward
qiling. Keyin «Kanalga e'lon chiqarish» — kanalga «Anonim savol berish»
tugmali post chiqadi. Savol kelsa, egasi javob yozadi, bot ko'rsatadi,
«Kanalga chiqarish» bosilsa savol-javob kanalga chiqadi va savol bergan
odamga xabar boradi.

## Stikerlar

Stiker 4 joyda chiqadi: salomlashuv, xabar yuborilganda, birinchi javob
kelganda, kanal ulanganda. Standart holatda ular `STIKER_TOPLAM`
to'plamidan mos emoji bo'yicha olinadi. Admin `/stiker` buyrug'i bilan
har bir joyga o'zi xohlagan stikerni qo'yadi.

## Railway'ga joylash

1. «Safarov bot» loyihasida **New → GitHub Repo → safarov-bot**.
   Boshqa servislarga tegilmaydi.
2. **Settings → Source → Root Directory:** `anonim`
3. **Volume qo'shing**, Mount path: `/data`
4. **Variables:**
   - `BOT_TOKEN` — @BotFather bergan token (@anonim_savol_uzbot)
   - `ADMIN_ID` — sizning Telegram ID'ingiz
   - `DATA_DIR` = `/data`
5. Domen shart emas: bot polling rejimida ishlaydi.

Bot ishga tushganda buyruqlar menyusini o'zi o'rnatadi. Rasm, about va tavsif @BotFather orqali qo'yiladi.

## Admin buyruqlari

| Buyruq | Vazifasi |
|---|---|
| `/stats` | Foydalanuvchilar, savollar, javoblar |
| `/xabar` | Biror xabarga reply qilib yozing: o'sha xabar hammaga boradi |
| `/stiker` | Qaysi joyda qaysi stiker chiqishini tanlash |
| `/zaxira` | Baza nusxasi fayl bo'lib keladi |

## Fayllar

| Fayl | Vazifasi |
|---|---|
| `bot.py` | Buyruqlar, savol-javob, kanal rejimi, admin |
| `baza.py` | SQLite (`/data/anonim.db`) |
| `kanal.py` | Kanalni topish, huquqlarni tekshirish |
| `stiker.py` | Stikerlar |
| `sozlama.py` | Railway o'zgaruvchilari |
