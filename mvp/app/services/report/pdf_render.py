"""F5 稽核报告 PDF 渲染器 —— 纯标准库，嵌入中文字体。

历史包袱：不能装 reportlab/weasyprint，所以 PDF 是手搓的。早期版本只用内置
Helvetica（14 个拉丁字体之一），把所有中文 asciiify 成下划线 —— 对中文医保报告
基本不可读。

本版改为 **嵌入一个 CJK TrueType 字体**（Type0 / CIDFontType2 / Identity-H），
让中文真正渲染：
  · 纯 stdlib 解析 TTF/TTC（cmap / glyf / loca / hmtx / head …），struct 拆字节；
  · 为控制体积，对 glyf 做**子集化**（只保留报告用到的字形，保持原 GID 编号以
    规避复合字形索引重映射）；
  · 多级回退：子集化失败 → 全量嵌入；找不到中文字体 → 退回 ASCII 摘要。
    任何一步异常都不会让导出崩溃。

浏览器「打印另存 PDF」（HTML 报告，render_html）仍是观感最佳的人读导出；本 PDF
负责「点击即直接下载的中文报告文件」与归档(/archive)。
"""
from __future__ import annotations

import os
import struct
import zlib
from datetime import datetime
from typing import Any

from app.core.logger import logger
from app.models.audit import AuditReport
from app.services.report.html_render import (
    ROUTE_LABEL, SEV_LABEL, SOURCE_LABEL, TYPE_LABEL, VERDICT_LABEL,
)

# 候选中文字体（按体积/可得性排序）。可用环境变量 REPORT_CJK_FONT 覆盖。
# Linux 容器装 fonts-droid-fallback（单文件 .ttf，~4MB，glyf）即可命中第 2 条。
_FONT_CANDIDATES = [
    os.environ.get("REPORT_CJK_FONT", ""),
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/STHeiti Light.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
]

PAGE_W, PAGE_H = 595, 842          # A4 in PDF points
MARGIN_X, TOP_Y, BOTTOM_Y = 50, 800, 48
MAX_LINE_CHARS = 46                # rough single-page wrap/clip width (full-width chars)


def _as_dict(audit: Any) -> dict:
    if isinstance(audit, dict):
        return audit
    if isinstance(audit, AuditReport):
        return audit.model_dump()
    raise TypeError(f"unsupported audit type: {type(audit)}")


# ======================================================================
#  TrueType 解析 + glyf 子集化（纯 stdlib）
# ======================================================================

def _read_sfnt_tables(data: bytes, base: int = 0) -> dict[bytes, tuple[int, int]]:
    """读 sfnt 表目录 → {tag: (offset, length)}（offset 为文件绝对偏移）。"""
    numTables = struct.unpack_from(">H", data, base + 4)[0]
    tables: dict[bytes, tuple[int, int]] = {}
    rec = base + 12
    for _ in range(numTables):
        tag, _csum, off, ln = struct.unpack_from(">4sLLL", data, rec)
        tables[tag] = (off, ln)
        rec += 16
    return tables


def _font_offset(data: bytes) -> int:
    """单 .ttf → 0；.ttc 集合 → 第一个字体的 sfnt 偏移。"""
    if data[:4] == b"ttcf":
        return struct.unpack_from(">L", data, 12)[0]  # offsetTable[0]
    return 0


def _checksum(table: bytes) -> int:
    s = 0
    pad = table + b"\x00" * ((4 - len(table) % 4) % 4)
    for i in range(0, len(pad), 4):
        s = (s + struct.unpack_from(">L", pad, i)[0]) & 0xFFFFFFFF
    return s


def _build_sfnt(tables: dict[bytes, bytes]) -> bytes:
    """由 {tag: data} 组装一个合法的单字体 sfnt（重算校验和、表目录）。"""
    items = sorted(tables.items())
    n = len(items)
    # binary-search header fields
    max_pow = 1 << (n.bit_length() - 1)
    search_range = max_pow * 16
    entry_selector = max_pow.bit_length() - 1
    range_shift = n * 16 - search_range
    out = bytearray(struct.pack(">LHHHH", 0x00010000, n, search_range, entry_selector, range_shift))
    offset = 12 + 16 * n
    body = bytearray()
    for tag, data in items:
        padded = data + b"\x00" * ((4 - len(data) % 4) % 4)
        out += struct.pack(">4sLLL", tag, _checksum(data), offset, len(data))
        body += padded
        offset += len(padded)
    return bytes(out) + bytes(body)


class _Font:
    """加载并解析一个 CJK TrueType 字体，提供 char→gid、gid→宽度、glyf 子集化。"""

    def __init__(self, raw: bytes):
        base = _font_offset(raw)
        tbl = _read_sfnt_tables(raw, base)
        if b"glyf" not in tbl or b"loca" not in tbl:
            raise ValueError("不是 glyf 轮廓字体（可能是 CFF/OTTO），跳过")
        self.raw = raw
        self._tbl = tbl

        def slab(tag: bytes) -> bytes:
            off, ln = tbl[tag]
            return raw[off:off + ln]

        head = slab(b"head")
        self.units_per_em = struct.unpack_from(">H", head, 18)[0] or 1000
        self.index_to_loc = struct.unpack_from(">h", head, 50)[0]
        self.bbox = tuple(struct.unpack_from(">hhhh", head, 36))  # xMin yMin xMax yMax
        self.num_glyphs = struct.unpack_from(">H", slab(b"maxp"), 4)[0]
        hhea = slab(b"hhea")
        self.ascent = struct.unpack_from(">h", hhea, 4)[0]
        self.descent = struct.unpack_from(">h", hhea, 6)[0]
        num_hmetrics = struct.unpack_from(">H", hhea, 34)[0]
        self._hmtx = slab(b"hmtx")
        self._num_hmetrics = num_hmetrics
        self._loca = self._parse_loca(slab(b"loca"))
        self._glyf = slab(b"glyf")
        self._cmap = self._parse_cmap(slab(b"cmap"))
        self._slab = slab

    # -------- loca / glyf --------
    def _parse_loca(self, loca: bytes) -> list[int]:
        if self.index_to_loc == 0:  # short: offsets/2
            cnt = len(loca) // 2
            return [v * 2 for v in struct.unpack(f">{cnt}H", loca[: cnt * 2])]
        cnt = len(loca) // 4
        return list(struct.unpack(f">{cnt}L", loca[: cnt * 4]))

    def _glyph_bytes(self, gid: int) -> bytes:
        if gid + 1 >= len(self._loca):
            return b""
        return self._glyf[self._loca[gid]:self._loca[gid + 1]]

    def _composite_components(self, gdata: bytes) -> list[int]:
        """复合字形引用的子字形 GID（保持原编号则无需重映射，只需一并保留）。"""
        if len(gdata) < 10 or struct.unpack_from(">h", gdata, 0)[0] >= 0:
            return []
        comps, pos = [], 10
        MORE, WORDS, WE_SCALE, X_Y, TWO = 0x0020, 0x0001, 0x0008, 0x0040, 0x0080
        while True:
            flags, gi = struct.unpack_from(">HH", gdata, pos)
            comps.append(gi)
            pos += 4
            pos += 4 if (flags & WORDS) else 2
            if flags & WE_SCALE:
                pos += 2
            elif flags & X_Y:
                pos += 4
            elif flags & TWO:
                pos += 8
            if not (flags & MORE):
                break
        return comps

    # -------- cmap --------
    def _parse_cmap(self, cmap: bytes) -> dict[int, int]:
        n = struct.unpack_from(">H", cmap, 2)[0]
        best = None  # (score, suboffset)
        for i in range(n):
            pid, eid, off = struct.unpack_from(">HHL", cmap, 4 + i * 8)
            score = {(3, 10): 5, (3, 1): 4, (0, 4): 3, (0, 3): 3, (0, 6): 2}.get((pid, eid), 1)
            if best is None or score > best[0]:
                best = (score, off)
        sub = best[1]
        fmt = struct.unpack_from(">H", cmap, sub)[0]
        if fmt == 4:
            return self._cmap_fmt4(cmap, sub)
        if fmt == 12:
            return self._cmap_fmt12(cmap, sub)
        if fmt == 6:
            first, cnt = struct.unpack_from(">HH", cmap, sub + 6)
            ids = struct.unpack_from(f">{cnt}H", cmap, sub + 10)
            return {first + i: g for i, g in enumerate(ids) if g}
        return {}

    def _cmap_fmt4(self, cmap: bytes, sub: int) -> dict[int, int]:
        segX2 = struct.unpack_from(">H", cmap, sub + 6)[0]
        segc = segX2 // 2
        p = sub + 14
        end = struct.unpack_from(f">{segc}H", cmap, p); p += segX2 + 2
        start = struct.unpack_from(f">{segc}H", cmap, p); p += segX2
        delta = struct.unpack_from(f">{segc}h", cmap, p); p += segX2
        ro_pos = p
        rng = struct.unpack_from(f">{segc}H", cmap, p)
        out: dict[int, int] = {}
        for s in range(segc):
            for c in range(start[s], end[s] + 1):
                if c == 0xFFFF:
                    continue
                if rng[s] == 0:
                    g = (c + delta[s]) & 0xFFFF
                else:
                    gi = ro_pos + s * 2 + rng[s] + (c - start[s]) * 2
                    g = struct.unpack_from(">H", cmap, gi)[0]
                    if g:
                        g = (g + delta[s]) & 0xFFFF
                if g:
                    out[c] = g
        return out

    def _cmap_fmt12(self, cmap: bytes, sub: int) -> dict[int, int]:
        ngroups = struct.unpack_from(">L", cmap, sub + 12)[0]
        out: dict[int, int] = {}
        p = sub + 16
        for _ in range(ngroups):
            sc, ec, sg = struct.unpack_from(">LLL", cmap, p); p += 12
            for c in range(sc, ec + 1):
                out[c] = sg + (c - sc)
        return out

    def gid(self, ch: str) -> int:
        return self._cmap.get(ord(ch), 0)

    def pdf_width(self, gid: int) -> int:
        idx = min(gid, self._num_hmetrics - 1)
        aw = struct.unpack_from(">H", self._hmtx, idx * 4)[0]
        return round(aw * 1000 / self.units_per_em)

    # -------- subset --------
    def subset_sfnt(self, gids: set[int]) -> bytes:
        """保留原 GID 编号、只裁 glyf 轮廓（含复合字形子件）的子集字体。"""
        keep = {0} | set(gids)
        stack = list(keep)
        while stack:                       # 闭包：复合字形的组件也要保留
            g = stack.pop()
            for c in self._composite_components(self._glyph_bytes(g)):
                if c not in keep:
                    keep.add(c); stack.append(c)

        new_glyf = bytearray()
        new_loca: list[int] = []
        for gid in range(self.num_glyphs):
            new_loca.append(len(new_glyf))
            if gid in keep:
                gd = self._glyph_bytes(gid)
                new_glyf += gd
                if len(gd) % 2:            # glyf 需 2 字节对齐
                    new_glyf += b"\x00"
        new_loca.append(len(new_glyf))

        if self.index_to_loc == 0:
            loca_bytes = b"".join(struct.pack(">H", o // 2) for o in new_loca)
        else:
            loca_bytes = b"".join(struct.pack(">L", o) for o in new_loca)

        # 保留渲染必需表，丢弃 hinting/排版表以减重；glyf/loca 用子集版
        out: dict[bytes, bytes] = {}
        for tag in (b"head", b"maxp", b"hhea", b"hmtx", b"cmap", b"name", b"post", b"OS/2"):
            if tag in self._tbl:
                out[tag] = bytearray(self._slab(tag))
        out[b"glyf"] = bytes(new_glyf)
        out[b"loca"] = loca_bytes
        # head.checksumAdjustment 置 0（文件布局已变）
        head = bytearray(out[b"head"]); struct.pack_into(">L", head, 8, 0); out[b"head"] = bytes(head)
        return _build_sfnt({k: bytes(v) for k, v in out.items()})


_FONT_CACHE: list[Any] = []  # [loaded _Font | None]; None = 已尝试且无可用字体


def _load_font() -> Any:
    if _FONT_CACHE:
        return _FONT_CACHE[0]
    font = None
    for path in _FONT_CANDIDATES:
        if path and os.path.exists(path):
            try:
                font = _Font(open(path, "rb").read())
                logger.info(f"[pdf] CJK font loaded: {path}")
                break
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[pdf] font parse failed {path}: {e}")
    if font is None:
        logger.warning("[pdf] no CJK font found → ASCII fallback")
    _FONT_CACHE.append(font)
    return font


# ======================================================================
#  PDF 构建
# ======================================================================

class _PDFBuilder:
    def __init__(self):
        self._objs: list[bytes] = []

    def add(self, body: bytes) -> int:
        self._objs.append(body)
        return len(self._objs)

    def build(self) -> bytes:
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, body in enumerate(self._objs, start=1):
            offsets.append(len(out))
            out += f"{i} 0 obj\n".encode("latin-1") + body
            if not body.endswith(b"\n"):
                out += b"\n"
            out += b"endobj\n"
        xref_pos = len(out)
        n = len(self._objs) + 1
        out += f"xref\n0 {n}\n".encode("latin-1") + b"0000000000 65535 f \n"
        for off in offsets:
            out += f"{off:010d} 00000 n \n".encode("latin-1")
        out += b"trailer\n" + f"<< /Size {n} /Root 1 0 R >>\n".encode("latin-1")
        out += b"startxref\n" + f"{xref_pos}\n".encode("latin-1") + b"%%EOF"
        return bytes(out)


def _clip(s: str, n: int = MAX_LINE_CHARS) -> str:
    s = (s or "").replace("\n", " ").replace("\r", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def _report_lines(a: dict) -> list[tuple[float, str]]:
    """报告正文（中文），(font_size, text) 列表。"""
    rx = a.get("prescription") or {}
    patient = rx.get("patient") or {}
    labs = patient.get("labs") or {}
    violations = a.get("violations") or []
    total = a.get("total_estimated_amount_cny") or a.get("total_amount_cny") or 0.0
    dur = a.get("audit_duration_ms") or a.get("duration_ms") or 0

    dx = "、".join(f"{d.get('icd10','')} {d.get('text','')}".strip() for d in rx.get("diagnosis", [])) or "—"
    meds = rx.get("medications", [])
    sev = {"high": 0, "medium": 0, "low": 0}
    for v in violations:
        sev[v.get("severity", "low")] = sev.get(v.get("severity", "low"), 0) + 1
    ev_total = sum(len(v.get("evidences") or []) for v in violations)

    L: list[tuple[float, str]] = []
    L.append((19, "医审星云 · 医保用药合规稽核报告"))
    L.append((10, "EvidenceLens — 处方循证合规稽核与证据链举证"))
    L.append((8, "─" * 42))
    L.append((11, f"病例编号：{a.get('case_id','')}"))
    L.append((9, f"报告生成：{datetime.now().strftime('%Y-%m-%d %H:%M')}    稽核耗时：{dur} ms"))
    L.append((8, "─" * 42))
    L.append((13, "一、处方明细"))
    L.append((10, f"患者：{patient.get('age','')} 岁 / {'男' if patient.get('gender')=='M' else '女'}"))
    labp = [f"{lbl} {labs.get(k)}" for k, lbl in (("creatinine_umol_l", "Cr"), ("eGFR", "eGFR"), ("alt", "ALT")) if labs.get(k) is not None]
    if labp:
        L.append((10, "关键检验：" + " · ".join(labp)))
    L.append((10, _clip(f"诊断：{dx}")))
    for m in meds:
        route = ROUTE_LABEL.get(m.get("route"), m.get("route", "") or "")
        L.append((9, _clip(f"· {m.get('name_cn','')} {m.get('dose','')} {m.get('frequency','')} {route} {m.get('duration_days','')}天")))
    L.append((8, "─" * 42))
    L.append((13, "二、违规判定汇总"))
    L.append((15, f"违规项数：{len(violations)}    高危 {sev['high']} / 中危 {sev['medium']} / 低危 {sev['low']}"))
    L.append((12, f"估算违规金额：￥{total:.2f}    引用证据：{ev_total} 条"))
    L.append((8, "─" * 42))
    L.append((13, "三、逐条违规 · 证据链"))
    if not violations:
        L.append((11, "本次稽核未发现违规项（合规）。"))
    for i, v in enumerate(violations, 1):
        label = TYPE_LABEL.get(v.get("type"), v.get("type"))
        sv = SEV_LABEL.get(v.get("severity"), "")
        amt = v.get("estimated_amount_cny") or 0
        L.append((10, _clip(f"#{i} [{sv}] {label} — {v.get('drug','')}")))
        L.append((8, _clip(f"    判定：{VERDICT_LABEL.get(v.get('verdict'), v.get('verdict') or '')}　估算 ￥{amt:.2f}　证据 {len(v.get('evidences') or [])} 条")))
        desc = v.get("description")
        if desc:
            L.append((8, _clip(f"    说明：{desc}")))
        for e in (v.get("evidences") or [])[:2]:
            src = SOURCE_LABEL.get(e.get("source"), e.get("source") or "")
            L.append((7, _clip(f"      · [{src}] {e.get('title','')}", 52)))
    L.append((8, "─" * 42))
    L.append((7, "本报告由「医审星云」智能稽核 Agent 自动生成，仅作辅助参考，最终扣款判定须由医保稽核员复核签字。"))
    return L


def _content_stream_cjk(font: _Font, lines: list[tuple[float, str]]) -> tuple[bytes, set[int], dict[int, int]]:
    """Type0 内容流：文本写成 GID 十六进制串。返回 (压缩流, 用到的GID集合, GID→宽度)。"""
    used: set[int] = set()
    widths: dict[int, int] = {}
    ops = ["BT"]
    y = TOP_Y
    for size, text in lines:
        y -= size * 1.5
        if y < BOTTOM_Y:
            ops.append("ET")
            stream = "\n".join(ops).encode("latin-1")
            # 行装不下：附一行提示后结束（PDF 为摘要，完整见 HTML）
            return zlib.compress(stream), used, widths
        gids = []
        for ch in text:
            g = font.gid(ch)
            used.add(g)
            widths[g] = font.pdf_width(g)
            gids.append(g)
        hexs = "".join(f"{g:04X}" for g in gids)
        ops.append(f"/F0 {size:.1f} Tf")
        ops.append(f"1 0 0 1 {MARGIN_X} {y:.1f} Tm")
        ops.append(f"<{hexs}> Tj")
    ops.append("ET")
    return zlib.compress("\n".join(ops).encode("latin-1")), used, widths


def _render_cjk_pdf(a: dict, font: _Font) -> bytes:
    lines = _report_lines(a)
    content, used, widths = _content_stream_cjk(font, lines)

    # 字体子集（失败则全量嵌入）
    try:
        font_prog = font.subset_sfnt(used)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[pdf] subset failed, embedding full font: {e}")
        font_prog = font.raw if _font_offset(font.raw) == 0 else font.subset_sfnt(set(range(font.num_glyphs)))
    font_comp = zlib.compress(font_prog)

    sc = 1000 / font.units_per_em
    bb = " ".join(str(round(c * sc)) for c in font.bbox)
    asc, desc = round(font.ascent * sc), round(font.descent * sc)
    # /W：仅为用到的字形写宽度
    w_arr = " ".join(f"{g} [{widths[g]}]" for g in sorted(used))

    b = _PDFBuilder()
    b.add(b"<< /Type /Catalog /Pages 2 0 R >>")                                  # 1
    b.add(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")                          # 2
    b.add(
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
        f"/Resources << /Font << /F0 5 0 R >> >> /Contents 4 0 R >>".encode("latin-1")
    )                                                                            # 3
    b.add(
        f"<< /Length {len(content)} /Filter /FlateDecode >>\nstream\n".encode("latin-1")
        + content + b"\nendstream"
    )                                                                            # 4
    b.add(
        b"<< /Type /Font /Subtype /Type0 /BaseFont /CJKReport "
        b"/Encoding /Identity-H /DescendantFonts [6 0 R] >>"
    )                                                                            # 5
    b.add(
        f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /CJKReport "
        f"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
        f"/FontDescriptor 7 0 R /CIDToGIDMap /Identity /DW 1000 /W [{w_arr}] >>".encode("latin-1")
    )                                                                            # 6
    b.add(
        f"<< /Type /FontDescriptor /FontName /CJKReport /Flags 4 "
        f"/FontBBox [{bb}] /ItalicAngle 0 /Ascent {asc} /Descent {desc} "
        f"/CapHeight {asc} /StemV 80 /FontFile2 8 0 R >>".encode("latin-1")
    )                                                                            # 7
    b.add(
        f"<< /Length {len(font_comp)} /Length1 {len(font_prog)} /Filter /FlateDecode >>\n"
        f"stream\n".encode("latin-1") + font_comp + b"\nendstream"
    )                                                                            # 8
    return b.build()


# ======================================================================
#  ASCII 回退（无中文字体时；保持旧行为，永不崩）
# ======================================================================

def _asciiify(s: Any) -> str:
    if s is None:
        return ""
    return "".join(ch if 32 <= ord(ch) < 127 else "_" for ch in str(s))


def _render_ascii_pdf(a: dict) -> bytes:
    rx = a.get("prescription") or {}
    patient = rx.get("patient") or {}
    violations = a.get("violations") or []
    total = a.get("total_estimated_amount_cny") or a.get("total_amount_cny") or 0.0
    sev = {"high": 0, "medium": 0, "low": 0}
    for v in violations:
        sev[v.get("severity", "low")] = sev.get(v.get("severity", "low"), 0) + 1

    lines = [
        (16, "EvidenceLens - Medical Insurance Audit Report"),
        (8, "=" * 70),
        (12, f"Case ID: {_asciiify(a.get('case_id'))}"),
        (9, f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}"),
        (9, "Note: no CJK font on host; see HTML report for full Chinese."),
        (8, "-" * 70),
        (11, "Audit Result"),
        (14, f"Violations: {len(violations)}"),
        (9, f"  high={sev['high']} medium={sev['medium']} low={sev['low']}"),
        (12, f"Est. amount: CNY {total:.2f}"),
        (9, f"Age/Sex: {_asciiify(patient.get('age'))}/{_asciiify(patient.get('gender'))}"),
    ]
    ops, y = ["BT"], 780.0
    for size, text in lines:
        y -= size * 1.35
        safe = _asciiify(text).replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        ops += [f"/F1 {size:.1f} Tf", f"1 0 0 1 50 {y:.1f} Tm", f"({safe}) Tj"]
    ops.append("ET")
    content = zlib.compress("\n".join(ops).encode("latin-1"))

    b = _PDFBuilder()
    b.add(b"<< /Type /Catalog /Pages 2 0 R >>")
    b.add(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    b.add(
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
    )
    b.add(
        f"<< /Length {len(content)} /Filter /FlateDecode >>\nstream\n".encode("latin-1")
        + content + b"\nendstream"
    )
    b.add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    return b.build()


def render_pdf_bytes(audit: Any) -> bytes:
    """渲染稽核报告 PDF。优先中文（嵌入字体）；任何异常回退 ASCII 摘要，保证可用。"""
    a = _as_dict(audit)
    try:
        font = _load_font()
        if font is not None:
            return _render_cjk_pdf(a, font)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[pdf] CJK render failed → ASCII fallback: {e}")
    return _render_ascii_pdf(a)
