# کاتالوگ‌ساز محصولات | Catalog Studio

نسخهٔ جدید و مستقل کاتالوگ‌ساز با گردش‌کار چهارمرحله‌ای، ویرایش تم و لایه‌های SVG، پیش‌نمایش PDF و خروجی Excel. پیاده‌سازی قدیمی برای حفظ سازگاری در ریشهٔ مخزن باقی مانده است.

The updated independent catalog builder offers a four-step workflow, editable themes and SVG layers, print-PDF previews, and Excel export. The earlier edition remains at the repository root for compatibility.

## تصویر محیط برنامه | Application screenshot

تصویر زیر از رابط واقعی برنامه با دادهٔ نمونهٔ ساختگی گرفته شده است؛ اطلاعات مشتری یا فایل تجاری واقعی در آن نیست.

This screenshot shows the actual app with synthetic sample data; no real customer or business records are shown.

![ویرایش تم و پیش‌نمایش | Theme editor and print preview](docs/screenshots/appearance.png)

## نصب و اجرای نسخهٔ جدید | Install and run this edition

از داخل پوشهٔ `catalog_studio`:

From the `catalog_studio` directory:

```powershell
python -m pip install -r requirements.txt
playwright install chromium
python main.py
```

تنظیمات و مسیر فایل‌های شخصی در `settings.json` محلی ذخیره می‌شوند و داخل مخزن نیستند. نمونه‌های آموزشی اکسل و تصویر ابزارها، داده‌های ساختگی هستند.

Personal file paths and runtime settings are stored in a local `settings.json` and excluded from the repository. Bundled training workbooks and sample tool illustrations use synthetic data.

## امکانات و بررسی‌ها | Features and validation

- داده، ساختار، ظاهر، پیش‌نمایش و ساخت | Data, structure, styling, preview and build
- رندر محلی HTML/Jinja2 → Chromium → PDF | Local HTML/Jinja2 → Chromium → PDF rendering
- ویرایش چیدمان با ماوس و Undo/Redo | Mouse-based layout editing and Undo/Redo
- لایه‌های متن، تصویر و SVG و اتصال به داده | Text, image and SVG layers with data bindings
- اعتبارسنجی و ورود بسته‌های تم | Theme-package validation and import
- کنترل کیفیت، خروجی PDF و Excel | Quality checks, PDF and Excel output

```powershell
python tests/lint.py
python tests/unit_plan_test.py
python tests/unit_preview_test.py
python tests/unit_build_test.py
python tests/theme_package_test.py
python tests/smoke_test.py
```

راهنمای فارسی در [THEME_GUIDE.md](THEME_GUIDE.md) و راهنمای انگلیسی ساخت تم در [AI_THEME_AUTHORING_EN.md](docs/AI_THEME_AUTHORING_EN.md) قرار دارند. توضیحات فنی و وضعیت پذیرش مراحل در ادامه آمده است.

See [THEME_GUIDE.md](THEME_GUIDE.md) for the Persian theme guide and [AI_THEME_AUTHORING_EN.md](docs/AI_THEME_AUTHORING_EN.md) for the English authoring guide. The detailed development and acceptance status follows below. Application code uses the repository's [MIT license](LICENSE); sample assets retain their own license notices.

### نتیجهٔ بررسی نسخهٔ منتشرشده | Published snapshot validation

در ۱۰ دسامبر ۲۰۲۶، lint و هشت مجموعهٔ بررسی مستقلِ پیش‌نمایش، صفحه‌بندی، ویرایش دستی، لایه‌ها، بستهٔ تم و خروجی PDF موفق شدند. آزمون کامل رابط نیز ۳۹ از ۳۹ بررسی را گذراند. در اجرای پیشین یک زمان‌انتظار رندر ثبت شده بود که در اجرای نهایی تکرار نشد. این انتشار شامل نسخهٔ آزموده‌شده است؛ تغییرات بعدی پوشهٔ توسعه خارج از این snapshot هستند.

On December 10, 2026, lint and eight standalone suites for previews, page planning, overrides, layers, theme packages, and PDF output passed. The full GUI smoke test passed all 39 checks. An earlier run hit a rendering timeout, which did not recur in the final run. This publication contains the tested snapshot and excludes subsequent changes in the development folder.

---

## راهنمای فنی فارسی | Persian technical notes

کاتالوگ‌ساز PDF تعاملی: اکسل + پوشه‌ی تصاویر → انتخاب و تنظیم تم → پیش‌نمایش → PDF.

- کاملاً مستقل از `teska_catalog` قدیمی؛ هیچ import بین پروژه‌ها نیست.
- **وضعیت انطباق رندر:** مسیر نهایی HTML/Jinja2 → Chromium (Playwright) → PDF چاپی پیاده‌سازی و با آزمون دودی و آزمون‌های رندر واقعی بررسی شده است. پیش‌نمایش نیز از همان PDF با `pypdfium2` ساخته می‌شود.
- مجوز: کتابخانه‌ها باید بدون AGPL باشند (فهرست در فاز ۶).

## اجرا

```bat
python main.py
```

## گام‌ها (ویزارد ۴ مرحله‌ای)

۱ داده ← ۲ ساختار ← ۳ ظاهر ← ۴ پیش‌نمایش و ساخت

## کنترل کیفیت (هر تحویل)

```bat
python tests/lint.py        # pyflakes: صفر خطای نام‌تعریف‌نشده/import جاافتاده
python tests/smoke_test.py  # اجرای آفلاین + grab همه‌ی گام‌ها + crash.log خالی
```

## وضعیت فازها و موارد باز

### فاز ۲ — قرارداد تم و رندر (انطباق‌یافته)

- `catstudio/core/theme_engine.py` — قرارداد تم (پوشه: theme.json + assets/)، ۲۱ کنترل ≤ ۲۵، هر کنترل معادل متغیر CSS `--<id>`؛ کنترل ناشناخته هشدار می‌دهد نه سکوت.
- `catstudio/core/renderer.py` — رندر یکسان HTML/Jinja2 در Chromium و پیش‌نمایش PNG حاصل از PDF؛ ابعاد صفحه از CSS میلی‌متری و هندسه از موتور گرفته می‌شود.
- دو تم مرجع: `soft-cards` (کارت گرد قاب‌دار) و `rows` (بدون قاب، خط تزئینی ضخیم).
- `catstudio/gui/step_style.py` — گام «ظاهر»: گالری تم + کنترل‌ها + پیش‌نمایش موجود؛ الزامات پیش‌نمایش انتخابی و `affects` باید با موتور وب نهایی بازآزمایی شوند.
- `catstudio/gui/image_report.py` — پنجره گزارش تصاویر (با عکس = شبکه بندانگشتی، بدون عکس = جدول + کپی) برای کالاها و گروه‌های هر دو بُعد.
- `THEME_GUIDE.md` — راهنمای فارسی ساخت تم پوشه‌ای، قالب‌ها، کنترل‌ها، فیلترها، محدودیت‌های چاپ و چک‌لیست آزمون.

### فاز ۳ — ظاهر و پیش‌نمایش انتخابی (در انتظار پذیرش کاربر)

- گالری تصویری تم‌ها و پنل کنترل‌ها از تعریف خود تم ساخته می‌شوند؛ هر گروه حداکثر ۸ کنترل دارد و راهنمای «؟» روی برچسب‌ها در دسترس است.
- فقط چند صفحه‌ی شاخص پیش از ساخت PDF انتخاب می‌شوند: جلد، فهرست، پُرترین صفحه محصول، صفحه‌ی کم‌کالا و پشت جلد؛ در صورت وجود یک صفحه‌ی تصویری هم انتخاب می‌شود. حداکثر ۶ نمونه، فقط از نوع‌های موجود در برنامه‌ی صفحه. داده‌ی نمایشی از داده‌ی کاربر جداست.
- کش تصویر بر اساس داده، هندسه، فایل‌ها و مقدار کنترل‌های `affects` است؛ تغییر کنترل، نمونه‌های نامرتبط را دوباره رندر نمی‌کند.
- پیش‌نمایش از PDF چاپی واقعی ساخته می‌شود. پردازش رندر جداست؛ پس از ۳۰ ثانیه یک بار مجدداً راه‌اندازی می‌شود و در صورت شکست دوم، خطا و امکان تلاش دستی نشان داده می‌شود. زمان واقعی رندر در رابط نمایش داده می‌شود؛ هدف حدود ۰٫۸ ثانیه هنوز نیازمند سنجش روی سیستم مقصد است.
- آزمون اثر دیداری هر ۲۱ کنترل، برای هر دو تم در `tests/unit_theme_test.py` انجام می‌شود. کنترل‌های سفارشی و ذخیره‌ی فارسی/لوگو در `tests/unit_preview_test.py` و رفتار واقعی رابط/کش/تایم‌اوت در `tests/smoke_test.py` بررسی می‌شوند.
- مراحل پذیرش و PNGهای تحویل: `docs/PHASE3_ACCEPTANCE.md`. تأیید خودکار معادل پذیرش کاربر نیست.

### فاز ۳٫۵ — ویرایش بخش‌های تم (در انتظار پذیرش جداگانه‌ی کاربر)

- در گام ظاهر و پیش‌نمایش، «ویرایش با ماوس» بخش‌های اعلام‌شده‌ی تم را با مختصات میلی‌متری ویرایش می‌کند؛ کنترل‌های عددی آن‌ها از `parts` تولید می‌شوند.
- انتخاب و کشیدن، هشت دستگیره، جهت‌ها، قفل محور با Shift، خاموش‌کردن snapping با Alt، خطوط راهنما، فاصله‌های قابل کشیدن، قاب قرمز برخورد، قفل بخش، بازنشانی و Undo/Redo در ویرایشگر مشترک قرار دارند.
- بازخورد حین کشیدن از QtWebEngine است؛ پس از رهاکردن، تصویر با رندر PDF چاپی Chromium جایگزین می‌شود. خروجی نهایی همان مسیر چاپ را دارد. دلیل انتخاب QtWebEngine، نرسیدن روش کلیپ Playwright به ۱۰fps در سنجش این دستگاه بود.
- برای تم ردیفی، «چیدمان ردیفی تک‌ستونی» داخل ویرایشگر، با انتخاب صریح کاربر ردیف‌های تمام‌عرض مشابه مرجع می‌سازد؛ انتخاب تم به‌تنهایی تعداد ستون را عوض نمی‌کند.
- مقادیر، قفل‌ها و هندسه‌ی ویرایش‌شده ذخیره می‌شوند؛ تعریف و پیش‌فرض بخش‌ها ثابت می‌مانند. مشخصات و پذیرش: `docs/PHASE3_5.md`؛ راهنمای قرارداد: بخش ۹ در `THEME_GUIDE.md`؛ آزمون: `python tests/part_editor_test.py`.

### فاز ۳٫۶ـ۱ — درج SVG و لایه‌های کارت

- «طراحی تم / ویرایش با ماوس» → «ساخت نسخه‌ی قابل طراحی» یک تم جدا با API ۲ می‌سازد؛ سپس SVG را در کارت درج، جابه‌جا، اندازه‌گذاری، چرخانده و لایه‌بندی کنید.
- تکثیر، حذف، جایگزینی فایل مستقل، قفل، نمایش، Undo/Redo و ذخیره‌ی اتمی ساختار/مقدارها پشتیبانی می‌شوند. نمونه‌های قرمز و طوسی در `examples/svg-layers/` هستند.
- متن‌های متغیر و مسیر چاپ واقعی PDF حفظ شده‌اند. این تحویل فقط کارت است؛ افزودن جایگاه‌های داده، محدوده‌های دیگر، بسته‌ی AI و آغاز دسته تحویل‌های بعدی‌اند.
- راهنما: بخش ۱۰ `THEME_GUIDE.md`؛ آزمون: `python -X utf8 tests/svg_layers_test.py`؛ پذیرش: `docs/PHASE3_6_1_ACCEPTANCE.md`.

### فاز ۳٫۶ـ۲ — قالب‌های تکرارشونده و اتصال داده

- ویرایشگر مشترک محدوده‌های کارت، سرگروه، سربرگ/پابرگ، جلد و پشت جلد دارد؛ جایگاه داده و متن/تصویر ثابت قابل افزودن‌اند. فایل‌های تصویر محلی همراه تم ذخیره می‌شوند.
- اتصال به چپ/مرکز/راست و بالا/مرکز/پایین، تعداد سطر، رنگ متن و اجازه‌ی هم‌پوشانی در پنل انتخاب لایه قرار دارند. متن و تصویر هر نمونه به داده‌ی همان نمونه متصل است.
- ارتفاع سربرگ/پابرگ تنظیم صریح پروژه است؛ از فضای محصولات کم می‌شود و انتخاب تم آن را تغییر نمی‌دهد. نوع صفحه‌های هدف در خود طرح ذخیره می‌شود. آغاز دسته‌بندی هنوز غیرفعال است.
- سه نمونه‌ی قرمز/سبز/آبی در گالری و `examples/layered-*/` هستند. راهنما: بخش ۱۱ `THEME_GUIDE.md`؛ پذیرش: `docs/PHASE3_6_2_ACCEPTANCE.md`؛ آزمون: `python -X utf8 tests/template_layers_test.py`.

### فاز ۳٫۶ـ۳ — بسته‌ی تم قابل تولید توسط هوش مصنوعی

- `catstudio/schemas/theme-v2.schema.json` قرارداد ماشینی API ۲ را مشخص می‌کند و `catstudio/core/theme_package.py` پوشه و `.tkt` را با محدودیت مسیر/حجم/دارایی وارد می‌کند.
- بسته‌ی declarative فقط `theme.json` و دارایی محلی لازم دارد؛ اگر `templates/` نداشته باشد، قالب استاندارد چاپ استفاده می‌شود. مسیر تم‌های API ۱ و قالب‌های قدیمی تغییر نکرده است.
- راهنمای مستقل: `docs/THEME_PACKAGE_GUIDE.md`؛ نمونه: `examples/ai-layered-demo/`؛ آزمون: `python -X utf8 tests/theme_package_test.py`؛ پذیرش: `docs/PHASE3_6_3_ACCEPTANCE.md`.

### فاز ۴ — پیش‌نمایش و ساخت

- `catstudio/core/quality.py` — گزارش کیفیت با ۴ سطح (سبز/اطلاعی/هشدار/قرمز): کد تکراری، بی‌قیمت، تصویر گمشده کالا/گروه، گروه‌های بی‌کالا، هشدارهای چیدمان، ادغام‌ها؛ قرمز = ساخت مسدود.
- `catstudio/gui/step_build.py` — جدول کیفیت، ساخت PDF در نخ پس‌زمینه، انتخاب پوشه/نام/کیفیت و بازکردن فایل/پوشه. پیش‌نمایش lazy، لینک‌های انتخاب بخش و رندر نهایی باید با HTML/Chromium تکمیل و پذیرش شوند.
- `catstudio/core/excel_out.py` — خروجی اکسل فهرست کالاها (RTL، سرستون رنگی، برچسب‌های extra، گروه‌ها، قیمت).
- آزمون‌های موجود باید پس از جایگزینی رندر با مسیر نهایی دوباره اجرا شوند.

### فاز ۵ — ویرایش‌های دستی محدود (پیاده‌سازی اولیه، در انتظار پذیرش)

- `catstudio/core/overrides.py` و `catstudio/gui/manual_edit.py` — عنوان/ترتیب/حذف بلوک، جابه‌جایی/ترتیب/مخفی‌کردن کالا، انتقال بین گروه‌ها، صفحه‌بندی دستی، شکست صفحه پیش/پس از بلوک، ذخیره‌ی اتمی در `catstudio/overrides.json` و گزارش اصلاح‌های بی‌استفاده.
- هندسه‌ی ثابت کارت دست‌نخورده می‌ماند؛ برنامه‌ی صفحه با شناسه‌ی پایدار بازسازی می‌شود.
- پذیرش این فاز منوط به چک‌لیست و تصویرهای `tests/shots/phase5_*.png` است؛ ادامه‌ی فاز بعد پس از تأیید کاربر.

### فاز ۶ — بسته‌بندی تم و مجوزها

- هنوز انجام نشده؛ فهرست وابستگی‌ها/مجوزها و نصب/اعتبارسنجی بسته‌های تم باید بعد از رفع مغایرت رندر بررسی شود.
