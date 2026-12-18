# ALUX SMART — نسخه دارای مدیریت اینترنتی با Cloudflare D1

این بسته شامل ارتباط اینترنتی سایت ↔ Worker ↔ ESP32 و حفظ پل فعلی ربات بله است. این نسخه از D1 استفاده می‌کند.

## ۱) ساخت D1
در ترمینال ویندوز داخل پوشه `worker` اجرا کن:

```powershell
npx wrangler d1 create alux-smart-db
```

خروجی، `database_id` می‌دهد. آن را در `worker/wrangler.toml` به‌جای `PASTE_YOUR_D1_DATABASE_ID_HERE` قرار بده.

سپس جدول‌ها را بساز:

```powershell
npx wrangler d1 execute alux-smart-db --remote --file=./schema.sql
```

## ۲) تنظیم اسرار Worker
در همان پوشه `worker` اجرا کن:

```powershell
npx wrangler secret put DEVICE_KEY
npx wrangler secret put ADMIN_TOKEN
npx wrangler secret put BALE_BOT_TOKEN
```

برای هر فرمان، مقدار محرمانه را در ترمینال وارد کن. `DEVICE_KEY` باید دقیقاً با مقدار داخل `esp32/cloud_config.py` یکی باشد. `ADMIN_TOKEN` کلید ورود پنل سایت است. `BALE_BOT_TOKEN` توکن ربات بله است.

در `wrangler.toml` متغیر `BALE_ADMIN_IDS` را در صورت نیاز اضافه کن:

```toml
[vars]
BALE_ADMIN_IDS = "YOUR_BALE_ADMIN_ID"
```

## ۳) انتشار Worker

```powershell
npx wrangler deploy
```

آدرس Worker را نگه دار.

## ۴) تنظیم ESP32
در `esp32/cloud_config.py` این مقادیر را وارد کن:
- `WORKER_URL`: آدرس Worker منتشرشده
- `DEVICE_KEY`: همان کلیدی که برای Secret ثبت کردی
- `INTERNET_SSID` و `INTERNET_PASSWORD`: اینترنت مودم
- `BALE_ADMIN_IDS`: شناسه عددی مدیر بله

چهار فایل `main.py`، `cloud.py`، `cloud_config.py` و کتابخانه OLED مورد نیاز نسخه برد (`ssd1306.py`) را در ریشه فایل‌سیستم ESP32 قرار بده. فایل `ssd1306.py` در ZIPهای این بسته نیست؛ همان درایوری را که اکنون روی برد کار می‌کند حفظ کن. سپس برد را ریستارت کن.

## ۵) پنل سایت
فایل `site/admin.html` را روی هاست استاتیک خودت (مثلاً Cloudflare Pages) منتشر کن یا مستقیم در مرورگر باز کن. آدرس Worker و `ADMIN_TOKEN` را وارد کن. پنل وضعیت برد و دما را می‌خواند و برای روشن/خاموش کردن چهار رله فرمان صف می‌کند.

## ۶) تست
- `https://YOUR-WORKER.workers.dev/health` باید `ok:true` برگرداند.
- پس از اتصال برد به اینترنت، در پنل باید وضعیت Online و دما دیده شود.
- فرمان سایت در صف D1 قرار می‌گیرد و برد در چرخه بعدی polling آن را دریافت می‌کند.

## محدودیت‌ها و نکات
- این بسته از کد برد موجود در `ALUX_esp_fixed(1).zip` استفاده می‌کند؛ فایل آپلودی جداگانه‌ای که در گفت‌وگوی قبل نام‌گذاری شده بود در این نشست به‌صورت قابل‌دسترسی نبود.
- تست‌های انجام‌شده صرفاً بررسی نحوی و ساختار فایل‌ها هستند؛ اجرای واقعی روی ESP32، بله، حساب Cloudflare و D1 از این محیط ممکن نیست.
- `DEVICE_KEY` و `ADMIN_TOKEN` را قوی و تصادفی انتخاب کن و در فایل عمومی یا GitHub قرار نده.
- پنل فعلاً فرمان‌های روشن/خاموش چهار رله و نمایش وضعیت/دما را ارائه می‌کند؛ مدیریت کاربران، چنددستگاهی، زمان‌بندی و پیکربندی کامل از سایت در این نسخه اضافه نشده است.
