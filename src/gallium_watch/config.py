"""Load and validate the per-mineral config files."""

from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class UsgsRelease(_Strict):
    """One annual edition of the USGS Mineral Commodity Summaries data release."""

    edition: int
    sciencebase_item: str
    doi: str
    published: date


class UsgsConfig(_Strict):
    commodities: list[str] = Field(min_length=1)
    releases: list[UsgsRelease] = Field(min_length=1)

    def release(self, edition: int | None = None) -> UsgsRelease:
        """Return the requested edition, or the newest one."""
        if edition is None:
            return max(self.releases, key=lambda r: r.edition)
        for release in self.releases:
            if release.edition == edition:
                return release
        known = ", ".join(str(r.edition) for r in self.releases)
        raise ValueError(f"USGS edition {edition} is not configured (known: {known})")


class CensusConfig(_Strict):
    imports_since: int = Field(ge=2010)
    """First year to load. The Census API starts in 2010."""


class FederalRegisterConfig(_Strict):
    since: date
    search_term: str = Field(min_length=1)
    incidental_phrases: list[str] = []
    """Phrases that contain the search term but say nothing about the mineral's supply."""


class NewsConfig(_Strict):
    query: str = Field(min_length=1)
    """A GDELT search. It matches words anywhere in an article, not only in the headline."""


class TradeCode(_Strict):
    code: str
    system: Literal["HS6", "HTS"]
    description: str
    exact: bool
    """False when the code also covers other materials."""
    caution: str | None = None
    """What a reader must know before using the figures. The agent sees it beside every figure."""


class ImportMeasure(_Strict):
    """How to measure one step of the chain from US imports."""

    stage: Literal["primary", "refining", "wafer", "epitaxy", "device"]
    code: str
    measure: Literal["quantity_kg", "value_usd"]
    """Weight for metal. Value for wafers, whose gross weight is mostly not the mineral."""
    label: str


class GraphConfig(_Strict):
    imports: list[ImportMeasure] = Field(min_length=1)
    """The first one is the metal itself."""


class MineralConfig(_Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    name: str
    symbol: str
    abbreviations: dict[str, str] = {}
    """Short forms the agent may use, and the lower-case words they stand for."""
    usgs: UsgsConfig
    census: CensusConfig
    federal_register: FederalRegisterConfig
    news: NewsConfig
    trade_codes: list[TradeCode]
    graph: GraphConfig

    @property
    def us_import_codes(self) -> list[TradeCode]:
        return [code for code in self.trade_codes if code.system == "HTS"]


def load_mineral(path: Path) -> MineralConfig:
    return MineralConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
