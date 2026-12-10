"""Theme-defined Qt editors and portable theme save regression checks."""

import os
import sys
import tempfile
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QSpinBox  # noqa: E402
from catstudio.core.renderer import _css_theme_values  # noqa: E402
from catstudio.core.session import Session  # noqa: E402
from catstudio.core.theme_engine import load_theme, theme_soft_cards  # noqa: E402
from catstudio.gui.step_style import StepStyle  # noqa: E402


def main():
    app = QApplication.instance() or QApplication([])
    step = StepStyle(Session())
    step.theme = theme_soft_cards()
    original = step.theme
    for cid, kind, value in (("copies", "integer", 2), ("caption", "text", "نمونه"),
                             ("portrait", "image", ""), ("typeface", "font", "Tahoma")):
        step.theme.control_defs.append(dict(
            id=cid, name="آزمایش " + cid, type=kind, default=value, group="گروه آزمایش",
            help="توضیح آزمایش", affects=["cover"], min=0, max=10, step=1))
        step.theme.controls[cid] = value
    step._build_controls()
    step._sync_editors()
    assert len(step._editors) == len(step.theme.all_control_defs())
    assert isinstance(step._editors["copies"], QSpinBox)
    assert isinstance(step._editors["caption"], QLineEdit)
    step._editors["copies"].setValue(3)
    step._editors["caption"].setText("عنوان تازه")
    assert step.theme.controls["copies"] == 3
    assert '--caption:"عنوان تازه";' in _css_theme_values(step.theme)
    step._debounce.stop()
    with tempfile.TemporaryDirectory(prefix="cs_ui_contract_") as folder:
        logo = os.path.join(folder, "source.png")
        Image.new("RGB", (24, 24), "#12839B").save(logo)
        step.e_logo.setText(logo)
        with patch("catstudio.gui.step_style.THEMES_DIR", folder), patch.object(
                QInputDialog, "getText", return_value=("تم آزمایشی", True)):
            step._save_current()
        saved, _warnings = load_theme(os.path.join(folder, "تم_آزمایشی"))
        assert saved.name == "تم آزمایشی"
        assert len(saved.control_defs) == 25
        assert saved.controls["copies"] == 3
        assert os.path.isfile(os.path.join(saved.folder, saved.meta["logo"]))
        assert original.id == "soft-cards"
    step._debounce.stop()
    app.processEvents()
    print("PASS: theme-defined editors, saved values, Persian name, portable logo, original preserved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
