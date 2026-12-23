"""Publication metadata and historical visibility shared by retrieval and citation checks."""
import json
import re
import unicodedata
from datetime import date, datetime, timezone
from itertools import chain

from ..agent_service.contracts import ServiceError
from ..core import timestamp


def publication_metadata(data):
    if "published_at" not in data and "available_at" not in data:
        return data
    result = dict(data)
    try:
        for stamp, day in (("published_at", "document_date"), ("available_at", "available_date")):
            value = timestamp(data[stamp])
            local_day = value.date().isoformat()
            if day in data and data[day] != local_day:
                raise ValueError
            result[stamp] = value.isoformat()
            result[day] = local_day
        if timestamp(result["available_at"]).astimezone(timezone.utc) < timestamp(result["published_at"]).astimezone(timezone.utc):
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ServiceError("INVALID_INPUT", "发布时间与可用时间须成对填写、包含时区且符合各自日期，可用时间不得早于发布") from None
    return result


def row_available(data_date, as_of, prior_day_only):
    if data_date is None:
        return True
    try:
        value = date.fromisoformat(data_date).isoformat()
    except (TypeError, ValueError):
        return False
    return value < as_of if prior_day_only else value <= as_of


ROW_DATES = ("date", "data_date", "日期", "数据日期", "available_date", "可用日期", "published_date")
ROW_TIMES = ("published_at", "发布时间", "available_at", "可用时间")
_COLUMNS = {key.replace("_", ""): key for key in (*ROW_DATES, *ROW_TIMES)}
_COLUMNS["publicationdate"] = "published_date"
_PREFIX = r"(?:(?:本?报告|本?公告|资料|实际)(?:的)?)?"
_TIME_COLUMN = re.compile(_PREFIX + r"(披露|发布|公告|可用)(日期|日|时间)")
_CALENDAR = re.compile(r"(\d{4})\s*([-/.])\s*(\d{1,2})\s*\2\s*(\d{1,2})")
_CHINESE_DAY = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")
# Do not normalize the surrounding prose. A hint's offsets must still index the original text.
_YEAR = re.compile(r"\d{4}")
_CALENDAR_TEXT = (r"\d{4}[^\S\r\n]*[-/年.．／－][^\S\r\n]*\d{1,2}[^\S\r\n]*"
                  r"[-/月.．／－][^\S\r\n]*\d{1,2}(?:[^\S\r\n]*日)?")
_DAY = rf"(?:{_CALENDAR_TEXT}|\d{{8}})"
_CLOCK = (r"\d{1,2}[:：]\d\d(?:[:：]\d\d)?(?:[.,．，]\d+)?"
          r"(?:[^\S\r\n]*(?:[ZＺ]|[-+－＋]\d\d[:：]?\d\d))?")
_EXACT = re.compile(rf"({_DAY})(?:T|[^\S\r\n]+)({_CLOCK})")
_END = rf"(?:(?:[TＴ]|[^\S\r\n]+){_CLOCK})?(?!\d)"
STAMP = rf"(?<!\d){_CALENDAR_TEXT}{_END}"
_UNLABELLED = re.compile(STAMP)
_EXPLICIT = rf"(?<!\d){_DAY}{_END}"
_ROW_STAMP = re.compile(_EXPLICIT)
_ACTUAL = r"(?<!拟)(?<!预计)(?<!预约)(?<!计划)(?<!预定)" + _PREFIX
_SEPARATOR = r"[^\S\r\n]*(?:[为是][^\S\r\n]*)?(?:[:：][^\S\r\n]*)?"
_PUBLISHED = _ACTUAL + r"(?:披露|发布|公告)(?:日期|时间|日)" + _SEPARATOR
_AVAILABLE = _ACTUAL + r"可用(?:日期|时间|日)" + _SEPARATOR
# A date before a release verb must be a complete statement, never an issuer's plan
# or a reference to a third-party report.
_AFTER = (r"(?:^|(?<=[，,；;。]))[^\S\r\n]*(?:(?:本(?:报告|公告|资料|文件))?(?:已)?于[^\S\r\n]*)?"
          + _EXPLICIT + r"[^\S\r\n]*(?:正式|对外)?(?:披露|发布)(?=[。.,，；;\s]|$)")
PUBLICATION = rf"(?:{_PUBLISHED}{_EXPLICIT}|{_AFTER})"
_MACHINE = r"(?:available|published)_(?:date|at)[^\S\r\n]*[:：][^\S\r\n]*"
_LABEL = re.compile(rf"(?:{_PUBLISHED}|{_AVAILABLE}|{_MACHINE})", re.I)
_PLANNED = re.compile(r"(?:拟|预计|预约|计划|预定)\s*$")
DECLARATION = re.compile(rf"(?:{PUBLICATION}|(?:{_AVAILABLE}|{_MACHINE}){_EXPLICIT})", re.I)
_OTHER_PERIOD = re.compile(r"报告期|(?:拟|预计|预约|计划|预定)\s*(?:发布|披露|公告|可用)")
_UNTITLED = re.compile(r"(?:未命名)?列\d+")
_HTML_CELL = re.compile(r"<t[dh](?:\s|>)", re.I)


def timing_column(name):
    """Recognize the declaration, without changing the original header shown in a citation."""
    if not isinstance(name, str):
        return None
    if name in ROW_DATES or name in ROW_TIMES:
        return name
    key = re.sub(r"[\s_\-\u200b\ufeff]", "", unicodedata.normalize("NFKC", name)).casefold()
    if match := _TIME_COLUMN.fullmatch(key):
        if match[1] == "可用":
            return "可用时间" if match[2] == "时间" else "可用日期"
        return "发布时间" if match[2] == "时间" else "published_date"
    return _COLUMNS.get(key)


def calendar_day(raw):
    """Convert only a complete calendar date. Never truncate a time or guess its zone."""
    if not isinstance(raw, str):
        return raw
    value = unicodedata.normalize("NFKC", raw).strip()
    try:
        if re.fullmatch(r"\d{8}", value):
            return date.fromisoformat(value).isoformat()
        if part := _CALENDAR.fullmatch(value):
            return date(*map(int, part.group(1, 3, 4))).isoformat()
        if part := _CHINESE_DAY.fullmatch(value):
            return date(*map(int, part.groups())).isoformat()
    except ValueError:
        pass
    return raw


def _time_value(raw):
    if isinstance(raw, str) and (parts := _EXACT.fullmatch(unicodedata.normalize("NFKC", raw).strip())):
        day = calendar_day(parts[1])
        clock = "".join(parts[2].split())
        if clock[1] == ":":
            clock = "0" + clock
        return f"{day}T{clock}"
    return raw


def _declared_times(value, columns=None):
    # A JSON object may wrap rows. If their constraints disagree, the combined evidence
    # cannot be safely attributed to a single point in time.
    if isinstance(value, list):
        for item in value:
            yield from _declared_times(item, columns)
    elif isinstance(value, dict):
        for field, entry in value.items():
            if columns is not None and field in columns:
                key = columns[field]
            else:
                key = timing_column(field)
                if columns is not None and len(columns) < 512:
                    columns[field] = key
            if key:
                yield key, calendar_day(entry) if key in ROW_DATES else _time_value(entry)
            elif (isinstance(entry, str) and isinstance(field, str) and _UNTITLED.fullmatch(field)
                  and _UNLABELLED.fullmatch(entry.strip())):
                if ":" in entry or "：" in entry:
                    yield "available_at", _time_value(entry)
                else:
                    yield "available_date", calendar_day(entry)
            elif isinstance(entry, (dict, list)):
                yield from _declared_times(entry, columns)


def is_stamp_part(text):
    if not text or len(text) > 128:
        return False
    if text[0].isdigit():
        return bool(_ROW_STAMP.fullmatch(text.rstrip("。")))
    return text.endswith(("日", "日期", "时间", "：", ":", "为", "是")) and bool(_LABEL.fullmatch(text))


def split_stamp(label, value):
    """Recognize only an isolated release label and one complete value on its next line."""
    return bool(len(label) <= 128 and len(value) <= 128 and _LABEL.fullmatch(label.strip()) and
                _ROW_STAMP.fullmatch(value.strip().rstrip("。")))


def text_time_evidence(value, location, *, declaration=False):
    """Return exact declarations and source offsets, including pre-upgrade flat tables."""
    if not isinstance(value, str) or not _YEAR.search(value):
        return
    if declaration and "\n" in value:
        parts = value.splitlines()
        if len(parts) == 2 and split_stamp(*parts):
            # Only the metadata read path recombines this pair. Stored text and positions are unchanged.
            value = " ".join(parts)
    offset = 0
    for line in value.splitlines(keepends=True):
        base, offset = offset, offset + len(line)
        table = "table_block" in location or "|" in line or "\t" in line or _HTML_CELL.search(line)
        labels = {}
        for marked in DECLARATION.finditer(line):
            if _PLANNED.search(line, 0, marked.start()):
                continue
            stamp = _ROW_STAMP.search(line, marked.start(), marked.end())
            labels[stamp.start()] = marked
        if not table and not labels and not declaration:
            if "line" not in location or len(line) > 240 or re.search(r"[，。；！？]", line):
                continue
            if not _ROW_STAMP.match(line.strip()) and (
                    _OTHER_PERIOD.search(line) or not any(_ROW_STAMP.fullmatch(word) for word in line.split())):
                continue
        for match in _ROW_STAMP.finditer(line):
            raw = match.group()
            label = labels.get(match.start())
            # Bare eight-digit numbers can be money, reference codes or quantities.
            if not label and re.match(r"\d{8}", raw):
                continue
            if labels and not table and not label:
                continue
            published = label and "可用" not in label[0] and not label[0].casefold().startswith("available")
            start = label.start() if label else match.start()
            phrase = label[0] if label else raw
            if ":" in raw or "：" in raw:
                yield "published_at" if published else "available_at", _time_value(raw), phrase, base + start
            else:
                yield "published_date" if published else "available_date", calendar_day(raw), phrase, base + start


def _text_row_times(chunk, *, declaration=False):
    # Early JSON imports kept nested-array rows as a serialized string only.
    if "json_pointer" in chunk.get("location", {}):
        raw = chunk.get("original", chunk.get("text", ""))
        if isinstance(raw, str) and raw.lstrip().startswith("["):
            try:
                yield from _declared_times(json.loads(raw))
            except (ValueError, RecursionError):
                yield "available_date", None
    # A legacy Markdown parent can contain multiple rows. Check each date, not only
    # the part that matched the query, before exposing that parent to the model.
    for key in ("text", "parent_context", "original"):
        if key == "original" and chunk.get(key) == chunk.get("text"):
            continue
        for name, value, _, _ in text_time_evidence(chunk.get(key), chunk.get("location", {}), declaration=declaration):
            yield name, value


def row_metadata(chunk, *, columns=None):
    """Keep row restrictions separate from publication of the containing file."""
    fields = chunk.get("normalized_fields") or chunk.get("fields", {})
    declarations = {}
    source = _declared_times(fields, columns) if fields else _text_row_times(chunk)
    filing = (pair for record in chunk.get("source_timing", ()) for pair in _text_row_times(record, declaration=True))
    for key, value in chain(source, filing):
        if key in declarations and declarations[key] != value:
            declarations = {"available_date": None}
            break
        declarations[key] = value
    result = {"data_date": chunk.get("data_date")}
    if declarations:
        result["row_timing"] = declarations
    return result


def visible_row(meta, as_of, cutoff, prior_day_only):
    fields = meta.get("row_timing", {})
    if not isinstance(fields, dict):
        return False
    # A precise document timestamp cannot establish availability of an individual table row.
    # A precise availability declaration on that row can, once checked against the cutoff.
    date_only = prior_day_only and not (cutoff is not None and ("available_at" in fields or "可用时间" in fields))
    if not row_available(meta.get("data_date"), as_of, date_only):
        return False
    dates = {}
    try:
        for key, raw in fields.items():
            if key in ROW_TIMES:
                value = timestamp(raw)
                name = "published" if key in ("published_at", "发布时间") else "available"
                if name in dates and dates[name] != value:
                    return False
                dates[name] = value
                if cutoff is not None:
                    if value > cutoff:
                        return False
                elif not row_available(value.date().isoformat(), as_of, prior_day_only):
                    return False
            elif key not in ROW_DATES or raw is None or not row_available(raw, as_of, date_only):
                return False
    except (TypeError, ValueError, OverflowError):
        return False
    available = dates.get("available")
    published = dates.get("published")
    if published is not None and "published_date" in fields and fields["published_date"] != published.date().isoformat():
        return False
    if available is None:
        return True
    if any(fields[k] != available.date().isoformat() for k in ("available_date", "可用日期") if k in fields):
        return False
    return "published" not in dates or dates["published"] <= available


def visible_version(meta, as_of: str, cutoff: datetime | None, prior_day_only=False):
    """Return a comparable version key, or None before any ranking or entity expansion."""
    if not isinstance(meta, dict) or type(prior_day_only) is not bool:
        return None
    source = meta.get("legacy", meta)
    if not isinstance(source, dict) or not visible_row(meta, as_of, cutoff, prior_day_only):
        return None
    # A later human edit cannot be evidence for the period before that edit. This
    # extra lower bound does not change ordering by the original availability.
    if "revised_at" in meta:
        try:
            amended = timestamp(meta["revised_at"]).astimezone(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            return None
        if cutoff is not None:
            if amended > cutoff:
                return None
        elif not row_available(amended.date().isoformat(), as_of, prior_day_only):
            return None
    precise = None
    origin = meta.get("origin", {})
    snapshot = isinstance(origin, dict) and "fetched_at" in origin and "published_at" not in source and "available_at" not in source
    if snapshot or "available_at" in source or "published_at" in source:
        try:
            if snapshot:
                # Confirmed source imports record observation time, not publication of the original page.
                precise = timestamp(origin["fetched_at"])
                if meta.get("available_date") != precise.date().isoformat() or not row_available(meta.get("document_date"), as_of, prior_day_only):
                    return None
            else:
                precise = timestamp(source["available_at"])
                published = timestamp(source["published_at"])
                if published > precise:
                    return None
                if "legacy" not in meta and (meta.get("available_date", precise.date().isoformat()) != precise.date().isoformat()
                                             or meta.get("document_date", published.date().isoformat()) != published.date().isoformat()):
                    return None
            if cutoff is not None:
                if precise > cutoff:
                    return None
                return precise.astimezone(cutoff.tzinfo).replace(tzinfo=None).isoformat(timespec="microseconds")
            precise = precise.astimezone(timezone.utc).replace(tzinfo=None).isoformat(timespec="microseconds")
        except (KeyError, TypeError, ValueError, OverflowError):
            return None
    available = meta.get("available_date")
    if available is None or not row_available(available, as_of, prior_day_only):
        return None
    if not row_available(meta.get("document_date"), as_of, prior_day_only):
        return None
    # A day-only query still orders precise intraday revisions by actual availability.
    return precise or available
