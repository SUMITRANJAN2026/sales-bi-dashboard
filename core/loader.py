"""Read uploaded CSV / Excel bytes into a raw DataFrame, with friendly errors."""
from __future__ import annotations

import csv
import hashlib
import io
from pathlib import Path

import pandas as pd

SUPPORTED = ("csv", "xlsx", "xls")
_ENCODINGS = ("utf-8-sig", "cp1252", "latin-1")
# pandas' default list without "NA": it is often a real value (North America).
# core.prepare decides per column whether "NA" means missing.
_NA_VALUES = ["", "#N/A", "#N/A N/A", "#NA", "N/A", "NULL", "NaN", "None", "nan", "null", "<NA>", "n/a"]


class DataLoadError(Exception):
    """Raised with a message that is safe to show to the user."""


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def extension(filename: str) -> str:
    return Path(filename).suffix.lower().lstrip(".")


def list_sheets(data: bytes, filename: str) -> list[str]:
    """Sheet names for Excel files; an empty list for CSV."""
    if extension(filename) not in ("xlsx", "xls"):
        return []
    try:
        with pd.ExcelFile(io.BytesIO(data)) as book:
            return [str(s) for s in book.sheet_names]
    except Exception as exc:
        raise DataLoadError(
            "This file could not be opened as an Excel workbook. It may be corrupted, "
            "password-protected, or a different format with an Excel extension."
        ) from exc


def _decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError as exc:
            raise DataLoadError("The text encoding of this CSV file could not be recognised.") from exc
    if b"\x00" in data[:4096]:
        raise DataLoadError("This file contains binary data and is not a valid CSV file.")
    for enc in _ENCODINGS:
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise DataLoadError("The text encoding of this CSV file could not be recognised.")


def _delimiter(text: str) -> str:
    """Pick the delimiter that splits the first lines most consistently."""
    lines = [ln for ln in text[:20000].splitlines() if ln.strip()][:20]
    best, best_score = ",", 0.0
    for delim in (",", ";", "\t", "|"):
        widths = [len(r) for r in csv.reader(lines, delimiter=delim)]
        if not widths or widths[0] < 2:
            continue
        score = widths[0] * sum(w == widths[0] for w in widths) / len(widths)
        if score > best_score:
            best, best_score = delim, score
    return best


def _read_csv(data: bytes) -> tuple[pd.DataFrame, int]:
    text = _decode(data)
    if not text.strip():
        raise DataLoadError("The file is empty.")
    opts = dict(sep=_delimiter(text), keep_default_na=False, na_values=_NA_VALUES, index_col=False)
    bad: list[int] = []

    def skip(fields: list[str]) -> None:
        bad.append(len(fields))

    try:
        df = pd.read_csv(io.StringIO(text), low_memory=False, **opts)
    except pd.errors.EmptyDataError as exc:
        raise DataLoadError("The file is empty.") from exc
    except pd.errors.ParserError:
        # Some rows have extra fields: use the tolerant parser and count what is skipped.
        try:
            df = pd.read_csv(io.StringIO(text), engine="python", on_bad_lines=skip, **opts)
        except Exception as exc:
            raise DataLoadError(f"The CSV file could not be parsed: {exc}") from exc
    return df, len(bad)


def read_table(data: bytes, filename: str, sheet: str | None = None) -> tuple[pd.DataFrame, list[str]]:
    """Return (raw DataFrame, warnings). Raises DataLoadError for unusable files."""
    ext = extension(filename)
    if ext not in SUPPORTED:
        raise DataLoadError(f"'.{ext}' files are not supported. Upload a CSV, XLSX or XLS file.")
    if not data:
        raise DataLoadError("The file is empty.")

    notes: list[str] = []
    if ext == "csv":
        df, n_bad = _read_csv(data)
        if n_bad:
            notes.append(f"{n_bad:,} malformed row(s) had too many fields and were skipped while reading the CSV.")
    else:
        sheets = list_sheets(data, filename)
        try:
            df = pd.read_excel(io.BytesIO(data), sheet_name=sheet if sheet in sheets else 0,
                               keep_default_na=False, na_values=_NA_VALUES)
        except Exception as exc:
            raise DataLoadError(f"The selected worksheet could not be read: {exc}") from exc

    if df.shape[1] == 0:
        raise DataLoadError("No columns were found in this file.")
    if df.dropna(how="all").empty:
        raise DataLoadError("The file has column headers but no data rows.")
    df.columns = _unique_names(df.columns)
    return df.reset_index(drop=True), notes


def _unique_names(columns) -> list[str]:
    out: list[str] = []
    for i, col in enumerate(columns):
        base = " ".join(str(col).split()) or f"Column {i + 1}"
        name, n = base, 2
        while name in out:
            name, n = f"{base} ({n})", n + 1
        out.append(name)
    return out
