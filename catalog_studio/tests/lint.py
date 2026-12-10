# -*- coding: utf-8 -*-
"""lint.py — کنترل کیفیت قاعده‌ی ۴: pyflakes روی کل پروژه‌ی Catalog Studio.

اجرا:  python tests/lint.py
پذیرش: خروجی خالی و کد بازگشت ۰ (صفر خطای F821، صفر import جاافتاده).
"""

import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGETS = [os.path.join(ROOT, "catstudio"),
           os.path.join(ROOT, "main.py"),
           os.path.join(ROOT, "tests")]


def main() -> int:
    from pyflakes.api import checkRecursive
    from pyflakes.reporter import Reporter

    import io
    import contextlib
    out = io.StringIO()
    rep = Reporter(out, out)
    with contextlib.redirect_stdout(out):
        n_err = checkRecursive(TARGETS, reporter=rep)
    text = out.getvalue().strip()
    if text:
        print(text)
    if n_err:
        print(f"❌ lint: {n_err} خطا — باید صفر باشد (قاعده‌ی ۴)")
        return 1
    print("✅ lint: صفر خطا")
    return 0


if __name__ == "__main__":
    sys.exit(main())
