"""Number formatting shared by the UI, the insights and the PDF."""
from __future__ import annotations

import math


def compact(v: float, symbol: str = "") -> str:
    """1234567 -> '1.23M'."""
    if v is None or not math.isfinite(v):
        return "n/a"
    sign, a = ("-" if v < 0 else ""), abs(v)
    for limit, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if a >= limit * 0.9995:
            return f"{sign}{symbol}{a / limit:,.2f}{suffix}"
    return f"{sign}{symbol}{a:,.0f}" if a == int(a) else f"{sign}{symbol}{a:,.2f}"


def full(v: float, symbol: str = "") -> str:
    if v is None or not math.isfinite(v):
        return "n/a"
    body = f"{abs(v):,.0f}" if v == int(v) else f"{abs(v):,.2f}"
    return f"{'-' if v < 0 else ''}{symbol}{body}"


def percent(v: float, digits: int = 1) -> str:
    return "n/a" if v is None or not math.isfinite(v) else f"{v * 100:,.{digits}f}%"


def value(v, kind: str, symbol: str = "") -> str:
    if v is None:
        return "n/a"
    if kind == "text":
        return str(v)
    if kind == "percent":
        return percent(v)
    if kind == "count":
        return f"{v:,.0f}"
    return compact(v, symbol if kind == "money" else "")


def shorten(text: str, limit: int = 34) -> str:
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
