"""Colours for both themes. Series order is colour-blind safe, so do not reorder it."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Theme:
    name: str
    surface: str
    page: str
    ink: str
    muted: str
    grid: str
    axis: str
    border: str
    series: tuple[str, ...]
    middle: str                 # neutral midpoint of the diverging scale
    good: str
    bad: str

    @property
    def sales(self) -> str:
        return self.series[0]

    @property
    def profit(self) -> str:
        return self.series[2]

    @property
    def negative(self) -> str:
        return self.series[7]


LIGHT = Theme("light", "#ffffff", "#f3f4f6", "#191919", "#5f6368", "#e7e7e7", "#c2c2c2", "rgba(11,11,11,0.10)",
              ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"),
              "#efefef", "#006c10", "#c22f30")
DARK = Theme("dark", "#191919", "#0b0b0b", "#efefef", "#9c9c9c", "#303030", "#474747", "rgba(255,255,255,0.12)",
             ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"),
             "#383838", "#53c556", "#f08080")


def get(name: str | None) -> Theme:
    return DARK if name == "dark" else LIGHT
