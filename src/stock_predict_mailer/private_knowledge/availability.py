"""Publication metadata and historical visibility shared by retrieval and citation checks."""
from datetime import date, datetime, timezone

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


ROW_DATES = ("date", "data_date", "日期", "数据日期", "available_date", "可用日期")
ROW_TIMES = ("published_at", "发布时间", "available_at", "可用时间")


def row_metadata(chunk):
    """Keep row restrictions separate from publication of the containing file."""
    fields = chunk.get("normalized_fields", chunk.get("fields", {}))
    declarations = {key: fields[key] for key in (*ROW_DATES, *ROW_TIMES) if key in fields}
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
