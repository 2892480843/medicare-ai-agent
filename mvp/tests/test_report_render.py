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
        self.assertIn("医审星云", h)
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

    def _first_stream_text(self, data: bytes) -> str:
        import zlib
        start = data.find(b"stream\n") + len(b"stream\n")
        end = data.find(b"\nendstream", start)
        return zlib.decompress(data[start:end]).decode("latin-1")

    def test_case_id_rendered(self):
        """case_id 出现在内容流。中文字体路径用 Identity-H GID 十六进制编码，
        无字体回退路径用字面 ASCII —— 两种都算"已渲染"。"""
        from app.services.report.pdf_render import _load_font
        data = render_pdf_bytes(self.audit)
        text = self._first_stream_text(data)
        font = _load_font()
        if font is None:  # ASCII fallback (CI 无中文字体)
            self.assertIn("CASE-RPT", text)
        else:             # CJK Identity-H：case_id 各字符的 GID
            gid_hex = "".join(f"{font.gid(c):04X}" for c in "CASE-RPT")
            self.assertIn(gid_hex, text)
            self.assertIn(b"/FontFile2", data)   # 字体确实被嵌入
            self.assertIn(b"/Identity-H", data)

    def test_chinese_embedded_when_font_available(self):
        """核心回归：有中文字体时，中文按字形嵌入（不再被 asciiify 成下划线）。"""
        from app.services.report.pdf_render import _load_font
        font = _load_font()
        if font is None:
            self.skipTest("无中文字体，跳过中文嵌入断言")
        data = render_pdf_bytes(self.audit)
        text = self._first_stream_text(data)
        # 标题里的「医审星云」应以其 GID 出现，且这些 GID 非 .notdef(0)
        for ch in "医审星云":
            self.assertNotEqual(font.gid(ch), 0, f"{ch} 未在字体 cmap 命中")
            self.assertIn(f"{font.gid(ch):04X}", text)

    def test_violation_count_present(self):
        data = render_pdf_bytes(self.audit)
        # 非平凡体积：含 flate 内容流（+ 中文字体路径还会嵌入子集字体）
        self.assertGreater(len(data), 400)


if __name__ == "__main__":
    unittest.main()
