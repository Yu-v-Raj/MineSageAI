"""Deterministic unit and currency normalisation.

Every comparison between a plan value and a regulatory threshold happens in canonical units defined here.
Unknown units raise `UnitError` — they are never guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


class UnitError(ValueError):
    pass


@dataclass(frozen=True)
class UnitDef:
    dimension: str
    factor: float  # multiply by factor to get canonical unit


# canonical units: length=m, area=ha, volume_rate=KLD (kilolitres/day), mass_rate=tpa (tonnes/year),
# power=kW, time=years, angle=deg, percent=%, count=count, mass=tonnes, currency handled separately.
CANONICAL = {
    "length": "m",
    "area": "ha",
    "volume_rate": "KLD",
    "mass_rate": "tpa",
    "power": "kW",
    "time": "years",
    "angle": "deg",
    "percent": "%",
    "count": "count",
    "mass": "tonnes",
    "currency": "INR",
    "boolean": "bool",
    "text": "text",
}

_UNITS: dict[str, UnitDef] = {}


def _reg(dimension: str, factor: float, *aliases: str) -> None:
    for a in aliases:
        _UNITS[a.lower()] = UnitDef(dimension, factor)


_reg("length", 1.0, "m", "metre", "metres", "meter", "meters", "mtr")
_reg("length", 1000.0, "km", "kilometre", "kilometres", "kilometer", "kilometers")
_reg("length", 0.01, "cm", "centimetre", "centimetres")
_reg("length", 0.3048, "ft", "feet", "foot")
_reg("area", 1.0, "ha", "hectare", "hectares", "hec")
_reg("area", 0.0001, "m2", "sq m", "sqm", "square metre", "square metres", "square meter", "square meters")
_reg("area", 100.0, "km2", "sq km", "square kilometre", "square kilometres")
_reg("area", 0.40468564224, "acre", "acres")
_reg("volume_rate", 1.0, "kld", "kl/day", "kl/d", "kl per day", "kilolitres/day", "kiloliters/day", "kilolitre/day",
     "kiloliter/day", "kilo litres per day", "kilolitres per day", "kiloliters per day", "m3/day", "m3/d", "cum/day", "cubic metres per day", "cubic meters per day")
_reg("volume_rate", 0.001, "l/day", "lpd", "litres per day", "liters per day", "litres/day")
_reg("volume_rate", 1000.0, "mld", "ml/day", "million litres per day")
_reg("volume_rate", 24.0, "m3/hr", "m3/h", "cum/hr")
_reg("mass_rate", 1.0, "tpa", "t/yr", "t/year", "tonnes/year", "tonnes per annum", "tonnes per year", "tons per annum", "tonnes/annum")
_reg("mass_rate", 1_000_000.0, "mtpa", "million tonnes per annum", "million tonnes/year", "mt/yr")
_reg("mass_rate", 1000.0, "ktpa", "thousand tonnes per annum")
_reg("mass_rate", 365.0, "tpd", "t/day", "tonnes/day", "tonnes per day")
_reg("power", 1.0, "kw", "kilowatt", "kilowatts")
_reg("power", 1000.0, "mw", "megawatt", "megawatts")
_reg("power", 0.745699872, "hp", "horsepower")
_reg("time", 1.0, "years", "year", "yr", "yrs", "y")
_reg("time", 1 / 12, "months", "month")
_reg("angle", 1.0, "deg", "degree", "degrees", "°")
_reg("percent", 1.0, "%", "percent", "per cent", "pct")
_reg("count", 1.0, "count", "nos", "no", "number", "persons", "people", "workers", "employees", "personnel", "staff",
     "headcount", "persons employed", "employees (total)")
_reg("mass", 1.0, "tonnes", "tonne", "t", "tons", "ton")
_reg("mass", 1000.0, "kt", "thousand tonnes")
_reg("mass", 1_000_000.0, "mt", "million tonnes")
_reg("boolean", 1.0, "bool", "boolean")
_reg("text", 1.0, "text")

# Currency: amounts are normalised to a base currency unit with Indian/International scale words.
CURRENCY_ALIASES = {
    "inr": "INR", "rs": "INR", "rs.": "INR", "₹": "INR", "rupees": "INR", "rupee": "INR",
    "usd": "USD", "$": "USD", "us$": "USD", "dollars": "USD",
    "eur": "EUR", "€": "EUR",
}
SCALE_WORDS = {
    "": 1.0,
    "crore": 1e7, "crores": 1e7, "cr": 1e7, "cr.": 1e7,
    "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
    "thousand": 1e3, "k": 1e3,
    "million": 1e6, "mn": 1e6, "m": 1e6,
    "billion": 1e9, "bn": 1e9,
}


# Period suffixes on money amounts, as multipliers to an annual figure: "crore/year", "lakh per month", "INR p.a."
_PERIOD_TO_ANNUAL = {
    "year": 1.0, "years": 1.0, "yr": 1.0, "yrs": 1.0, "annum": 1.0, "annually": 1.0, "annual": 1.0, "pa": 1.0, "p.a.": 1.0, "p.a": 1.0, "y": 1.0,
    "month": 12.0, "months": 12.0, "mo": 12.0, "monthly": 12.0, "pm": 12.0, "p.m.": 12.0,
    "day": 365.0, "days": 365.0, "daily": 365.0, "d": 365.0,
}
_PERIOD_RE = re.compile(r"(?:\s*/\s*|\s+per\s+|\s+)(?P<period>[a-z.]+)\s*$")


def split_period(unit: str) -> tuple[str, float | None]:
    """Split a trailing period off a money unit: 'INR crore/year' -> ('INR crore', 1.0); 'lakh per month' -> ('lakh', 12.0)."""
    u = unit.strip().lower()
    m = _PERIOD_RE.search(u)
    if m and m.group("period") in _PERIOD_TO_ANNUAL:
        base = u[: m.start()].strip()
        if base:
            return base, _PERIOD_TO_ANNUAL[m.group("period")]
    return unit.strip(), None


def _norm(unit: str) -> str:
    return re.sub(r"\s+", " ", unit.strip().lower())


def dimension_of(unit: str) -> str:
    u = next((c for c in _unit_candidates(unit) if c in _UNITS), _norm(unit))
    if u in _UNITS:
        return _UNITS[u].dimension
    if parse_currency_unit(unit, strict=False) is not None:
        return "currency"
    raise UnitError(f"Unknown unit: {unit!r}")


def _unit_candidates(unit: str) -> list[str]:
    """'kilolitres/day (kL/day)' -> ['kilolitres/day (kl/day)', 'kilolitres/day', 'kl/day']: try the alias in brackets too."""
    u = _norm(unit)
    out = [u]
    m = re.fullmatch(r"(.+?)\s*\((.+)\)", u)
    if m:
        out += [m.group(1).strip(), m.group(2).strip()]
    return out


def to_canonical(value: float, unit: str, expected_dimension: str | None = None) -> tuple[float, str]:
    """Convert a physical quantity to its canonical unit. Currency is handled by `to_currency`."""
    u = next((c for c in _unit_candidates(unit) if c in _UNITS), None)
    if u is None:
        raise UnitError(f"Unknown unit: {unit!r}")
    d = _UNITS[u]
    if expected_dimension and d.dimension != expected_dimension:
        raise UnitError(f"Unit {unit!r} is {d.dimension}, expected {expected_dimension}")
    return value * d.factor, CANONICAL[d.dimension]


def parse_currency_unit(unit: str, strict: bool = True) -> tuple[str, float] | None:
    """Parse units such as 'INR crore', '₹ lakh', 'USD million', 'crore' (INR implied for Indian scale words)."""
    u = _norm(split_period(unit)[0]).replace("₹", " ₹ ").replace("$", " $ ")
    tokens = [t for t in re.split(r"[\s/]+", u) if t]
    currency: str | None = None
    scale = 1.0
    for t in tokens:
        if t in CURRENCY_ALIASES:
            currency = CURRENCY_ALIASES[t]
        elif t in SCALE_WORDS:
            scale *= SCALE_WORDS[t]
        else:
            if strict:
                raise UnitError(f"Unknown currency unit: {unit!r}")
            return None
    if currency is None:
        # Indian scale words imply INR; anything else is ambiguous.
        if any(t in {"crore", "crores", "cr", "cr.", "lakh", "lakhs", "lac", "lacs"} for t in tokens):
            currency = "INR"
        elif strict:
            raise UnitError(f"Currency not specified in unit: {unit!r}")
        else:
            return None
    return currency, scale


def to_currency(value: float, unit: str, target: str = "INR", exchange_rates: dict[str, float] | None = None,
                annual: bool = False) -> float:
    """Normalise a monetary amount to `target` base units. `exchange_rates` maps 'USD' -> units of target per 1 USD.

    `annual=True` (recurring costs such as annual opex) converts a stated period to a yearly figure
    ('0.4 crore/month' -> 4.8 crore). A period on a one-off amount (capex, total cost) is rejected rather than guessed.
    """
    base, per_year = split_period(unit)
    if per_year is not None and not annual:
        raise UnitError(f"{unit!r} is a recurring amount, but this value should be a one-off total")
    currency, scale = parse_currency_unit(base)  # type: ignore[misc]
    amount = value * scale * (per_year or 1.0)
    if currency == target:
        return amount
    rate = (exchange_rates or {}).get(currency)
    if rate is None:
        raise UnitError(f"No exchange rate supplied for {currency}->{target}")
    return amount * rate
