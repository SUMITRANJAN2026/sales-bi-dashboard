"""Runs the real app headlessly: every page with every dataset, filters, reset and dataset replacement."""
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from core import history
from tests.datasets import ALL
from ui import state

APP = str(Path(__file__).resolve().parent.parent / "app.py")
PAGE_KEYS = ["home", "upload", "overview", "sales", "profit", "product", "region", "customer", "insights", "reports"]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "DB_PATH", tmp_path / "h.db")


def open_page(monkeypatch, key, name=None):
    """AppTest cannot switch between function pages, so make st.navigation return the wanted one."""
    real = st.navigation

    def choose(groups, **kw):
        real(groups, **kw)
        from ui.components import PAGES
        page = PAGES[key]
        page._can_be_called = True
        return page
    monkeypatch.setattr(st, "navigation", choose)
    at = AppTest.from_file(APP, default_timeout=60)
    if name:
        put(at, name)
    at.run()
    return at


def put(at, name):
    """Same steps as state.activate, without a browser session."""
    from core.loader import file_hash, list_sheets
    from core.prepare import CleanOptions
    filename, data = ALL[name]()
    sheets = list_sheets(data, filename)
    at.session_state["dataset"] = state.Dataset(data, filename, file_hash(data), sheets, sheets[0] if sheets else None, CleanOptions(), {})


def check(at):
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]


@pytest.mark.parametrize("key", PAGE_KEYS)
def test_pages_without_data(monkeypatch, key):
    check(open_page(monkeypatch, key))


@pytest.mark.parametrize("name", ALL)
@pytest.mark.parametrize("key", PAGE_KEYS)
def test_pages_with_data(monkeypatch, key, name):
    check(open_page(monkeypatch, key, name))


def test_filters_reset_and_replacement(monkeypatch):
    at = open_page(monkeypatch, "sales", "retail_full")
    total = len(at.session_state["_view"].d.df)
    region = next(m for m in at.multiselect if m.label == "Region")
    region.set_value(["West"]).run()
    check(at)
    view = at.session_state["_view"]
    assert set(view.d.df["Region"]) == {"West"} and len(view.d.df) < total

    next(s for s in at.selectbox if s.label == "Date range").set_value("Year 2023").run()
    check(at)
    assert set(at.session_state["_view"].d.df["Order Date"].dt.year) == {2023}

    next(b for b in at.button if b.label == "Reset filters").click().run()
    check(at)
    assert len(at.session_state["_view"].d.df) == total
    assert next(m for m in at.multiselect if m.label == "Region").value == []

    next(m for m in at.multiselect if m.label == "Region").set_value(["West"]).run()
    put(at, "online_retail")
    at.run()
    check(at)
    view = at.session_state["_view"]
    assert view.dataset.filename == "online_retail.xlsx" and view.selection.active == 0
    assert "Region" not in [m.label for m in at.multiselect]


def test_mapping_form(monkeypatch):
    at = open_page(monkeypatch, "upload", "retail_full")
    box = next(s for s in at.selectbox if s.label == "Sales / revenue")
    assert box.value == "Sales"
    box.set_value("Not available")
    next(b for b in at.button if b.label == "Apply mapping").click().run()
    check(at)
    assert "revenue" not in at.session_state["_view"].p.mapping
    next(b for b in at.button if b.label == "Detect automatically").click().run()
    check(at)
    assert at.session_state["_view"].p.mapping["revenue"] == "Sales"


def test_pdf_button(monkeypatch):
    at = open_page(monkeypatch, "reports", "one_row")
    next(b for b in at.button if b.label == "Create PDF report").click().run()
    check(at)
    assert at.session_state["report|pdf"][1].startswith(b"%PDF")
