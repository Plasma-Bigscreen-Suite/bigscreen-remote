"""Writes TOML, for the shapes a config file uses. The standard library only reads it."""

import json
import math
import re
from collections.abc import Mapping
from typing import Any

_BARE_KEY = re.compile(r"[A-Za-z0-9_-]+")


def dumps(data: Mapping[str, Any], *, inline_depth: int | None = None) -> str:
    """`data` as TOML text. Tables become `[headers]`; a table inside a list, or `inline_depth`
    or more levels down, is written inline. Raises TypeError for a value TOML cannot hold."""
    blocks: list[str] = []
    _table(data, (), blocks, inline_depth)
    return "\n".join(blocks)


def _table(table: Mapping[str, Any], path: tuple[str, ...], blocks: list[str], inline: int | None) -> None:
    nested = inline is None or len(path) + 1 < inline
    lines, tables = [], []
    for key, value in table.items():
        if isinstance(value, Mapping) and nested:
            tables.append((key, value))
        else:
            lines.append(f"{_key(key)} = {_value(value)}\n")
    if path and (lines or not tables):
        lines.insert(0, f"[{'.'.join(_key(part) for part in path)}]\n")
    if lines:
        blocks.append("".join(lines))
    for key, value in tables:
        _table(value, (*path, key), blocks, inline)


def _key(key: Any) -> str:
    if not isinstance(key, str):
        raise TypeError(f"a TOML key must be text, not {type(key).__name__}")
    return key if _BARE_KEY.fullmatch(key) else _text(key)


def _text(text: str) -> str:
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007f")


def _value(value: Any) -> str:
    if isinstance(value, str):
        return _text(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and math.isfinite(value):
        return repr(value)
    if isinstance(value, list | tuple):
        return "[" + ", ".join(_value(item) for item in value) + "]"
    if isinstance(value, Mapping):
        if not value:
            return "{}"
        return "{ " + ", ".join(f"{_key(key)} = {_value(item)}" for key, item in value.items()) + " }"
    raise TypeError(f"TOML cannot hold {value!r}")
