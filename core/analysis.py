"""Business aggregations. Everything works on roles, never on fixed column names."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from core import schema
from core.prepare import Prepared, discount_rate

MEASURES = ("revenue", "profit", "quantity")
DIMENSIONS = ("region", "country", "state", "city", "category", "subcategory", "product", "segment")


@dataclass
class Data:
    """A (filtered) table together with what its columns mean."""
    df: pd.DataFrame
    p: Prepared

    def col(self, role: str) -> str | None:
        m = self.p.mapping
        if role == "product":
            return m.get("product") or m.get("product_id")
        if role == "customer":
            return m.get("customer") or m.get("customer_id")
        return m.get(role)

    def has(self, *roles: str) -> bool:
        return all(self.col(r) is not None for r in roles)

    def s(self, role: str) -> pd.Series:
        return self.df[self.col(role)]

    def missing(self, *roles: str) -> list[str]:
        return [schema.ROLE_BY_KEY[r].label for r in roles if not self.has(r)]

    @property
    def customer_key(self) -> str | None:
        """Prefer the ID: two customers can share a name."""
        return self.p.mapping.get("customer_id") or self.p.mapping.get("customer")

    @property
    def total(self) -> float:
        return float(self.s("revenue").sum()) if self.has("revenue") else 0.0


# ---------- groupings ----------

def _summary(d: Data, keys) -> pd.DataFrame:
    spec = {r: (d.col(r), "sum") for r in MEASURES if d.has(r)}
    if d.has("order_id"):
        spec["orders"] = (d.col("order_id"), "nunique")
    spec["records"] = (d.df.columns[0], "size")
    return d.df.groupby(keys, observed=True).agg(**spec)


def by_dimension(d: Data, role: str) -> pd.DataFrame:
    """One row per value of a dimension: label, revenue, profit, quantity, orders, margin, share."""
    if role == "customer":
        return by_customer(d)
    out = _summary(d, d.col(role)).reset_index(names="label")
    return _ratios(out)


def _ratios(out: pd.DataFrame) -> pd.DataFrame:
    out["label"] = out["label"].astype(str)
    if {"revenue", "profit"} <= set(out):
        out["margin"] = out["profit"] / out["revenue"].where(out["revenue"] > 0)
    if "revenue" in out:
        total = out["revenue"].sum()
        out["share"] = out["revenue"] / total if total > 0 else np.nan
        out = out.sort_values("revenue", ascending=False)
    return out.reset_index(drop=True)


def by_customer(d: Data) -> pd.DataFrame:
    key, name = d.customer_key, d.p.mapping.get("customer")
    out = _summary(d, key)
    if name and name != key:
        names = d.df.groupby(key, observed=True)[name].first()
        label = names.reindex(out.index).astype(object)
        label = label.where(label.notna(), pd.Series(out.index.astype(str), index=out.index))
        shared = label.duplicated(keep=False)
        label[shared] = label[shared].astype(str) + " (" + out.index[shared].astype(str) + ")"
        out.insert(0, "label", label)
        out = out.reset_index(drop=True)
    else:
        out = out.reset_index(names="label")
    return _ratios(out)


# ---------- time ----------

FREQ = {"Daily": "D", "Weekly": "W-MON", "Monthly": "MS", "Quarterly": "QS", "Yearly": "YS"}


def over_time(d: Data, freq: str = "MS") -> pd.DataFrame:
    """Totals per period, including empty periods as zero. Index = period start."""
    cols = {r: d.col(r) for r in MEASURES if d.has(r)}
    base = d.df.loc[d.s("date").notna(), [d.col("date"), *cols.values()]].set_index(d.col("date"))
    if base.empty:
        return pd.DataFrame(columns=list(cols))
    extra = dict(closed="left", label="left") if freq.startswith("W") else {}
    out = base.resample(freq, **extra).sum()
    out.columns = list(cols)
    return out.rename_axis("period")


def is_monthly_data(d: Data) -> bool:
    """True when every date is the 1st, i.e. the file has no day-level detail."""
    dates = d.s("date").dropna()
    return len(dates) > 0 and bool((dates.dt.day == 1).all())


def complete_months(d: Data) -> pd.DataFrame:
    """Monthly totals without a part-filled first or last month, which would fake a rise or drop."""
    m = over_time(d, "MS")
    if m.empty or is_monthly_data(d):
        return m
    dates = d.s("date").dropna()
    if dates.max().day < 25:
        m = m.iloc[:-1]
    if len(m) and dates.min().day > 7 and m.index[0] == dates.min().to_period("M").start_time:
        m = m.iloc[1:]
    return m


def recent_trend(d: Data) -> dict | None:
    """Last three complete months against the three before, and against the same months a year earlier."""
    m = complete_months(d)
    if len(m) < 6:
        return None
    last, before = m["revenue"].iloc[-3:], m["revenue"].iloc[-6:-3]
    if before.sum() <= 0:
        return None
    out = {"last": float(last.sum()), "before": float(before.sum()),
           "change": float(last.sum() / before.sum() - 1), "from": last.index[0], "to": last.index[-1]}
    if len(m) >= 15:
        year_ago = m["revenue"].iloc[-15:-12]
        if year_ago.sum() > 0:
            out["yoy"] = float(last.sum() / year_ago.sum() - 1)
    steps = np.sign(m["revenue"].diff().to_numpy()[1:])
    run = 0
    for step in steps[::-1]:
        if step >= 0:
            break
        run += 1
    out["falling_months"] = run
    return out


# ---------- discounts ----------

BANDS = ("No discount", "0–10%", "10–20%", "20–30%", "30–50%", "Over 50%")


def discount_bands(d: Data) -> pd.DataFrame | None:
    """Sales, profit and margin per discount band."""
    if not d.has("revenue", "profit"):
        return None
    rate = discount_rate(d.p, d.df)
    if rate is None or rate.dropna().empty:
        return None
    band = pd.cut(rate, [-np.inf, 0, 0.1, 0.2, 0.3, 0.5, np.inf], labels=list(BANDS))
    t = d.df.assign(_band=band).groupby("_band", observed=True).agg(
        revenue=(d.col("revenue"), "sum"), profit=(d.col("profit"), "sum"), records=(d.col("revenue"), "size"))
    t["margin"] = t["profit"] / t["revenue"].where(t["revenue"] > 0)
    return t.reset_index(names="label").assign(label=lambda x: x["label"].astype(str))


def discount_margin_correlation(d: Data) -> float | None:
    """Correlation of discount rate with line margin."""
    if not d.has("revenue", "profit"):
        return None
    rate = discount_rate(d.p, d.df)
    if rate is None:
        return None
    rev = d.s("revenue")
    margin = d.s("profit") / rev.where(rev > 0)
    pair = pd.DataFrame({"r": rate, "m": margin}).dropna()
    if len(pair) < 30 or pair["r"].nunique() < 2 or pair["m"].nunique() < 2:
        return None
    return float(pair["r"].corr(pair["m"]))


# ---------- customers ----------

def purchase_counts(d: Data) -> pd.Series | None:
    """Purchases per customer: distinct orders, or distinct purchase days when there is no order ID."""
    key = d.customer_key
    unit = d.p.mapping.get("order_id") or d.p.mapping.get("date")
    if key is None or unit is None:
        return None
    vals = d.df[unit] if unit == d.p.mapping.get("order_id") else d.df[unit].dt.normalize()
    n = vals.groupby(d.df[key], observed=True).nunique()
    return n[n > 0]


SEGMENT_ORDER = ("Champions", "Loyal", "Recent", "At risk", "Dormant")
SEGMENT_RULES = {
    "Champions": "bought recently, buy often and spend the most",
    "Loyal": "buy more often than most and are still active",
    "Recent": "bought recently but not often yet",
    "At risk": "used to buy often, but not lately",
    "Dormant": "bought rarely and not lately",
}
MIN_CUSTOMERS = 20


def rfm(d: Data) -> pd.DataFrame | None:
    """Recency / frequency / monetary segments, scored by rank within this dataset."""
    if not (d.customer_key and d.has("date", "revenue")):
        return None
    freq = purchase_counts(d)
    if freq is None or len(freq) < MIN_CUSTOMERS:
        return None
    g = d.df.groupby(d.customer_key, observed=True)
    t = pd.DataFrame({"last": g[d.col("date")].max(), "revenue": g[d.col("revenue")].sum(), "frequency": freq}).dropna()
    if len(t) < MIN_CUSTOMERS:
        return None
    t["recency_days"] = (d.s("date").max() - t["last"]).dt.days
    r = 1 - t["recency_days"].rank(pct=True)           # 1 = most recent
    f, m = t["frequency"].rank(pct=True), t["revenue"].rank(pct=True)
    recent, often = r >= 0.5, f > 0.5
    t["segment"] = np.select(
        [(r >= 0.6) & (f >= 0.7) & (m >= 0.7), recent & often, recent, often],
        ["Champions", "Loyal", "Recent", "At risk"], "Dormant")
    return t.reset_index(names="customer")


def rfm_summary(t: pd.DataFrame) -> pd.DataFrame:
    s = t.groupby("segment").agg(customers=("customer", "size"), revenue=("revenue", "sum"),
                                 frequency=("frequency", "mean"), recency_days=("recency_days", "mean"))
    return s.reindex([x for x in SEGMENT_ORDER if x in s.index]).reset_index(names="label")


def pareto(values: pd.Series) -> pd.DataFrame:
    """Cumulative share of revenue against cumulative share of customers, largest first."""
    v = values[values > 0].sort_values(ascending=False).to_numpy(dtype=float)
    n = len(v)
    out = pd.DataFrame({"customers": np.arange(1, n + 1) / n, "revenue": v.cumsum() / v.sum() if n else []})
    return out if n <= 400 else out.iloc[np.unique(np.linspace(0, n - 1, 400).astype(int))].reset_index(drop=True)
