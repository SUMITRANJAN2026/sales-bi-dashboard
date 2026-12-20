"""Turn a raw table into an analysis-ready copy.

The raw DataFrame is never modified. Every step is recorded in `Prepared.steps` and can be switched off.
"""
from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from core import schema

MISSING_TOKENS = {"", "n/a", "#n/a", "nan", "null", "none", "-", "--", "?", "nil", "#value!", "#ref!", "#div/0!"}
_NA_IS_A_PLACE = {"region", "territory", "market", "zone", "continent", "area", "country"}
CURRENCY_SYMBOLS = "₹$€£¥"
_CURRENCY = re.compile(rf"(?i)[{CURRENCY_SYMBOLS}]|\b(?:rs\.?|inr|usd|eur|gbp|aed|cad|aud)(?=[\s\d-]|$)")
_EURO_NUMBER = re.compile(r"^-?\d{1,3}(\.\d{3})*,\d{1,2}$")
_DATE_LIKE = re.compile(
    r"^\s*(?:\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}|\d{4}[-/]\d{1,2}\s*$|"
    r"(?:\d|[a-z]{3,9}[\s,]+)?.{0,4}\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b[\s,./-]*\d)", re.I)
_DMY = re.compile(r"^\s*(\d{1,2})[-/.](\d{1,2})[-/.]\d{2,4}")
_MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


@dataclass(frozen=True)
class CleanOptions:
    convert_types: bool = True
    trim_text: bool = True
    drop_empty: bool = True
    drop_duplicates: bool = False
    drop_missing_key: bool = False
    fill_missing_labels: bool = False
    date_order: str = "auto"          # auto | day | month
    discount_unit: str = "auto"       # auto | fraction | percent | amount


@dataclass
class Step:
    name: str
    detail: str
    affected: int


@dataclass
class Prepared:
    df: pd.DataFrame
    mapping: dict[str, str] = field(default_factory=dict)        # role -> column
    confidence: dict[str, float] = field(default_factory=dict)
    types: dict[str, str] = field(default_factory=dict)
    steps: list[Step] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    derived: dict[str, str] = field(default_factory=dict)        # role -> formula
    discount_unit: str = "auto"
    currency: str = ""


# ---------- type conversion ----------

def _is_text(s: pd.Series) -> bool:
    return pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s)


def parse_numbers(s: pd.Series) -> pd.Series:
    """Parse '₹1,23,456.50', '(250)', '12%' and '1.234,56'; unreadable values become NaN."""
    codes, uniq = pd.factorize(s.astype("string"))
    t = pd.Series(uniq, dtype="string").str.strip()
    t = t.str.replace(_CURRENCY, "", regex=True).str.replace(r"[\s\u00a0%]", "", regex=True)
    t = t.str.replace(r"^\((.*)\)$", r"-\1", regex=True)
    present = t.dropna()
    if len(present) and present.str.match(_EURO_NUMBER).mean() > 0.5:
        t = t.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    else:
        t = t.str.replace(",", "", regex=False)
    values = pd.to_numeric(t, errors="coerce").astype("Float64").to_numpy(dtype="float64", na_value=np.nan)
    return pd.Series(np.append(values, np.nan)[codes], index=s.index)


def _day_first(values: pd.Series, order: str) -> tuple[bool, bool]:
    """Return (day_first, ambiguous) for d/m/y-style text."""
    if order in ("day", "month"):
        return order == "day", False
    parts = values.str.extract(_DMY).dropna().astype(int)
    if parts.empty:
        return False, False
    if (parts[0] > 12).any():
        return True, False
    return False, not (parts[1] > 12).any()


def parse_dates(s: pd.Series, order: str = "auto") -> tuple[pd.Series, bool]:
    """Parse text to timestamps through its unique values (fast, because dates repeat)."""
    text = s.astype("string").str.strip()
    uniq = pd.Series(text.dropna().unique(), dtype="string")
    day_first, ambiguous = _day_first(uniq, order)
    iso = uniq.str.match(r"^\d{4}").astype(bool)       # ISO dates ignore the day-first setting
    parsed = pd.Series(pd.NaT, index=uniq.index, dtype="datetime64[ns]")
    for mask, flag in ((iso, False), (~iso, day_first)):
        if mask.any():
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                got = pd.to_datetime(uniq[mask], format="mixed", dayfirst=flag, errors="coerce", utc=True)
            parsed[mask] = got.dt.tz_localize(None).astype("datetime64[ns]")
    codes = pd.Index(uniq).get_indexer(pd.Index(text.fillna("\0")))
    values = np.where(codes >= 0, parsed.to_numpy()[codes], np.datetime64("NaT", "ns"))
    return pd.Series(values, index=s.index, dtype="datetime64[ns]"), ambiguous


def _numeric_dates(s: pd.Series) -> pd.Series | None:
    """Excel serial numbers (45292) or compact dates (20240131)."""
    v = s.dropna()
    if v.empty or not (v % 1 == 0).all():
        return None
    if v.between(19000101, 21001231).all():
        out = pd.to_datetime(s.astype("Int64").astype("string"), format="%Y%m%d", errors="coerce")
    elif v.between(20000, 80000).all():
        out = pd.to_datetime(s, unit="D", origin="1899-12-30", errors="coerce")
    else:
        return None
    return out.astype("datetime64[ns]") if out.notna().sum() >= 0.8 * len(v) else None


def _dateish_name(name: str) -> bool:
    w = schema.words(name)
    return bool(set(w) & {"date", "datetime", "timestamp"}) or "".join(w).endswith("date")


def _convert(df: pd.DataFrame, opt: CleanOptions, out: Prepared) -> None:
    for c in df.columns:
        s = df[c]
        if schema.is_date(s):
            df[c] = (s.dt.tz_localize(None) if getattr(s.dt, "tz", None) else s).astype("datetime64[ns]")
            continue
        if not _is_text(s):
            dates = _numeric_dates(s) if schema.is_number(s) and _dateish_name(c) else None
            if dates is not None:
                df[c] = dates
                out.steps.append(Step("Converted to date", f"'{c}' held numeric dates", int(dates.notna().sum())))
            continue
        present = s.dropna()
        if present.empty:
            continue
        kind, values, ambiguous = None, None, False
        if present.astype("string").head(500).str.match(_DATE_LIKE).mean() >= 0.8:
            values, ambiguous = parse_dates(s, opt.date_order)
            kind = "date" if values.notna().sum() >= 0.8 * len(present) else None
        if kind is None and not schema.looks_like_identifier(c):     # IDs stay text, so leading zeros survive
            values = parse_numbers(s)
            kind = "number" if values.notna().sum() >= 0.9 * len(present) else None
        if kind is None:
            # Mixed Python types in one column break grouping and display
            df[c] = s.astype("string").astype(object).where(s.notna(), np.nan)
            continue
        ok = int(values.notna().sum())
        lost = len(present) - ok
        df[c] = values
        out.steps.append(Step(f"Converted to {kind}", f"'{c}' was read from text"
                              + (f"; {lost:,} unreadable value(s) became missing" if lost else ""), ok))
        if ambiguous:
            out.notes.append(
                f"Dates in '{c}' could be day/month or month/day. They were read as month/day. "
                "If that is wrong, change 'Date order' on the Upload Dataset page.")


def detect_currency(raw: pd.DataFrame) -> str:
    """Currency symbol found in the headers or values; empty when the file does not say."""
    codes = {"inr": "₹", "rs": "₹", "usd": "$", "eur": "€", "gbp": "£"}
    for c in raw.columns:
        for sym in CURRENCY_SYMBOLS:
            if sym in str(c):
                return sym
        for w in re.split(r"[^a-z]+", str(c).lower()):
            if w in codes:
                return codes[w]
    for c in raw.columns:
        if _is_text(raw[c]):
            for v in raw[c].dropna().head(20).astype(str):
                found = re.match(rf"^\s*[-(]?\s*([{CURRENCY_SYMBOLS}])\s*-?\d", v)
                if found:
                    return found.group(1)
    return ""


# ---------- calculated fields ----------

def _guess_discount_unit(s: pd.Series, name: str) -> str:
    v, w = s.dropna().abs(), set(schema.words(name))
    if v.empty or v.max() <= 1:
        return "fraction"
    if w & {"amount", "amt", "value", "total"}:
        return "amount"
    if v.max() <= 100 and (w & {"%", "pct", "percent", "percentage", "rate"} or v.nunique() <= 25):
        return "percent"
    return "amount"


def discount_rate(p: Prepared, df: pd.DataFrame) -> pd.Series | None:
    """Discount as a fraction of the pre-discount value, whatever unit the file uses."""
    col = p.mapping.get("discount")
    if col is None:
        return None
    d = df[col].astype(float)
    if p.discount_unit != "amount":
        return d / (100 if p.discount_unit == "percent" else 1)
    if "revenue" not in p.mapping:
        return None
    gross = df[p.mapping["revenue"]] + d
    return d / gross.where(gross > 0)


def _add(out: Prepared, role: str, name: str, values: pd.Series, formula: str) -> None:
    while name in out.df.columns:
        name += " *"
    out.df[name] = values
    out.mapping[role], out.derived[role] = name, formula
    out.types[name] = schema.DATE if role == "date" else schema.NUMERIC
    out.steps.append(Step("Added calculated column", f"'{name}' = {formula}", int(values.notna().sum())))


def _month_number(v) -> float:
    text = str(v).strip().lower()
    if text[:3] in _MONTHS:
        return _MONTHS[text[:3]]
    n = pd.to_numeric(text, errors="coerce")
    return float(n) if pd.notna(n) and 1 <= n <= 12 else np.nan


def _derive(out: Prepared, blocked: set[str]) -> None:
    """Fill in roles that can be worked out from others, unless the user set them to 'not available'."""
    m, df = out.mapping, out.df
    if "date" not in m and "date" not in blocked and "year" in m and "month" in m:
        year = pd.to_numeric(df[m["year"]], errors="coerce")
        month = df[m["month"]].map(_month_number).astype(float)
        ok = year.between(1900, 2100) & month.notna()
        if ok.any():
            values = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
            values[ok] = pd.to_datetime(dict(year=year[ok].astype(int), month=month[ok].astype(int), day=1))
            _add(out, "date", "Date (calculated)", values, f"first day of '{m['month']}' in '{m['year']}'")
            out.notes.append("This file has no full date column, so dates were built from year and month. "
                             "Daily and weekday charts are not meaningful here.")
    if "discount" in m and out.discount_unit == "auto":
        out.discount_unit = _guess_discount_unit(df[m["discount"]], m["discount"])
    if "revenue" not in m and "revenue" not in blocked and "quantity" in m and "unit_price" in m:
        value = df[m["quantity"]] * df[m["unit_price"]]
        formula = f"'{m['quantity']}' × '{m['unit_price']}'"
        if "discount" in m:
            d = df[m["discount"]].fillna(0)
            if out.discount_unit == "amount":
                value, formula = value - d, formula + f" − '{m['discount']}'"
            else:
                value = value * (1 - d / (100 if out.discount_unit == "percent" else 1))
                formula += f" × (1 − '{m['discount']}')"
        _add(out, "revenue", "Revenue (calculated)", value, formula)
    if "profit" not in m and "profit" not in blocked and "revenue" in m:
        rev = df[m["revenue"]]
        if "cost" in m:
            _add(out, "profit", "Profit (calculated)", rev - df[m["cost"]], f"'{m['revenue']}' − '{m['cost']}'")
        elif "unit_cost" in m and "quantity" in m:
            _add(out, "profit", "Profit (calculated)", rev - df[m["unit_cost"]] * df[m["quantity"]],
                 f"'{m['revenue']}' − '{m['unit_cost']}' × '{m['quantity']}'")


# ---------- pipeline ----------

def _clean_text(df: pd.DataFrame, out: Prepared) -> None:
    trimmed = blanked = 0
    for c in df.columns:
        if not _is_text(df[c]):
            continue
        # Work on distinct values, then map back: labels repeat many times in large files
        codes, uniq = pd.factorize(df[c].astype(object))
        s = pd.Series(uniq, dtype=object)
        counts = pd.Series(np.bincount(codes[codes >= 0], minlength=len(uniq)))
        is_str = s.map(lambda v: isinstance(v, str)).astype(bool)
        if not is_str.any():
            continue
        text = s[is_str].astype(str)
        clean = text.str.strip()
        tokens = MISSING_TOKENS | (set() if set(schema.words(c)) & _NA_IS_A_PLACE else {"na"})
        blank = clean.str.lower().isin(tokens)
        changed = (clean != text).to_numpy()
        if not changed.any() and not blank.any():
            continue
        trimmed += int(counts[is_str][changed].sum())
        blanked += int(counts[is_str][blank.to_numpy()].sum())
        s[is_str] = clean.where(~blank, np.nan).astype(object)
        df[c] = pd.Series(np.append(s.to_numpy(dtype=object), np.nan)[codes], index=df.index, dtype=object)
    if trimmed:
        out.steps.append(Step("Trimmed text", "Removed leading and trailing spaces", trimmed))
    if blanked:
        out.steps.append(Step("Marked missing values", "Entries such as 'N/A', '-' or 'null' count as missing", blanked))


def _apply_overrides(out: Prepared, overrides: dict[str, str | None]) -> None:
    for role, col in overrides.items():
        out.mapping.pop(role, None)
        out.confidence.pop(role, None)
        if col and col in out.df.columns:
            for other in [k for k, v in out.mapping.items() if v == col]:     # a column plays one role only
                out.mapping.pop(other)
                out.confidence.pop(other, None)
            out.mapping[role], out.confidence[role] = col, 100.0


def _labels_to_text(out: Prepared) -> None:
    """Numeric codes used as labels become clean text: 1001.0 -> '1001'."""
    for role, col in out.mapping.items():
        if schema.ROLE_BY_KEY[role].kind != "label" or role in ("year", "month"):
            continue
        v = out.df[col]
        if pd.api.types.is_bool_dtype(v) or schema.is_number(v):
            whole = schema.is_number(v) and bool((v.dropna() % 1 == 0).all())
            text = (v.astype("Int64") if whole else v).astype("string").astype(object)
            out.df[col] = text.where(v.notna(), np.nan)


def prepare(raw: pd.DataFrame, opt: CleanOptions = CleanOptions(),
            overrides: dict[str, str | None] | None = None) -> Prepared:
    """Clean a copy of `raw`, detect roles, apply the user's corrections and add calculated fields."""
    overrides = overrides or {}
    df = raw.copy()
    out = Prepared(df=df, discount_unit=opt.discount_unit, currency=detect_currency(raw))

    if opt.trim_text:
        _clean_text(df, out)
    if opt.drop_empty:
        empty_cols = [c for c in df.columns if df[c].isna().all()]
        if empty_cols:
            df = df.drop(columns=empty_cols)
            out.steps.append(Step("Ignored empty columns", ", ".join(empty_cols), len(empty_cols)))
        empty_rows = df.isna().all(axis=1)
        if empty_rows.any():
            df = df[~empty_rows].copy()
            out.steps.append(Step("Ignored blank rows", "Every column is empty in these rows", int(empty_rows.sum())))
    if opt.convert_types:
        _convert(df, opt, out)
    if opt.drop_duplicates:
        dup = df.duplicated()
        if dup.any():
            df = df[~dup].copy()
            out.steps.append(Step("Removed duplicate rows", "Exact copies of an earlier row", int(dup.sum())))

    out.df = df.reset_index(drop=True)
    out.mapping, out.confidence = schema.detect_roles(out.df)
    _apply_overrides(out, overrides)
    _labels_to_text(out)

    if opt.fill_missing_labels:
        filled = 0
        for role, col in out.mapping.items():
            if schema.ROLE_BY_KEY[role].kind == "label" and role not in schema.ID_ROLES | {"year", "month"}:
                gap = out.df[col].isna()
                filled += int(gap.sum())
                out.df[col] = out.df[col].where(~gap, "Unknown")
        if filled:
            out.steps.append(Step("Filled missing labels", "Missing names and categories became 'Unknown'", filled))

    out.types = {c: schema.semantic_type(out.df[c], c) for c in out.df.columns}
    _derive(out, {r for r, c in overrides.items() if not c})
    if out.discount_unit == "auto":
        out.discount_unit = "fraction"

    if opt.drop_missing_key:
        keys = [out.mapping[r] for r in ("revenue", "date") if r in out.mapping]
        gap = out.df[keys].isna().any(axis=1) if keys else pd.Series(False, index=out.df.index)
        if gap.any():
            out.df = out.df[~gap].reset_index(drop=True)
            out.steps.append(Step("Removed incomplete rows", "Missing " + " or ".join(keys), int(gap.sum())))
    return out
