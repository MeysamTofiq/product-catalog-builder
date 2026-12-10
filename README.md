# کاتالوگ‌ساز محصولات (Product Catalog Builder)

## نسخهٔ جدید و مستقل | Updated application

نسخهٔ جدید **Catalog Studio 0.1.0** همراه با سورس، راهنمای استفاده و تصویر محیط برنامه در پوشهٔ [`catalog_studio/`](catalog_studio/README.md) قرار دارد. نسخهٔ قبلی ریشهٔ مخزن برای حفظ سازگاری حذف نشده است.

The updated, independent **Catalog Studio 0.1.0** app, source, bilingual feature guide, and screenshot are in [`catalog_studio/`](catalog_studio/README.md). The earlier root-level edition is preserved for compatibility.

![محیط ویرایش تم در Catalog Studio | Catalog Studio theme editor](catalog_studio/docs/screenshots/appearance.png)

## تصاویر محیط برنامه | Screenshots

دو تب واقعی «ساخت کاتالوگ» و «ساخت تم» در اجرای جداگانه با تنظیمات پیش‌فرض؛ فایل‌ها و قیمت‌های واقعی بارگذاری نشده‌اند.

Actual Catalog Builder and Theme Builder tabs, running separately with default settings and no real product or price data.

![تب ساخت کاتالوگ — Catalog Builder tab](docs/screenshots/main.png)
![تب ساخت تم — Theme Builder tab](docs/screenshots/catalog.png)

## معرفی (فارسی)

آرزوی هر شرکت: **کاتالوگ عکس‌دار شیک با قیمت‌های به‌روز** — حتی در تورم لحظه‌ای! این برنامه دسکتاپ (PySide6) اکسل کالاهای شما را به یک **کاتالوگ PDF طراحی‌شده** تبدیل می‌کند؛ با عکس واقعی هر کالا، دسته‌بندی و قیمت جدید که کنارش قیمت قبلی هم علامت می‌خورد.

> 📌 این **نسخه پایدار اولیه** است؛ توسعه اصلی روی نسخه بعدی ادامه دارد.

### ورودی‌ها

| ورودی | توضیح |
|---|---|
| 📊 اکسل کالاها | قیمت، نام کالا، دسته‌بندی سطح ۱ و ۲، گروه‌بندی و کد کالا |
| 🖼 پوشه تصاویر کالا | عکس هر کالا با **نام کد کالا** |
| 🎨 پوشه تصاویر سرگروه‌ها | عکس/بنر مخصوص هر سرگروه |
| 📉 اکسل قیمت قبلی | کالاهایی که قیمتشان تغییر کرده، **بج «قیمت جدید»** می‌گیرند |

### ویژگی‌ها

- 🎨 **دو تم آماده** (Base و Industrial) با سیستم تم ماژولار — هر تم پکیجی از `theme.json`، قالب‌های Jinja2 و CSS محلی است (هیچ منبع آنلاینی لازم ندارد)
- 🖥 رابط گرافیکی کاملاً فارسی و راست‌به‌چپ با دو تب «ساخت تم» و «ساخت کاتالوگ»
- 🧹 گزینه کنار گذاشتن کارشناسان/دسته‌ها و تنظیم جلد (عنوان + زیرعنوان)
- 📤 خروجی: **PDF طراحی‌شده** + HTML قابل چاپ + اکسل
- ⚡ کش تصاویر برای ساخت سریع کاتالوگ‌های حجیم
- 🔒 کاملاً آفلاین — هیچ داده‌ای به بیرون ارسال نمی‌شود

### ساختار کد

```
main.py                 ← رابط گرافیکی (PySide6)
catalog_maker/          ← پکیج اصلی برنامه
  data_loader.py        ← خواندن و اعتبارسنجی اکسل کالاها
  image_cache.py        ← مدیریت تصاویر کالا و سرگروه‌ها
  pdf_renderer.py       ← رندر PDF نهایی
  excel_output.py       ← خروجی اکسل
  engine/               ← موتور تم (packages, render, values, migration)
themes/
  catalog-base/         ← تم پایه (قالب‌ها + CSS + داده نمونه)
  catalog-industrial/   ← تم صنعتی (فرزند تم پایه)
```

### اجرا

```bash
pip install -r requirements.txt
python main.py
# یا اجرا.bat را دوبار کلیک کنید
```

> برای رندر PDF از Playwright استفاده می‌شود؛ یک‌بار `playwright install chromium` را اجرا کنید.

---

# Product Catalog Builder

## Overview (English)

Every company's dream: a **beautiful photo catalog with up-to-date prices** — even with prices changing daily! This desktop app (PySide6) turns your products Excel into a **fully designed PDF catalog** with real product photos, categories, and a "new price" badge on items whose price changed.

### Inputs

| Input | Description |
|---|---|
| 📊 Products Excel | price, name, category level 1 & 2, grouping, product code |
| 🖼 Product images folder | each photo named by its **product code** |
| 🎨 Group header images folder | banner per category group |
| 📉 Previous-prices Excel | items with changed prices get a **"new price" badge** |

### Features

- 🎨 **Two ready themes** (Base & Industrial) with a modular theme system (`theme.json` + Jinja2 templates + local CSS — zero online resources)
- 🖥 Fully Persian RTL GUI with "Theme builder" and "Catalog builder" tabs
- 🧹 Expert/category exclusions, cover title & subtitle settings
- 📤 Outputs: designed **PDF** + printable HTML + Excel
- ⚡ Image cache for building huge catalogs fast
- 🔒 Fully offline — nothing is sent anywhere

### Run

```bash
pip install -r requirements.txt
python main.py
```

> PDF rendering uses Playwright — run `playwright install chromium` once.

> 📌 This is the initial stable version; active development continues on the next edition.
