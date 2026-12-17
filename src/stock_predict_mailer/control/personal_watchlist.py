"""Explicit ordinary-mode watchlists, separate from conversation memory."""
import re

from ..agent_service.contracts import ServiceError

LIMIT = 100


def canonical_symbol(value):
    if isinstance(value, str) and value.isascii():
        code = value.strip().upper()
        if match := re.fullmatch(r"(SH|SZ|BJ)([0-9]{6})", code):
            return f"{match[2]}.{match[1]}"
        if re.fullmatch(r"[0-9]{6}[.](SH|SZ|BJ)", code):
            return code
    return None


def change(memory, owner, update=None):
    key = f"watchlist:standard:{owner}"
    if update is not None:
        if set(update) != {"revision", "action", "symbol"} or update["action"] not in ("add", "remove"):
            raise ServiceError("INVALID_INPUT", "请选择添加或移除一只自选股，并提供清单版本")
        if type(update["revision"]) is not int or update["revision"] < 0:
            raise ServiceError("INVALID_INPUT", "自选股清单版本无效")
        symbol = canonical_symbol(update["symbol"])
        if not symbol:
            raise ServiceError("INVALID_INPUT", "请填写六位证券代码和市场，例如 600519.SH、000001.SZ 或 830001.BJ")

    connection = memory.store.db if update is not None else memory.store.history_reader
    with connection() as con:
        if update is not None:
            con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT body FROM state WHERE id=?", (key,)).fetchone()
        saved = memory.open(row[0].encode()) if row else {"revision": 0, "symbols": []}
        if update is not None:
            if update["revision"] != saved["revision"]:
                raise ServiceError("MEMORY_CONFLICT", "自选股已在其他窗口更新，请刷新清单后重试")
            symbols = saved["symbols"]
            add = update["action"] == "add"
            if add != (symbol in symbols):
                if add:
                    if len(symbols) >= LIMIT:
                        raise ServiceError("INVALID_INPUT", f"自选股最多 {LIMIT} 只，请先移除不再关注的证券")
                    symbols.append(symbol)
                else:
                    symbols.remove(symbol)
                # Keep the revision even if the final symbol is removed.
                saved["revision"] += 1
                con.execute("INSERT INTO state(id,body) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body",
                            (key, memory.seal(saved).decode()))
        return {**saved, "limit": LIMIT}
