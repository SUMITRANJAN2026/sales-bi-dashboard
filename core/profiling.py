"""Automatic exploratory data analysis and data-quality checks."""
from __future__ import annotations

import pandas as pd

from core import schema
from core.prepare import Prepared


def columns_table(df: pd.DataFrame, types: dict[str, str]) -> pd.DataFrame:
    n = max(len(df), 1)
    return pd.DataFrame([{
        "Column": c, "Detected type": types.get(c, ""), "Storage type": str(df[c].dtype),
        "Missing": int(df[c].isna().sum()), "Missing %": df[c].isna().sum() / n * 100,
        "Unique values": int(df[c].nunique()),
        "Example": "" if df[c].dropna().empty else str(df[c].dropna().iloc[0])[:60],
    } for c in df.columns])


def numeric_columns(p: Prepared) -> list[str]:
    return [c for c, t in p.types.items() if t == schema.NUMERIC and c in p.df and p.df[c].notna().any()]


def outlier_bounds(s: pd.Series) -> tuple[float, float] | None:
    """Tukey fences; None when the middle half of the values is identical."""
    q1, q3 = s.quantile([0.25, 0.75])
    iqr = q3 - q1
    return (q1 - 1.5 * iqr, q3 + 1.5 * iqr) if iqr > 0 else None


def numeric_summary(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    rows = []
    for c in cols:
        s = df[c].dropna().astype(float)
        if s.empty:
            continue
        fences = outlier_bounds(s)
        out = int(((s < fences[0]) | (s > fences[1])).sum()) if fences else 0
        rows.append({"Column": c, "Count": len(s), "Sum": s.sum(), "Mean": s.mean(), "Median": s.median(),
                     "Std. deviation": s.std(), "Minimum": s.min(), "25%": s.quantile(.25), "75%": s.quantile(.75),
                     "Maximum": s.max(), "Outliers": out, "Outliers %": out / len(s) * 100})
    return pd.DataFrame(rows)


def correlations(df: pd.DataFrame, cols: list[str], limit: int = 12) -> pd.DataFrame | None:
    usable = [c for c in cols if df[c].nunique() > 1][:limit]
    if len(usable) < 2 or len(df) < 3:
        return None
    return df[usable].astype(float).corr()


def date_ranges(df: pd.DataFrame, types: dict[str, str]) -> pd.DataFrame:
    rows = []
    for c, t in types.items():
        if t == schema.DATE and c in df and df[c].notna().any():
            s = df[c].dropna()
            rows.append({"Column": c, "First": s.min().date(), "Last": s.max().date(),
                         "Days covered": (s.max() - s.min()).days + 1, "Distinct days": s.dt.normalize().nunique(),
                         "Missing": int(df[c].isna().sum())})
    return pd.DataFrame(rows)


def quality_notes(p: Prepared, df: pd.DataFrame) -> list[tuple[str, str]]:
    """(level, message) pairs; level is 'ok', 'info' or 'warning'."""
    out: list[tuple[str, str]] = []
    n, m = len(df), p.mapping
    if not n:
        return [("warning", "There are no records to check.")]
    dup = int(df.duplicated().sum())
    if dup:
        out.append(("warning", f"{dup:,} rows ({dup / n:.1%}) are exact duplicates. They are counted in every total "
                               "unless you turn on 'Remove duplicate rows' on the Upload Dataset page."))
    gaps = df.isna().mean()
    high = gaps[gaps > 0.2].sort_values(ascending=False)
    if len(high):
        out.append(("warning", "More than 20% of values are missing in: "
                    + ", ".join(f"{c} ({v:.0%})" for c, v in high.head(6).items()) + "."))
    elif gaps.any():
        out.append(("info", f"{int(df.isna().sum().sum()):,} values are missing in {int((gaps > 0).sum())} column(s), "
                            "with no column above 20%."))
    for role, what in (("revenue", "sales"), ("quantity", "quantity")):
        if role in m:
            neg = int((df[m[role]] < 0).sum())
            if neg:
                out.append(("info", f"{neg:,} records have negative {what}. These are usually returns or "
                                    "cancellations, and they reduce the totals."))
    for role in ("revenue", "date"):
        if role in m and df[m[role]].isna().any():
            k = int(df[m[role]].isna().sum())
            out.append(("info", f"{k:,} records have no value in '{m[role]}' and are left out of charts that need it."))
    if "date" in m and df[m["date"]].notna().any() and df[m["date"]].max() > pd.Timestamp.now() + pd.Timedelta(days=1):
        out.append(("warning", f"'{m['date']}' contains dates in the future (latest {df[m['date']].max():%d %b %Y})."))
    constant = [c for c in df.columns if df[c].nunique(dropna=False) == 1]
    if constant and n > 1:
        out.append(("info", "These columns hold a single value and add no detail: " + ", ".join(constant[:8]) + "."))
    cased = []
    for c, t in p.types.items():
        if t == schema.CATEGORY and c in df and not schema.is_number(df[c]):
            u = pd.Series(df[c].dropna().astype(str).unique())
            if u.str.lower().nunique() < len(u):
                cased.append(c)
    if cased:
        out.append(("warning", "Some values differ only by upper or lower case, so they are counted separately, in: "
                    + ", ".join(cased[:6]) + "."))
    if not any(level == "warning" for level, _ in out):
        out.insert(0, ("ok", "No serious data-quality problems were found."))
    return out
