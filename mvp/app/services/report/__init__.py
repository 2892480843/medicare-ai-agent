"""Report rendering for the F5 稽核报告 deliverable.

Two renderers, both pure standard-library (no reportlab / jinja2 — we can't
install packages in this env):
  - html_render.render_html(audit) -> str : self-contained HTML, perfect CJK,
    browser "打印另存为 PDF" is the primary human-readable export.
  - pdf_render.render_pdf_bytes(audit) -> bytes : a hand-built minimal PDF
    (built from app/models/audit.py shapes or the stored dict shape).
"""
