"""Business KPIs, each with its definition, or the reason it cannot be calculated."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core import analysis, formatting
from core.analysis import Data
from core.prepare import discount_rate


@dataclass
class KPI:
    key: str
    label: str
    kind: str                       # money | number | count | percent | text
    definition: str
    value: float | str | None = None
    detail: str = ""
    reason: str = ""                # why it is unavailable
    previous: float | None = None   # same KPI in the preceding period

    @property
    def available(self) -> bool:
        return self.value is not None

    def display(self, symbol: str = "") -> str:
        return formatting.value(self.value, self.kind, symbol)

    @property
    def change(self) -> float | None:
        """Relative change, or percentage points for percent KPIs."""
        if self.previous is None or not isinstance(self.value, (int, float)):
            return None
        if self.kind == "percent":
            return self.value - self.previous
        return self.value / self.previous - 1 if self.previous > 0 else None


def _needs(d: Data, *roles: str) -> str:
    return "Needs a column for: " + ", ".join(d.missing(*roles)) + "."


def compute(d: Data, previous: Data | None = None) -> list[KPI]:
    has_rows = len(d.df) > 0
    out: list[KPI] = []

    def add(key, label, kind, definition, roles, fn, detail=""):
        k = KPI(key, label, kind, definition)
        if not d.has(*roles):
            k.reason = _needs(d, *roles)
        elif not has_rows:
            k.reason = "No records match the current filters."
        else:
            result = fn(d)
            if isinstance(result, tuple):
                k.value, k.detail = result
            else:
                k.value, k.detail = result, detail
            if k.value is None or (isinstance(k.value, float) and pd.isna(k.value)):
                k.value, k.reason = None, "The available values are not enough to calculate this."
        out.append(k)

    def total(role):
        return lambda x: float(x.s(role).sum()) if x.s(role).notna().any() else None

    def aov(x):
        valid = x.s("order_id").notna()
        n = x.s("order_id").nunique()
        return float(x.s("revenue")[valid].sum() / n) if n else None

    def margin(x):
        both = x.s("revenue").notna() & x.s("profit").notna()
        rev = x.s("revenue")[both].sum()
        return float(x.s("profit")[both].sum() / rev) if rev > 0 else None

    def discount(x):
        if x.p.discount_unit == "amount":
            return float(x.s("discount").mean()) if x.s("discount").notna().any() else None
        rate = discount_rate(x.p, x.df)
        return float(rate.mean()) if rate.notna().any() else None

    def customers(x):
        return int(x.df[x.customer_key].nunique()) or None

    def best(role, measure, text):
        def run(x):
            t = analysis.by_dimension(x, role)
            t = t[t[measure] > 0]
            if t.empty:
                return None
            row = t.loc[t[measure].idxmax()]
            shown = (formatting.compact(row[measure], x.p.currency) if measure == "revenue"
                     else f"{row[measure]:,.0f}")
            return str(row["label"]), f"{shown} {text}"
        return run

    add("revenue", "Total sales", "money", "Sum of sales / revenue over all records.", ["revenue"], total("revenue"))
    add("profit", "Total profit", "money", "Sum of profit over all records.", ["profit"], total("profit"))
    add("orders", "Total orders", "count", "Number of distinct order IDs. An order with several lines counts once.",
        ["order_id"], lambda x: int(x.s("order_id").nunique()) or None)
    add("quantity", "Quantity sold", "number", "Sum of quantity over all records.", ["quantity"], total("quantity"))
    add("aov", "Average order value", "money", "Sales divided by the number of distinct orders.",
        ["revenue", "order_id"], aov)
    add("margin", "Profit margin", "percent",
        "Total profit divided by total sales, so large orders weigh more than small ones.", ["revenue", "profit"], margin)
    amount = d.p.discount_unit == "amount"
    add("discount", "Average discount", "money" if amount else "percent",
        "Simple average of the discount " + ("amount per record." if amount else "rate over all records."),
        ["discount"], discount)
    add("customers", "Customers", "count", "Number of distinct customers, by ID when the file has one.",
        ["customer"], customers)
    by_units = d.has("quantity")
    measure = "quantity" if by_units else "revenue"
    add("best_product", "Best-selling product", "text",
        "Product with the most units sold." if by_units else "Product with the highest sales (there is no quantity column).",
        ["product", measure], best("product", measure, "units" if by_units else "sales"))
    place = next((r for r in ("region", "country", "state", "city") if d.has(r)), "region")
    add("top_region", f"Top {place}", "text", f"{place.capitalize()} with the highest sales.",
        [place, "revenue"], best(place, "revenue", "sales"))

    if previous is not None and len(previous.df):
        old = {k.key: k.value for k in compute(previous)}
        for k in out:
            if k.available and k.kind != "text" and old.get(k.key) is not None:
                k.previous = float(old[k.key])
    return out


def to_frame(kpis: list[KPI], symbol: str = "") -> pd.DataFrame:
    return pd.DataFrame([{
        "KPI": k.label,
        "Value": k.value if k.available else "Not available",
        "Display": k.display(symbol) if k.available else "Not available",
        "Detail": k.detail or k.reason,
        "Definition": k.definition,
    } for k in kpis]).astype({"Value": str})
