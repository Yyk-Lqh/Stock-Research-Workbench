"""Publication metadata and historical visibility shared by retrieval and citation checks."""
from datetime import datetime, timezone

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
    return not data_date or (isinstance(data_date, str) and (data_date < as_of if prior_day_only else data_date <= as_of))


def visible_version(meta, as_of: str, cutoff: datetime | None, prior_day_only=False):
    """Return a comparable version key, or None before any ranking or entity expansion."""
    source = meta.get("legacy", meta)
    if not isinstance(source, dict) or not row_available(meta.get("data_date"), as_of, prior_day_only):
        return None
    if cutoff is not None and ("available_at" in source or "published_at" in source):
        try:
            available = timestamp(source["available_at"])
            if not timestamp(source["published_at"]) <= available <= cutoff:
                return None
            return available.astimezone(cutoff.tzinfo).replace(tzinfo=None).isoformat(timespec="microseconds")
        except (KeyError, TypeError, ValueError, OverflowError):
            return None
    available = meta.get("available_date")
    document = meta.get("document_date") or ""
    if not isinstance(available, str) or not available or not isinstance(document, str):
        return None
    latest = max(available, document)
    if latest > as_of or (prior_day_only and latest == as_of):
        return None
    return available
