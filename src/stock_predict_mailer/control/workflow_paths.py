"""Limited JSON property and array lookups for mapped tool arguments."""
import re

KEY = re.compile(r"[A-Za-z_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff-]{0,63}")
INDEX = re.compile(r"\[(0|[1-9][0-9]{0,3})\]")
CREDENTIAL_KEYS = {"apikey", "authorization", "cookie", "setcookie", "password", "secret",
                   "clientsecret", "token", "accesstoken", "refreshtoken", "privatekey"}
MISSING = object()


def sensitive(key):
    return re.sub(r"[^a-z]", "", key.lower()) in CREDENTIAL_KEYS


def allowed(key):
    return bool(KEY.fullmatch(key) and key not in ("constructor", "__proto__", "prototype") and not sensitive(key))


def parse(path):
    if not isinstance(path, str) or not 1 <= len(path) <= 200:
        raise ValueError("字段路径须为 1 至 200 个字符")
    parts = []
    offset = 0
    while offset < len(path):
        if len(parts) >= 8:
            raise ValueError("字段路径最多 8 层")
        index = INDEX.match(path, offset)
        if index:
            parts.append(int(index[1]))
            offset = index.end()
            continue
        if offset and path[offset] != ".":
            raise ValueError("字段之间请用点分隔，数组索引为 0 至 9999")
        field = KEY.match(path, offset + int(bool(offset)))
        if not field or not allowed(field[0]):
            raise ValueError("字段名无效或受保护，请使用 facts[0].id 形式的路径")
        parts.append(field[0])
        offset = field.end()
    return parts


def check_root(kind, path):
    return kind == "any" or kind == ("list" if path.startswith("[") else "object")


def read(value, path):
    for part in parse(path):
        if isinstance(part, int):
            if not isinstance(value, list):
                raise ValueError("路径需要数组")
            if part >= len(value):
                return MISSING
        else:
            if not isinstance(value, dict):
                raise ValueError("路径需要对象")
            if part not in value:
                return MISSING
        value = value[part]
    return value


def outline(schema):
    """Use index zero as a placeholder for homogeneous array items."""
    result = []

    def visit(item, path, depth):
        if len(path) > 200 or depth > 8 or len(result) >= 64 or not isinstance(item, dict):
            return
        if path:
            raw = item.get("type", [])
            types = [raw] if isinstance(raw, str) else raw
            result.append({"path": path, "types": [kind for kind in types if kind in (
                "object", "array", "number", "integer", "string", "boolean", "null")] if isinstance(types, list) else []})
        for key, child in item.get("properties", {}).items():
            if len(result) >= 64:
                break
            if allowed(key):
                visit(child, path + "." + key if path else key, depth + 1)
        if "items" in item:
            visit(item["items"], path + "[0]", depth + 1)

    visit(schema, "", 0)
    return result


def declared(paths, path):
    canonical = INDEX.sub("[0]", path)
    return next((row["types"] for row in paths if row["path"] == canonical), [])
