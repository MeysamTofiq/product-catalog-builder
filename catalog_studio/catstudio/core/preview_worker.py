"""Isolated, disposable process for the shared print-PDF preview pipeline."""

import json
import os
import pickle
import sys
from contextlib import redirect_stdout


def main(folder, browser_session=None):
    try:
        from pypdf import PdfReader
        from .renderer import build_pdf, LAYOUT_METRICS_JS
        from .pdf_tools import render_pdf_pages

        with open(os.path.join(folder, "request.pkl"), "rb") as stream:
            request = pickle.load(stream)
            session, theme, indices, lazy, scale = request[:5]
        metrics = []
        capture_layout = len(request) > 5 and request[5]
        path = os.path.join(folder, "preview.pdf")
        warnings, _ = build_pdf(session, theme, path, dpi=100, page_indices=indices,
                                browser_session=browser_session,
                                layout_cb=(lambda page:metrics.append(page.evaluate(LAYOUT_METRICS_JS)))
                                if capture_layout else None)
        total = len(PdfReader(path).pages)
        filenames = []
        if not lazy:
            for index, image in enumerate(render_pdf_pages(path, scale=scale)):
                filename = f"page-{index}.png"
                image.save(os.path.join(folder, filename))
                filenames.append(filename)
        result = {"total": total, "warnings": warnings, "images": filenames}
        if capture_layout:
            result["metrics"] = metrics[0]
    except Exception as exc:  # noqa: BLE001 — parent displays worker failures
        result = {"error": f"{type(exc).__name__}: {exc}"}
    with open(os.path.join(folder, "response.json"), "w", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False)


if __name__ == "__main__":
    if sys.argv[1] == "--serve":
        from playwright.sync_api import sync_playwright
        from .pdf_tools import _launch_browser
        with sync_playwright() as playwright:
            browser, channel = _launch_browser(playwright)
            try:
                for line in sys.stdin:
                    folder = json.loads(line)
                    with redirect_stdout(sys.stderr):
                        main(folder, browser_session=(browser, channel))
                    print(json.dumps(folder), flush=True)
            finally:
                browser.close()
    else:
        main(sys.argv[1])
