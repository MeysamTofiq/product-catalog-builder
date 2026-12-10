# راهنمای ساخت بسته‌ی تم API ۲

این راهنما برای ساخت دستی یا تولید با هوش مصنوعی نوشته شده است. بسته‌ی معتبر
با یک پوشه یا آرشیو `.tkt` وارد می‌شود و برای داده، چیدمان و دارایی مسیر کد
اختصاصی لازم ندارد.

راهنمای مستقل انگلیسی برای ارسال همراه تصویر به هوش مصنوعی:
[AI_THEME_AUTHORING_EN.md](AI_THEME_AUTHORING_EN.md). این سند شامل درخواست آماده،
قرارداد کامل لایه‌ها، نمونهٔ معتبر و تفاوت هندسهٔ پروژه با تم است. بستهٔ همراه
`ai-theme-authoring-kit.zip` شامل همین راهنما، schema و پوشهٔ شروع معتبر است.

## ساختار بسته

```text
my-theme/
├── theme.json
├── preview.png                 # اختیاری، اما اگر اعلام شود باید وجود داشته باشد
├── README.md                   # اختیاری
├── LICENSE.txt                 # اختیاری
└── assets/
    ├── svg/*.svg
    └── images/*.png|*.jpg|*.jpeg
```

آرشیو `.tkt` یک ZIP معمولی بدون رمز است و باید همین ساختار را در ریشه داشته
باشد. `templates/`، Python، JavaScript، فونت، مسیر بیرون از بسته و منبع آنلاین
در بسته‌ی declarative پذیرفته نمی‌شوند. بسته ابتدا در پوشه‌ی موقت بررسی می‌شود؛
بعد از موفقیت با شناسه‌ی تازه در گالری منتشر می‌شود.

## حداقل `theme.json`

```json
{
  "$schema": "urn:catalog-studio:theme:v2",
  "id": "ai-product-theme",
  "name": "تم محصول هندسی",
  "version": "1.0.0",
  "api": 2,
  "controls": [],
  "design": {
    "version": 1,
    "layouts": {
      "card": {
        "reference_size_mm": {"w": 60, "h": 80},
        "clip": "bounds",
        "layers": [
          {
            "id": "card-bg",
            "name": "زمینه کارت",
            "type": "svg",
            "role": "decoration",
            "asset": "assets/svg/card-bg.svg",
            "defaults": {"x": 0, "y": 0, "w": 60, "h": 80}
          },
          {
            "id": "item-name",
            "name": "نام کالا",
            "type": "binding",
            "role": "content",
            "binding": "item.name",
            "defaults": {
              "x": 4, "y": 58, "w": 52, "h": 10,
              "font-size": 3, "line-height": 4,
              "align": "right", "pad-top": 0, "pad-bottom": 0
            },
            "lines": 2
          }
        ]
      }
    }
  }
}
```

ابعاد مرجع فقط مبنای شروع طراحی‌اند و اندازه‌ی پروژه را تغییر نمی‌دهند. هر
لایه `id` یکتا، نوع، نام و `defaults.x/y/w/h` دارد. ترتیب `layers` از پشت به
جلوست. نوع‌های `svg` و `image` به `asset` محلی، نوع `binding` به یکی از
جایگاه‌های محدود داده و نوع `text` به `text` ثابت نیاز دارد.

## bindingهای مجاز

- کارت: `item.name`، `item.code`، `item.price`، `item.image` و
  `item.extra.extra1/extra2/extra3`
- سرگروه: `group.title`، `group.image`، `group.path`
- برند: `brand.name`، `brand.cover_title`، `brand.cover_sub`، `brand.footer`،
  `brand.logo`
- محدوده‌های غیرکارت: `page.number` و `page.total`

عبارت Python، Jinja یا JavaScript قابل استفاده نیست. نبود داده مقدار ساختگی
تولید نمی‌کند و در گزارش هشدار می‌دهد.

## محدودیت دارایی و امنیت

هر بسته حداکثر ۵۱۲ ورودی، ۶۴MiB حجم بازشده و ۳۲MiB حجم آرشیو دارد؛ هر SVG
حداکثر ۲MiB، ۵۰۰۰ گره، عمق ۶۴ و ۵۰۰٬۰۰۰ نویسه مسیر دارد. تصویر PNG/JPEG باید
واقعی و حداکثر ۱۶ میلیون پیکسل باشد. SVG شامل script، event، foreignObject،
DTD/XXE، URL بیرونی، فیلتر/blur یا ارجاع شکسته رد می‌شود. فقط شکل‌های ایستا،
path، transform، gradient و clipPath محلی پشتیبانی می‌شوند.

## مقدارهای جاری و ذخیره

پیش‌فرض‌ها در تعریف لایه می‌مانند. ویرایش در `values` با کلیدهایی مانند
`layer-item-name-x` و ترتیب با `layout-card-order` ذخیره می‌شود. بسته پس از
ورود یک کپی مستقل در گالری است؛ انتقال پوشه‌ی اصلی نباید روی آن اثر بگذارد.

## پذیرش سریع

۱. از گام ظاهر «ورود تم از پوشه» را انتخاب کنید، یا `.tkt` بسازید و «ورود بسته»
را بزنید.
۲. داده‌ی نمونه را در کارت ببینید و نام دو کالای متفاوت را بررسی کنید.
۳. یک SVG را با ماوس جابه‌جا کنید و PDF تثبیت‌شده را بسازید.
۴. «ذخیره به‌عنوان تم جدید» را بزنید، پوشه را به مسیر دیگری ببرید و بازگشایی
کنید؛ چیدمان و دارایی باید همان باشد.

مرجع ماشینی این قرارداد در `catstudio/schemas/theme-v2.schema.json` است.
