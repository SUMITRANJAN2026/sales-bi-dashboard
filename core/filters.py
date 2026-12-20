"""Filter logic. The UI collects a `Selection`; this module applies it."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core import schema
from core.analysis import DIMENSIONS, Data
from core.prepare import Prepared

MAX_OPTIONS = 2000


@dataclass(frozen=True)
class Selection:
    """Hashable, so it can be a cache key."""
    start: pd.Timestamp | None = None
    end: pd.Timestamp | None = None
    values: tuple[tuple[str, tuple[str, ...]], ...] = ()     # ((column, chosen values), ...)

    @property
    def active(self) -> int:
        return len(self.values) + (self.start is not None)


def available(p: Prepared) -> tuple[list[tuple[str, str]], list[str]]:
    """(business filters as (label, column), other low-cardinality columns worth filtering on)."""
    main = []
    for role in DIMENSIONS:
        col = Data(p.df, p).col(role)
        if col and 2 <= p.df[col].nunique() <= MAX_OPTIONS:
            main.append((schema.ROLE_BY_KEY[role].label, col))
    used = set(p.mapping.values())
    other = [c for c, t in p.types.items()
             if c not in used and t in (schema.CATEGORY, schema.BOOLEAN) and 2 <= p.df[c].nunique() <= 30]
    return main, other[:8]


def options(p: Prepared, col: str) -> list[str]:
    values = p.df[col].dropna()
    numeric = schema.is_number(values)
    return [str(v) for v in sorted(values.unique(), key=(lambda v: v) if numeric else (lambda v: str(v).lower()))]


def date_limits(p: Prepared) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    col = p.mapping.get("date")
    if not col or p.df[col].dropna().empty:
        return None
    return p.df[col].min().normalize(), p.df[col].max().normalize()


def _mask(p: Prepared, sel: Selection) -> pd.Series:
    keep = pd.Series(True, index=p.df.index)
    for col, chosen in sel.values:
        if col in p.df:
            keep &= p.df[col].notna() & p.df[col].astype(str).isin(chosen)
    if sel.start is not None and "date" in p.mapping:
        dates = p.df[p.mapping["date"]]
        keep &= (dates >= sel.start) & (dates < sel.end + pd.Timedelta(days=1))
    return keep


def apply(p: Prepared, sel: Selection) -> Data:
    return Data(p.df[_mask(p, sel)] if sel.active else p.df, p)


def previous_period(p: Prepared, sel: Selection) -> tuple[Data, pd.Timestamp, pd.Timestamp] | None:
    """The equally long period just before the selected dates, when the file fully covers it."""
    limits = date_limits(p)
    if sel.start is None or limits is None:
        return None
    end = sel.start - pd.Timedelta(days=1)
    start = end - (sel.end - sel.start)
    if start < limits[0]:
        return None
    return apply(p, Selection(start, end, sel.values)), start, end


def describe(sel: Selection, p: Prepared) -> str:
    parts = []
    if sel.start is not None:
        parts.append(f"{sel.start:%d %b %Y} to {sel.end:%d %b %Y}")
    for col, chosen in sel.values:
        shown = ", ".join(chosen[:3]) + (f" and {len(chosen) - 3} more" if len(chosen) > 3 else "")
        parts.append(f"{col}: {shown}")
    return "; ".join(parts) or "No filters applied"
