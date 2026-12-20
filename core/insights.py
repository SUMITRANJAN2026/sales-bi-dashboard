"""Rule-based insights. Every sentence is built from numbers calculated on the current data."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from core import analysis
from core.analysis import Data
from core.formatting import compact, percent, shorten

GOOD, RISK, INFO = "Strength", "Risk", "Observation"


@dataclass
class Insight:
    kind: str       # Strength | Risk | Observation
    topic: str
    title: str
    detail: str
    action: str = ""


def _m(d: Data, v: float) -> str:
    return compact(v, d.p.currency)


def _month(t: pd.Timestamp) -> str:
    return t.strftime("%b %Y")


def _plural(n: int, word: str) -> str:
    return f"{n:,} {word}" if n == 1 else f"{n:,} {word}s"


# ---------- rules: each returns a list of insights ----------

def _category(d: Data) -> list[Insight]:
    role = next((r for r in ("category", "subcategory") if d.has(r)), None)
    if role is None or not d.has("revenue"):
        return []
    t = analysis.by_dimension(d, role)
    if len(t) < 2 or t["revenue"].iloc[0] <= 0:
        return []
    top, out = t.iloc[0], []
    detail = f"It brought in {_m(d, top['revenue'])}, {percent(top['share'])} of sales across {len(t)} categories."
    if "margin" in t and pd.notna(top["margin"]):
        detail += f" Its profit margin is {percent(top['margin'])}."
    out.append(Insight(GOOD, "Category", f"{top['label']} is the highest-revenue category", detail,
                       f"Protect stock and visibility for {top['label']}, since it carries the largest share of sales."))
    if "margin" in t:
        overall = t["profit"].sum() / t["revenue"].sum()
        weak = t[(t["share"] >= 0.15) & (t["margin"] < overall * 0.5)]
        if overall > 0 and len(weak):
            w = weak.iloc[0]
            out.append(Insight(
                RISK, "Category", f"{w['label']} sells well but earns little",
                f"It makes up {percent(w['share'])} of sales with a {percent(w['margin'])} margin, "
                f"against {percent(overall)} overall.",
                f"Review pricing, discounts and supplier cost in {w['label']}."))
    return out


def _region(d: Data) -> list[Insight]:
    role = next((r for r in ("region", "country", "state", "city") if d.has(r)), None)
    if role is None or not d.has("revenue"):
        return []
    t = analysis.by_dimension(d, role)
    if len(t) < 2:
        return []
    plural = {"country": "countries", "city": "cities"}.get(role, role + "s")
    if "profit" not in t:
        top, low = t.iloc[0], t.iloc[-1]
        return [Insight(INFO, "Region", f"{top['label']} leads sales by {role}",
                        f"{_m(d, top['revenue'])} ({percent(top['share'])} of sales). The lowest of {len(t)} {plural} "
                        f"is {low['label']} with {_m(d, low['revenue'])}.")]
    best, out = t.loc[t["profit"].idxmax()], []
    if best["profit"] > 0:
        out.append(Insight(GOOD, "Region", f"{best['label']} is the most profitable {role}",
                           f"It earned {_m(d, best['profit'])} profit on {_m(d, best['revenue'])} sales, "
                           f"a {percent(best['margin'])} margin.",
                           f"Compare what {best['label']} does differently on pricing and product mix."))
    losing = t[t["profit"] < 0].sort_values("profit")
    if len(losing):
        w = losing.iloc[0]
        out.append(Insight(
            RISK, "Region", f"{_plural(len(losing), role) if len(losing) == 1 else f'{len(losing):,} {plural}'} running at a loss",
            f"Together they lost {_m(d, -losing['profit'].sum())}. The largest loss is in {w['label']}: "
            f"{_m(d, -w['profit'])} on {_m(d, w['revenue'])} sales.",
            f"Check discounting and delivery costs in {w['label']} first."))
    return out


def _trend(d: Data) -> list[Insight]:
    if not d.has("date", "revenue"):
        return []
    t, out = analysis.recent_trend(d), []
    if t:
        span = f"{_month(t['from'])} to {_month(t['to'])}"
        facts = f"Sales were {_m(d, t['last'])} in {span}, against {_m(d, t['before'])} in the three months before."
        if "yoy" in t:
            facts += f" Against the same months a year earlier, sales changed by {t['yoy'] * 100:+.1f}%."
        if t["falling_months"] >= 3:
            facts += f" Sales have fallen for {t['falling_months']} months in a row."
        seasonal = t["change"] < 0 < t.get("yoy", -1)
        if t["change"] <= -0.05:
            out.append(Insight(
                INFO if seasonal else RISK, "Trend", f"Recent sales are down {percent(-t['change'])}", facts,
                "Sales are still above last year, so the drop may be seasonal. Compare with last year before acting."
                if seasonal else "Find which categories and regions fell most, starting with the largest."))
        elif t["change"] >= 0.05:
            out.append(Insight(GOOD, "Trend", f"Recent sales are up {percent(t['change'])}", facts,
                               "Check that stock and staffing can support the higher volume."))
        else:
            out.append(Insight(INFO, "Trend", "Recent sales are steady", facts))
    m = analysis.complete_months(d)
    if len(m) >= 3 and m["revenue"].max() > 0:
        best, worst = m["revenue"].idxmax(), m["revenue"].idxmin()
        avg = m["revenue"].mean()
        out.append(Insight(
            GOOD, "Trend", f"{_month(best)} was the top-performing month",
            f"Sales reached {_m(d, m['revenue'].max())}, {percent(m['revenue'].max() / avg - 1, 0)} above the monthly "
            f"average of {_m(d, avg)}. The weakest month was {_month(worst)} with {_m(d, m['revenue'].min())}."))
    if len(m) >= 24:
        years = m.index.year.nunique()
        season = m["revenue"].groupby(m.index.month).mean()
        peak = season.idxmax()
        if len(season) == 12 and season.max() > 1.25 * season.mean():
            name = pd.Timestamp(2000, peak, 1).strftime("%B")
            out.append(Insight(INFO, "Trend", f"{name} is usually the busiest month",
                               f"Across {years} calendar years, {name} averages {_m(d, season.max())}, "
                               f"{percent(season.max() / season.mean() - 1, 0)} above a typical month.",
                               f"Plan stock and campaigns ahead of {name}."))
    return out


def _products(d: Data) -> list[Insight]:
    if not d.has("product", "revenue"):
        return []
    t, out = analysis.by_dimension(d, "product"), []
    if "profit" in t:
        losing = t[t["profit"] < 0].sort_values("profit")
        if len(losing):
            worst = losing.head(3)
            names = "; ".join(f"{shorten(r['label'], 45)} ({_m(d, r['profit'])})" for _, r in worst.iterrows())
            out.append(Insight(
                RISK, "Product", f"{_plural(len(losing), 'product')} {'is' if len(losing) == 1 else 'are'} losing money",
                f"That is {percent(len(losing) / len(t))} of {len(t):,} products, with a combined loss of "
                f"{_m(d, -losing['profit'].sum())}. Largest losses: {names}.",
                "Raise the price, cut the discount or stop selling the products with the largest losses."))
    if len(t) >= 20 and t["revenue"].sum() > 0:
        n = max(1, round(len(t) * 0.2))
        share = t["revenue"].iloc[:n].sum() / t["revenue"].sum()
        out.append(Insight(INFO, "Product", f"The top 20% of products bring in {percent(share, 0)} of sales",
                           f"{_plural(n, 'product')} out of {len(t):,} account for "
                           f"{_m(d, t['revenue'].iloc[:n].sum())}. The best seller by value is "
                           f"{shorten(t['label'].iloc[0], 60)} with {_m(d, t['revenue'].iloc[0])}.",
                           "Never let these products run out of stock."))
    return out


def _discounts(d: Data) -> list[Insight]:
    t = analysis.discount_bands(d)
    if t is None or len(t) < 2:
        return []
    r = analysis.discount_margin_correlation(d)
    corr = f" The correlation between discount and margin is {r:+.2f}." if r is not None else ""
    negative = t[t["profit"] < 0]
    if len(negative) and t["profit"].iloc[0] >= 0:
        share = negative["revenue"].sum() / t["revenue"].sum()
        return [Insight(
            RISK, "Discount", "Some discount levels lose money",
            f"Sales in these discount bands lost {_m(d, -negative['profit'].sum())} in total: "
            f"{', '.join(negative['label'])}. They cover {percent(share)} of sales. "
            f"'{t['label'].iloc[0]}' sales have a {percent(t['margin'].iloc[0])} margin.{corr}",
            f"Require approval for discounts in the {negative['label'].iloc[0]} band and above.")]
    first, last = t.iloc[0], t.iloc[-1]
    if pd.isna(first["margin"]) or pd.isna(last["margin"]):
        return []
    gap = last["margin"] - first["margin"]
    if abs(gap) < 0.02:
        return [Insight(INFO, "Discount", "Discounts show little link with margin",
                        f"Margin is {percent(first['margin'])} for '{first['label']}' and {percent(last['margin'])} "
                        f"for '{last['label']}'.{corr}")]
    lower = gap < 0
    return [Insight(
        RISK if lower else INFO, "Discount", f"Higher discounts go with {'lower' if lower else 'higher'} margins",
        f"Margin goes from {percent(first['margin'])} for '{first['label']}' to {percent(last['margin'])} for "
        f"'{last['label']}'.{corr}",
        "Test smaller discounts and check whether volume holds." if lower else "")]


def _customers(d: Data) -> list[Insight]:
    if not (d.has("customer", "revenue") and len(d.df)):
        return []
    t, out = analysis.by_customer(d), []
    if len(t) >= 10 and t["revenue"].sum() > 0:
        top = t.head(10)
        share = top["revenue"].sum() / t["revenue"].sum()
        names = ", ".join(shorten(x, 30) for x in top["label"].head(3))
        out.append(Insight(
            RISK if share > 0.5 and len(t) > 20 else INFO, "Customer",
            f"The top 10 customers bring in {percent(share)} of sales",
            f"These ten of {len(t):,} customers spent {_m(d, top['revenue'].sum())}. The largest are {names}.",
            "Sales depend on a few accounts, so assign an owner to each one." if share > 0.5 and len(t) > 20
            else "Give these customers priority service and early offers."))
    n = analysis.purchase_counts(d)
    if n is not None and len(n) >= 10:
        repeat = float((n > 1).mean())
        out.append(Insight(GOOD if repeat >= 0.5 else INFO, "Customer", f"{percent(repeat)} of customers bought more than once",
                           f"{int((n > 1).sum()):,} of {len(n):,} customers made a repeat purchase. "
                           f"The average is {n.mean():.1f} purchases per customer.",
                           "" if repeat >= 0.5 else "Follow up first purchases with an offer for the second one."))
    seg = analysis.rfm(d)
    if seg is not None:
        risk = seg[seg["segment"] == "At risk"]
        if len(risk):
            out.append(Insight(
                RISK, "Customer", f"{_plural(len(risk), 'frequent customer')} may be leaving",
                f"They used to buy often but last bought {risk['recency_days'].median():,.0f} days before the latest "
                f"sale (median). They are worth {_m(d, risk['revenue'].sum())} in past sales.",
                "Contact this group with a win-back offer."))
    return out


RULES = (_trend, _category, _region, _products, _discounts, _customers)


def generate(d: Data) -> list[Insight]:
    """All insights for the current data: risks first, then strengths, then observations."""
    if d.df.empty:
        return []
    found = [i for rule in RULES for i in rule(d)]
    return sorted(found, key=lambda i: (RISK, GOOD, INFO).index(i.kind))


def to_frame(items: list[Insight]) -> pd.DataFrame:
    return pd.DataFrame([{"Type": i.kind, "Topic": i.topic, "Finding": i.title, "Evidence": i.detail,
                          "Suggested action": i.action} for i in items],
                        columns=["Type", "Topic", "Finding", "Evidence", "Suggested action"])


def to_text(items: list[Insight], heading: str, scope: list[str]) -> str:
    lines = [heading, "=" * len(heading), "", *scope, ""]
    for n, i in enumerate(items, 1):
        lines += [f"{n}. [{i.kind}] {i.title}", f"   {i.detail}"]
        if i.action:
            lines.append(f"   Suggested action: {i.action}")
        lines.append("")
    if not items:
        lines.append("No insights could be calculated from the available columns and filters.")
    return "\n".join(lines)
