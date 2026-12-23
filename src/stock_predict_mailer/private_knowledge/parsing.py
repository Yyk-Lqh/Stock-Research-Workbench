"""Deterministic, provenance-preserving document tools; no model execution."""
from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
import zipfile
from bisect import bisect_right
from datetime import date
from xml.etree import ElementTree as ET

from ..agent_service.contracts import ServiceError
from ..intake_readers import IntakeError, text_decode
from .availability import ROW_DATES, calendar_day, row_metadata, text_time_evidence, timing_column, visible_row
from .document_formats import MAX_ROW_CHARACTERS, DocumentHTML, headers, markdown, slides, spreadsheet, table_row
from .financial import MEASURE, filing_paragraphs, financial_hints, row_heading, sections

FORMATS = (".txt", ".md", ".csv", ".tsv", ".json", ".docx", ".xlsx", ".pptx", ".pdf", ".html", ".htm")
MAX_PIECES = 50_000
MAX_CHARACTERS = 10_000_000
MAX_CHECKPOINT_BYTES = 64_000_000
MAX_WARNING_COUNT = 100
# 版式提取把列间距留成空格串，这是纯文本里唯一残留的结构信息。
PDF_CELL = re.compile(r"\s{2,}")
PDF_SENTENCE = re.compile(r"[。！？；，、：]")
PDF_NUMBER = re.compile(r"^[-\u2212+]?[\d,]*\.?\d+\s*(%|pct|PCT|个百分点|亿元|万元|元|Wh|GWh|MWh|吨|天|倍|股|户)?$")
PDF_CELL_LIMIT = 24
_PDF_HAN_WRAP = re.compile(r"(?<=[\u3400-\u9fff])\n(?=[\u3400-\u9fff])")
CONTACT = re.compile(r"https?://[^\s<>，。；、！？）]+|(?<![\w.+-])[\w.+-]+@[\w.-]+\.[a-z]{2,}", re.I | re.ASCII)
_NON_BLANK = re.compile(r"[^\s\x00]")


def estimated_tokens(text):
    """Rough UI estimate: one per non-ASCII character, one per four ASCII characters."""
    ascii_count = len(text.encode("ascii", "ignore"))
    return len(text) - ascii_count + (ascii_count + 3) // 4


def valid_separator(value):
    return isinstance(value, str) and len(value) <= 24 and all(char in "\n\t" or char.isprintable() for char in value)


def segment_options(size, raw=None):
    if type(size) is not int or not 400 <= size <= 4000:
        raise ServiceError("INVALID_INPUT", "分段长度需要 400–4000 字符")
    if raw is None:
        return None
    defaults = {"mode": "general", "separator": "", "overlap": min(160, size // 10),
                "normalize_space": False, "remove_contacts": False, "parent_size": 3200,
                "parent_separator": "\n\n"}
    if not isinstance(raw, dict) or raw.keys() - defaults.keys():
        raise ServiceError("INVALID_INPUT", "分段选项无效")
    options = {**defaults, **raw}
    if options["mode"] != "parent_child":
        options.update(parent_size=3200, parent_separator="\n\n")
    if (options["mode"] not in ("general", "parent_child", "heading", "financial", "qa") or not valid_separator(options["separator"])
            or not valid_separator(options["parent_separator"]) or type(options["overlap"]) is not int
            or not 0 <= options["overlap"] <= min(400, size // 2)
            or type(options["parent_size"]) is not int or not 400 <= options["parent_size"] <= 4000
            or options["mode"] == "parent_child" and options["parent_size"] < size
            or any(type(options[key]) is not bool for key in ("normalize_space", "remove_contacts"))):
        raise ServiceError("INVALID_INPUT", "请检查分隔符、重叠长度与父块上限")
    return None if options == defaults else options


def _measure_boundary(text, start, point):
    for match in MEASURE.finditer(text, max(start, point - 64), min(len(text), point + 64)):
        if start < match.start() < point < match.end():
            return match.start()
    return point


def segment_spans(text, size, separator, overlap, *, financial=False):
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if separator and end < len(text):
            boundary = text.rfind(separator, start + max(overlap + 1, size // 2), end)
            if boundary >= 0:
                end = boundary + len(separator)
        elif end < len(text):
            boundary = max(text.rfind(mark, start + size // 2, end) for mark in ("。", "；", "\n", ". "))
            if boundary >= 0:
                end = boundary + 1
        if financial and end < len(text):
            boundary = _measure_boundary(text, start, end)
            if boundary > start + overlap:
                end = boundary
        yield start, end
        if end == len(text):
            break
        following = max(start + 1, end - overlap)
        # Both edges matter. Starting a second window inside −1,236.40 would make
        # its remaining digits look like a smaller positive amount.
        start = _measure_boundary(text, start, following) if financial and overlap else following


def _mask_contacts(value):
    # Mask once on the complete source. Offsets still address the original text when a
    # URL crosses both a child and a parent boundary.
    if "@" not in value and "://" not in value:
        return value
    return CONTACT.sub(lambda hit: " " + "\x00" * (len(hit[0]) - 1), value)


def segment_text(value, options):
    # Manual revisions can call this on a complete, previously unmasked string.
    if options and options["remove_contacts"]:
        value = _mask_contacts(value)
    value = unicodedata.normalize("NFC", value).replace("\x00", "")
    if options and options["normalize_space"]:
        value = re.sub(r"\s+", " ", value)
    return value.strip()


def parent_pieces(pieces):
    """Join adjacent unstructured text while preserving individual source locations."""
    group, previous_kind = [], None
    for piece in pieces:
        location = piece["location"]
        kind = next(iter(location), None) if len(location) == 1 and not piece["fields"] else None
        if kind not in ("line", "paragraph"):
            kind = None
        if group:
            last = group[-1]
            same_section = piece.get("nested_heading") or (piece["heading"] == last["heading"] and not piece["section_start"])
            if (kind != previous_kind or location[kind] != last["location"][kind] + 1
                    or not same_section or piece.get("source_timing") != last.get("source_timing")):
                yield joined_pieces(group, previous_kind)
                group = []
        if kind:
            group.append(piece)
        else:
            yield piece
        previous_kind = kind
    if group:
        yield joined_pieces(group, previous_kind)


def joined_pieces(pieces, kind):
    separator = "\n" if kind == "line" else "\n\n"
    locations, offset = [], 0
    for piece in pieces:
        locations.append((offset, piece["location"]))
        offset += len(piece["original"]) + len(separator)
    return {**pieces[0], "heading": pieces[-1]["heading"], "original": separator.join(piece["original"] for piece in pieces),
            "source_locations": locations}


_QA_MARKER = re.compile(
    r"^\s*(?:[-+*]\s+)?(?:\*\*)?(?:(?P<question>问(?:题)?|提问|投资者(?:提)?问|q(?:uestion)?)"
    r"|答(?:复)?|回复|回答|公司(?:回复|回答|答复)|a(?:nswer)?)\s*(?P<number>\d{1,5})?"
    r"(?:\*\*)?\s*[:：](?:\*\*)?\s*(?=\S)", re.IGNORECASE)


def question_pairs(pieces):
    """Bind explicit adjacent Q/A paragraphs. Never infer pairs across gaps or sections."""
    pending = None
    for piece in pieces:
        location = piece["location"]
        kind = next(iter(location), None) if len(location) == 1 and not piece["fields"] else None
        marker = _QA_MARKER.match(piece["original"]) if kind in ("line", "paragraph") else None
        if pending:
            question, previous, number = pending
            pending = None
            if (marker and not marker["question"] and previous == kind and not piece["section_start"]
                    and location[kind] == question["location"][kind] + 1
                    and piece["heading"] == question["heading"]
                    and piece.get("source_timing") == question.get("source_timing")
                    and (not marker["number"] or not number or number == marker["number"])):
                pair = joined_pieces([question, piece], kind)
                pair["qa"] = {"question": question["location"], "answer": location}
                pair["answer_start"] = pair["source_locations"][1][0] + marker.end()
                # Keep the question available on later slices of a long answer.
                pair["qa_title"] = question["original"].strip()
                yield pair
                continue
            yield {**question, "qa": {"question": question["location"]}}
        if marker and marker["question"]:
            pending = piece, kind, marker["number"]
        else:
            yield piece
    if pending:
        question = pending[0]
        yield {**question, "qa": {"question": question["location"]}}


def _pdf_cell(cell):
    """表格单元格要短且无句读；千分位数字例外，`,` 是数字的一部分。"""
    return len(cell) <= PDF_CELL_LIMIT and (bool(PDF_NUMBER.match(cell)) or not PDF_SENTENCE.search(cell))


def pdf_blocks(text):
    """Split one page of layout text into prose blocks and table blocks.

    ``extraction_mode="layout"`` keeps column positions as runs of spaces, which is
    the only structure a text extractor leaves behind. Consecutive lines splitting
    into the same number of short, punctuation-free cells are a table.

    Column count alone cannot decide this: a two-column page — 「三、资产质量 / 五、
    募集资金使用情况」并排 — is laid out exactly like a two-column table. What
    separates them is cell shape: table cells are labels and numbers, prose cells are
    sentences, so a long cell or a full stop disqualifies the block. Empty lines are
    ignored inside a table because layout mode pads rows apart, but they still end a
    paragraph.
    """
    blocks, prose, table = [], [], []

    def close_table():
        nonlocal table
        if not table:
            return
        if len(table) >= 2 and len({len(row) for row in table}) == 1 and all(_pdf_cell(cell) for row in table for cell in row):
            blocks.append({"kind": "table", "rows": table})
        else:
            blocks.append({"kind": "prose", "lines": ["  ".join(row) for row in table]})
        table = []

    def close_prose():
        nonlocal prose
        if prose:
            blocks.extend({"kind": "prose", "lines": group} for group in filing_paragraphs(prose))
            prose = []

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            close_prose()
            continue
        cells = [cell.strip() for cell in PDF_CELL.split(line) if cell.strip()]
        if len(cells) >= 2:
            close_prose()
            # 列数变了就是另一张表：先收掉上一张，免得一条两栏正文把整张表拖成段落。
            new_header = len(table) >= 2 and (cells == table[0] or (
                cells[0] in ("项目", "指标", "科目", "证券代码", "股票代码", "公司名称", "Item", "Metric")
                and any(PDF_NUMBER.fullmatch(cell) for cell in table[-1][1:])))
            if table and (len(cells) != len(table[0]) or new_header):
                close_table()
            table.append(cells)
            continue
        close_table()
        prose.append(line)
    close_table()
    close_prose()
    return blocks


def _json_rows(text, add):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ServiceError("REVIEW_REQUIRED", "JSON 含重复键，请对照原件修正")
            result[key] = value
        return result

    def invalid_constant(_):
        raise ServiceError("PARSE_INVALID", "JSON 含非有限数，请检查原始数值")

    decoder = json.JSONDecoder(parse_float=str, parse_int=str, parse_constant=invalid_constant, object_pairs_hook=unique)
    text = text.strip()
    array = text.startswith("[")
    pos, count = int(array), 0
    whitespace = re.compile(r"\s*")
    while True:
        pos = whitespace.match(text, pos).end()
        if array and count == 0 and pos == len(text) - 1 and text[pos] == "]":
            break
        start = pos
        row, pos = decoder.raw_decode(text, pos)
        if row is not None and row not in ("", {}, []):
            value = json.dumps(row, ensure_ascii=False, allow_nan=False)
            value.encode("utf-8")  # Reject unpaired escaped surrogates before SQLite or a checkpoint.
            pointer = f"/{count}" if array else ""
            # A nested array is still one source record. Preserve its coordinates so a
            # date inside one child constrains every window of that record.
            fields = row if isinstance(row, dict) else {pointer: row} if isinstance(row, list) else None
            add(value, {"json_pointer": pointer}, fields,
                verbatim=text[start:pos] if pos - start <= MAX_ROW_CHARACTERS and text[start:pos] != value else None)
        count += 1
        if count > MAX_PIECES:
            raise ServiceError("FILE_LIMIT", "JSON 数组最多 50000 行")
        pos = whitespace.match(text, pos).end()
        if (not array and pos == len(text)) or (array and pos == len(text) - 1 and text[pos] == "]"):
            break
        if not array or text[pos:pos + 1] != ",":
            raise ServiceError("PARSE_INVALID", "JSON 结构无效，请核对逗号与括号")
        pos += 1


def _word(archive, add, warnings):
    """Release each direct paragraph and table row as soon as its text has been copied."""
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    spaces = {w + "tab": "\t", w + "br": "\n", w + "cr": "\n"}

    def content(node):
        return "".join((item.text or "") if item.tag == w + "t" else spaces.get(item.tag, "") for item in node.iter())

    index, row_number, columns = 0, 0, []
    stack = []
    with archive.open("word/document.xml") as part:
        for event, element in ET.iterparse(part, events=("start", "end")):
            if event == "start":
                if stack and stack[-1].tag == w + "body":
                    index += 1
                    if element.tag == w + "tbl":
                        row_number = 0
                        warnings.append("Word 表格：首行为字段名假设，请复核周期、单位和合并单元格")
                stack.append(element)
                continue
            stack.pop()
            if not stack:
                continue
            parent = stack[-1]
            if parent.tag == w + "body":
                if element.tag != w + "tbl":
                    style = element.find(w + "pPr/" + w + "pStyle")
                    title = style.get(w + "val", "") if style is not None else ""
                    level = re.fullmatch(r"(?:heading|标题)\s*([1-9])", title, re.I)
                    add(content(element), {"paragraph": index}, heading_level=int(level[1]) if level else None)
            elif (element.tag == w + "tr" and parent.tag == w + "tbl"
                  and len(stack) > 1 and stack[-2].tag == w + "body"):
                row_number += 1
                cells = [" ".join(content(p) for p in cell.findall(w + "p")) for cell in element.findall(w + "tc")]
                if row_number == 1:
                    columns = headers(cells, f"Word 表格 {index}")
                else:
                    table_row(add, columns, cells, {"table_block": index, "row": row_number})
            else:
                continue
            parent.remove(element)
            element.clear()


def _pdf(raw, add, warnings):
    if not raw.startswith(b"%PDF-"):
        raise ServiceError("PARSE_INVALID", "PDF 文件头无效，请检查是否选择了正确的原件")
    try:
        from pypdf import PdfReader
        from pypdf.errors import PyPdfError
    except ImportError:
        raise ServiceError("PARSER_MISSING", "请安装 knowledge 可选依赖以解析 PDF") from None
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted or len(reader.pages) > 500:
            raise ServiceError("REVIEW_REQUIRED", "加密或超过 500 页 PDF 需另行处理")
        for number, page in enumerate(reader.pages, 1):
            try:
                text = page.extract_text(extraction_mode="layout")
            except TypeError:  # Older installations do not have layout extraction.
                text = page.extract_text()
            if not text or not any(ch.isalnum() for ch in text):
                warnings.append(f"第 {number} 页无可提取文本，需要 OCR")
                continue
            if len(text) > MAX_CHARACTERS:
                raise ServiceError("FILE_LIMIT", "PDF 单页提取内容过长，请先拆分")
            for index, block in enumerate(pdf_blocks(text), 1):
                if block["kind"] == "prose":
                    prose = _PDF_HAN_WRAP.sub("", "\n".join(block["lines"])).replace("\n", " ")
                    add(prose, {"page": number, "paragraph": index})
                    continue
                columns, rows = block["rows"][0], block["rows"][1:]
                if not all(columns) or len(set(columns)) != len(columns):
                    warnings.append(f"第 {number} 页表格 {index} 表头为空或重复，未结构化，需对照原页复核")
                    for row_number, values in enumerate(block["rows"], 1):
                        add(" ".join(values), {"page": number, "table_block": index, "row": row_number})
                    continue
                if any(PDF_NUMBER.fullmatch(cell) and not re.fullmatch(r"(?:19|20)\d\d", cell) for cell in columns[1:]):
                    warnings.append(f"第 {number} 页表格 {index} 首行疑似数值，未推断表头，需对照原页复核")
                    columns, rows = [f"列{i + 1}" for i in range(len(columns))], block["rows"]
                warnings.append(f"第 {number} 页表格 {index} 的列边界按版式空格推断，合并单元格与折行需对照原页复核")
                for row_number, cells in enumerate(rows, 1):
                    table_row(add, columns, cells, {"page": number, "table_block": index, "row": row_number})
    except PyPdfError:
        raise ServiceError("PARSE_INVALID", "PDF 结构或文本流损坏，请重新导出原文") from None
    warnings.append("PDF 按版式提取文本，双栏阅读顺序需对照原页复核")


def _source_label(location):
    names = {"line": "第 {} 行", "page": "第 {} 页", "paragraph": "第 {} 段", "slide": "第 {} 张幻灯片",
             "table_block": "表格 {}", "row": "第 {} 行", "sheet": "工作表「{}」", "cells": "单元格 {}",
             "json_pointer": "JSON 路径 {}"}
    parts = [template.format(str(location[key] or "/")[:80]) for key, template in names.items() if key in location]
    return " · ".join(parts) or "该分段"


def _warnings(values):
    messages = sorted(set(values))
    if len(messages) > MAX_WARNING_COUNT:
        return messages[:MAX_WARNING_COUNT] + [f"另有 {len(messages) - MAX_WARNING_COUNT} 条提示，请对照原件复核"]
    return messages


def _bytes(value):
    # Match service.packed's spelling, including whitespace. Sorting keys does not
    # change the length. Only one block or chunk is serialized at a time.
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def _budget(size):
    if size > MAX_CHECKPOINT_BYTES:
        raise ServiceError("FILE_LIMIT", "解析或分段结果过大，请拆分文件、减小重叠与父段长度，或增大子段长度")
    return size


def _delimited_lines(text):
    for line in io.StringIO(text, newline=""):
        # A quoted field can double the number of quotes, but even a single
        # physical line larger than this cannot fit within the rendered row cap.
        if len(line) > 2 * MAX_ROW_CHARACTERS + 4:
            raise ServiceError("REVIEW_REQUIRED", "分隔文件的单行过长，请按列拆分并保留主体、周期和单位")
        yield line


def parse(filename, raw):
    suffix = "." + filename.rsplit(".", 1)[-1].lower()
    if suffix not in FORMATS:
        raise ServiceError("FORMAT_UNSUPPORTED", "不支持的文件格式")
    if not isinstance(raw, bytes) or not 1 <= len(raw) <= 10 * 1024 * 1024:
        raise ServiceError("FILE_LIMIT", "原文件须为 1 字节至 10 MiB")
    pieces, warnings, characters = [], [], 0
    size = _bytes({"pieces": [], "warnings": []})

    def add(text, location, fields=None, **extras):
        nonlocal characters, size
        if not text.strip():
            return
        characters += len(text)
        if len(pieces) >= MAX_PIECES or characters > MAX_CHARACTERS:
            raise ServiceError("FILE_LIMIT", "解析内容超过 50000 个文本块或 1000 万字符，请先拆分文件")
        if fields and len(text) > MAX_ROW_CHARACTERS:
            raise ServiceError("REVIEW_REQUIRED", "单行表格内容过长，请先拆分字段并保留周期单位")
        piece = {"original": text, "location": location, "fields": fields or {},
                 **{k: v for k, v in extras.items() if v is not None}}
        size = _budget(size + _bytes(piece) + (2 if pieces else 0))
        pieces.append(piece)

    try:
        if suffix in (".docx", ".xlsx", ".pptx"):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                files = archive.infolist()
                if len(files) > 10000 or sum(part.file_size for part in files) > 50 * 1024 * 1024:
                    raise ServiceError("FILE_LIMIT", "压缩文档展开后超出限制")
                if any(part.flag_bits & 1 for part in files):
                    raise ServiceError("REVIEW_REQUIRED", "加密文档需先解密后导入")
                if suffix == ".pptx":
                    slides(archive, add, warnings)
                elif suffix == ".docx":
                    _word(archive, add, warnings)
                else:
                    spreadsheet(raw, archive, add, warnings)
        elif suffix == ".pdf":
            _pdf(raw, add, warnings)
        else:
            text, encoding = text_decode(raw)
            if encoding != "utf-8-sig":
                warnings.append(f"按 {encoding.upper()} 读取文本，请核对中文、数字及单位")
            if suffix == ".txt":
                for index, line in enumerate(io.StringIO(text, newline=None), 1):
                    add(line.rstrip("\n"), {"line": index})
            elif suffix == ".md":
                markdown(io.StringIO(text, newline=None), add)
            elif suffix in (".html", ".htm"):
                parser = DocumentHTML(add, warnings)
                parser.feed(text)
                parser.close()
            elif suffix in (".csv", ".tsv"):
                label = suffix[1:].upper()
                delimiter = "\t" if suffix == ".tsv" else ","
                reader = csv.reader(_delimited_lines(text), delimiter=delimiter, strict=True)
                columns = headers(next(reader, []), label)
                for values in reader:
                    if values:
                        table_row(add, columns, values, {"row": reader.line_num})
            elif suffix == ".json":
                _json_rows(text, add)
    except IntakeError:
        raise ServiceError("UNSUPPORTED_ENCODING", "请将文本转换为 UTF-8，或使用带 BOM 的 UTF-16 或 GB18030 编码") from None
    except (ValueError, KeyError, IndexError, TypeError, OverflowError, RecursionError, OSError,
            csv.Error, zipfile.BadZipFile, ET.ParseError) as error:
        raise ServiceError("PARSE_INVALID", f"{suffix[1:].upper()} 文件结构无效，请检查内容或重新导出") from error
    if not pieces:
        if suffix == ".pdf":
            raise ServiceError("OCR_REQUIRED", "PDF 没有可提取文本，请先做 OCR 并导入带文本层的版本")
        raise ServiceError("REVIEW_REQUIRED", "没有可提取文本")
    warnings = _warnings(warnings)
    _budget(size + _bytes(warnings) - 2)
    return {"pieces": pieces, "warnings": warnings}


def _fields(values, location, warnings):
    normalized, data_date = {}, None
    for name, raw in values.items():
        key = timing_column(name)
        value = raw.strip() if isinstance(raw, str) else raw
        if key in ROW_DATES or name in ("valid_from", "valid_to"):
            value = calendar_day(value)
        if key in ("date", "data_date", "日期", "数据日期"):
            try:
                data_date = date.fromisoformat(value).isoformat()
            except (TypeError, ValueError):
                warnings.append(f"{_source_label(location)}的日期无法规范，保留原值并从召回中排除")
        normalized[name] = value
    return normalized, data_date


def _redact_fields(value):
    if isinstance(value, str):
        return segment_text(_mask_contacts(value), None)
    if isinstance(value, list):
        return [_redact_fields(item) for item in value]
    if isinstance(value, dict):
        cleaned = {_redact_fields(k): _redact_fields(v) for k, v in value.items()}
        if len(cleaned) != len(value) or "" in cleaned:
            raise ServiceError("REVIEW_REQUIRED", "字段名包含联系方式，移除后无法可靠区分，请先修正字段名")
        return cleaned
    return value


def _slices(original, text, size, options):
    parent_child = options and options["mode"] == "parent_child"
    parents = (segment_spans(original, options["parent_size"], options["parent_separator"], 0)
               if parent_child else [(0, len(text))])
    for start, end in parents:
        parent = segment_text(text[start:end], options) if parent_child else None
        for left, right in segment_spans(original[start:end], size, options["separator"] if options else "",
                                        options["overlap"] if options else min(160, size // 10),
                                        financial=bool(options and options["mode"] in ("financial", "qa"))):
            offset, limit = start + left, start + right
            cleaned = segment_text(text[offset:limit], options)
            if cleaned:
                yield offset, limit, cleaned, parent


def _piece_timing(piece, size, locations, starts):
    """Do not detach the tail of a long disclosure from a date outside its window."""
    rows = list(piece.get("source_timing", ()))
    if piece["fields"] or len(piece["original"]) <= size:
        return rows
    declared = {}
    for name, value, phrase, position in text_time_evidence(piece["original"], piece["location"]):
        if declared.get(name) == value:
            continue
        if len(phrase) > 128:
            raise ServiceError("REVIEW_REQUIRED", "时间声明过长，请核对日期和时区后重新导入")
        offset, source = locations[bisect_right(starts, position)-1] if starts else (0, piece["location"])
        rows.append({"text": phrase, "location": {**source, "extracted_text_offset": position - offset}})
        if name in declared:
            break  # Two conflicting values suffice to exclude the combined evidence.
        declared[name] = value
    return rows


def clean(parsed, chunk_size=1600, segmentation=None):
    options = segment_options(chunk_size, segmentation)
    mode = options["mode"] if options else "general"
    redact = bool(options and options["remove_contacts"])
    chunks, seen, warnings = [], {}, list(parsed["warnings"])
    size = _bytes({"chunks": [], "warnings": []})
    pieces = sections(parsed["pieces"], mode)
    if mode == "qa":
        pieces = question_pairs(pieces)
    elif mode != "general":
        pieces = parent_pieces(pieces)
    for piece in pieces:
        original = piece["original"]
        heading = piece["heading"]
        raw_fields = piece["fields"]
        if mode == "financial" and raw_fields and len(original) > chunk_size:
            heading = row_heading(heading, raw_fields)
        location = piece["location"]
        # Do not merge equal values from unrelated issuers, reports, pages, sheets or tables.
        scope = tuple(location.get(name) for name in ("page", "slide", "sheet", "table_block"))
        fields_id = json.dumps(raw_fields, sort_keys=True, ensure_ascii=False) if raw_fields else ""
        if len(fields_id) > MAX_ROW_CHARACTERS:
            raise ServiceError("REVIEW_REQUIRED", "单行表格内容过长，请先拆分字段并保留周期单位")
        dates = tuple(row["text"] for row in piece.get("source_timing", ()))
        key = (unicodedata.normalize("NFC", original).strip(), fields_id, heading, scope, len(piece.get("source_locations", ())), dates)
        if key in seen:
            for chunk, source_index in seen[key]:
                source = piece["source_locations"][source_index][1] if source_index is not None and "source_locations" in piece else location
                size = _budget(size + _bytes(source) + 2)
                chunk["occurrences"].append(source)
            continue
        seen[key] = []
        source_text = _mask_contacts(original) if redact else original
        heading = segment_text(_mask_contacts(heading) if redact else heading, options)
        if piece.get("qa_title") and len(original) > chunk_size:
            title = segment_text(piece["qa_title"], options)[:200]
            heading = " › ".join(filter(None, (heading, title)))
        if "qa" in piece and "answer" not in piece["qa"]:
            warnings.append(f"{_source_label(location)}的提问没有匹配到相邻回答，仅在分段详情保留")
        fields = _redact_fields(raw_fields) if redact and raw_fields else raw_fields
        normalized, data_date = _fields(fields, location, warnings)
        # The same full row is stored on every slice. Account for these two objects
        # once per row, then replace each pair of empty {} placeholders (4 bytes).
        if fields:
            field_size = len(fields_id.encode("utf-8")) if fields is raw_fields else _bytes(fields)
            field_delta = field_size + (field_size if normalized == fields else _bytes(normalized)) - 4
        validate_time = True
        locations = piece.get("source_locations")
        starts = [offset for offset, _ in locations] if locations else None
        timing = _piece_timing(piece, chunk_size, locations, starts)
        for offset, end, content, parent in _slices(original, source_text, chunk_size, options):
            source, source_offset, source_index = location, 0, None
            first = _NON_BLANK.search(source_text, offset, end).start()
            if starts:
                source_index = bisect_right(starts, first) - 1
                source_offset, source = locations[source_index]
            excerpt = piece.get("verbatim", original) if offset == 0 and end == len(original) else original[offset:end]
            chunk = {"data_date": data_date, "text": content, "original": excerpt, "heading": heading,
                     "normalized_fields": normalized, "fields": fields,
                     "location": {**source, "extracted_text_offset": first - source_offset}, "occurrences": [source]}
            if parent and parent != content:
                chunk["parent_context"] = parent
            if mode == "financial":
                chunk["financial_hints"] = financial_hints(content)
            if "qa" in piece:
                chunk["qa"] = piece["qa"]
                if "answer_start" not in piece or end <= piece["answer_start"]:
                    chunk["question_only"] = True
            if timing:
                chunk["source_timing"] = timing
            # Wide rows repeat their complete fields in each slice. Count this expansion
            # before serializing a potentially much larger SQLite checkpoint.
            added = _bytes({**chunk, "fields": {}, "normalized_fields": {}}) + field_delta if fields else _bytes(chunk)
            size = _budget(size + added + (2 if chunks else 0))
            if len(chunks) >= MAX_PIECES:
                raise ServiceError("FILE_LIMIT", "分段或上下文过多，请拆分文件、减小重叠或增大分段长度")
            if validate_time and not visible_row(row_metadata(chunk), "9999-12-31", None, False):
                warnings.append(f"{_source_label(source)}的时间无效、矛盾或含多条日期，请对照原文修正后再检索")
            validate_time = not fields
            chunks.append(chunk)
            seen[key].append((chunk, source_index))
    if not chunks:
        raise ServiceError("REVIEW_REQUIRED", "清洗后没有有效内容，请调整清洗规则或检查原文")
    warnings = _warnings(warnings)
    _budget(size + _bytes(warnings) - 2)
    return {"chunks": chunks, "warnings": warnings}
