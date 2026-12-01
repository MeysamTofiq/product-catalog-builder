# قرارداد بسته‌ی تم catalog (THEME_SPEC)

نسخه‌ی موتور: `ENGINE_API = 1` · دامنه‌ی پذیرفته‌شده: `THEME_API_MIN=1` تا `THEME_API_MAX=1`

---

## ۱) ساختار بسته

هر تم یا **پوشه** است یا **فایل بسته‌ی `.tkt`** (همان پوشه فشرده‌شده):

```
<theme-id>/
├── theme.json        ← هویت، وراثت، پیش‌فرض‌های خاص بسته
├── schema.json       ← قرارداد کلیدها/انواع (اختیاری؛ ارث می‌رسد)
├── layout.json       ← نقشه‌ی صفحات: کدام قالب برای کدام نوع صفحه (اختیاری)
├── templates/        ← قالب‌های Jinja2
│   ├── cover.html, toc_cars.html, toc_cats.html
│   ├── divider_simple.html, divider_brand.html
│   ├── products_grid.html (یا products_industrial.html / قالب مشتق)
│   ├── styleguide.html
│   └── _decor.html, _nav.html, _footer.html, _card.html, _macros.html
├── assets/css/
│   ├── main.css      ← توکن‌ها و کلاس‌ها (در تم پایه)
│   └── override.css  ← بازنویسی‌های تم مشتق (اختیاری)
├── assets/fonts/     ← فونت اختیاری (ttf/otf)
└── sample_data.json  ← داده‌ی نمونه برای پیش‌نمایش/استایل‌گاید (اختیاری)
```

### theme.json

```json
{
  "id": "catalog-soft",
  "name": "برند شما — کارت نرم",
  "version": "1.0.0",
  "engine_api": 1,
  "extends": "catalog-base",
  "description": "...",
  "default_overrides": {
    "layout.template": "soft_cards",
    "card.shadow": true
  }
}
```

- `id` فقط حروف/عدد/خط‌تیره — بین همه‌ی تم‌ها یکتا.
- `extends` زنجیره‌ی وراثت می‌سازد (حلقه ممنوع — اعتبارسنج خطا می‌دهد).
- قالب‌ها/assetها/سکماهای گمشده از والد ارث می‌رسند؛ تم‌های داخلی
  `catalog-base` (والد نهایی)، `catalog-industrial`، `catalog-soft` قابل حذف نیستند.

## ۲) schema.json — قرارداد تنظیمات

فهرست گروه‌ها؛ هر کلید: `id` (نقطه‌گذاری‌شده مثل `card.image_height`)،
`type` (`bool|text|enum|int|number|color|gradient|file|image`), `label`،
`default`، و برای عددی `min/max/step`، برای enum `options`، برای gradient
جفت رنگ (`gradient_pair`) و کلید زاویه (`gradient_angle_key`).

- کلید تکراری یا بدون `id` → خطای اعتبارسنجی.
- کلیدِ موجود در `default_overrides` ولی ناشناخته در schema → خطا.
- **تزریق CSS:** نقطه/زیرخط → خط‌تیره (`card.image_height` → `--card-image-height`)؛
  `bool` و مقدار خالی تزریق نمی‌شوند؛ کلیدهای موتوری (`css:false` از META) تزریق نمی‌شوند.
- متغیرهای مشتق (گرادیان نوارها، کاشی هاشور SVG، سایه‌ی کارت بدون blur و…)
  در `build_css_vars` موتور ساخته می‌شوند و قابل بازنویسی با کلید خام هستند.
- `@page` (اندازه‌ی کاغذ) **همیشه با مقدار خام از موتور** تزریق می‌شود؛
  `var()` داخل `@page` در Chromium پشتیبانی نمی‌شود (باگ shrink-to-fit می‌سازد).

## ۳) layout.json — نقشه‌ی صفحات

```json
{
  "cover": {"template": "cover.html"},
  "toc_cars": {"template": "toc_cars.html"},
  "toc_cats": {"template": "toc_cats.html"},
  "intro":    {"template": "divider_simple.html"},
  "intro_car":{"template": "divider_brand.html"},
  "products": {"template": "products_grid.html"},
  "styleguide": {"template": "styleguide.html"}
}
```

قالب گم‌شده در زنجیره → خطای اعتبارسنجی. قالب محصول مشتق باید در
`default_overrides.layout.template` هم تنظیم شود.

## ۴) قرارداد قالب‌ها (variables)

هر صفحه یک `<div class="page" id="...">` با ابعاد `var(--page-width/height)` است؛
دکور (`{% include "_decor.html" %}`) **حتماً داخل .page** — بیرون بودنش باعث
سرریز سند و shrink-to-fit در PDF می‌شود. متغیرهای جهانی:

- `catalog` (title/subtitle/date)، `nav` (prev/next/breadcrumb)، `values`
- `fa_digits()` و `money()` برای اعداد و قیمت فارسی
- صفحات: `cover.bg`, `cover.logo`, `pages` (فهرست فایل‌های پی‌دی‌اف صفحه)

قالب محصولات: `cells` (لیست سلول با `.item`)، زیرگروه‌ها از `page.groups`.
ردیف جدولی صنعتی از **macro** در `_macros.html` استفاده می‌کند (include در حلقه،
متغیر فریمی نمی‌بیند).

خطای قالب هرگز برنامه را نمی‌بندد: در پیش‌نمایش → صفحه‌ی خطای قرمز؛
در ساخت → `ThemeError` با پیام فارسی.

## ۵) values.json کاربر

مسیر: `Program/values/<theme-id>.json` (per-theme). اولویت ترکیب:
پیش‌فرض schema ← `default_overrides` بسته‌ها در زنجیره ← مقادیر کاربر.
انواع مطابق schema امن‌سازی می‌شوند (`بله/خیر` → bool، اعداد فارسی/ویرگول → عدد).
تبادل اکسل: شیت «تنظیمات» با ستون‌های «کلید | مقدار | توضیح» (RTL) —
`export_values_xlsx` / `import_values_xlsx`.

## ۶) مهاجرت از تم‌های قدیمی

- `theme*.xlsx` قدیمی با `import_legacy_theme` وارد می‌شود
  (نگاشت `grid_cards→catalog-base`، `industrial_rows→catalog-industrial`،
  `soft_cards→catalog-soft`؛ مقادیر xlsx به values.json منتقل می‌شود).
- در اولین اجرا `migrate_settings` کلیدهای قدیمی
  (`theme_file`/`catalog_theme_file`) را حذف و `active_theme` می‌سازد.
- کلید واحد «تم فعال» در `settings.json`: `active_theme: "catalog-soft"`.

## ۷) اعتبارسنجی و پیش‌نمایش

- `pkg.validate()`: قالب گم‌شده، schema خراب، default ناشناخته، asset گم‌شده، سینتکس قالب‌ها.
- `validate_layout()`: هشدار فارسی (مثلاً «۴ سطر جا نمی‌شود؛ حدود ۱۵mm کمبود»).
- `theme_summary()`: خلاصه‌ی تم قبل از ساخت (نام/والد/قالب/شبکه/کاغذ/فونت/آسمان/لوگو).
- `build_preview_pages()`: ۵ صفحه‌ی نمونه با sample_data (شامل استایل‌گاید).
- Hot-reload توسعه: `QFileSystemWatcher` روی پوشه‌ی تم + `values.json` (تأخیر ۳۰۰ms).

## ۸) قواعد سخت (برای حفظ کیفیت PDF)

- بدون blur در سایه‌ها (`box-shadow` با شعاع blur در Chromium رستر و سنگین می‌شود).
- بدون منبع آنلاین/CDN؛ همه‌ی assetها محلی.
- ابرها با `radial-gradient` (بدون `filter:blur`)، حداکثر اندازه‌ی معقول.
- هدف حجم PDF ≤ ۲۰MB؛ فشرده‌سازی چندپاسه‌ی pypdf در `pdf_renderer._shrink`.
