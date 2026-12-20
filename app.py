"""Sales BI Dashboard. Start with: streamlit run app.py"""
from __future__ import annotations

import logging

import streamlit as st

from core.loader import DataLoadError
from ui import components, pages, sidebar, state

st.set_page_config(page_title="Sales BI Dashboard", page_icon=":material/monitoring:", layout="wide")

PAGES = {
    "home": st.Page(pages.home, title="Dashboard", icon=":material/dashboard:", url_path="dashboard", default=True),
    "upload": st.Page(pages.upload, title="Upload Dataset", icon=":material/upload_file:", url_path="upload"),
    "overview": st.Page(pages.overview, title="Data Overview", icon=":material/table_view:", url_path="data-overview"),
    "sales": st.Page(pages.sales, title="Sales Analysis", icon=":material/trending_up:", url_path="sales"),
    "profit": st.Page(pages.profit, title="Profit Analysis", icon=":material/account_balance:", url_path="profit"),
    "product": st.Page(pages.product, title="Product Analysis", icon=":material/inventory_2:", url_path="products"),
    "region": st.Page(pages.region, title="Regional Analysis", icon=":material/map:", url_path="regions"),
    "customer": st.Page(pages.customer, title="Customer Analysis", icon=":material/groups:", url_path="customers"),
    "insights": st.Page(pages.business_insights, title="Business Insights", icon=":material/lightbulb:", url_path="insights"),
    "reports": st.Page(pages.reports, title="Download Reports", icon=":material/download:", url_path="reports"),
}
components.PAGES.update(PAGES)


def build_view() -> None:
    """Load (from cache), prepare and filter the active dataset for whichever page is open."""
    st.session_state["_view"] = None
    ds = state.current()
    if ds is None:
        st.sidebar.caption("Filters appear here once a dataset is loaded.")
        return
    raw, notes = state.load(ds)
    p = state.prepared(ds, raw)
    selection = sidebar.render(p, state.filter_prefix(ds))
    st.session_state["_view"] = state.make_view(ds, p, raw, notes, selection)


page = st.navigation({
    "Start": [PAGES["home"], PAGES["upload"], PAGES["overview"]],
    "Analysis": [PAGES[k] for k in ("sales", "profit", "product", "region", "customer")],
    "Results": [PAGES["insights"], PAGES["reports"]],
}, expanded=True)
components.inject_css()
try:
    build_view()
    page.run()
except DataLoadError as exc:
    st.error(str(exc))
except Exception:        # last resort: keep the app usable; Streamlit's own control flow is not an Exception
    logging.getLogger("sales_bi").exception("Page failed")
    st.error("This page could not be drawn for the current data. Check the column mapping on the Upload Dataset page, "
             "or reset the filters. The technical details are in the terminal.")
st.sidebar.caption("Light or dark theme: open the ⋮ menu at the top right.")
