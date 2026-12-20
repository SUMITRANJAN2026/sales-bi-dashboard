"""Detect what each column means (its business role) from its name and contents."""
from __future__ import annotations

import re
from dataclasses import dataclass

import pandas as pd

NUMERIC, DATE, CATEGORY, TEXT, IDENTIFIER, BOOLEAN = (
    "Numerical", "Date / time", "Categorical", "Text", "Identifier", "Boolean")


@dataclass(frozen=True)
class Role:
    key: str
    label: str
    kind: str                     # "number", "date" or "label"
    names: tuple[str, ...]        # known names, best first
    avoid: tuple[str, ...] = ()   # words that rule the role out


ROLES: tuple[Role, ...] = (
    Role("date", "Order date", "date",
         ("order date", "transaction date", "invoice date", "sales date", "sale date", "purchase date",
          "date of purchase", "date of sale", "bill date", "billing date", "order datetime", "order timestamp",
          "order purchase timestamp", "transaction time", "date", "datetime", "timestamp", "order day", "day", "week",
          "created at", "created date", "month year", "period"),
         ("ship", "shipping", "shipped", "delivery", "delivered", "due", "birth", "dob", "return", "returned",
          "required", "join", "signup", "registration", "expiry", "launch", "first", "last", "estimated")),
    Role("year", "Year (if there is no date)", "label",
         ("year", "order year", "sales year", "year id", "fiscal year")),
    Role("month", "Month (if there is no date)", "label",
         ("month", "order month", "sales month", "month id", "month name")),
    Role("order_id", "Order ID", "label",
         ("order id", "order number", "order no", "invoice no", "invoice number", "invoice id", "invoice",
          "transaction id", "transaction number", "transaction no", "bill no", "bill number", "receipt no",
          "receipt number", "receipt id", "sale id", "sales id", "sales order number", "sales order", "order code",
          "order ref", "order", "transaction"),
         ("line", "date", "status", "priority", "quantity", "qty", "value", "amount", "type", "time", "mode")),
    Role("revenue", "Sales / revenue", "number",
         ("total revenue", "revenue", "total sales", "sales", "net sales", "sales amount", "net revenue",
          "total amount", "sale amount", "total price", "gross sales", "gross revenue", "order value",
          "order total", "invoice amount", "transaction amount", "purchase amount", "sales value", "sale value",
          "sales revenue", "turnover", "line total", "total value", "total sale", "amount paid", "net amount",
          "item total", "extended price", "weekly sales", "monthly sales", "daily sales", "grand total",
          "payment value", "amount", "sale price", "total", "sale", "gmv"),
         ("cost", "tax", "discount", "profit", "qty", "quantity", "units", "unit", "target", "id", "margin",
          "shipping", "freight", "forecast", "budget", "rank", "growth", "rep", "person", "prev", "previous",
          "returned", "refund", "count", "price each", "commission")),
    Role("profit", "Profit", "number",
         ("profit", "total profit", "net profit", "gross profit", "profit amount", "order profit",
          "order profit per order", "gross income", "net income", "earnings", "total margin", "gross margin amount"),
         ("pct", "percent", "percentage", "ratio", "rate", "%", "margin")),
    Role("cost", "Total cost", "number",
         ("total cost", "cost", "cogs", "cost of goods sold", "total cogs", "cost amount", "sales cost",
          "total expense"),
         ("unit", "shipping", "freight", "price", "per")),
    Role("unit_cost", "Cost per unit", "number",
         ("unit cost", "cost per unit", "cost price", "product cost", "item cost", "standard cost",
          "purchase price")),
    Role("quantity", "Quantity sold", "number",
         ("quantity", "qty", "units sold", "quantity sold", "order quantity", "quantity ordered", "units",
          "qty sold", "qty ordered", "item quantity", "order item quantity", "items sold", "no of units",
          "number of units", "num of units", "unit sold", "total quantity", "sales quantity", "volume",
          "sales volume", "pieces", "total units"),
         ("price", "cost", "stock", "inventory", "available", "reorder", "returned")),
    Role("unit_price", "Unit price", "number",
         ("unit price", "price per unit", "price each", "selling price", "item price", "product price",
          "retail price", "price", "list price", "rate", "mrp"),
         ("total", "cost", "discount", "tax", "exchange", "growth", "shipping", "interest", "conversion")),
    Role("discount", "Discount", "number",
         ("discount", "discount rate", "discount percent", "discount percentage", "discount pct", "discount %",
          "discount amount", "total discount", "discount applied", "discounts", "order item discount rate",
          "order item discount", "disc", "unit price discount pct", "discount value"),
         ("price", "code", "band", "coupon")),
    Role("product", "Product", "label",
         ("product name", "product", "item name", "item", "product title", "product description",
          "item description", "description", "model", "sku name", "article", "menu item", "brand", "product model"),
         ("category", "type", "price", "cost", "qty", "quantity", "group", "line", "sub", "family", "segment",
          "count", "id", "code", "weight", "size", "color")),
    Role("product_id", "Product ID", "label",
         ("product id", "product code", "stock code", "sku", "sku id", "item id", "item code", "product key",
          "product number", "product card id", "article id", "asin")),
    Role("category", "Category", "label",
         ("category", "product category", "item category", "category name", "product line", "item type",
          "product type", "department", "product group", "product family", "department name", "class", "family"),
         ("sub", "customer", "id", "age", "ship")),
    Role("subcategory", "Sub-category", "label",
         ("sub category", "product sub category", "sub category name", "sub class", "product subtype",
          "item sub category"), ("id",)),
    Role("customer", "Customer name", "label",
         ("customer name", "customer", "client name", "client", "buyer name", "buyer", "customer full name",
          "account name", "account", "member name", "consumer"),
         ("segment", "type", "id", "age", "gender", "city", "state", "country", "region", "email", "phone", "group",
          "category", "rating", "key", "code", "number", "no", "since", "count", "zip", "satisfaction", "market")),
    Role("customer_id", "Customer ID", "label",
         ("customer id", "client id", "customer number", "customer no", "customer code", "customer key", "buyer id",
          "cust id", "user id", "member id", "account id", "customer unique id", "customer email",
          "order customer id")),
    Role("segment", "Customer segment", "label",
         ("customer segment", "segment", "customer type", "client type", "customer group", "customer category",
          "market segment", "client segment", "buyer type", "member type", "customer class"), ("id",)),
    Role("region", "Region", "label",
         ("region", "sales region", "customer region", "order region", "region name", "territory",
          "sales territory", "zone", "market", "area"), ("id", "code", "segment", "manager", "country")),
    Role("country", "Country", "label",
         ("country", "country name", "customer country", "order country", "ship country", "nation",
          "country region"), ("code",)),
    Role("state", "State", "label",
         ("state", "state name", "province", "state province", "order state", "customer state", "ship state",
          "shipping state", "store state"), ("id", "status")),
    Role("city", "City", "label",
         ("city", "city name", "order city", "customer city", "ship city", "shipping city", "store city", "town",
          "store location", "location", "branch"), ("id", "population")),
)
ROLE_BY_KEY = {r.key: r for r in ROLES}
ID_ROLES = {"order_id", "product_id", "customer_id"}


def words(name: str) -> list[str]:
    """'OrderDate', 'order_date' and 'ORDER DATE' all become ['order', 'date']."""
    s = str(name)
    bare = re.sub(r"\([^)]*\)|\[[^\]]*\]", lambda m: " % " if "%" in m.group() else " ", s)
    if bare.strip(" %"):
        s = bare
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", s)
    s = s.replace("%", " % ").replace("#", " number ")
    return [w for w in re.split(r"[^a-z0-9%]+", s.lower()) if w]


_ID_WORDS = {"id", "code", "zip", "postal", "postcode", "pincode", "phone", "mobile", "no", "number", "key", "sku",
             "barcode", "ean", "upc", "index", "serial"}
_ID_SQUASHED = re.compile(r"(number|code|zip|phone|postal)$")


def looks_like_identifier(name: str) -> bool:
    w = words(name)
    if w[:2] in (["number", "of"], ["no", "of"]):     # "Number of items" is a measure
        return False
    return bool(set(w) & _ID_WORDS) or bool(_ID_SQUASHED.search("".join(w)))


def is_number(s: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)


def is_date(s: pd.Series) -> bool:
    return pd.api.types.is_datetime64_any_dtype(s)


def semantic_type(s: pd.Series, name: str) -> str:
    if is_date(s):
        return DATE
    if pd.api.types.is_bool_dtype(s):
        return BOOLEAN
    if looks_like_identifier(name):
        return IDENTIFIER
    if is_number(s):
        w = words(name)
        return CATEGORY if w and w[-1] in {"year", "month", "quarter", "qtr"} else NUMERIC
    n, u = int(s.notna().sum()), s.nunique()
    return TEXT if u > 50 and u / max(n, 1) > 0.9 else CATEGORY


def _name_score(col_words: list[str], role: Role) -> float:
    squashed, col_set = "".join(col_words), set(col_words)
    blocked = any(set(a.split()) <= col_set for a in role.avoid)
    best = 0.0
    for rank, syn in enumerate(role.names):
        syn_words = syn.split()
        if squashed == "".join(syn_words):
            return 100 - rank * 0.5          # an exact known name wins even over an avoid word
        if not blocked and set(syn_words) <= col_set:
            extra = len(col_set) - len(set(syn_words))
            best = max(best, 72 - extra * 9 - rank * 0.5 + 4 * (len(syn_words) - 1))
    return best


def _compatible(s: pd.Series, role: Role) -> bool:
    """Do the column's contents fit the role?"""
    if s.notna().sum() == 0:
        return False
    if role.kind == "date":
        return is_date(s)
    if role.kind == "number":
        return is_number(s)
    if is_date(s):
        return False
    if is_number(s) and role.key not in ID_ROLES | {"year", "month"}:
        # Names and places stored as numbers must at least be whole codes
        return role.key in {"product", "customer", "category", "segment", "region"} and bool((s.dropna() % 1 == 0).all())
    return True


MIN_SCORE = 45


def detect_roles(df: pd.DataFrame) -> tuple[dict[str, str], dict[str, float]]:
    """Best one-to-one assignment of roles to columns: (role -> column, role -> confidence 0-100)."""
    col_words = {c: words(c) for c in df.columns}
    scored = []
    for order, role in enumerate(ROLES):
        for c in df.columns:
            score = _name_score(col_words[c], role)
            if score >= MIN_SCORE and _compatible(df[c], role):
                scored.append((-score, order, str(c), role.key))
    mapping: dict[str, str] = {}
    confidence: dict[str, float] = {}
    for neg, _, col, key in sorted(scored):
        if key not in mapping and col not in mapping.values():
            mapping[key], confidence[key] = col, round(min(-neg, 100), 1)
    if "date" not in mapping:
        dates = [c for c in df.columns if is_date(df[c]) and df[c].notna().any()]
        if len(dates) == 1:      # the only date column, whatever it is called
            mapping["date"], confidence["date"] = dates[0], 40.0
    return mapping, confidence


def role_options(df: pd.DataFrame, role_key: str) -> list[str]:
    """Columns a user may assign to a role by hand."""
    kind = ROLE_BY_KEY[role_key].kind
    test = {"date": is_date, "number": is_number, "label": lambda s: not is_date(s)}[kind]
    return [c for c in df.columns if test(df[c])]
