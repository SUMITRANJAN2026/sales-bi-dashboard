"""Chart definitions: which data each chart shows. Drawing lives in render_plotly / render_static.

Register a chart with @chart(...). `build` checks the required columns first and returns
`Unavailable` with an explanation when a chart cannot be made.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Callable

import numpy as np
import pandas as pd

from core import analysis, schema
from core.analysis import Data
from core.formatting import shorten


@dataclass
class ChartSpec:
    id: str
    title: str
    kind: str                          # line | column | bar | scatter | heatmap | histogram | box
    data: pd.DataFrame
    x: str = "label"
    series: list[tuple[str, str, str]] = field(default_factory=list)   # (column, legend name, colour key)
    fmt: str = "money"                 # money | number | count | percent | ratio
    x_fmt: str = "text"                # text | date | money | percent
    x_title: str = ""
    y_title: str = ""
    note: str = ""
    symbol: str = ""
    date_format: str = "%d %b %Y"


@dataclass
class Unavailable:
    id: str
    title: str
    reason: str


@dataclass(frozen=True)
class _Entry:
    id: str
    title: str
    section: str
    needs: tuple[str, ...]
    fn: Callable


REGISTRY: dict[str, _Entry] = {}
SALES, PROFIT, QTY = ("revenue", "Sales", "sales"), ("profit", "Profit", "profit"), ("quantity", "Quantity", "sales")


def chart(id: str, title: str, section: str, *needs: str):
    def wrap(fn):
        REGISTRY[id] = _Entry(id, title, section, needs, fn)
        return fn
    return wrap


def build(id: str, d: Data, **options) -> ChartSpec | Unavailable:
    e = REGISTRY[id]
    if not d.has(*e.needs):
        return Unavailable(id, e.title, "Needs a column for: " + ", ".join(d.missing(*e.needs)) + ".")
    if d.df.empty:
        return Unavailable(id, e.title, "No records match the current filters.")
    result = e.fn(d, **options)
    if isinstance(result, str):
        return Unavailable(id, e.title, result)
    if result.data.empty:
        return Unavailable(id, e.title, "There are no usable values for this chart in the current selection.")
    return replace(result, id=id, title=result.title or e.title, symbol=d.p.currency)


def section(name: str) -> list[str]:
    return [e.id for e in REGISTRY.values() if e.section == name]


def _gap_note(d: Data, role: str) -> str:
    n = int(d.s(role).isna().sum())
    return f"{n:,} records without a {schema.ROLE_BY_KEY[role].label.lower()} are not shown." if n else ""


# ---------- sales ----------

@chart("sales_over_time", "Sales over time", "sales", "date", "revenue")
def _sales_over_time(d: Data, freq: str = "Monthly"):
    t = analysis.over_time(d, analysis.FREQ[freq]).reset_index()
    fmt = {"Monthly": "%b %Y", "Quarterly": "%b %Y", "Yearly": "%Y"}.get(freq, "%d %b %Y")
    if len(t) == 1:
        return "All sales fall in one period at this interval. Choose a shorter interval."
    return ChartSpec("", f"{freq} sales", "line", t[["period", "revenue"]], "period", [SALES], x_fmt="date",
                     y_title="Sales", date_format=fmt, note="Periods without records are shown as zero.")


@chart("monthly_trend", "Monthly sales trend", "sales", "date", "revenue")
def _monthly_trend(d: Data):
    t = analysis.over_time(d, "MS").reset_index()[["period", "revenue"]]
    if len(t) < 2:
        return "Needs sales in at least two months."
    series = [SALES]
    if len(t) >= 6:
        t["average"] = t["revenue"].rolling(3).mean()
        series.append(("average", "3-month average", "accent"))
    return ChartSpec("", "", "line", t, "period", series, x_fmt="date", y_title="Sales", date_format="%b %Y")


@chart("yearly_sales", "Yearly sales comparison", "sales", "date", "revenue")
def _yearly(d: Data):
    t = analysis.over_time(d, "YS")
    if len(t) < 2:
        return "Needs sales in at least two calendar years."
    t = t.assign(label=t.index.strftime("%Y")).reset_index(drop=True)
    dates = d.s("date").dropna()
    partial = []
    if dates.min().day_of_year > 7 and not (analysis.is_monthly_data(d) and dates.min().month == 1):
        partial.append(str(dates.min().year))
    if dates.max() < pd.Timestamp(dates.max().year, 12, 24) and not (
            analysis.is_monthly_data(d) and dates.max().month == 12):
        partial.append(str(dates.max().year))
    note = f"Not a full year of data: {', '.join(dict.fromkeys(partial))}." if partial else ""
    return ChartSpec("", "", "column", t[["label", "revenue"]], series=[SALES], y_title="Sales", note=note)


@chart("year_over_year", "Same month, year against year", "sales", "date", "revenue")
def _year_over_year(d: Data):
    t = analysis.over_time(d, "MS")
    years = sorted(t.index.year.unique())
    if len(years) < 2:
        return "Needs sales in at least two calendar years."
    shown = years[-4:]
    p = t.assign(y=t.index.year, m=t.index.month).pivot_table(index="m", columns="y", values="revenue", aggfunc="sum")
    p = p.reindex(range(1, 13))[shown]
    p.columns = [str(c) for c in p.columns]
    p.insert(0, "label", [pd.Timestamp(2000, m, 1).strftime("%b") for m in p.index])
    return ChartSpec("", "", "line", p.reset_index(drop=True), series=[(str(y), str(y), str(i)) for i, y in enumerate(shown)],
                     y_title="Sales", note="Showing the latest four years." if len(years) > 4 else "")


@chart("daily_sales", "Daily sales trend", "sales", "date", "revenue")
def _daily(d: Data):
    if analysis.is_monthly_data(d):
        return "The dates in this file have no day-level detail."
    t = analysis.over_time(d, "D").reset_index()[["period", "revenue"]]
    if len(t) < 2:
        return "Needs sales on at least two days."
    note = ""
    if len(t) > 366:
        t["average"] = t["revenue"].rolling(7).mean()
        t, note = t.tail(366), "Showing the latest 12 months of the selection. Use the date filter to see earlier days."
    elif len(t) >= 14:
        t["average"] = t["revenue"].rolling(7).mean()
    series = [SALES] + ([("average", "7-day average", "accent")] if "average" in t else [])
    return ChartSpec("", "", "line", t.reset_index(drop=True), "period", series, x_fmt="date", y_title="Sales", note=note)


@chart("weekday_sales", "Average sales by weekday", "sales", "date", "revenue")
def _weekday(d: Data):
    if analysis.is_monthly_data(d):
        return "The dates in this file have no day-level detail."
    t = analysis.over_time(d, "D")
    if len(t) < 14:
        return "Needs at least two weeks of data."
    g = t["revenue"].groupby(t.index.day_of_week).mean().reindex(range(7)).fillna(0)
    out = pd.DataFrame({"label": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], "revenue": g.to_numpy()})
    return ChartSpec("", "", "column", out, series=[("revenue", "Average daily sales", "sales")],
                     y_title="Average daily sales")


# ---------- one measure by one dimension ----------

def _ranked(d: Data, role: str, measure: str, top: int, title: str = "", lowest: bool = False,
            positive: bool = False) -> ChartSpec | str:
    t = analysis.by_dimension(d, role)
    total = len(t)
    if positive:
        t = t[t[measure] > 0]
        if t.empty:
            return "No values above zero in the current selection."
    t = t.dropna(subset=[measure]).sort_values(measure, ascending=lowest, kind="stable").head(top)
    note = "" if role == "customer" else _gap_note(d, role)
    if len(t) < total:
        note = f"Showing {len(t):,} of {total:,}. " + note
    keep = [c for c in ("label", "revenue", "profit", "quantity", "orders", "margin", "share") if c in t]
    series = {"revenue": SALES, "profit": PROFIT, "quantity": QTY}[measure]
    return ChartSpec("", title, "bar", t[keep].reset_index(drop=True), series=[series], x_title=series[1],
                     note=note.strip(), fmt="number" if measure == "quantity" else "money")


def _simple(id: str, title: str, sec: str, role: str, measure: str, top: int = 15):
    @chart(id, title, sec, role, measure)
    def fn(d: Data, top: int = top):
        return _ranked(d, role, measure, top)
    return fn


_simple("profit_by_category", "Profit by category", "profit", "category", "profit")
_simple("profit_by_subcategory", "Profit by sub-category", "profit", "subcategory", "profit", 20)
_simple("profit_by_region", "Profit by region", "profit", "region", "profit")


@chart("profit_trend", "Monthly sales and profit", "profit", "date", "revenue", "profit")
def _profit_trend(d: Data):
    t = analysis.over_time(d, "MS").reset_index()[["period", "revenue", "profit"]]
    if len(t) < 2:
        return "Needs data in at least two months."
    return ChartSpec("", "", "line", t, "period", [SALES, PROFIT], x_fmt="date", date_format="%b %Y")


@chart("sales_vs_profit", "Sales against profit by product", "profit", "product", "revenue", "profit")
def _sales_vs_profit(d: Data):
    t = analysis.by_dimension(d, "product").dropna(subset=["revenue", "profit"])
    if len(t) < 3:
        return "Needs at least three products."
    note = "Each dot is a product. Dots below the zero line lose money."
    if len(t) > 1500:
        note += f" Showing the 1,500 largest of {len(t):,} products."
        t = t.head(1500)
    return ChartSpec("", "", "scatter", t[["label", "revenue", "profit"]].reset_index(drop=True), "revenue", [PROFIT],
                     x_fmt="money", x_title="Sales", y_title="Profit", note=note)


@chart("margin_by_category", "Profit margin by category", "profit", "category", "revenue", "profit")
def _margin(d: Data):
    t = analysis.by_dimension(d, "category").dropna(subset=["margin"]).sort_values("margin", ascending=False).head(15)
    return ChartSpec("", "", "bar", t[["label", "margin", "revenue", "profit"]].reset_index(drop=True),
                     series=[("margin", "Profit margin", "profit")], fmt="percent", x_title="Profit margin")


@chart("discount_margin", "Profit margin by discount level", "profit", "discount", "revenue", "profit")
def _discount(d: Data):
    t = analysis.discount_bands(d)
    if t is None or len(t) < 2:
        return "Needs records with at least two different discount levels."
    return ChartSpec("", "", "column", t[["label", "margin", "revenue", "profit", "records"]],
                     series=[("margin", "Profit margin", "profit")], fmt="percent", y_title="Profit margin",
                     x_title="Discount")


# ---------- products ----------

@chart("top_products_sales", "Top products by sales", "product", "product", "revenue")
def _top_sales(d: Data, top: int = 10):
    return _ranked(d, "product", "revenue", top, f"Top {top} products by sales", positive=True)


@chart("top_products_profit", "Top products by profit", "product", "product", "profit")
def _top_profit(d: Data, top: int = 10):
    return _ranked(d, "product", "profit", top, f"Top {top} products by profit", positive=True)


@chart("bottom_products", "Lowest-performing products", "product", "product")
def _bottom(d: Data, top: int = 10):
    measure = next((m for m in ("profit", "revenue", "quantity") if d.has(m)), None)
    if measure is None:
        return "Needs a column for: Profit, Sales / revenue or Quantity sold."
    return _ranked(d, "product", measure, top, f"Lowest {top} products by {'sales' if measure == 'revenue' else measure}",
                   lowest=True)


@chart("top_products_quantity", "Top products by quantity", "product", "product", "quantity")
def _top_quantity(d: Data, top: int = 10):
    return _ranked(d, "product", "quantity", top, f"Top {top} products by quantity", positive=True)


def _performance(d: Data, role: str, top: int) -> ChartSpec:
    spec = _ranked(d, role, "revenue", top)
    if d.has("profit"):
        spec.series, spec.x_title = [SALES, PROFIT], ""
    return spec


@chart("category_performance", "Category performance", "product", "category", "revenue")
def _category_performance(d: Data):
    return _performance(d, "category", 10)


@chart("subcategory_performance", "Sub-category performance", "product", "subcategory", "revenue")
def _subcategory_performance(d: Data):
    return _performance(d, "subcategory", 10)


# ---------- regions ----------

_simple("sales_by_region", "Sales by region", "region", "region", "revenue")
_simple("region_profit", "Profit by region", "region", "region", "profit")
_simple("sales_by_country", "Sales by country", "region", "country", "revenue")
_simple("sales_by_state", "Sales by state", "region", "state", "revenue")
_simple("profit_by_state", "Profit by state", "region", "state", "profit")
_simple("sales_by_city", "Sales by city", "region", "city", "revenue")


# ---------- customers ----------

@chart("top_customers", "Top customers by sales", "customer", "customer", "revenue")
def _top_customers(d: Data, top: int = 10):
    return _ranked(d, "customer", "revenue", top, f"Top {top} customers by sales", positive=True)


@chart("purchase_frequency", "Customer purchase frequency", "customer", "customer")
def _frequency(d: Data):
    n = analysis.purchase_counts(d)
    if n is None:
        return "Needs a column for: Order ID or Order date."
    if n.empty:
        return "No customers have a recorded purchase in this selection."
    cap = 10
    if n.max() > 15:        # spread-out counts: use ranges
        edges = np.unique(np.ceil(np.geomspace(1, n.max() + 1, 9)).astype(int))
        edges[-1] = int(n.max()) + 1
        labels = [str(a) if b - a == 1 else f"{a}–{b - 1}" for a, b in zip(edges[:-1], edges[1:])]
        g = pd.cut(n, edges, right=False, labels=labels).value_counts(sort=False)
    else:
        g = n.clip(upper=cap).value_counts().reindex(range(1, int(min(n.max(), cap)) + 1), fill_value=0)
        g.index = [f"{cap}+" if i == cap and n.max() > cap else str(i) for i in g.index]
    out = pd.DataFrame({"label": g.index.astype(str), "customers": g.to_numpy()})
    by_order = "order_id" in d.p.mapping
    return ChartSpec("", "", "column", out, series=[("customers", "Customers", "sales")], fmt="count",
                     x_title="Orders per customer" if by_order else "Purchase days per customer", y_title="Customers",
                     note="" if by_order else "There is no order ID, so purchases are counted as distinct days.")


@chart("customer_contribution", "Customer revenue contribution", "customer", "customer", "revenue")
def _contribution(d: Data):
    t = analysis.pareto(analysis.by_customer(d)["revenue"])
    if len(t) < 5:
        return "Needs at least five customers."
    reach = float(t.loc[t["revenue"] >= 0.8, "customers"].iloc[0])
    return ChartSpec("", "", "line", t, "customers", [("revenue", "Share of sales", "sales")], fmt="percent",
                     x_fmt="percent", x_title="Share of customers, largest first", y_title="Cumulative share of sales",
                     note=f"{reach:.0%} of customers bring in 80% of sales.")


def _segment_frame(d: Data) -> pd.DataFrame | str:
    t = analysis.rfm(d)
    if t is None:
        return f"Needs a date and at least {analysis.MIN_CUSTOMERS} customers with purchases."
    return analysis.rfm_summary(t)


@chart("segments_count", "Customers by behaviour segment", "customer", "customer", "date", "revenue")
def _segments_count(d: Data):
    t = _segment_frame(d)
    return t if isinstance(t, str) else ChartSpec(
        "", "", "bar", t, series=[("customers", "Customers", "sales")], fmt="count", x_title="Customers",
        note="Segments come from how recently, how often and how much each customer bought.")


@chart("segments_revenue", "Sales by behaviour segment", "customer", "customer", "date", "revenue")
def _segments_revenue(d: Data):
    t = _segment_frame(d)
    return t if isinstance(t, str) else ChartSpec("", "", "bar", t, series=[SALES], x_title="Sales")


@chart("sales_by_segment", "Sales by customer segment", "customer", "segment", "revenue")
def _sales_by_segment(d: Data):
    return _performance(d, "segment", 12)


# ---------- data overview (built directly from a table) ----------

def missing_chart(columns: pd.DataFrame) -> ChartSpec:
    t = columns[columns["Missing"] > 0].sort_values("Missing", ascending=False).head(20)
    out = pd.DataFrame({"label": t["Column"], "missing": t["Missing %"] / 100, "values": t["Missing"]})
    return ChartSpec("missing_values", "Missing values by column", "bar", out.reset_index(drop=True),
                     series=[("missing", "Missing", "sales")], fmt="percent", x_title="Share of records")


def correlation_chart(corr: pd.DataFrame) -> ChartSpec:
    return ChartSpec("correlation", "Correlation between numerical columns", "heatmap", corr, fmt="ratio")


def distribution_charts(s: pd.Series, name: str) -> list[ChartSpec]:
    v = pd.DataFrame({"value": s.dropna().astype(float)})
    series = [("value", name, "sales")]
    counts, edges = np.histogram(v["value"], bins=min(40, max(5, int(np.sqrt(len(v))))))
    hist = pd.DataFrame({"from": edges[:-1], "to": edges[1:], "records": counts})
    return [
        ChartSpec("distribution", f"Distribution of {shorten(name)}", "histogram", hist, "from",
                  [("records", "Records", "sales")], fmt="count", x_title=name, y_title="Records"),
        ChartSpec("box", f"Spread and outliers of {shorten(name)}", "box", v, "value", series, fmt="number", x_title=name),
    ]
