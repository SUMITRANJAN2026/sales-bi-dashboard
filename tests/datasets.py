"""Synthetic files for tests only. Each mimics the headers and quirks of a common real-world export."""
from __future__ import annotations

import io

import numpy as np
import pandas as pd


def _csv(df: pd.DataFrame, **kw) -> bytes:
    enc = kw.pop("encoding", "utf-8")
    return df.to_csv(index=False, **kw).encode(enc)


def retail_full() -> tuple[str, bytes]:
    """Every field present; multi-line orders, US dates, money as text, a shipping date as a decoy."""
    r = np.random.default_rng(1)
    n = 1500
    orders = np.sort(r.integers(0, 700, n))
    order_day = pd.to_datetime("2022-01-01") + pd.to_timedelta(np.linspace(0, 1094, 700).astype(int), unit="D")
    cust = r.integers(0, 90, 700)
    place = pd.DataFrame({"Region": ["West", "East", "South", "Central"] * 3, "State": [f"State {i}" for i in range(12)]})
    place["City"] = [f"City {i}" for i in range(12)]
    where = place.iloc[r.integers(0, 12, 700)].reset_index(drop=True)
    prod = r.integers(0, 40, n)
    cats = np.array(["Furniture", "Technology", "Office Supplies"])
    sales, disc = r.gamma(2, 120, n).round(2), r.choice([0, 0.1, 0.2, 0.4, 0.7], n)
    days = order_day[orders]
    df = pd.DataFrame({
        "Row ID": range(1, n + 1), "Order ID": [f"CA-{1000 + o}" for o in orders],
        "Order Date": days.strftime("%m/%d/%Y"), "Ship Date": (days + pd.Timedelta(days=4)).strftime("%m/%d/%Y"),
        "Ship Mode": r.choice(["First", "Second", "Standard"], n), "Customer ID": [f"C-{c:03d}" for c in cust[orders]],
        "Customer Name": [f"Person {c}" for c in cust[orders]],
        "Segment": np.array(["Consumer", "Corporate", "Home Office"])[cust[orders] % 3],
        **{c: where[c].to_numpy()[orders] for c in ("City", "State", "Region")},
        "Postal Code": 10000 + orders, "Product ID": [f"P-{p:03d}" for p in prod], "Category": cats[prod % 3],
        "Sub-Category": [f"Sub {p % 9}" for p in prod], "Product Name": [f"Product {p}, size \"L\"" for p in prod],
        "Sales": [f"${s:,.2f}" for s in sales], "Quantity": r.integers(1, 9, n), "Discount": disc,
        "Profit": (sales * (0.35 - disc)).round(2)})
    return "retail_full.csv", _csv(df)


def online_retail() -> tuple[str, bytes]:
    """No sales column, only quantity and price; returns, missing customers, xlsx with two sheets."""
    r = np.random.default_rng(2)
    n = 900
    inv = np.sort(r.integers(536000, 536300, n))
    df = pd.DataFrame({
        "InvoiceNo": inv, "StockCode": r.choice(["85123A", "71053", "00123", "22752"], n),
        "Description": r.choice(["WHITE LANTERN", "RED MUG", "BLUE CLOCK", None], n, p=[.4, .3, .25, .05]),
        "Quantity": r.integers(1, 12, n), "InvoiceDate": pd.Timestamp("2011-01-04 08:26") + pd.to_timedelta((inv - 536000) * 1.1, unit="D"),
        "UnitPrice": r.uniform(1, 9, n).round(2), "CustomerID": np.where(r.random(n) < .2, np.nan, 12000 + inv % 60),
        "Country": r.choice(["United Kingdom", "France", "Germany"], n, p=[.7, .2, .1])})
    df.loc[:19, "Quantity"] *= -1
    out = io.BytesIO()
    with pd.ExcelWriter(out) as w:
        df.to_excel(w, sheet_name="Online Retail", index=False)
        pd.DataFrame({"Info": ["notes"]}).to_excel(w, sheet_name="About", index=False)
    return "online_retail.xlsx", out.getvalue()


def squashed_headers() -> tuple[str, bytes]:
    """Upper-case headers without separators, a region called 'NA', Windows encoding."""
    r = np.random.default_rng(3)
    n = 400
    d = pd.Timestamp("2003-01-06") + pd.to_timedelta(np.sort(r.integers(0, 860, n)), unit="D")
    df = pd.DataFrame({
        "ORDERNUMBER": 10100 + np.arange(n) // 4, "QUANTITYORDERED": r.integers(20, 50, n), "PRICEEACH": r.uniform(30, 100, n).round(2),
        "ORDERLINENUMBER": np.arange(n) % 4 + 1, "SALES": r.uniform(800, 9000, n).round(2),
        "ORDERDATE": [f"{x.month}/{x.day}/{x.year} 0:00" for x in d], "STATUS": "Shipped", "QTR_ID": d.quarter, "MONTH_ID": d.month,
        "YEAR_ID": d.year, "PRODUCTLINE": r.choice(["Classic Cars", "Motorcycles", "Ships"], n), "MSRP": r.integers(40, 200, n),
        "PRODUCTCODE": [f"S{r.integers(10, 30)}_1" for _ in range(n)], "CUSTOMERNAME": r.choice([f"Café {i}" for i in range(30)], n),
        "CITY": r.choice(["NYC", "Reims", "Paris"], n), "STATE": r.choice(["NY", None], n), "COUNTRY": r.choice(["USA", "France"], n),
        "TERRITORY": r.choice(["NA", "EMEA", "APAC"], n)})
    return "squashed.csv", _csv(df, encoding="cp1252")


def supermarket() -> tuple[str, bytes]:
    """Order total called 'Total', profit called 'gross income', no product name. Legacy .xls."""
    import xlwt
    r = np.random.default_rng(4)
    heads = ["Invoice ID", "Branch", "City", "Customer type", "Gender", "Product line", "Unit price", "Quantity", "Tax 5%",
             "Total", "Date", "Payment", "cogs", "gross margin percentage", "gross income", "Rating"]
    book = xlwt.Workbook()
    ws = book.add_sheet("Sheet1")
    for c, h in enumerate(heads):
        ws.write(0, c, h)
    for i in range(1, 301):
        price, q = round(r.uniform(10, 99), 2), int(r.integers(1, 10))
        cogs = price * q
        day = pd.Timestamp("2019-01-01") + pd.Timedelta(days=int(r.integers(0, 89)))
        row = [f"750-{i:04d}", "ABC"[i % 3], ["Yangon", "Mandalay", "Naypyitaw"][i % 3], ["Member", "Normal"][i % 2],
               ["Male", "Female"][i % 2], ["Food", "Sports", "Fashion"][int(r.integers(0, 3))], price, q, cogs * .05, cogs * 1.05,
               day.strftime("%m/%d/%Y"), "Cash", cogs, 4.76, cogs * .05, 7.1]
        for c, v in enumerate(row):
            ws.write(i, c, v)
    out = io.BytesIO()
    book.save(out)
    return "supermarket.xls", out.getvalue()


def monthly_european() -> tuple[str, bytes]:
    """Semicolons, decimal commas, year and month but no date, almost no other fields."""
    rows = [(y, m, f"{1000 * (y - 2021) + 100 * i:,.2f}".replace(",", "x").replace(".", ",").replace("x", "."))
            for y in (2022, 2023, 2024) for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())]
    return "monthly.csv", _csv(pd.DataFrame(rows, columns=["Year", "Month", "Net Sales"]), sep=";")


def no_sales() -> tuple[str, bytes]:
    """Not a sales file at all. The app must stay usable."""
    return "staff.csv", _csv(pd.DataFrame({"Employee": ["Ann", "Bob", "Cy"], "Department": ["HR", "IT", "IT"], "Age": [30, 41, 25]}))


def one_row() -> tuple[str, bytes]:
    return "one.csv", b"Order ID,Order Date,Product,Sales,Profit\nA1,2024-03-05,Pen,10,-2\n"


ALL = {f.__name__: f for f in (retail_full, online_retail, squashed_headers, supermarket, monthly_european, no_sales, one_row)}
