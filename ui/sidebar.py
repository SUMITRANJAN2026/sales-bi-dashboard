"""Global filter panel. It is drawn on every page, so selections survive navigation."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from core import filters
from core.filters import Selection
from core.prepare import Prepared


def _reset() -> None:
    st.session_state["filter_reset"] = st.session_state.get("filter_reset", 0) + 1


def _dates(p: Prepared, prefix: str) -> tuple[pd.Timestamp | None, pd.Timestamp | None]:
    limits = filters.date_limits(p)
    if limits is None or limits[0] == limits[1]:
        return None, None
    lo, hi = limits
    span = (hi - lo).days + 1
    presets = {"All dates": None}
    for label, days in (("Last 30 days", 30), ("Last 90 days", 90), ("Last 12 months", 365)):
        if span > days:
            presets[label] = (hi - pd.Timedelta(days=days - 1), hi)
    years = range(hi.year, lo.year - 1, -1)
    if len(years) > 1:
        for y in years:
            presets[f"Year {y}"] = (max(lo, pd.Timestamp(y, 1, 1)), min(hi, pd.Timestamp(y, 12, 31)))
    choice = st.selectbox("Date range", [*presets, "Custom range"], key=prefix + "date",
                          help=f"The file covers {lo:%d %b %Y} to {hi:%d %b %Y}. 'Last' ranges count back from its latest date.")
    if choice != "Custom range":
        return presets[choice] or (None, None)
    picked = st.date_input("From and to", (lo.date(), hi.date()), min_value=lo.date(), max_value=hi.date(),
                           key=prefix + "custom", format="DD/MM/YYYY")
    if isinstance(picked, (tuple, list)) and len(picked) == 2:
        return pd.Timestamp(picked[0]), pd.Timestamp(picked[1])
    st.caption("Pick an end date to apply the range.")
    return None, None


def render(p: Prepared, prefix: str) -> Selection:
    with st.sidebar:
        head = st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute")
        head.markdown("**Filters**")
        head.button("Reset filters", on_click=_reset, type="tertiary", icon=":material/restart_alt:")
        start, end = _dates(p, prefix)
        main, other = filters.available(p)
        chosen: list[tuple[str, tuple[str, ...]]] = []

        def pick(label: str, col: str) -> None:
            got = st.multiselect(label, filters.options(p, col), key=prefix + col, placeholder="All")
            if got:
                chosen.append((col, tuple(got)))

        for label, col in main:
            pick(label, col)
        if other:
            with st.expander("More filters"):
                for col in other:
                    pick(col, col)
        if start is None and not main and not other:
            st.caption("This file has no columns to filter on.")
    return Selection(start, end, tuple(chosen))
