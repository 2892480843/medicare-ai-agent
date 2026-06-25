"""Minimal pure-standard-library PDF report renderer.

We cannot install reportlab/fitz, and a from-scratch CJK font subset embedder
needs fonttools. So this PDF targets the **machine-readable summary** use case
(batch archiving, system integration): ASCII content using the 14 built-in
PDF fonts (Helvetica), covering case id, counts, ATC/ICD codes, amounts,
evidence counts, duration. The full Chinese human-readable report is the
HTML renderer (browser → print to PDF).

The PDF is built by hand: a sequential object stream, an xref table, and a
trailer — compressed with zlib (ASCII85-free, raw /FlateDecode). It is a valid
%PDF-1.4 that any reader (Preview, Acrobat, Chrome) opens.
"""
from __future__ import annotations

import zlib
from datetime import datetime
from typing import Any

from app.models.audit import AuditReport
from app.services.report.html_render import TYPE_LABEL


def _as_dict(audit: Any) -> dict:
    if isinstance(audit, dict):
        return audit
    if isinstance(audit, AuditReport):
        return audit.model_dump()
    raise TypeError(f"unsupported audit type: {type(audit)}")


def _asciiify(s: Any) -> str:
    """Strip non-ASCII for the built-in Helvetica font; keep meaning via codes."""
    if s is None:
        return ""
    out = []
    for ch in str(s):
        out.append(ch if 32 <= ord(ch) < 127 else "_")
    return "".join(out)


class _PDFBuilder:
    """Incremental PDF writer producing a valid %PDF-1.4 document."""

    def __init__(self):
        self._objs: list[bytes] = []  # 1-indexed; _objs[0] is obj 1

    def add(self, body: bytes) -> int:
        self._objs.append(body)
        return len(self._objs)  # object number

    def build(self) -> bytes:
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = []
        for i, body in enumerate(self._objs, start=1):
            offsets.append(len(out))
            out += f"{i} 0 obj\n".encode("latin-1")
            out += body
            if not body.endswith(b"\n"):
                out += b"\n"
            out += b"endobj\n"

        xref_pos = len(out)
        n = len(self._objs) + 1
        out += f"xref\n0 {n}\n".encode("latin-1")
        out += b"0000000000 65535 f \n"
        for off in offsets:
            out += f"{off:010d} 00000 n \n".encode("latin-1")
        out += b"trailer\n"
        out += f"<< /Size {n} /Root 1 0 R >>\n".encode("latin-1")
        out += b"startxref\n"
        out += f"{xref_pos}\n".encode("latin-1")
        out += b"%%EOF"
        return bytes(out)


def _text_stream(lines: list[tuple[float, str]], width=540, height=780) -> bytes:
    """Build a content stream of left-aligned text lines.

    Each entry is (font_size, text). Lines are laid out top-to-bottom with a
    fixed leading per font size.
    """
    ops: list[str] = []
    y = height
    ops.append("BT")
    for size, text in lines:
        leading = size * 1.35
        y -= leading
        ops.append(f"/F{size:.0f} {size:.1f} Tf")
        ops.append(f"1 0 0 1 50 {y:.1f} Tm")
        # hard ascii-ify at the boundary (defensive; callers should pre-ascii)
        safe_txt = _asciiify(text)
        # escape parentheses / backslashes
        safe = safe_txt.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        ops.append(f"({safe}) Tj")
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1")
    return zlib.compress(stream)


def render_pdf_bytes(audit: Any) -> bytes:
    a = _as_dict(audit)
    rx = a.get("prescription") or {}
    patient = rx.get("patient") or {}
    labs = patient.get("labs") or {}
    violations = a.get("violations") or []

    total = a.get("total_estimated_amount_cny") or a.get("total_amount_cny") or 0.0
    dur = a.get("audit_duration_ms") or a.get("duration_ms") or 0
    case_id = _asciiify(a.get("case_id"))

    dx_codes = ",".join(_asciiify(d.get("icd10")) for d in rx.get("diagnosis", []))
    meds = rx.get("medications", [])
    atc = ",".join(_asciiify(m.get("atc_code")) for m in meds if m.get("atc_code"))
    drug_names = ",".join(_asciiify(m.get("name_cn")) for m in meds)
    sev_count = {"high": 0, "medium": 0, "low": 0}
    for v in violations:
        s = v.get("severity", "low")
        sev_count[s] = sev_count.get(s, 0) + 1
    ev_total = sum(len(v.get("evidences") or []) for v in violations)

    lines: list[tuple[float, str]] = []
    lines.append((16, "EvidenceSentinel - Medical Insurance Audit Report"))
    lines.append((10, "(xun zheng shao bing / 循证哨兵)"))
    lines.append((8, "=" * 70))
    lines.append((12, f"Case ID: {case_id}"))
    lines.append((9, f"Generated: {_asciiify(datetime.now().strftime('%Y-%m-%d %H:%M'))}"))
    lines.append((9, f"Engine note: machine-readable summary; see HTML for full CN report."))
    lines.append((8, "-" * 70))
    lines.append((11, "1. Patient & Prescription"))
    lines.append((9, f"Age/Sex: {_asciiify(patient.get('age'))}/{_asciiify(patient.get('gender'))}"))
    if labs.get("eGFR") is not None:
        lines.append((9, f"eGFR: {_asciiify(labs.get('eGFR'))}   Cr: {_asciiify(labs.get('creatinine_umol_l'))}"))
    lines.append((9, f"ICD-10: {dx_codes or '-'}"))
    lines.append((9, f"Drugs: {drug_names[:90]}"))
    if atc:
        lines.append((9, f"ATC: {atc}"))
    lines.append((8, "-" * 70))
    lines.append((11, "2. Audit Result"))
    lines.append((14, f"Violations: {len(violations)}"))
    lines.append((9, f"  high={sev_count.get('high',0)} medium={sev_count.get('medium',0)} low={sev_count.get('low',0)}"))
    lines.append((12, f"Est. amount: CNY {total:.2f}"))
    lines.append((9, f"Cited evidences: {ev_total}"))
    lines.append((9, f"Duration: {dur} ms"))
    lines.append((8, "-" * 70))
    lines.append((11, "3. Violation Detail"))
    for i, v in enumerate(violations, 1):
        label = TYPE_LABEL.get(v.get("type"), v.get("type"))
        amt = v.get("estimated_amount_cny") or 0
        lines.append((9, f"#{i} [{_asciiify(v.get('severity'))}] {_asciiify(label)} :: {_asciiify(v.get('drug'))}"))
        lines.append((8, f"    type={_asciiify(v.get('type'))} verdict={_asciiify(v.get('verdict'))} amt={amt:.2f}"))
        lines.append((8, f"    evidences={len(v.get('evidences') or [])}"))
    if not violations:
        lines.append((10, "No violations detected. (compliant)"))
    lines.append((8, "=" * 70))
    lines.append((7, "Disclaimer: advisory only; final adjudication by human auditor."))

    content_stream = _text_stream(lines)

    b = _PDFBuilder()
    # obj 1: Catalog
    b.add(b"<< /Type /Catalog /Pages 2 0 R >>")
    # obj 2: Pages
    b.add(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    # obj 3: Page
    b.add(
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F7 5 0 R /F8 5 0 R /F9 5 0 R "
        b"/F10 5 0 R /F11 5 0 R /F12 5 0 R /F14 5 0 R /F16 5 0 R >> >> "
        b"/Contents 4 0 R >>"
    )
    # obj 4: content stream
    b.add(
        f"<< /Length {len(content_stream)} /Filter /FlateDecode >>\n"
        f"stream\n".encode("latin-1")
        + content_stream
        + b"\nendstream"
    )
    # obj 5: Font (Helvetica) — all /Fn aliases point here
    b.add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    return b.build()
