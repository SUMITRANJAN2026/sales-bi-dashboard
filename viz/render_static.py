"""Draw a ChartSpec as a PNG with Matplotlib / Seaborn (for downloads and the PDF report)."""
from __future__ import annotations

import io
import threading

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

from core.formatting import compact, percent, shorten
from viz.charts import ChartSpec
from viz.render_plotly import colour, text_of
from viz.theme import LIGHT, Theme

_LOCK = threading.Lock()        # Matplotlib is not thread-safe and Streamlit runs one thread per user
_RC = {"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
       "text.parse_math": False}


def _formatter(fmt: str, symbol: str) -> FuncFormatter:
    if fmt == "percent":
        return FuncFormatter(lambda v, _: percent(v, 0))

    def short(v, _):
        text = compact(v, symbol if fmt == "money" else "")
        return text.replace(".00", "").replace("0K", "0K")
    return FuncFormatter(short)


def png(spec: ChartSpec, t: Theme = LIGHT, width: float = 8.0, title: bool = True, dpi: int = 150) -> bytes:
    with _LOCK, matplotlib.rc_context(_RC):
        rows = len(spec.data)
        height = {"bar": max(2.4, 1.0 + rows * (0.42 if len(spec.series) > 1 else 0.29)),
                  "heatmap": max(3.2, 1.2 + rows * 0.45), "box": 2.2}.get(spec.kind, 3.6)
        fig = Figure(figsize=(width, height), dpi=dpi, facecolor=t.surface, layout="constrained")
        ax = fig.add_subplot(facecolor=t.surface)
        ax.tick_params(colors=t.muted, length=0)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(t.axis)
        ax.set_axisbelow(True)
        _DRAW[spec.kind](ax, spec, t)
        for label in (ax.xaxis.label, ax.yaxis.label):
            label.set_color(t.muted)
        if title:
            ax.set_title(spec.title, loc="left", color=t.ink, fontsize=12, fontweight="bold",
                         pad=26 if len(spec.series) > 1 else 10)
        if len(spec.series) > 1:
            ax.legend(loc="lower left", bbox_to_anchor=(0, 1), ncols=len(spec.series), frameon=False,
                      labelcolor=t.muted, borderaxespad=0.2, handlelength=1.4)
        out = io.BytesIO()
        fig.savefig(out, format="png", facecolor=t.surface)
        return out.getvalue()


def _line(ax, s: ChartSpec, t: Theme) -> None:
    x = s.data[s.x]
    for col, name, key in s.series:
        y, c = s.data[col], colour(key, t)
        ax.plot(x, y, color=c, linewidth=1.8, label=name, marker="o" if len(x) <= 24 and key != "accent" else None, markersize=4)
        if len(s.series) == 1 and y.min() >= 0:
            ax.fill_between(x, y, color=c, alpha=0.1, linewidth=0)
    ax.grid(axis="y", color=t.grid, linewidth=0.8)
    if s.x_fmt == "date":
        loc = mdates.AutoDateLocator(minticks=3, maxticks=9)
        ax.xaxis.set_major_locator(loc)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc))
    elif s.x_fmt == "percent":
        ax.xaxis.set_major_formatter(_formatter("percent", ""))
    ax.yaxis.set_major_formatter(_formatter(s.fmt, s.symbol))
    lowest = np.nanmin(s.data[[c for c, _, _ in s.series]].to_numpy(dtype=float))
    if lowest >= 0:
        ax.set_ylim(bottom=0)
    ax.set_xlabel(s.x_title)
    ax.set_ylabel(s.y_title)


def _colours(v: pd.Series, key: str, t: Theme) -> list[str]:
    return [t.negative if x < 0 else colour(key, t) for x in v]


def _limits(s: ChartSpec) -> tuple[float, float]:
    v = s.data[[c for c, _, _ in s.series]].to_numpy(dtype=float)
    v = v[np.isfinite(v)]
    lo, hi = min(0, v.min(initial=0)), max(0, v.max(initial=0))
    pad = (hi - lo or 1) * 0.14
    return (lo - pad if lo < 0 else 0), (hi + pad if hi > 0 else pad * 0.2)


def _column(ax, s: ChartSpec, t: Theme) -> None:
    col, name, key = s.series[0]
    y, pos = s.data[col].fillna(0), np.arange(len(s.data))
    bars = ax.bar(pos, y, width=0.62, color=_colours(y, key, t), label=name)
    if len(y) <= 12:
        ax.bar_label(bars, text_of(s.data[col], s.fmt, s.symbol), padding=3, color=t.ink, fontsize=8)
    ax.set_xticks(pos, [shorten(v, 16) for v in s.data["label"]], color=t.ink)
    ax.yaxis.set_major_formatter(_formatter(s.fmt, s.symbol))
    ax.grid(axis="y", color=t.grid, linewidth=0.8)
    ax.axhline(0, color=t.axis, linewidth=0.8)
    ax.set_ylim(*_limits(s))
    ax.set_xlabel(s.x_title)
    ax.set_ylabel(s.y_title)


def _bar(ax, s: ChartSpec, t: Theme) -> None:
    pos, n = np.arange(len(s.data)), len(s.series)
    size = 0.72 / n
    for i, (col, name, key) in enumerate(s.series):
        v = s.data[col].fillna(0)
        bars = ax.barh(pos + (i - (n - 1) / 2) * size, v, height=size * 0.92, color=_colours(v, key, t), label=name)
        ax.bar_label(bars, text_of(s.data[col], s.fmt, s.symbol), padding=3, color=t.ink, fontsize=8)
    ax.set_yticks(pos, [shorten(v, 34) for v in s.data["label"]], color=t.ink)
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(_formatter(s.fmt, s.symbol))
    ax.grid(axis="x", color=t.grid, linewidth=0.8)
    ax.axvline(0, color=t.axis, linewidth=0.8)
    ax.set_xlim(*_limits(s))
    ax.set_xlabel(s.x_title)


def _scatter(ax, s: ChartSpec, t: Theme) -> None:
    col, _, key = s.series[0]
    ax.scatter(s.data[s.x], s.data[col], s=26, c=_colours(s.data[col], key, t), alpha=0.75, edgecolors=t.surface,
               linewidths=0.6)
    ax.axhline(0, color=t.axis, linewidth=0.8)
    ax.grid(color=t.grid, linewidth=0.8)
    ax.xaxis.set_major_formatter(_formatter(s.x_fmt, s.symbol))
    ax.yaxis.set_major_formatter(_formatter(s.fmt, s.symbol))
    ax.set_xlabel(s.x_title)
    ax.set_ylabel(s.y_title)


def _heatmap(ax, s: ChartSpec, t: Theme) -> None:
    cmap = LinearSegmentedColormap.from_list("diverging", [t.negative, t.middle, t.sales])
    data = s.data.rename(columns=lambda c: shorten(c, 18), index=lambda c: shorten(c, 18))
    sns.heatmap(data, ax=ax, cmap=cmap, vmin=-1, vmax=1, annot=True, fmt=".2f", linewidths=1.5, linecolor=t.surface,
                cbar_kws={"shrink": 0.7}, annot_kws={"size": 8})
    ax.tick_params(axis="x", rotation=35)
    for label in ax.get_xticklabels():
        label.set_ha("right")


def _histogram(ax, s: ChartSpec, t: Theme) -> None:
    lo, hi = s.data["from"], s.data["to"]
    ax.bar(lo, s.data["records"], width=(hi - lo) * 0.94, align="edge", color=t.sales)
    ax.xaxis.set_major_formatter(_formatter("number", ""))
    ax.grid(axis="y", color=t.grid, linewidth=0.8)
    ax.set_xlabel(s.x_title)
    ax.set_ylabel(s.y_title)


def _box(ax, s: ChartSpec, t: Theme) -> None:
    sns.boxplot(x=s.data["value"], ax=ax, color=t.sales, width=0.4, linecolor=t.muted,
                flierprops=dict(marker="o", markersize=4, markerfacecolor=t.series[1], markeredgewidth=0, alpha=0.5))
    ax.xaxis.set_major_formatter(_formatter("number", ""))
    ax.grid(axis="x", color=t.grid, linewidth=0.8)
    ax.set_xlabel(s.x_title)


_DRAW = {"line": _line, "column": _column, "bar": _bar, "scatter": _scatter, "heatmap": _heatmap,
         "histogram": _histogram, "box": _box}
