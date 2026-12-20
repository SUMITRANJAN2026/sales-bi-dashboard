"""Every chart, in both renderers and themes, plus the exports, for every dataset and for awkward filters."""
import io
import zipfile

import pytest

from core import filters, insights, kpis, profiling
from core.analysis import Data
from core.filters import Selection
from reports import exports
from tests.datasets import ALL
from tests.test_core import load
from viz import charts, render_plotly, render_static, theme
from viz.charts import ChartSpec, Unavailable


def specs(d):
    built = [charts.build(i, d) for i in charts.REGISTRY]
    for b in built:
        assert isinstance(b, (ChartSpec, Unavailable))
        if isinstance(b, Unavailable):
            assert b.reason.endswith(".")
    return [b for b in built if isinstance(b, ChartSpec)]


@pytest.mark.parametrize("name", ALL)
def test_charts_and_reports(name):
    _, p, d = load(name)
    made = specs(d)
    nums = profiling.numeric_columns(p)
    corr = profiling.correlations(d.df, nums)
    extra = [charts.missing_chart(profiling.columns_table(d.df, p.types)), *(
        [charts.correlation_chart(corr)] if corr is not None else []), *(
        charts.distribution_charts(d.df[nums[0]], nums[0]) if nums else [])]
    for s in made + [e for e in extra if len(e.data)]:
        for t in (theme.LIGHT, theme.DARK):
            render_plotly.figure(s, t).to_json()
        assert render_static.png(s, dpi=50).startswith(b"\x89PNG")
    pdf = exports.pdf_report(filename="a & b <x>.csv", scope="All", shape=d.df.shape, kpis=kpis.compute(d),
                             insights=insights.generate(d), specs=made[:4], quality=profiling.quality_notes(p, d.df),
                             steps=[s.detail for s in p.steps], symbol=p.currency)
    assert pdf.startswith(b"%PDF")
    assert zipfile.ZipFile(io.BytesIO(exports.png_archive(made[:2]))).testzip() is None


def test_expected_charts_exist():
    assert len(specs(load("retail_full")[2])) == len(charts.REGISTRY) - 1        # only 'country' is absent
    assert specs(load("no_sales")[2]) == []


@pytest.mark.parametrize("name", ["retail_full", "online_retail"])
@pytest.mark.parametrize("keep", [0, 1, 2, 7])
def test_tiny_selections(name, keep):
    _, p, _ = load(name)
    d = Data(p.df.head(keep), p)
    kpis.compute(d), insights.generate(d), profiling.quality_notes(p, d.df)
    for s in specs(d):
        render_plotly.figure(s, theme.LIGHT)
        render_static.png(s, dpi=40)


def test_filter_changes_charts():
    _, p, d = load("retail_full")
    west = filters.apply(p, Selection(values=(("Region", ("West",)),)))
    assert charts.build("sales_by_region", west).data["label"].tolist() == ["West"]
    a, b = (charts.build("monthly_trend", x).data["revenue"].sum() for x in (d, west))
    assert 0 < b < a
