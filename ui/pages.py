"""The ten pages. They only arrange results; all calculation happens in `core` and `viz`."""
from __future__ import annotations

import sqlite3
from dataclasses import asdict

import pandas as pd
import streamlit as st

from core import history, insights, kpis, profiling, schema
from core.loader import DataLoadError
from core.prepare import CleanOptions
from reports import exports
from ui import components as ui
from ui import state
from viz import charts
from viz.charts import ChartSpec


def _kpis_for(v: state.View, *keys: str):
    found, _ = state.build_kpis(v)
    return [k for k in found if k.key in keys]


# ---------- 1. dashboard ----------

def home() -> None:
    v = ui.need_data("Sales Dashboard")
    if v is None:
        return
    found, period = state.build_kpis(v)
    ui.kpi_cards(found, v.symbol)
    if period:
        st.caption(f"Changes compare with the period just before: {period[0]:%d %b %Y} to {period[1]:%d %b %Y}.")
    items = state.build_insights(v)
    if items:
        head = st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute")
        head.subheader("What stands out")
        head.page_link(ui.PAGES["insights"], label=f"All {len(items)} insights", icon=":material/arrow_forward:")
        risks = [i for i in items if i.kind == insights.RISK][:2]
        ui.insight_cards((risks + [i for i in items if i not in risks])[:4])
    st.subheader("Overview")
    ui.chart_grid(v, ["monthly_trend"], key="home-")
    ui.chart_grid(v, ["category_performance", "sales_by_region", "top_products_sales", "profit_trend"], key="home-")


# ---------- 2. upload ----------

def upload() -> None:
    v = state.view()
    ui.header("Upload Dataset", v, "Start here: upload a CSV or Excel file with one row per sale")
    nonce = st.session_state.setdefault("uploader", 0)
    with st.container(border=True, key="card-upload"):
        up = st.file_uploader("Drag and drop a sales file, or browse for one", type=["csv", "xlsx", "xls"], key=f"up-{nonce}",
                              help="A new file replaces the current one everywhere in the app.")
        st.caption("Files are processed in memory. Only a summary (name, size, KPIs, column mapping) is kept in the local history.")
    if up is not None and st.session_state.get("handled") != up.file_id:
        st.session_state["handled"] = up.file_id
        try:
            state.activate(up.getvalue(), up.name)
        except DataLoadError as exc:
            st.session_state["upload_error"] = f"**{up.name}** could not be used. {exc}"
        else:
            st.session_state.pop("upload_error", None)
            st.toast(f"{up.name} is ready", icon=":material/check_circle:")
        st.rerun()
    if error := st.session_state.get("upload_error"):
        st.error(error + (" The previous dataset is still active." if v else ""))
    if v is None:
        _history()
        return

    ds = v.dataset
    if len(ds.sheets) > 1:
        sheet = st.selectbox("Worksheet", ds.sheets, index=ds.sheets.index(ds.sheet))
        if sheet != ds.sheet:
            try:
                state.activate(ds.data, ds.filename, sheet)
            except DataLoadError as exc:
                st.error(f"Worksheet '{sheet}' could not be used. {exc}")
            else:
                st.rerun()

    row = st.container(horizontal=True, vertical_alignment="center")
    row.success(f"**{ds.filename}** loaded: {v.raw.shape[0]:,} rows and {v.raw.shape[1]:,} columns",
                icon=":material/check_circle:")
    if row.button("Remove dataset", icon=":material/delete:"):
        state.remove()
        st.session_state["uploader"] = nonce + 1
        st.rerun()
    for note in v.load_notes + v.p.notes:
        st.warning(note)

    preview, mapping, cleaning, past = st.tabs(["Preview", "Column mapping", "Cleaning steps", "Upload history"])
    with preview:
        st.caption("The first 100 rows, exactly as uploaded.")
        st.dataframe(v.raw.head(100), hide_index=True, height=380)
        st.markdown("**Columns and detected types**")
        st.dataframe(profiling.columns_table(v.p.df, v.p.types), hide_index=True, column_config={
            "Missing %": st.column_config.NumberColumn(format="%.1f%%")})
    with mapping:
        _mapping_form(v)
    with cleaning:
        _cleaning_form(v)
    with past:
        _history()


NONE, AUTO = "Not available", "Detect automatically"


def _mapping_form(v: state.View) -> None:
    p, ds = v.p, v.dataset
    st.write("Each business field below was matched to a column. Correct any that are wrong. "
             "Your corrections are remembered for files with the same headers.")
    picks: dict[str, str] = {}
    with st.form(f"map-{state.filter_prefix(ds)}"):
        slots = st.columns(3)
        for n, role in enumerate(schema.ROLES):
            col = None if role.key in p.derived else p.mapping.get(role.key)
            names = [c for c in schema.role_options(p.df, role.key) if c not in {p.mapping[r] for r in p.derived}]
            choices = [NONE, *names]
            if role.key in p.derived:
                choices = [f"Calculated: {p.derived[role.key]}", *choices]
                hint = "Calculated from other columns."
            elif col is None:
                hint = "No matching column was found."
            elif role.key in ds.overrides:
                hint = "Set by you."
            else:
                c = p.confidence.get(role.key, 0)
                hint = f"Detected with {'high' if c >= 85 else 'medium' if c >= 60 else 'low'} confidence."
            index = choices.index(col) if col in choices else 0
            picks[role.key] = slots[n % 3].selectbox(role.label, choices, index=index, help=hint,
                                                     key=f"map-{state.filter_prefix(ds)}{role.key}")
        buttons = st.container(horizontal=True)
        apply = buttons.form_submit_button("Apply mapping", type="primary")
        auto = buttons.form_submit_button(AUTO, disabled=not ds.overrides)
    if auto:
        _save_overrides(v, {})
    if apply:
        new = dict(ds.overrides)
        for role, choice in picks.items():
            before = None if role in p.derived else p.mapping.get(role)
            chosen = None if choice == NONE else choice
            if choice.startswith("Calculated: ") and role in p.derived:
                continue
            if chosen != before or (role in p.derived and chosen is None):
                new[role] = chosen
        columns = [c for c in new.values() if c]
        if len(columns) != len(set(columns)):
            st.error("One column is assigned to two fields. Give each field its own column.")
        elif new != ds.overrides:
            _save_overrides(v, new)
        else:
            st.info("Nothing to change: the mapping is already applied.")


def _save_overrides(v: state.View, overrides: dict) -> None:
    state.update(overrides=overrides)
    try:
        history.save_mapping(v.raw.columns, overrides)
    except (sqlite3.Error, OSError):
        pass
    st.toast("Mapping updated", icon=":material/check_circle:")
    st.rerun()


def _cleaning_form(v: state.View) -> None:
    ds, o = v.dataset, v.dataset.options
    st.write("Your file is never changed. These steps apply to a working copy, and you can turn each one off.")
    orders = {"auto": "Automatic", "day": "Day first (31/12/2024)", "month": "Month first (12/31/2024)"}
    units = {"auto": "Automatic", "fraction": "Fraction (0.2 = 20%)", "percent": "Percent (20 = 20%)", "amount": "Money amount"}
    symbols = {None: "Automatic" + (f" ({v.p.currency})" if ds.currency is None and v.p.currency else ""), "": "None",
               "₹": "₹ Rupee", "$": "$ Dollar", "€": "€ Euro", "£": "£ Pound", "¥": "¥ Yen"}
    with st.form(f"clean-{state.filter_prefix(ds)}"):
        a, b = st.columns(2)
        trim = a.checkbox("Trim spaces and mark 'N/A', '-' and similar as missing", o.trim_text)
        convert = a.checkbox("Convert text that holds dates or numbers", o.convert_types)
        empty = a.checkbox("Ignore blank rows and columns", o.drop_empty)
        dups = b.checkbox("Remove duplicate rows", o.drop_duplicates)
        keys = b.checkbox("Remove rows without sales or a date", o.drop_missing_key)
        fill = b.checkbox("Show missing names and categories as 'Unknown'", o.fill_missing_labels)
        x, y, z = st.columns(3)
        order = x.selectbox("Date order", list(orders), list(orders).index(o.date_order), format_func=orders.get)
        unit = y.selectbox("Discount values are", list(units), list(units).index(o.discount_unit), format_func=units.get)
        cur = z.selectbox("Currency symbol", list(symbols), list(symbols).index(ds.currency), format_func=symbols.get)
        if st.form_submit_button("Apply steps", type="primary"):
            state.update(options=CleanOptions(convert, trim, empty, dups, keys, fill, order, unit), currency=cur)
            st.rerun()
    st.markdown("**What was done to the working copy**")
    if v.p.steps:
        st.dataframe(pd.DataFrame([asdict(s) for s in v.p.steps]).rename(
            columns={"name": "Step", "detail": "Detail", "affected": "Values or rows affected"}), hide_index=True)
    else:
        st.caption("Nothing needed changing.")
    if o != CleanOptions() and st.button("Undo my changes", icon=":material/undo:"):
        state.update(options=CleanOptions(), currency=None)
        st.rerun()


def _history() -> None:
    try:
        past = history.recent()
    except (sqlite3.Error, OSError, ValueError):
        st.caption("Upload history is not available on this computer.")
        return
    if past.empty:
        return
    st.markdown("**Recent uploads**")
    st.dataframe(past, hide_index=True)
    if st.button("Clear history", help="Deletes the list of uploads and all saved column mappings."):
        history.clear()
        st.rerun()


# ---------- 3. data overview ----------

def overview() -> None:
    v = ui.need_data("Data Overview")
    if v is None:
        return
    df, p = v.d.df, v.p
    cols = profiling.columns_table(df, p.types)
    dup = int(df.duplicated().sum())
    cards = [("Records", f"{len(df):,}"), ("Columns", f"{df.shape[1]:,}"),
             ("Missing values", f"{int(cols['Missing'].sum()):,}"), ("Duplicate rows", f"{dup:,}"),
             ("Numerical columns", f"{sum(t == schema.NUMERIC for t in p.types.values())}"),
             ("Categorical columns", f"{sum(t == schema.CATEGORY for t in p.types.values())}"),
             ("Date columns", f"{sum(t == schema.DATE for t in p.types.values())}")]
    ui.kpi_cards([kpis.KPI(k, k, "text", k, value=val) for k, val in cards], "")

    quality, columns, numbers, relations, dates = st.tabs(
        ["Data quality", "Columns", "Numerical summary", "Correlation", "Date ranges"])
    with quality:
        for level, msg in profiling.quality_notes(p, df):
            {"ok": st.success, "info": st.info, "warning": st.warning}[level](msg)
        if cols["Missing"].any():
            ui.chart_card(charts.missing_chart(cols))
        if dup:
            with st.expander(f"Show duplicate rows ({dup:,})"):
                st.dataframe(df[df.duplicated(keep=False)].head(200), hide_index=True)
    with columns:
        st.dataframe(cols, hide_index=True, height=min(600, 38 + 35 * len(cols)), column_config={
            "Missing %": st.column_config.NumberColumn(format="%.1f%%")})
        labels = [c for c, t in p.types.items() if t in (schema.CATEGORY, schema.BOOLEAN)]
        if labels:
            pick = st.selectbox("Show the most common values of", labels)
            counts = df[pick].value_counts(dropna=False).head(20).rename_axis(pick).reset_index(name="Records")
            counts["Share"] = counts["Records"] / len(df) * 100
            st.dataframe(counts, hide_index=True, column_config={
                "Share": st.column_config.ProgressColumn(format="%.1f%%", min_value=0, max_value=100)})
    nums = [c for c in profiling.numeric_columns(p) if df[c].notna().any()]
    with numbers:
        if not nums:
            st.info("This file has no numerical columns.")
        else:
            st.dataframe(profiling.numeric_summary(df, nums), hide_index=True, column_config={
                **{c: st.column_config.NumberColumn(format="localized") for c in
                   ("Count", "Sum", "Mean", "Median", "Std. deviation", "Minimum", "25%", "75%", "Maximum", "Outliers")},
                "Outliers %": st.column_config.NumberColumn(format="%.1f%%")})
            st.caption("Outliers lie more than 1.5 times the interquartile range beyond the middle half of the values. "
                       "They are reported, not removed.")
            pick = st.selectbox("Look closer at", nums)
            for slot, spec in zip(st.columns(2), charts.distribution_charts(df[pick], pick)):
                with slot:
                    ui.chart_card(spec)
    with relations:
        corr = profiling.correlations(df, nums)
        if corr is None:
            st.info("Correlation needs at least two numerical columns with varying values.")
        else:
            ui.chart_card(charts.correlation_chart(corr))
            st.caption("1 means two columns rise together, −1 means one falls as the other rises, 0 means no linear link. "
                       "Correlation does not show cause.")
    with dates:
        ranges = profiling.date_ranges(df, p.types)
        if ranges.empty:
            st.info("No date column was found, so time-based charts are not available.")
        else:
            st.dataframe(ranges, hide_index=True)


# ---------- 4-8. analysis ----------

def sales() -> None:
    v = ui.need_data("Sales Analysis")
    if v is None:
        return
    ui.kpi_cards(_kpis_for(v, "revenue", "orders", "quantity", "aov"), v.symbol)
    freq = "Monthly"
    if v.d.has("date", "revenue"):
        freq = st.segmented_control("Interval", ["Daily", "Weekly", "Monthly", "Quarterly", "Yearly"],
                                    default="Monthly", key="sales-freq") or "Monthly"
    ui.chart_grid(v, ["sales_over_time"], options={"sales_over_time": {"freq": freq}}, key="main-")
    ui.chart_grid(v, [i for i in charts.section("sales") if i != "sales_over_time"])


def profit() -> None:
    v = ui.need_data("Profit Analysis")
    if v is None:
        return
    ui.kpi_cards(_kpis_for(v, "profit", "margin", "discount", "revenue"), v.symbol)
    if not v.d.has("profit"):
        st.info("This file has no profit column, and no cost column to calculate it from. If one exists under "
                "another name, set it in **Column mapping** on the Upload Dataset page.")
    ui.chart_grid(v, charts.section("profit"))


def product() -> None:
    v = ui.need_data("Product Analysis")
    if v is None:
        return
    ui.kpi_cards(_kpis_for(v, "best_product", "quantity", "revenue", "profit"), v.symbol)
    top = st.slider("Products per chart", 5, 25, 10, key="top-products") if v.d.has("product") else 10
    ids = charts.section("product")
    ui.chart_grid(v, ids, options={i: {"top": top} for i in ids if "products" in i})


def region() -> None:
    v = ui.need_data("Regional Analysis")
    if v is None:
        return
    ui.kpi_cards(_kpis_for(v, "top_region", "revenue", "profit", "margin"), v.symbol)
    places = [r for r in ("region", "country", "state", "city") if v.d.has(r)]
    ids = charts.section("region")
    top = 15
    if places:
        top = st.slider("Places per chart", 5, 30, 15, key="top-places")
    ui.chart_grid(v, ids, options={i: {"top": top} for i in ids})


def customer() -> None:
    v = ui.need_data("Customer Analysis")
    if v is None:
        return
    ui.kpi_cards(_kpis_for(v, "customers", "aov", "orders", "revenue"), v.symbol)
    top = st.slider("Customers in the ranking", 5, 25, 10, key="top-customers") if v.d.has("customer") else 10
    ui.chart_grid(v, charts.section("customer"), options={"top_customers": {"top": top}})
    if isinstance(state.build_chart(v, "segments_count"), ChartSpec):
        with st.expander("How the behaviour segments work"):
            for name in charts.analysis.SEGMENT_ORDER:
                st.markdown(f"- **{name}**: {charts.analysis.SEGMENT_RULES[name]}")
            st.caption("Customers are ranked against each other within the current selection.")


# ---------- 9. insights ----------

def business_insights() -> None:
    v = ui.need_data("Business Insights")
    if v is None:
        return
    items = state.build_insights(v)
    if not items:
        st.info("No insights could be calculated. They need a sales column and at least one of: date, category, region, "
                "product or customer.")
        return
    st.caption("Calculated from the records in the current selection. They describe patterns, not proven causes.")
    kinds = [k for k in (insights.RISK, insights.GOOD, insights.INFO) if any(i.kind == k for i in items)]
    pick = st.segmented_control("Show", ["All", *kinds], default="All", key="insight-kind") or "All"
    ui.insight_cards([i for i in items if pick in ("All", i.kind)])


# ---------- 10. reports ----------

def reports() -> None:
    v = ui.need_data("Download Reports")
    if v is None:
        return
    found, _ = state.build_kpis(v)
    items = state.build_insights(v)
    st.caption("Every download follows the filters in the sidebar.")
    left, right = st.columns(2)
    with left.container(border=True, key="card-data"):
        st.markdown("**Data and KPIs**")
        st.write(f"{len(v.d.df):,} filtered records, {sum(k.available for k in found)} KPIs.")
        ui.download_csv("Filtered dataset (CSV)", v.d.df, "filtered_dataset.csv", "dl-data")
        ui.download_csv("KPI summary (CSV)", kpis.to_frame(found, v.symbol), "kpi_summary.csv", "dl-kpi")
    with right.container(border=True, key="card-insights"):
        st.markdown("**Business insights**")
        st.write(f"{len(items)} findings with evidence and suggested actions.")
        ui.download_csv("Insights (CSV)", insights.to_frame(items), "business_insights.csv", "dl-ins")
        st.download_button("Insights (text)", insights.to_text(items, "Business insights", [
            f"Source: {v.dataset.filename}", f"Scope: {v.scope}", f"Records: {len(v.d.df):,}"]),
            "business_insights.txt", "text/plain", on_click="ignore", icon=":material/download:")

    specs = {s.title: s for i in charts.REGISTRY if isinstance(s := state.build_chart(v, i), ChartSpec)}
    default = [t for t, s in specs.items() if s.id in exports.REPORT_CHARTS]
    with st.container(border=True, key="card-charts"):
        st.markdown("**PDF report and chart images**")
        st.write("The PDF contains the KPIs, findings, chosen charts and data-quality notes.")
        chosen = st.multiselect("Charts to include", list(specs), default=default,
                                key=f"report|charts|{hash(v.key)}")
        picked = [specs[t] for t in chosen]
        stamp = (v.key, tuple(chosen))
        row = st.container(horizontal=True)
        if row.button("Create PDF report", type="primary", icon=":material/picture_as_pdf:"):
            with st.spinner("Creating the report…"):
                st.session_state["report|pdf"] = (stamp, exports.pdf_report(
                    filename=v.dataset.filename, scope=v.scope, shape=v.d.df.shape, kpis=found, insights=items,
                    specs=picked, quality=profiling.quality_notes(v.p, v.d.df),
                    steps=[f"{s.name}: {s.detail} ({s.affected:,})" for s in v.p.steps], symbol=v.symbol))
        if row.button("Create PNG images", icon=":material/image:", disabled=not picked):
            with st.spinner("Drawing the charts…"):
                st.session_state["report|png"] = (stamp, exports.png_archive(picked))
        for key, label, name, mime in (("report|pdf", "Download PDF report", "sales_report.pdf", "application/pdf"),
                                       ("report|png", "Download PNG images (ZIP)", "charts.zip", "application/zip")):
            made = st.session_state.get(key)
            if made and made[0] == stamp:        # never offer a report made for other filters
                st.download_button(label, made[1], name, mime, key=f"get-{name}", on_click="ignore",
                                   icon=":material/download:")
