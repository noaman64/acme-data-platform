"""The hotels and suppliers that every simulated system shares."""

import tomllib
from datetime import date
from importlib.resources import files
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

RoomType = Literal["standard", "superior", "suite"]


class Record(BaseModel):
    """Refuses unknown fields, so a spelling mistake in the file is caught."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Outlet(Record):
    """A restaurant or bar."""

    code: str
    name: str
    kind: Literal["restaurant", "bar"]
    # Outdoor tables sell more in good weather.
    outdoor_seating: bool = False


class Hotel(Record):
    code: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    name: str
    region: str
    # Limits that roughly surround the UK, to catch swapped or mistyped numbers.
    latitude: Annotated[float, Field(ge=49, le=61)]
    longitude: Annotated[float, Field(ge=-9, le=2)]
    rooms: dict[RoomType, PositiveInt]
    outlets: tuple[Outlet, ...]

    @property
    def total_rooms(self) -> int:
        return sum(self.rooms.values())


class Supplier(Record):
    code: Annotated[str, Field(pattern=r"^SUP\d{3}$")]
    name: str
    category: Literal["food", "drink"]
    # Only currencies that the exchange rate pipeline can convert.
    currency: Literal["GBP", "EUR"]


class Reference(Record):
    hotels: tuple[Hotel, ...]
    suppliers: tuple[Supplier, ...]

    @model_validator(mode="after")
    def codes_are_unique(self) -> Self:
        codes = [hotel.code for hotel in self.hotels]
        codes += [outlet.code for hotel in self.hotels for outlet in hotel.outlets]
        codes += [supplier.code for supplier in self.suppliers]
        repeated = {code for code in codes if codes.count(code) > 1}
        if repeated:
            raise ValueError(f"Codes used more than once: {sorted(repeated)}")
        return self


def load_reference() -> Reference:
    """Read and check the shared file."""
    text = files(__name__).joinpath("reference.toml").read_text(encoding="utf-8")
    return Reference.model_validate(tomllib.loads(text))


def load_bank_holidays(region: str) -> frozenset[date]:
    """The bank holidays in a hotel's region. Scotland has its own."""
    text = files(__name__).joinpath("bank_holidays.toml").read_text(encoding="utf-8")
    nation = "scotland" if region == "Scotland" else "england_and_wales"
    return frozenset(tomllib.loads(text)[nation])
