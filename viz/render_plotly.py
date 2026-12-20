"""Draw a ChartSpec as an interactive Plotly figure."""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from core import formatting
from core.formatting import shorten
from viz.charts import ChartSpec
from viz.theme import Theme

FONT = '"Segoe UI", system-ui, -apple-system, sans-serif'


def colour(key: str, t: Theme) -> str:
    if key.isdigit():
        return t.series[int(key)]
    return {"sales": t.sales, "profit": t.profit, "accent": t.series[1]}[key]


def text_of(values, fmt: str, symbol: str) -> list[str]:
    if fmt == "percent":
        return [formatting.percent(v) for v in values]
    if fmt == "count":
        return ["n/a" if pd.isna(v) else f"{v:,.0f}" for v in values]
    return [formatting.compact(v, symbol if fmt == "money" else "") for v in values]


def full_text(values, fmt: str, symbol: str) -> list[str]:
    if fmt in ("percent", "count"):
        return text_of(values, fmt, symbol)
    return [formatting.full(v, symbol if fmt == "money" else "") for v in values]


def _axis_format(fmt: str, symbol: str) -> dict:
    if fmt == "percent":
        return {"tickformat": ".0%"}
    if fmt == "money" and symbol == "$":
        return {"tickformat": "$~s"}         # puts the minus sign before the symbol
    return {"tickformat": "~s", "tickprefix": symbol if fmt == "money" else ""}


def _signed(values: pd.Series, key: str, t: Theme) -> list[str]:
    return [t.negative if v < 0 else colour(key, t) for v in values]


def figure(spec: ChartSpec, t: Theme) -> go.Figure:
    fig = go.Figure()
    {"line": _line, "column": _column, "bar": _bar, "scatter": _scatter, "heatmap": _heatmap,
     "histogram": _histogram, "box": _box}[spec.kind](fig, spec, t)
    fig.update_layout(
        height=fig.layout.height or 340, margin=dict(l=8, r=16, t=34 if len(spec.series) > 1 else 10, b=8),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT, size=12, color=t.muted), dragmode="zoom", bargap=0.35, bargroupgap=0.08,
        showlegend=len(spec.series) > 1, legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, title_text=""),
        hoverlabel=dict(bgcolor=t.surface, bordercolor=t.axis, font=dict(family=FONT, color=t.ink, size=12)),
        modebar=dict(bgcolor="rgba(0,0,0,0)", color=t.muted, activecolor=t.ink),
    )
    fig.update_xaxes(gridcolor=t.grid, linecolor=t.axis, zeroline=False, automargin=True)
    fig.update_yaxes(gridcolor=t.grid, linecolor=t.axis, zeroline=False, automargin=True)
    return fig


def _line(fig: go.Figure, s: ChartSpec, t: Theme) -> None:
    x = s.data[s.x]
    single = len(s.series) == 1
    for i, (col, name, key) in enumerate(s.series):
        y, c = s.data[col], colour(key, t)
        smooth = key == "accent"
        first_of_pair = not single and s.series[1][2] == "accent" and i == 0
        fig.add_scatter(
            x=x, y=y, name=name, mode="lines+markers" if len(x) <= 24 and not smooth else "lines",
            line=dict(color=c, width=1.5 if first_of_pair and len(x) > 60 else 2), marker=dict(size=7, color=c),
            opacity=0.55 if first_of_pair and len(x) > 60 else 1,
            fill="tozeroy" if single and y.min() >= 0 else None,
            fillcolor=f"rgba({','.join(str(int(c[k:k + 2], 16)) for k in (1, 3, 5))},0.10)",
            customdata=full_text(y, s.fmt, s.symbol), hovertemplate="%{customdata}<extra>" + name + "</extra>")
    fig.update_layout(hovermode="x unified")
    fig.update_xaxes(showgrid=False, showline=True, title_text=s.x_title)
    if s.x_fmt == "date":
        fig.update_xaxes(hoverformat=s.date_format)
        if len(x) <= 12:
            fig.update_xaxes(tickvals=list(x), ticktext=[d.strftime(s.date_format) for d in x])
    elif s.x_fmt == "percent":
        fig.update_xaxes(tickformat=".0%", hoverformat=".1%", range=[0, 1.01])
    fig.update_yaxes(title_text=s.y_title, rangemode="tozero", **_axis_format(s.fmt, s.symbol))


def _hover_rows(s: ChartSpec) -> list[str]:
    """One tooltip per record, listing every measure the chart's table holds."""
    names = {"revenue": ("Sales", "money"), "profit": ("Profit", "money"), "quantity": ("Quantity", "number"),
             "orders": ("Orders", "count"), "margin": ("Margin", "percent"), "share": ("Share of sales", "percent"),
             "records": ("Records", "count"), "customers": ("Customers", "count"), "values": ("Missing values", "count"),
             "missing": ("Share missing", "percent")}
    cols = [c for c in s.data.columns if c in names]
    texts = {c: full_text(s.data[c], names[c][1], s.symbol) for c in cols}
    return ["<br>".join([f"<b>{shorten(label, 70)}</b>"] + [f"{names[c][0]}: {texts[c][i]}" for c in cols])
            for i, label in enumerate(s.data["label"].astype(str))]


def _column(fig: go.Figure, s: ChartSpec, t: Theme) -> None:
    hover = _hover_rows(s)
    for col, name, key in s.series:
        y = s.data[col]
        fig.add_bar(x=s.data["label"].astype(str), y=y, name=name, marker=dict(color=_signed(y, key, t), cornerradius=4),
                    text=text_of(y, s.fmt, s.symbol) if len(y) <= 12 else None, textposition="outside",
                    textfont=dict(color=t.ink), cliponaxis=False, customdata=hover,
                    hovertemplate="%{customdata}<extra></extra>")
    fig.update_xaxes(type="category", showgrid=False, showline=True, title_text=s.x_title)
    fig.update_yaxes(title_text=s.y_title, **_axis_format(s.fmt, s.symbol))
    _room(fig.update_yaxes, s)
    fig.add_hline(y=0, line_color=t.axis, line_width=1)


def _room(update, s: ChartSpec) -> None:
    """Leave space for the value labels at the bar ends."""
    v = s.data[[c for c, _, _ in s.series]].to_numpy(dtype=float)
    v = v[np.isfinite(v)]
    lo, hi = min(0, v.min(initial=0)), max(0, v.max(initial=0))
    pad = (hi - lo or 1) * 0.16
    update(range=[lo - pad * 1.6 if lo < 0 else 0, hi + pad if hi > 0 else pad * 0.2])


def _bar(fig: go.Figure, s: ChartSpec, t: Theme) -> None:
    hover = _hover_rows(s)
    pos = list(range(len(s.data)))
    for col, name, key in s.series:
        v = s.data[col]
        fig.add_bar(y=pos, x=v, name=name, orientation="h", marker=dict(color=_signed(v, key, t), cornerradius=4),
                    text=text_of(v, s.fmt, s.symbol), textposition="outside", textfont=dict(color=t.ink),
                    cliponaxis=False, customdata=hover, hovertemplate="%{customdata}<extra></extra>")
    if len(s.series) > 1:        # per-point colours hide the series colour from the legend
        for tr, (_, _, key) in zip(fig.data, s.series):
            if (s.data[tr.name.lower().replace("sales", "revenue")] >= 0).all():
                tr.marker.color = colour(key, t)
        fig.update_layout(legend_traceorder="normal")
    fig.update_yaxes(tickvals=pos, ticktext=[shorten(x, 30) for x in s.data["label"]], showgrid=False,
                     range=[len(pos) - 0.4, -0.6], tickfont=dict(color=t.ink))
    fig.update_xaxes(title_text=s.x_title, **_axis_format(s.fmt, s.symbol))
    _room(fig.update_xaxes, s)
    fig.add_vline(x=0, line_color=t.axis, line_width=1)
    per_row = 46 if len(s.series) > 1 else 30
    fig.update_layout(height=max(230, 80 + per_row * len(pos)))


def _scatter(fig: go.Figure, s: ChartSpec, t: Theme) -> None:
    col, name, key = s.series[0]
    y = s.data[col]
    fig.add_scatter(x=s.data[s.x], y=y, mode="markers", name=name,
                    marker=dict(size=9, color=_signed(y, key, t), opacity=0.75, line=dict(color=t.surface, width=1)),
                    customdata=_hover_rows(s), hovertemplate="%{customdata}<extra></extra>")
    fig.add_hline(y=0, line_color=t.axis, line_width=1)
    fig.update_layout(height=420, hovermode="closest")
    fig.update_xaxes(title_text=s.x_title, **_axis_format(s.x_fmt, s.symbol))
    fig.update_yaxes(title_text=s.y_title, **_axis_format(s.fmt, s.symbol))


def _heatmap(fig: go.Figure, s: ChartSpec, t: Theme) -> None:
    labels = [shorten(c, 22) for c in s.data.columns]
    pos = list(range(len(labels)))
    z = s.data.to_numpy(dtype=float)
    fig.add_heatmap(z=z, x=pos, y=pos, zmin=-1, zmax=1, xgap=2, ygap=2, text=np.round(z, 2), texttemplate="%{text:.2f}",
                    colorscale=[[0, t.negative], [0.5, t.middle], [1, t.sales]], customdata=[
                        [f"{a} and {b}" for a in s.data.columns] for b in s.data.index],
                    hovertemplate="%{customdata}<br>Correlation: %{z:.2f}<extra></extra>",
                    colorbar=dict(thickness=10, outlinewidth=0, tickvals=[-1, 0, 1]))
    fig.update_xaxes(tickvals=pos, ticktext=labels, showgrid=False)
    fig.update_yaxes(tickvals=pos, ticktext=labels, showgrid=False, autorange="reversed")
    fig.update_layout(height=max(320, 120 + 38 * len(pos)))


def _histogram(fig: go.Figure, s: ChartSpec, t: Theme) -> None:
    lo, hi = s.data["from"], s.data["to"]
    fig.add_bar(x=(lo + hi) / 2, y=s.data["records"], width=(hi - lo) * 0.94, marker=dict(color=t.sales, cornerradius=3),
                customdata=[f"{formatting.full(round(a, 2))} to {formatting.full(round(b, 2))}<br>{n:,} records"
                            for a, b, n in zip(lo, hi, s.data["records"])],
                hovertemplate="%{customdata}<extra></extra>")
    fig.update_xaxes(title_text=s.x_title, showgrid=False, showline=True, tickformat="~s")
    fig.update_yaxes(title_text=s.y_title)


def _box(fig: go.Figure, s: ChartSpec, t: Theme) -> None:
    v = s.data["value"]
    q1, med, q3 = v.quantile([0.25, 0.5, 0.75])
    lo, hi = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
    inside, out = v[(v >= lo) & (v <= hi)], v[(v < lo) | (v > hi)]
    fig.add_box(q1=[q1], median=[med], q3=[q3], lowerfence=[inside.min()], upperfence=[inside.max()], y=[0],
                orientation="h", name="", line=dict(color=t.sales, width=2), whiskerwidth=0.4, width=0.4)
    if len(out):
        shown = out if len(out) <= 1000 else out.sample(1000, random_state=0)
        fig.add_scatter(x=shown, y=np.zeros(len(shown)), mode="markers", name="Outlier",
                        marker=dict(size=8, color=t.series[1], opacity=0.5),
                        hovertemplate="Outlier: %{x:,.2f}<extra></extra>")
    fig.update_yaxes(showticklabels=False, showgrid=False, range=[-0.6, 0.6])
    fig.update_xaxes(title_text=s.x_title, tickformat="~s")
