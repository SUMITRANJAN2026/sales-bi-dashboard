"""Downloads: CSV, text, PNG archive and the PDF business report."""
from __future__ import annotations

import io
import zipfile
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import CondPageBreak, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.insights import Insight
from core.kpis import KPI
from viz import render_static
from viz.charts import ChartSpec
from viz.theme import LIGHT, Theme

REPORT_CHARTS = (
    "monthly_trend", "yearly_sales", "category_performance", "profit_by_subcategory", "sales_by_region", "region_profit",
    "sales_by_state", "top_products_sales", "top_products_profit", "bottom_products", "discount_margin",
    "top_customers", "customer_contribution", "segments_count")


def csv_bytes(df: pd.DataFrame) -> bytes:
    """UTF-8 with a BOM so Excel shows ₹ and accents correctly."""
    return df.to_csv(index=False).encode("utf-8-sig")


def png_archive(specs: list[ChartSpec], theme: Theme = LIGHT) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for i, s in enumerate(specs, 1):
            z.writestr(f"{i:02d}_{s.id}.png", render_static.png(s, theme))
    return out.getvalue()


# ---------- PDF ----------

_BLUE, _INK, _MUTED, _LINE = (colors.HexColor(c) for c in ("#1b64be", "#191919", "#5f6368", "#d9dce1"))
_KIND = {"Risk": colors.HexColor("#c22f30"), "Strength": colors.HexColor("#006c10"), "Observation": _BLUE}


def _fonts() -> None:
    """DejaVu ships with Matplotlib and covers ₹ and most scripts; the built-in PDF fonts do not."""
    if "Body" not in pdfmetrics.getRegisteredFontNames():
        folder = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
        pdfmetrics.registerFont(TTFont("Body", str(folder / "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("Body-Bold", str(folder / "DejaVuSans-Bold.ttf")))
        pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body", boldItalic="Body-Bold")


def _style(name: str, size: float, **kw) -> ParagraphStyle:
    kw = {"fontName": "Body", "textColor": _INK, "leading": size * 1.4, **kw}
    return ParagraphStyle(name, fontSize=size, **kw)


def _kpi_grid(kpis: list[KPI], symbol: str, width: float) -> Table:
    label, value, small = _style("kl", 7.5, textColor=_MUTED), _style("kv", 13, fontName="Body-Bold"), _style("ks", 7, textColor=_MUTED)
    long_value = _style("kt", 9, fontName="Body-Bold")
    cells = [[Paragraph(escape(k.label), label), Paragraph(escape(k.display(symbol)), long_value if k.kind == "text" else value),
              Paragraph(escape(k.detail), small)] for k in kpis]
    per_row = 4
    cells += [""] * (-len(cells) % per_row)
    t = Table([cells[i:i + per_row] for i in range(0, len(cells), per_row)], colWidths=[width / per_row] * per_row)
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, _LINE), ("INNERGRID", (0, 0), (-1, -1), 0.6, _LINE),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 6),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    return t


def pdf_report(*, filename: str, scope: str, shape: tuple[int, int], kpis: list[KPI], insights: list[Insight],
               specs: list[ChartSpec], quality: list[tuple[str, str]], steps: list[str], symbol: str) -> bytes:
    _fonts()
    out = io.BytesIO()
    margin = 16 * mm
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin,
                            bottomMargin=18 * mm, title="Sales business report", author="Sales BI Dashboard")
    h1 = _style("h1", 20, fontName="Body-Bold")
    h2 = _style("h2", 13, fontName="Body-Bold", textColor=_BLUE, spaceBefore=12, spaceAfter=6)
    h3, body = _style("h3", 10, fontName="Body-Bold"), _style("body", 9)
    muted = _style("muted", 8, textColor=_MUTED)

    story = [Paragraph("Sales business report", h1), Spacer(1, 4),
             Paragraph(f"Source: {escape(filename)}", muted),
             Paragraph(f"Scope: {escape(scope)}", muted),
             Paragraph(f"{shape[0]:,} records, {shape[1]:,} columns. Created {datetime.now():%d %b %Y, %H:%M}.", muted)]

    shown = [k for k in kpis if k.available]
    story.append(Paragraph("Key figures", h2))
    story.append(_kpi_grid(shown, symbol, doc.width) if shown else Paragraph("No KPI could be calculated.", body))
    lacking = [k for k in kpis if not k.available]
    if lacking:
        story += [Spacer(1, 5), Paragraph("Not available: " + escape("; ".join(f"{k.label} ({k.reason.rstrip('.')})" for k in lacking)) + ".", muted)]

    story.append(Paragraph("Important findings", h2))
    for i in insights:
        tag = f'<font color="{_KIND[i.kind].hexval().replace("0x", "#")}">{i.kind}</font>'
        block = [Paragraph(f"{tag} &nbsp; {escape(i.title)}", h3), Paragraph(escape(i.detail), body)]
        if i.action:
            block.append(Paragraph(f"<b>Suggested action:</b> {escape(i.action)}", body))
        story.append(KeepTogether([*block, Spacer(1, 7)]))
    if not insights:
        story.append(Paragraph("No insights could be calculated from the available columns and filters.", body))

    if specs:
        story += [CondPageBreak(110 * mm), Paragraph("Charts", h2)]
        for s in specs:
            image = Image(io.BytesIO(render_static.png(s, LIGHT, width=7.6, title=False)))
            ratio = min(doc.width / image.imageWidth, 150 * mm / image.imageHeight)
            image.drawWidth, image.drawHeight = image.imageWidth * ratio, image.imageHeight * ratio
            image.hAlign = "LEFT"
            parts = [Paragraph(escape(s.title), h3), image]
            if s.note:
                parts.append(Paragraph(escape(s.note), muted))
            story.append(KeepTogether([*parts, Spacer(1, 10)]))

    story += [CondPageBreak(40 * mm), Paragraph("Data quality and preparation", h2)]
    story += [Paragraph("• " + escape(msg), body) for _, msg in quality]
    story += [Paragraph("• " + escape(x), body) for x in steps] or []

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Body", 7.5)
        canvas.setFillColor(_MUTED)
        canvas.drawString(margin, 10 * mm, "Sales BI Dashboard")
        canvas.drawRightString(A4[0] - margin, 10 * mm, f"Page {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()
