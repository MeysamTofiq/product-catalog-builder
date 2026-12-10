"""Phase 3.6-3: schema, portable declarative themes and bounded .tkt import."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from catstudio.core.renderer import _render_html  # noqa: E402
from catstudio.core.session import Session  # noqa: E402
from catstudio.core.theme_package import (export_theme_package, import_theme_package,
                                           validate_manifest)  # noqa: E402
from catstudio.gui.preview import preview_session  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "examples" / "ai-layered-demo"


def check(name, condition, detail=""):
    print(("PASS " if condition else "FAIL ") + name + (f" — {detail}" if detail else ""), flush=True)
    if not condition:
        raise AssertionError(name)


def declarative_copy(source: Path, target: Path):
    target.mkdir(parents=True)
    shutil.copy2(source / "theme.json", target / "theme.json")
    shutil.copy2(source / "preview.png", target / "preview.png")
    shutil.copy2(source / "LICENSE.txt", target / "LICENSE.txt")
    shutil.copytree(source / "assets", target / "assets")


def expect_rejected(source: Path, destination: Path, name: str):
    try:
        import_theme_package(source, destination)
    except ValueError as exc:
        check(name, True, str(exc))
    else:
        check(name, False, "بسته نباید وارد می‌شد")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="cs_theme_package_test-") as temporary:
        root = Path(temporary)
        source = root / "source"
        declarative_copy(SOURCE, source)
        data = json.loads((source / "theme.json").read_text(encoding="utf-8-sig"))
        validate_manifest(data)
        check("schema_accepts_sample", True)

        gallery = root / "gallery"
        theme, warnings = import_theme_package(source, gallery)
        check("folder_import_unique_id", theme.id.startswith("import-"))
        check("folder_import_has_no_warning", not warnings)
        check("source_is_not_rewritten", json.loads((source / "theme.json").read_text(encoding="utf-8-sig"))["id"] == data["id"])

        session, _ = preview_session(Session())
        html = _render_html(session, theme, str(root / "render"))
        check("declarative_uses_standard_renderer", 'data-binding="item.name"' in html and "card_layers" not in html)
        distinct = {item.name for item in session.data.items}
        check("different_items_reach_html", len(distinct) > 1 and all(name in html for name in distinct))

        archive = root / "sample.tkt"
        export_theme_package(gallery / theme.id, archive)
        moved_gallery = root / "moved"
        moved, moved_warnings = import_theme_package(archive, moved_gallery)
        check("archive_import_unique_id", moved.id.startswith("import-") and moved.id != theme.id)
        check("archive_import_portable", not moved_warnings and (moved_gallery / moved.id / "assets").is_dir())
        moved_html = _render_html(session, moved, str(root / "render-moved"))
        check("moved_package_renders", 'data-binding="item.name"' in moved_html)

        bad_manifest = root / "bad-manifest"
        declarative_copy(SOURCE, bad_manifest)
        invalid = json.loads((bad_manifest / "theme.json").read_text(encoding="utf-8"))
        invalid["api"] = 99
        (bad_manifest / "theme.json").write_text(json.dumps(invalid), encoding="utf-8")
        expect_rejected(bad_manifest, gallery, "unknown_api_rejected")

        bad_file = root / "bad-file"
        declarative_copy(SOURCE, bad_file)
        (bad_file / "run.py").write_text("print('no')", encoding="utf-8")
        expect_rejected(bad_file, gallery, "executable_file_rejected")

        traversal = root / "traversal.tkt"
        with zipfile.ZipFile(traversal, "w") as archive_file:
            archive_file.writestr("../escape.txt", "no")
        expect_rejected(traversal, gallery, "archive_traversal_rejected")

        invalid_binding = root / "bad-binding"
        declarative_copy(SOURCE, invalid_binding)
        broken = json.loads((invalid_binding / "theme.json").read_text(encoding="utf-8"))
        broken["design"]["layouts"]["card"]["layers"][1]["binding"] = "item.execute"
        (invalid_binding / "theme.json").write_text(json.dumps(broken), encoding="utf-8")
        expect_rejected(invalid_binding, gallery, "binding_rejected")
    print("PASS phase 3.6-3 package checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
