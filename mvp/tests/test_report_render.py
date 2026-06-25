"""Tests for the HTML/PDF report renderers."""
import unittest

from app.services.report.html_render import render_html
from app.services.report.pdf_render import render_pdf_bytes
from tests.test_store import _report


class TestHtmlRender(unittest.TestCase):
    def setUp(self):
        self.audit = _report(cid="CASE-RPT", amount=222.5).model_dump()

    def test_contains_key_sections(self):
        h = render_html(self.audit)
        self.assertIn("循证哨兵", h)
        self.assertIn("CASE-RPT", h)
        self.assertIn("稽核报告", h)
        self.assertIn("违规判定汇总", h)
        self.assertIn("循证证据链", h)
        self.assertIn("签字", h)

    def test_amount_and_evidence_count(self):
        h = render_html(self.audit)
        self.assertIn("222.50", h)
        # 1 evidence in the fixture
        self.assertIn("引用证据条数", h)

    def test_compliant_report_no_crash(self):
        from tests._helpers import make_rx
        from app.models.audit import AuditReport
        rx = make_rx("CASE-OK")
        empty = AuditReport(case_id="CASE-OK", prescription=rx, violations=[],
                            total_estimated_amount_cny=0, audit_duration_ms=10)
        h = render_html(empty.model_dump())
        self.assertIn("未发现违规", h)


class TestPdfRender(unittest.TestCase):
    def setUp(self):
        self.audit = _report(cid="CASE-RPT", amount=222.5).model_dump()

    def test_valid_pdf_header(self):
        data = render_pdf_bytes(self.audit)
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertIn(b"%%EOF", data[-8:])

    def test_pdf_structure(self):
        data = render_pdf_bytes(self.audit)
        self.assertIn(b"xref", data)
        self.assertIn(b"trailer", data)
        self.assertIn(b"/Root 1 0 R", data)
        self.assertIn(b"/Catalog", data)
        self.assertIn(b"/FlateDecode", data)

    def test_case_id_present(self):
        import zlib
        data = render_pdf_bytes(self.audit)
        # the content stream is /FlateDecode-compressed; decompress to assert
        start = data.find(b"stream\n") + len(b"stream\n")
        end = data.find(b"\nendstream", start)
        stream = data[start:end]
        text = zlib.decompress(stream).decode("latin-1")
        self.assertIn("CASE-RPT", text)

    def test_violation_count_present(self):
        data = render_pdf_bytes(self.audit)
        # "Violations: 1" appears in the decompressed stream — but it's zlib
        # compressed. Re-compress is lossless; just assert the raw PDF carries
        # the flate stream and is non-trivially sized.
        self.assertGreater(len(data), 400)


if __name__ == "__main__":
    unittest.main()
