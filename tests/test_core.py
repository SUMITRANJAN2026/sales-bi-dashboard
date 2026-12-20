import io

import numpy as np
import pandas as pd
import pytest

from core import analysis, filters, history, insights, kpis, profiling, schema
from core.analysis import Data
from core.filters import Selection
from core.loader import DataLoadError, read_table
from core.prepare import CleanOptions, parse_dates, parse_numbers, prepare
from tests.datasets import ALL


def load(name, options=CleanOptions(), overrides=None):
    filename, data = ALL[name]()
    raw, _ = read_table(data, filename)
    p = prepare(raw, options, overrides)
    return raw, p, Data(p.df, p)


def small(text, **kw):
    raw, _ = read_table(text.encode(), "t.csv")
    p = prepare(raw, **kw)
    return p, Data(p.df, p)


def value(d, key, previous=None):
    return next(k for k in kpis.compute(d, previous) if k.key == key)


# ---------- column detection ----------

EXPECTED = {
    "retail_full": dict(date="Order Date", order_id="Order ID", revenue="Sales", profit="Profit", quantity="Quantity",
                        discount="Discount", product="Product Name", product_id="Product ID", category="Category",
                        subcategory="Sub-Category", customer="Customer Name", customer_id="Customer ID", segment="Segment",
                        region="Region", state="State", city="City"),
    "online_retail": dict(date="InvoiceDate", order_id="InvoiceNo", revenue="Revenue (calculated)", quantity="Quantity",
                          unit_price="UnitPrice", product="Description", product_id="StockCode", customer_id="CustomerID",
                          country="Country"),
    "squashed_headers": dict(date="ORDERDATE", order_id="ORDERNUMBER", revenue="SALES", quantity="QUANTITYORDERED",
                             unit_price="PRICEEACH", product_id="PRODUCTCODE", category="PRODUCTLINE", customer="CUSTOMERNAME",
                             region="TERRITORY", country="COUNTRY", state="STATE", city="CITY", year="YEAR_ID", month="MONTH_ID"),
    "supermarket": dict(date="Date", order_id="Invoice ID", revenue="Total", profit="gross income", cost="cogs",
                        quantity="Quantity", unit_price="Unit price", category="Product line", segment="Customer type", city="City"),
    "monthly_european": dict(date="Date (calculated)", year="Year", month="Month", revenue="Net Sales"),
    "no_sales": dict(category="Department"),
    "one_row": dict(date="Order Date", order_id="Order ID", revenue="Sales", profit="Profit", product="Product"),
}


@pytest.mark.parametrize("name", EXPECTED)
def test_roles(name):
    assert load(name)[1].mapping == EXPECTED[name]


@pytest.mark.parametrize("column,role", [
    ("Total Revenue", "revenue"), ("total_sales", "revenue"), ("SalesAmount", "revenue"), ("Purchase Amount (USD)", "revenue"),
    ("Transaction Date", "date"), ("TransactionDate", "date"), ("Units Sold", "quantity"), ("Qty", "quantity"),
    ("Discount %", "discount"), ("Net Profit", "profit"), ("Client Name", "customer"), ("Sales Region", "region")])
def test_name_variations(column, role):
    values = {"date": "2024-01-05", "customer": "Ann", "region": "West"}.get(role, "5")
    p, _ = small(f"{column},x\n{values},a\n{values},b\n")
    assert p.mapping.get(role) == column


@pytest.mark.parametrize("column", ["Profit Margin %", "Shipping Cost", "Tax", "Sales Rep ID", "Customer Age", "Unit Cost"])
def test_decoys_are_not_money_totals(column):
    p, _ = small(f"{column},x\n5,a\n6,b\n")
    assert not {"revenue", "profit", "cost", "customer"} & set(p.mapping)


# ---------- reading and parsing ----------

@pytest.mark.parametrize("name,data", [
    ("a.csv", b""), ("a.csv", b"   \n"), ("a.csv", b"x,y\n"), ("a.csv", b"\x00\x01\x02\x00"), ("a.xlsx", b"not excel"),
    ("a.xls", b"a,b\n1,2"), ("a.txt", b"a,b\n1,2"), ("noextension", b"a"), ("a.csv", b"a,b\n,\n,\n")])
def test_bad_files_give_friendly_errors(name, data):
    with pytest.raises(DataLoadError):
        read_table(data, name)


def test_malformed_rows_are_counted():
    df, notes = read_table(b"a,b\n1,2\n3,4,5,6\n7,8\n", "a.csv")
    assert len(df) == 2 and "1 malformed" in notes[0]


def test_numbers():
    got = parse_numbers(pd.Series(["₹1,23,456.50", "(250)", "12%", "Rs. 40", "-$3.5", "x", None]))
    np.testing.assert_array_equal(got, [123456.5, -250, 12, 40, -3.5, np.nan, np.nan])
    assert parse_numbers(pd.Series(["1.234,50", "7,25"])).tolist() == [1234.5, 7.25]


def test_dates():
    d, ambiguous = parse_dates(pd.Series(["31/01/2024", "02/03/2024"]))
    assert d.tolist() == [pd.Timestamp(2024, 1, 31), pd.Timestamp(2024, 3, 2)] and not ambiguous
    d, ambiguous = parse_dates(pd.Series(["01/02/2024"]))
    assert d[0] == pd.Timestamp(2024, 1, 2) and ambiguous
    assert parse_dates(pd.Series(["01/02/2024"]), "day")[0][0] == pd.Timestamp(2024, 2, 1)
    assert parse_dates(pd.Series(["2024-02-03", "2024-02-04"]), "day")[0][0] == pd.Timestamp(2024, 2, 3)


def test_excel_serial_and_compact_dates():
    assert small("Order Date,Sales\n45292,1\n45293,2\n")[0].df["Order Date"][0] == pd.Timestamp(2024, 1, 1)
    assert small("Order Date,Sales\n20240131,1\n20240201,2\n")[0].df["Order Date"][0] == pd.Timestamp(2024, 1, 31)


def test_codes_are_not_read_as_dates_or_numbers():
    p, _ = small("SKU,Product,Sales\n00123,May 5 Special,1\n00456,Plain Mug,2\n")
    assert p.df["Product"][0] == "May 5 Special"
    assert p.types["SKU"] == schema.IDENTIFIER


def test_region_na_survives_but_other_na_is_missing():
    p, _ = small("Region,Category,Sales\nNA,NA,1\nEMEA,Toys,2\n")
    assert p.df["Region"][0] == "NA" and pd.isna(p.df["Category"][0])


# ---------- transparency ----------

@pytest.mark.parametrize("name", ALL)
def test_raw_data_is_never_modified(name):
    filename, data = ALL[name]()
    raw, _ = read_table(data, filename)
    before = raw.copy(deep=True)
    prepare(raw, CleanOptions(drop_duplicates=True, drop_missing_key=True, fill_missing_labels=True))
    pd.testing.assert_frame_equal(raw, before)


def test_cleaning_is_optional_and_logged():
    text = "Product,Sales\nPen,1\nPen,1\n,5\nCup,\n"
    assert len(small(text)[0].df) == 4
    p, _ = small(text, opt=CleanOptions(drop_duplicates=True, drop_missing_key=True, fill_missing_labels=True))
    assert p.df["Product"].tolist() == ["Pen", "Unknown"]
    assert {"Removed duplicate rows", "Removed incomplete rows", "Filled missing labels"} <= {s.name for s in p.steps}


def test_manual_mapping():
    p, d = small("A,B,Sales\n1,x,3\n2,y,4\n", overrides={"revenue": "A", "product": "B"})
    assert d.total == 3 and d.col("product") == "B"
    p, _ = small("Qty,Price\n1,3\n", overrides={"revenue": None})
    assert "revenue" not in p.mapping


# ---------- KPIs checked by hand ----------

HAND = ("Order ID,Order Date,Customer,Product,Region,Sales,Profit,Quantity,Discount\n"
        "1,2024-01-10,Ann,Pen,West,100,20,2,0\n1,2024-01-10,Ann,Cup,West,50,-10,1,0.2\n"
        "2,2024-02-10,Bob,Pen,East,200,40,5,0\n3,2024-02-20,Ann,Cup,East,50,10,1,0.2\n")


def test_kpis():
    _, d = small(HAND)
    got = {k.key: k.value for k in kpis.compute(d)}
    assert got == {"revenue": 400, "profit": 60, "orders": 3, "quantity": 9, "aov": pytest.approx(400 / 3), "margin": 0.15,
                   "discount": pytest.approx(0.1), "customers": 2, "best_product": "Pen", "top_region": "East"}


def test_missing_columns_explain_themselves():
    _, d = small("Product,Sales\nPen,1\n")
    for key in ("profit", "orders", "aov", "margin", "customers", "discount"):
        k = value(d, key)
        assert not k.available and "Needs a column for" in k.reason


def test_derived_revenue_and_discount_units():
    assert small("Qty,Unit Price,Discount\n2,10,0.1\n1,5,0\n")[1].total == pytest.approx(23)
    assert small("Qty,Unit Price,Discount %\n2,10,10\n1,5,0\n")[1].total == pytest.approx(23)
    assert small("Qty,Unit Price,Discount Amount\n2,10,2\n1,5,0\n")[1].total == pytest.approx(23)
    p, d = small("Qty,Sales,Unit Cost\n2,10,3\n")
    assert value(d, "profit").value == 4 and "profit" in p.derived


def test_same_name_customers_stay_separate():
    _, d = small("Customer ID,Customer Name,Sales\n1,Ann,5\n2,Ann,7\n")
    assert value(d, "customers").value == 2
    assert analysis.by_customer(d)["label"].tolist() == ["Ann (2)", "Ann (1)"]


@pytest.mark.parametrize("name", ALL)
def test_dimension_totals_add_up(name):
    _, _, d = load(name)
    for role in analysis.DIMENSIONS:
        if d.has(role, "revenue"):
            assert analysis.by_dimension(d, role)["revenue"].sum() == pytest.approx(
                d.s("revenue")[d.s(role).notna()].sum())
    if d.has("date", "revenue"):
        for f in analysis.FREQ.values():
            assert analysis.over_time(d, f)["revenue"].sum() == pytest.approx(d.s("revenue")[d.s("date").notna()].sum())


# ---------- filters ----------

def test_filters_and_previous_period():
    p, _ = small(HAND)
    assert filters.apply(p, Selection(values=(("Region", ("East",)),))).total == 250
    feb = Selection(pd.Timestamp(2024, 2, 1), pd.Timestamp(2024, 2, 20))
    assert filters.apply(p, feb).total == 250
    late = Selection(pd.Timestamp(2024, 2, 5), pd.Timestamp(2024, 2, 20))
    old, start, end = filters.previous_period(p, late)
    assert (start, end) == (pd.Timestamp(2024, 1, 20), pd.Timestamp(2024, 2, 4)) and old.df.empty
    assert filters.previous_period(p, feb) is not None
    assert filters.previous_period(p, Selection(pd.Timestamp(2024, 1, 11), pd.Timestamp(2024, 2, 20))) is None


def test_end_date_includes_times_on_that_day():
    p, _ = small("Date,Sales\n2024-01-01 09:00,1\n2024-01-02 23:30,2\n")
    assert filters.apply(p, Selection(pd.Timestamp(2024, 1, 2), pd.Timestamp(2024, 1, 2))).total == 2


# ---------- insights ----------

def titles(d):
    return [i.title for i in insights.generate(d)]


def test_insights_use_real_numbers():
    _, d = small(HAND)
    found = insights.generate(d)
    loss = next(i for i in found if "losing money" in i.title) if any("losing" in i.title for i in found) else None
    assert loss is None                                  # Cup nets to zero, so nothing loses money overall
    assert any(i.title == "East is the most profitable region" and "50" in i.detail for i in found)


def test_trend_direction_and_partial_month():
    def monthly(values, last_day=28):
        rows = [f"{pd.Timestamp(2024, 1, 1) + pd.DateOffset(months=i):%Y-%m}-{d},{v}" for i, v in enumerate(values) for d in ("02", "28")]
        rows += [f"2024-07-03,1"] if last_day < 25 else []
        return small("Date,Sales\n" + "\n".join(rows) + "\n")[1]
    assert any("down" in t for t in titles(monthly([10, 10, 10, 5, 5, 5])))
    assert any("up" in t for t in titles(monthly([5, 5, 5, 10, 10, 10])))
    # three days of July must not look like a collapse
    assert any("steady" in t for t in titles(monthly([10] * 6, last_day=3)))


def test_discount_losses_found():
    _, _, d = load("retail_full")
    found = [i for i in insights.generate(d) if i.topic == "Discount"]
    assert found[0].kind == insights.RISK and "30–50%" in found[0].detail and "Over 50%" in found[0].detail


def test_no_insights_without_sales():
    assert insights.generate(load("no_sales")[2]) == []


# ---------- profiling, segments, history ----------

def test_profiling():
    p, _ = small("Product,Sales\n" + "\n".join(["Pen,10", "Cup,11", "Hat,12", "Bag,13", "Mat,500", "Mat,500"]) + "\n")
    s = profiling.numeric_summary(p.df, ["Sales"]).iloc[0]
    assert (s["Minimum"], s["Maximum"], s["Median"]) == (10, 500, 12.5)
    assert any("1 rows" in m and "duplicates" in m for _, m in profiling.quality_notes(p, p.df))


def test_rfm_covers_every_customer():
    _, _, d = load("retail_full")
    t = analysis.rfm(d)
    assert len(t) == d.df["Customer ID"].nunique() and set(t["segment"]) <= set(analysis.SEGMENT_ORDER)
    assert t["revenue"].sum() == pytest.approx(d.total)


def test_history(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "DB_PATH", tmp_path / "h.db")
    history.record("a.csv", None, "x", (3, 2), {"Total sales": "₹5"})
    assert history.recent().iloc[0]["Total sales"] == "₹5"
    history.save_mapping(["b", "a"], {"revenue": "a"})
    assert history.load_mapping(["a", "b"]) == {"revenue": "a"}
    history.clear()
    assert history.recent().empty and history.load_mapping(["a", "b"]) == {}
