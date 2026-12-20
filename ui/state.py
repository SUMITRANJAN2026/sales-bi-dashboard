"""Session state and cached processing. Pages read everything through `view()`."""
from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass, replace

import pandas as pd
import streamlit as st

from core import filters, history, insights, kpis, loader
from core.analysis import Data
from core.filters import Selection
from core.prepare import CleanOptions, Prepared, prepare
from viz import charts


@dataclass
class Dataset:
    data: bytes
    filename: str
    hash: str
    sheets: list[str]
    sheet: str | None
    options: CleanOptions
    overrides: dict[str, str | None]
    currency: str | None = None          # None = detected


@dataclass
class View:
    """Everything a page needs: the dataset, its meaning and the filtered records."""
    dataset: Dataset
    raw: pd.DataFrame
    load_notes: list[str]
    p: Prepared
    d: Data
    selection: Selection
    key: tuple

    @property
    def symbol(self) -> str:
        return self.p.currency

    @property
    def scope(self) -> str:
        return filters.describe(self.selection, self.p)


# cache_resource: returns the shared object without copying it. Nothing may modify these results.
@st.cache_resource(max_entries=6, show_spinner="Reading the file…")
def _load(file_hash: str, ext: str, sheet: str | None, _data: bytes, _name: str):
    return loader.read_table(_data, _name, sheet)


@st.cache_resource(max_entries=12, show_spinner="Analysing the columns…")
def _prepare(key: tuple, _raw: pd.DataFrame) -> Prepared:
    _, _, _, options, overrides = key
    return prepare(_raw, options, dict(overrides))


@st.cache_resource(max_entries=24, show_spinner=False)
def _filtered(key: tuple, selection: Selection, _p: Prepared) -> Data:
    return filters.apply(_p, selection)


@st.cache_data(max_entries=600, show_spinner=False)
def _chart(key: tuple, chart_id: str, options: tuple, _d: Data):
    return charts.build(chart_id, _d, **dict(options))


@st.cache_data(max_entries=60, show_spinner=False)
def _insights(key: tuple, _d: Data):
    return insights.generate(_d)


@st.cache_data(max_entries=60, show_spinner=False)
def _kpis(key: tuple, _d: Data, _p: Prepared, _sel: Selection):
    prev = filters.previous_period(_p, _sel)
    return kpis.compute(_d, prev[0] if prev else None), prev[1:] if prev else None


def build_chart(v: View, chart_id: str, **options):
    return _chart(v.key, chart_id, tuple(sorted(options.items())), v.d)


def build_insights(v: View):
    return _insights(v.key, v.d)


def build_kpis(v: View):
    """(KPIs, (start, end) of the comparison period or None)."""
    return _kpis(v.key, v.d, v.p, v.selection)


# ---------- dataset lifecycle ----------

def current() -> Dataset | None:
    return st.session_state.get("dataset")


def _key(ds: Dataset) -> tuple:
    return ds.hash, loader.extension(ds.filename), ds.sheet, ds.options, tuple(sorted(ds.overrides.items()))


def load(ds: Dataset) -> tuple[pd.DataFrame, list[str]]:
    return _load(ds.hash, loader.extension(ds.filename), ds.sheet, ds.data, ds.filename)


def prepared(ds: Dataset, raw: pd.DataFrame) -> Prepared:
    p = _prepare(_key(ds), raw)
    return p if ds.currency is None else replace(p, currency=ds.currency)


def activate(data: bytes, filename: str, sheet: str | None = None) -> None:
    """Validate a file, then make it the active dataset. Raises DataLoadError and keeps the old one on failure."""
    sheets = loader.list_sheets(data, filename)
    ds = Dataset(data, filename, loader.file_hash(data), sheets, sheet or (sheets[0] if sheets else None),
                 CleanOptions(), {})
    raw, _ = load(ds)
    try:
        ds.overrides = history.load_mapping(raw.columns)
    except (sqlite3.Error, OSError, ValueError):
        pass                       # history is optional
    p = prepared(ds, raw)
    # New object, new filters: nothing from the previous dataset survives
    for k in [k for k in st.session_state if str(k).startswith(("flt|", "report|"))]:
        del st.session_state[k]
    st.session_state["dataset"] = ds
    try:
        shown = {k.label: k.display(p.currency) for k in kpis.compute(Data(p.df, p)) if k.available}
        history.record(filename, ds.sheet, ds.hash, raw.shape, shown)
    except (sqlite3.Error, OSError):
        pass


def update(**changes) -> None:
    st.session_state["dataset"] = replace(current(), **changes)


def remove() -> None:
    st.session_state.pop("dataset", None)


def filter_prefix(ds: Dataset) -> str:
    """Widget keys change with the dataset, its settings and each reset, so filters start clean."""
    digest = hashlib.md5(repr(_key(ds)).encode()).hexdigest()[:10]
    return f"flt|{digest}|{st.session_state.get('filter_reset', 0)}|"


def make_view(ds: Dataset, p: Prepared, raw: pd.DataFrame, notes: list[str], sel: Selection) -> View:
    key = (*_key(ds), p.currency, sel)
    d = _filtered(key, sel, p)
    return View(ds, raw, notes, p, d, sel, key)


def view() -> View | None:
    return st.session_state.get("_view")
