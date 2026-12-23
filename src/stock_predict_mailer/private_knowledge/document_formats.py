"""Extract searchable blocks and source locations from markup and Office formats."""
import io
import posixpath
import re
from datetime import datetime
from decimal import Decimal
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

from ..agent_service.contracts import ServiceError
from .availability import ROW_DATES, timing_column

MAX_ROW_CHARACTERS = 20_000
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
HTML_BLOCKS = HEADINGS | {"article", "aside", "blockquote", "br", "div", "footer", "header", "hr",
                         "li", "main", "p", "pre", "section", "tr"}
HTML_IGNORED = {"head", "script", "style", "template", "noscript", "svg"}
_SPLIT_CELL = re.compile(r"(?<!\\)\|")
_RULE = re.compile(r":?-+:?")


def headers(cells, label):
    if sum(len(name) + 3 for name in cells) > MAX_ROW_CHARACTERS + 1:
        raise ServiceError("REVIEW_REQUIRED", f"{label} 表头过宽，请拆成较窄的表格并保留主体、周期和单位")
    names = [name.strip() for name in cells]
    if not names or not all(names) or len(set(names)) != len(names):
        raise ServiceError("REVIEW_REQUIRED", f"{label} 首行字段为空或重复，请对照原件修正")
    return names


def table_row(add, names, values, location, **context):
    if len(names) != len(values):
        raise ServiceError("REVIEW_REQUIRED", f"表格第 {location['row']} 行列数与表头不一致")
    if not any(value.strip() for value in values):
        return
    if sum(len(k) + len(v) + 3 for k, v in zip(names, values, strict=True)) > MAX_ROW_CHARACTERS + 1:
        raise ServiceError("REVIEW_REQUIRED", "表格行展开后超过 20000 字符，请按指标拆表并保留主体、周期和单位")
    fields = dict(zip(names, values, strict=True))
    add("；".join(f"{k}: {v}" for k, v in fields.items()), location, fields, **context)


def _pipe_cells(line):
    value = line.strip()
    if value.startswith("|"):
        value = value[1:]
    if value.endswith("|") and not value.endswith("\\|"):
        value = value[:-1]
    return [part.strip().replace("\\|", "|") for part in _SPLIT_CELL.split(value)]


def markdown(lines, add):
    """Read a pipe table only after its delimiter line. Preserve escaped pipes and line numbers."""
    pending, columns, block, row, fence = None, None, 0, 0, None

    def emit():
        nonlocal row
        number, line, values = pending
        if columns:
            row += 1
            table_row(add, columns, values, {"line": number, "table_block": block, "row": row}, verbatim=line)
        else:
            add(line, {"line": number})

    for number, raw in enumerate(lines, 1):
        line = raw.rstrip("\r\n")
        cells = _pipe_cells(line) if "|" in line and not fence else None
        if pending:
            if cells and all(_RULE.fullmatch(c) for c in cells):
                columns = headers(pending[2], "Markdown 表格")
                if len(columns) != len(cells):
                    raise ServiceError("REVIEW_REQUIRED", f"Markdown 第 {number} 行的分隔列与表头不一致")
                pending, block, row = None, block + 1, 1
                continue
            emit()
            pending = None
        if cells:
            pending = (number, line, cells)
        else:
            columns = None
            if match := re.match(r"^\s*([\x60~])\1{2,}", line):
                fence = None if fence == match[1] else fence or match[1]
            add(line, {"line": number})
    if pending:
        emit()


def _looks_like_header(cells):
    return any(timing_column(cell) or cell in {"公司", "项目", "科目", "证券代码", "股票代码", "指标", "本期", "上期"}
               for cell in cells)


def _excel_value(name, cell):
    value = cell.value
    if value is None:
        return "[缺失]"
    if isinstance(value, datetime) and timing_column(name) in ROW_DATES and value == datetime.combine(value.date(), datetime.min.time()):
        return value.date().isoformat()
    if isinstance(value, (int, float)) and type(value) is not bool:
        # Only explicit display formats are interpreted. Formula strings stay unchanged.
        fmt = cell.number_format or ""
        if name.casefold() in ("股票代码", "证券代码", "stock_code", "ticker") and fmt == "000000" and isinstance(value, int) and 0 <= value <= 999999:
            return f"{value:06d}"
        if re.fullmatch(r"0(?:\.0+)?%", fmt):
            percent = (Decimal(str(value)) * 100).normalize()
            precision = max(len(fmt.partition(".")[2].rstrip("%")), -percent.as_tuple().exponent)
            return f"{percent:.{precision}f}%"
    return str(value)


def spreadsheet(raw, archive, add, warnings):
    """Stream sheet rows, preserving source coordinates without expanding an entire sparse grid."""
    try:
        from openpyxl import load_workbook
        from openpyxl.utils import get_column_letter
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError:
        raise ServiceError("PARSER_MISSING", "请安装 knowledge 可选依赖以解析 Excel") from None
    # Read-only worksheets do not expose merged_cells. Inspect the bounded ZIP part
    # incrementally, without creating a full grid of Cell objects.
    for name in archive.namelist():
        if name.startswith("xl/worksheets/") and name.endswith(".xml"):
            with archive.open(name) as part:
                tail = b""
                while block := part.read(65536):
                    if b"mergeCell" in tail + block:
                        warnings.append("Excel 含合并单元格，字段与单位需复核")
                        break
                    tail = block[-12:]
    try:
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    except InvalidFileException:
        raise ServiceError("PARSE_INVALID", "Excel 文件结构损坏，请检查工作簿") from None
    try:
        for sheet in book:
            if len(sheet.title) > 200:
                raise ServiceError("REVIEW_REQUIRED", "工作表名称过长，请缩短名称后重新导入")
            if (sheet.max_row or 0) > 50000 or (sheet.max_column or 0) > 200:
                raise ServiceError("FILE_LIMIT", "工作表超出 50000 行或 200 列")
            # Some exporters incorrectly declare A1:A1. Inspect actual rows, too.
            sheet.reset_dimensions()
            columns = None
            for number, cells in enumerate(sheet.iter_rows(max_row=50001), 1):
                if number > 50000 or len(cells) > 200:
                    raise ServiceError("FILE_LIMIT", "工作表超出 50000 行或 200 列")
                if not any(cell.value is not None for cell in cells):
                    continue
                if columns is None:
                    columns = headers([str(c.value) if c.value is not None else f"未命名列{i}"
                                       for i, c in enumerate(cells, 1)], "Excel")
                    continue
                if len(cells) > len(columns) and any(c.value is not None for c in cells[len(columns):]):
                    raise ServiceError("REVIEW_REQUIRED", f"Excel 第 {number} 行含无表头的数据，请先核对列名")
                if any(cell.data_type == "f" for cell in cells):
                    warnings.append(f"{sheet.title} 第 {number} 行含公式，保留公式不猜测计算值")
                values = [_excel_value(col, cells[i]) if i < len(cells) else "[缺失]" for i, col in enumerate(columns)]
                table_row(add, columns, values,
                          {"sheet": sheet.title, "cells": f"A{number}:{get_column_letter(len(columns))}{number}"})
    finally:
        book.close()


class DocumentHTML(HTMLParser):
    def __init__(self, add, warnings=None):
        super().__init__(convert_charrefs=True)
        self.add = add
        self.ignored = []
        self.parts = []
        self.line = 1
        self.heading = ""
        self.in_heading = 0
        self.path = {}
        self.warnings = warnings if warnings is not None else []
        self.table = self.row = 0
        self.in_table = False
        self.columns = self.cells = self.cell = None
        self.header = False

    def flush(self):
        value = " ".join("".join(self.parts).split())
        self.parts.clear()
        if value:
            if self.in_heading:
                self.path = {key: text for key, text in self.path.items() if key < self.in_heading}
                self.path[self.in_heading] = value[:240]
                self.heading = " › ".join(self.path.values())[:240]
            self.add(value, {"line": self.line}, heading=self.heading or None, heading_level=self.in_heading or None)

    def close_cell(self):
        if self.cell is not None:
            if len(self.cells) >= MAX_ROW_CHARACTERS // 4:
                raise ServiceError("REVIEW_REQUIRED", "HTML 表格列数过多，请按指标拆表后导入")
            self.cells.append(" ".join("".join(self.cell).split()))
            self.cell = None

    def close_row(self):
        self.close_cell()
        values, self.cells = self.cells, None
        if not values or not any(values):
            return
        self.row += 1
        if self.row == 1:
            if self.header or _looks_like_header(values):
                self.columns = headers(values, "HTML 表格")
                return
            self.columns = [f"列{i}" for i in range(1, len(values) + 1)]
            self.warnings.append("HTML 表格没有明确表头，请对照原表核对列名和单位")
        table_row(self.add, self.columns, values, {"line": self.row_line, "table_block": self.table, "row": self.row},
                  heading=self.heading or None)

    def handle_starttag(self, tag, attrs):
        if tag in HTML_IGNORED:
            self.flush()
            self.ignored.append(tag)
        elif self.ignored:
            return
        elif tag == "table":
            if self.in_table:
                raise ServiceError("REVIEW_REQUIRED", "HTML 嵌套表格需拆成独立表格后导入")
            self.flush()
            self.in_table, self.table, self.row = True, self.table + 1, 0
        elif self.in_table and tag == "tr":
            self.close_row()
            self.flush()
            self.cells, self.header, self.row_line = [], False, self.getpos()[0]
        elif self.cells is not None and tag in ("th", "td"):
            if any(k in ("rowspan", "colspan") and v != "1" for k, v in attrs):
                raise ServiceError("REVIEW_REQUIRED", "HTML 表格含跨行或跨列单元格，请先拆分并核对表头")
            self.close_cell()
            self.header |= tag == "th"
            self.cell = []
        elif self.cell is not None:
            if tag in HTML_BLOCKS:
                self.cell.append(" ")
        elif tag in HTML_BLOCKS:
            if not self.in_heading:
                self.flush()
            if tag in HEADINGS:
                self.in_heading = int(tag[1])

    def handle_endtag(self, tag):
        if self.ignored:
            if tag == self.ignored[-1]:
                self.ignored.pop()
        elif tag in ("td", "th"):
            self.close_cell()
        elif self.in_table and tag in ("tr", "table"):
            self.close_row()
            if tag == "table":
                self.in_table = False
                self.columns = None
        elif self.cell is not None:
            return
        elif tag in HTML_BLOCKS and (not self.in_heading or tag in HEADINGS):
            self.flush()
            if tag in HEADINGS:
                self.in_heading = 0

    def handle_data(self, data):
        if self.ignored:
            return
        if self.cell is not None:
            self.cell.append(data)
        elif not self.in_table or data.strip():
            if not self.parts:
                self.line = self.getpos()[0]
            self.parts.append(data)

    def close(self):
        super().close()
        self.close_row()
        self.flush()


def slides(archive, add, warnings=None):
    """Use the presentation's relationship order, which can differ from slide filename order."""
    ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main",
          "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    try:
        presentation = ET.fromstring(archive.read("ppt/presentation.xml"))
        relationships = ET.fromstring(archive.read("ppt/_rels/presentation.xml.rels"))
        targets = {item.get("Id"): item.get("Target", "") for item in relationships
                   if item.get("Type", "").endswith("/slide") and item.get("TargetMode") != "External"}
        for number, entry in enumerate(presentation.findall("p:sldIdLst/p:sldId", ns), 1):
            target = targets[entry.get(rel)]
            part = posixpath.normpath(target.lstrip("/") if target.startswith("/") else "ppt/" + target)
            if not part.startswith("ppt/slides/") or not part.endswith(".xml"):
                raise ServiceError("PARSE_INVALID", "PPTX 幻灯片部件路径无效")
            slide = ET.fromstring(archive.read(part))
            heading = ""
            for shape in slide.findall(".//p:sp", ns):
                placeholder = shape.find("p:nvSpPr/p:nvPr/p:ph", ns)
                if placeholder is not None and placeholder.get("type") in ("title", "ctrTitle"):
                    heading = " ".join(node.text for node in shape.findall(".//a:t", ns) if node.text)[:240]
                    break
            tables = {element: index for index, element in enumerate(slide.findall(".//a:tbl", ns), 1)}
            cells = {p for table in tables for p in table.findall(".//a:p", ns)}
            paragraphs = {p: index for index, p in enumerate(slide.findall(".//a:p", ns), 1) if p not in cells}
            for element in slide.iter():
                if element in paragraphs:
                    value = "".join(node.text or "" for node in element.findall(".//a:t", ns))
                    add(value, {"slide": number, "paragraph": paragraphs[element]}, heading=heading)
                elif element in tables:
                    props = element.find("a:tblPr", ns)
                    explicit = props is not None and props.get("firstRow") in ("1", "true")
                    for row_number, row in enumerate(element.findall("a:tr", ns), 1):
                        values = [" ".join("".join(n.text or "" for n in p.findall(".//a:t", ns))
                                           for p in cell.findall(".//a:p", ns)).strip()
                                  for cell in row.findall("a:tc", ns)]
                        if row_number == 1:
                            if explicit or _looks_like_header(values):
                                columns = headers(values, "PPTX 表格")
                                continue
                            columns = [f"列{i}" for i in range(1, len(values) + 1)]
                            if warnings is not None:
                                warnings.append("PPTX 表格没有明确表头，请对照幻灯片核对列名和单位")
                        table_row(add, columns, values, {"slide": number, "table_block": tables[element], "row": row_number},
                                  heading=heading)
    except (ET.ParseError, KeyError, ValueError):
        raise ServiceError("PARSE_INVALID", "PPTX 缺少可读取的幻灯片内容或结构损坏") from None
