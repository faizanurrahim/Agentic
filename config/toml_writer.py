import datetime
import json
import math
import re
from typing import Any, Dict, List, Tuple

from config.errors import AgenticConfigError


_BARE_KEY = re.compile(r"^[A-Za-z0-9_-]+$")


def _format_key(key: str) -> str:
    if not isinstance(key, str):
        raise AgenticConfigError("TOML table keys must be strings.")
    if _BARE_KEY.fullmatch(key):
        return key
    return json.dumps(key, ensure_ascii=False)


def _format_value(value: Any) -> str:
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "nan"
        if math.isinf(value):
            return "-inf" if value < 0 else "inf"
        return repr(value)
    if isinstance(value, (datetime.datetime, datetime.date, datetime.time)):
        return value.isoformat()
    if isinstance(value, list):
        return "[" + ", ".join(_format_value(item) for item in value) + "]"
    if isinstance(value, dict):
        fields = (
            f"{_format_key(key)} = {_format_value(item)}"
            for key, item in value.items()
        )
        return "{ " + ", ".join(fields) + " }"
    raise AgenticConfigError(
        f"Cannot serialize value of type {type(value).__name__} to TOML."
    )


def dumps_toml(data: Dict[str, Any]) -> str:
    if not isinstance(data, dict):
        raise AgenticConfigError("TOML output must be a table.")

    lines: List[str] = []

    def write_table(path: Tuple[str, ...], table: Dict[str, Any]) -> None:
        if path:
            if lines and lines[-1] != "":
                lines.append("")
            section = ".".join(_format_key(part) for part in path)
            lines.append(f"[{section}]")

        child_tables = []
        for key, value in table.items():
            formatted_key = _format_key(key)
            if isinstance(value, dict):
                child_tables.append((key, value))
            else:
                lines.append(f"{formatted_key} = {_format_value(value)}")

        for key, child in child_tables:
            write_table(path + (key,), child)

    write_table((), data)
    return "\n".join(lines).rstrip() + "\n"
