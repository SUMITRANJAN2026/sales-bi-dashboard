"""Reusable interface pieces: styling, header, KPI cards, chart cards, insight cards."""
from __future__ import annotations

from html import escape

import pandas as pd
import streamlit as st

from core.insights import Insight
from core.kpis import KPI
from reports.exports import csv_bytes
from ui import state
from ui.state import View
from viz import render_plotly, render_static, theme
from viz.charts import ChartSpec, Unavailable

PAGES: dict[str, st.Page] = {}      # filled by app.py


def active_theme() -> theme.Theme:
    return theme.get(st.context.theme.type)


def inject_css() -> None:
    t = active_theme()
    st.html(f"""<style>
    .block-container {{ padding-top: 4rem; padding-bottom: 3rem; max-width: 1500px; }}
    [data-testid="stMain"] [data-testid="stVerticalBlockBorderWrapper"],
    [class*="st-key-card"] {{ background: {t.surface}; }}
    [data-testid="stSidebar"] {{ border-right: 1px solid {t.border}; }}
    .bi-head h1 {{ font-size: 1.6rem; font-weight: 650; margin: 0; padding: 0; color: {t.ink}; }}
    .bi-head p {{ color: {t.muted}; margin: .2rem 0 0; font-size: .9rem; overflow-wrap: anywhere; }}
    .bi-kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 12px; }}
    .bi-kpi {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px; padding: 12px 14px; min-width: 0; }}
    .bi-kpi .l {{ color: {t.muted}; font-size: .8rem; }}
    .bi-kpi .v {{ color: {t.ink}; font-size: 1.55rem; font-weight: 650; line-height: 1.3; }}
    .bi-kpi .v.t {{ font-size: 1.02rem; line-height: 1.35; padding: .28rem 0; overflow-wrap: anywhere;
        display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }}
    .bi-kpi .s {{ color: {t.muted}; font-size: .76rem; line-height: 1.35; }}
    .bi-kpi .up {{ color: {t.good}; font-weight: 600; }} .bi-kpi .down {{ color: {t.bad}; font-weight: 600; }}
    .bi-kpi.off .v {{ color: {t.muted}; font-size: 1.02rem; font-weight: 500; padding: .28rem 0; }}
    .bi-title {{ color: {t.ink}; font-weight: 600; font-size: 1rem; }}
    .bi-note {{ color: {t.muted}; font-size: .8rem; }}
    .bi-ins {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px; padding: 14px 16px; height: 100%; }}
    .bi-ins .k {{ font-size: .78rem; font-weight: 600; }}
    .bi-ins h3 {{ font-size: 1.02rem; font-weight: 600; margin: .15rem 0 .3rem; padding: 0; color: {t.ink}; overflow-wrap: anywhere; }}
    .bi-ins p {{ margin: 0; font-size: .9rem; line-height: 1.5; color: {t.ink}; overflow-wrap: anywhere; }}
    .bi-ins p.a {{ margin-top: .45rem; color: {t.muted}; }}
    .bi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 420px), 1fr)); gap: 12px; }}
    </style>""")


def header(title: str, v: View | None, subtitle: str = "") -> None:
    if v is None:
        line = subtitle or "No dataset loaded"
    else:
        shown, total = len(v.d.df), len(v.p.df)
        count = f"{total:,} records" if shown == total else f"{shown:,} of {total:,} records"
        sheet = f" ({v.dataset.sheet})" if len(v.dataset.sheets) > 1 else ""
        line = f"{v.dataset.filename}{sheet} · {count} · {v.scope}"
    st.html(f'<div class="bi-head"><h1>{escape(title)}</h1><p>{escape(line)}</p></div>')


def need_data(title: str) -> View | None:
    """Draw the header; without usable data, explain what to do and return None."""
    v = state.view()
    header(title, v)
    if v is None:
        with st.container(border=True, key="card-empty"):
            st.markdown("**Upload a sales file to see this page**")
            st.write("Use a CSV or Excel file with one row per sale. The columns are detected automatically.")
            st.page_link(PAGES["upload"], label="Go to Upload Dataset", icon=":material/upload_file:")
        return None
    if v.d.df.empty:
        st.warning("No records match the current filters. Widen them or select **Reset filters** in the sidebar.")
        return None
    return v


# ---------- KPI cards ----------

def _change(k: KPI) -> str:
    c = k.change
    if c is None:
        return ""
    text = f"{c * 100:+.1f} pts" if k.kind == "percent" else f"{c * 100:+.1f}%"
    tone = "" if k.key == "discount" or abs(c) < 0.0005 else ("up" if c > 0 else "down")
    return f'<span class="{tone}">{"▲" if c > 0 else "▼" if c < 0 else ""} {text}</span> vs previous period'


def kpi_cards(kpis: list[KPI], symbol: str) -> None:
    cards = []
    for k in kpis:
        tip = escape(k.definition, quote=True)
        if k.available:
            cls = "v t" if k.kind == "text" else "v"
            sub = _change(k) or escape(k.detail)
            cards.append(f'<div class="bi-kpi" title="{tip}"><div class="l">{escape(k.label)}</div>'
                         f'<div class="{cls}">{escape(k.display(symbol))}</div><div class="s">{sub}</div></div>')
        else:
            cards.append(f'<div class="bi-kpi off" title="{tip}"><div class="l">{escape(k.label)}</div>'
                         f'<div class="v">Not available</div><div class="s">{escape(k.reason)}</div></div>')
    st.html(f'<div class="bi-kpis">{"".join(cards)}</div>')


# ---------- charts ----------

def chart_card(spec: ChartSpec, key: str = "") -> None:
    key = key or spec.id
    with st.container(border=True, key=f"card-{key}", height="stretch"):
        st.html(f'<div class="bi-title">{escape(spec.title)}</div>')
        st.plotly_chart(
            render_plotly.figure(spec, active_theme()), theme=None, key=f"plot-{key}", width="stretch",
            config={"displaylogo": False, "scrollZoom": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"],
                    "toImageButtonOptions": {"format": "png", "filename": spec.id, "scale": 2}})
        if spec.note:
            st.html(f'<div class="bi-note">{escape(spec.note)}</div>')
        foot = st.container(horizontal=True, vertical_alignment="center")
        with foot.popover("Table", type="tertiary", icon=":material/table_chart:"):
            st.dataframe(_table(spec), hide_index=spec.kind != "heatmap", width=520, height=320)
        foot.download_button("PNG", data=lambda: render_static.png(spec), file_name=f"{spec.id}.png", mime="image/png",
                             key=f"png-{key}", on_click="ignore", type="tertiary", icon=":material/download:")


_NAMES = {"label": "Name", "period": "Period", "revenue": "Sales", "profit": "Profit", "quantity": "Quantity",
          "orders": "Orders", "margin": "Margin", "share": "Share of sales", "average": "Moving average",
          "records": "Records", "customers": "Customers", "missing": "Missing", "values": "Missing values",
          "frequency": "Average purchases", "recency_days": "Average days since last purchase", "from": "From", "to": "To"}


def _table(spec: ChartSpec) -> pd.DataFrame:
    if spec.id == "customer_contribution":
        return spec.data.rename(columns={"customers": "Share of customers", "revenue": "Share of sales"})
    t = spec.data.rename(columns=_NAMES)
    if "Period" in t:
        t["Period"] = t["Period"].dt.date
    return t if spec.kind == "heatmap" else t.round(4)


def chart_grid(v: View, ids: list[str], columns: int = 2, options: dict[str, dict] | None = None,
               key: str = "") -> int:
    """Draw every chart that can be made, then list the others with the reason. Returns the number drawn."""
    built = [state.build_chart(v, i, **(options or {}).get(i, {})) for i in ids]
    ready = [b for b in built if isinstance(b, ChartSpec)]
    for i in range(0, len(ready), columns):
        row = ready[i:i + columns]
        for slot, spec in zip(st.columns(len(row)), row):
            with slot:
                chart_card(spec, f"{key}{spec.id}")
    unavailable([b for b in built if isinstance(b, Unavailable)], nothing_shown=not ready)
    return len(ready)


def unavailable(items: list[Unavailable], nothing_shown: bool = False) -> None:
    if not items:
        return
    with st.expander(f"{len(items)} chart{'s' if len(items) > 1 else ''} not available for this data",
                     expanded=nothing_shown, icon=":material/info:"):
        for u in items:
            st.markdown(f"**{u.title}**: {u.reason}")
        st.page_link(PAGES["upload"], label="Check the column mapping", icon=":material/tune:")


# ---------- insights ----------

_ICONS = {"Risk": "▲", "Strength": "●", "Observation": "■"}


def insight_cards(items: list[Insight]) -> None:
    t = active_theme()
    tones = {"Risk": t.bad, "Strength": t.good, "Observation": t.sales}
    cards = []
    for i in items:
        action = f'<p class="a"><b>Suggested action:</b> {escape(i.action)}</p>' if i.action else ""
        cards.append(f'<div class="bi-ins"><div class="k" style="color:{tones[i.kind]}">{_ICONS[i.kind]} {i.kind} · '
                     f'{escape(i.topic)}</div><h3>{escape(i.title)}</h3><p>{escape(i.detail)}</p>{action}</div>')
    st.html(f'<div class="bi-grid">{"".join(cards)}</div>')


def download_csv(label: str, df: pd.DataFrame, name: str, key: str) -> None:
    st.download_button(label, data=lambda: csv_bytes(df), file_name=name, mime="text/csv", key=key, on_click="ignore",
                       icon=":material/download:")
