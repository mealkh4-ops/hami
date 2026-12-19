فایل‌های سرور (Cloudflare Worker)
=================================
ساختار: wrangler.toml ، src/index.js ، src/panel.js  (کل پوشه را در ریشه ریپوی گیت‌هاب بریزید)

مراحل:
1) wrangler.toml: مقدار database_id را با شناسه دیتابیس D1 خودتان (از داشبورد کلادفلر) عوض کنید.
   اسم Worker در فایل "hami" است؛ اگر Worker شما اسم دیگری دارد، name را همان بگذارید.
2) در Cloudflare > Worker > Settings > Variables and Secrets این سه Secret را بسازید:
   DEVICE_KEY = 24ed30388d42c97a18535ad121074d81        (همان key داخل cloud.json برد)
   PANEL_PIN  = یک رمز ۴ رقمی دلخواه (برای پنل سایت و ربات)
   BALE_TOKEN = توکن ربات بله
3) ریپو را push کنید تا ساخته شود. جدول‌ها خودکار ساخته می‌شوند.
4) یک بار این آدرس را در مرورگر باز کنید تا وب‌هوک بله ثبت شود (PIN را جایگزین کنید):
   https://hami.mealkh4.workers.dev/setup?pin=PIN
5) در بله به ربات بنویسید: /login PIN  ← بعد از آن دکمه‌های کنترل می‌آیند.
   پنل سایت: https://hami.mealkh4.workers.dev/

دستورهای ربات: /status  /on 1  /off 1  /alloff  /timer 1 on 30  /logout
هر چت بله که با PIN وارد شود مجاز است؛ با /logout حذف می‌شود.
