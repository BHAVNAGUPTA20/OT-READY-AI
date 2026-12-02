"""Deterministic unit normalisation and value parsing.

Only physical unit conversions are encoded here (e.g. 1 bar = 100 kPa). No clinical or
regulatory thresholds live in this module.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

# canonical unit -> (dimension, factor to canonical)
_UNITS: dict[str, tuple[str, str, float]] = {}


def _reg(dimension: str, canonical: str, aliases: dict[str, float]) -> None:
    for alias, factor in aliases.items():
        _UNITS[alias] = (dimension, canonical, factor)


_reg("flow", "L/min", {"l/min": 1, "lpm": 1, "litres per minute": 1, "liters per minute": 1,
                       "litre/min": 1, "liter/min": 1, "ml/min": 0.001})
_reg("volume", "mL", {"ml": 1, "millilitres": 1, "milliliters": 1, "l": 1000, "litres": 1000, "liters": 1000})
_reg("pressure", "kPa", {"kpa": 1, "bar": 100, "mbar": 0.1, "hpa": 0.1, "cmh2o": 0.0980665,
                         "cm h2o": 0.0980665, "psi": 6.894757, "mpa": 1000})
_reg("time", "min", {"min": 1, "mins": 1, "minute": 1, "minutes": 1, "h": 60, "hr": 60, "hrs": 60,
                     "hour": 60, "hours": 60, "s": 1 / 60, "sec": 1 / 60, "seconds": 1 / 60})
_reg("calendar", "months", {"month": 1, "months": 1, "year": 12, "years": 12, "yr": 12, "yrs": 12})
_reg("voltage", "V", {"v": 1, "vac": 1, "volt": 1, "volts": 1, "kv": 1000})
_reg("apparent_power", "VA", {"va": 1, "kva": 1000})
_reg("power", "W", {"w": 1, "kw": 1000, "watt": 1, "watts": 1})
_reg("length", "inch", {"inch": 1, "inches": 1, '"': 1, "cm": 1 / 2.54, "mm": 1 / 25.4})
_reg("mass", "kg", {"kg": 1, "g": 0.001, "lb": 0.45359237, "lbs": 0.45359237})
_reg("sound", "dB(A)", {"db(a)": 1, "dba": 1, "db": 1})

# longest alias first for regex alternation
_UNIT_ALT = "|".join(re.escape(a) for a in sorted(_UNITS, key=len, reverse=True))
NUM = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:[.,]\d+)?"
UNIT_RE = rf"(?:{_UNIT_ALT})(?![a-z0-9])"


def clean_text(text: str) -> str:
    t = text.replace("₂", "2").replace("–", "-").replace("—", "-").replace(" ", " ")
    t = t.replace("≥", ">=").replace("≤", "<=").replace("×", "x")
    return re.sub(r"\s+", " ", t).strip()


def parse_number(s: str) -> float:
    s = s.strip()
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", s):
        return float(s.replace(",", ""))
    return float(s.replace(",", "."))


def unit_info(unit: Optional[str]) -> Optional[tuple[str, str, float]]:
    if unit is None:
        return None
    return _UNITS.get(unit.strip().lower())


def canonical_unit(unit: Optional[str]) -> Optional[str]:
    info = unit_info(unit)
    return info[1] if info else (unit if unit else None)


def to_canonical(value: float, unit: Optional[str]) -> tuple[float, Optional[str], Optional[str]]:
    """Return (value_in_canonical, canonical_unit, dimension). Unknown/no unit passes through."""
    info = unit_info(unit)
    if info is None:
        return value, ("count" if unit in (None, "", "count") else unit), ("count" if unit in (None, "", "count") else None)
    dim, canon, factor = info
    return value * factor, canon, dim


# ------------------------------------------------------------------ vendor value parsing
YES = ["yes", "included", "standard", "provided", "available", "integrated", "supported", "enclosed",
       "attached", "supplied", "fitted", "y"]
NO = ["no", "not included", "not available", "not supported", "not offered", "excluded", "none",
      "by others", "n", "not provided"]
OPTIONAL = ["optional", "option", "at additional cost", "at extra cost", "available as option", "optional extra"]
PENDING = ["to be provided", "to follow", "after award", "on request", "will be submitted", "upon award",
           "will be provided", "post award", "to be confirmed", "tbc", "tba", "subject to confirmation"]
# phrases that, appearing anywhere after an affirmative token, qualify or limit it
PARTIAL = ["excluding", "except", "excludes", "excluded", "not included", "by others", "without", "limited to",
           "only for", "subject to", "partially", "partial"]

GAS_ALIASES = {"o2": "O2", "oxygen": "O2", "air": "AIR", "medical air": "AIR", "n2o": "N2O",
               "nitrous oxide": "N2O", "vac": "VAC", "vacuum": "VAC", "co2": "CO2", "agss": "AGSS"}


@dataclass
class ParsedValue:
    kind: str  # number | range | bool | list | text
    raw: str
    value: Optional[float] = None
    value_max: Optional[float] = None
    unit: Optional[str] = None
    flag: Optional[str] = None  # yes | no | optional | pending
    items: dict[str, int] = field(default_factory=dict)

    def canonical(self) -> tuple[Optional[float], Optional[float], Optional[str], Optional[str]]:
        lo = hi = None
        canon = dim = None
        if self.value is not None:
            lo, canon, dim = to_canonical(self.value, self.unit)
        if self.value_max is not None:
            hi, canon, dim = to_canonical(self.value_max, self.unit)
        return lo, hi, canon, dim

    def display(self) -> str:
        return self.raw


def _starts_with_token(t: str, tokens: list[str]) -> Optional[str]:
    for tok in sorted(tokens, key=len, reverse=True):
        if re.match(rf"^{re.escape(tok)}(?![a-z0-9])", t):
            return tok
    return None


def parse_value(raw: str) -> ParsedValue:
    text = clean_text(raw)
    t = text.lower()
    # range: "2.8 - 6.0 bar", "2.8 to 6.0 bar", "20 mL to 1500 mL"
    m = re.match(rf"^(?:from\s+)?({NUM})\s*({UNIT_RE})?\s*(?:-|to)\s*({NUM})\s*({UNIT_RE})", t)
    if m:
        u1, u2 = m.group(2), m.group(4)
        lo = parse_number(m.group(1))
        if u1 and unit_info(u1) and unit_info(u2) and unit_info(u1)[1] == unit_info(u2)[1] and u1 != u2:
            lo = lo * unit_info(u1)[2] / unit_info(u2)[2]
        return ParsedValue("range", text, value=lo, value_max=parse_number(m.group(3)), unit=u2)
    m = re.match(rf"^({NUM})\s*({UNIT_RE})?\s*(?:±|\+/-|\+-)\s*({NUM})\s*(%|{UNIT_RE})?", t)
    if m:  # tolerance band -> explicit range (audit fix: tolerance was silently dropped)
        nominal, unit, tol = parse_number(m.group(1)), m.group(2), parse_number(m.group(3))
        delta = nominal * tol / 100 if m.group(4) == "%" else tol
        return ParsedValue("range", text, value=nominal - delta, value_max=nominal + delta, unit=unit)
    m = re.match(rf"^(?:approx\.?\s*|approximately\s*|max\.?\s*|min\.?\s*)?({NUM})\s*({UNIT_RE})?(?:\s|$|\(|,|;)", t + " ")
    if m and not re.match(rf"^{NUM}\s*x\s", t):
        unit = m.group(2)
        # bare number followed by a word (e.g. '2 sessions', '3 positions') counts as count
        return ParsedValue("number", text, value=parse_number(m.group(1)), unit=unit or "count")
    # gas list: "O2 x2, AIR x2, N2O x1" or "O2, AIR, N2O"
    gas_items = _parse_gas_list(t)
    if gas_items:
        return ParsedValue("list", text, items=gas_items)
    # Whole-statement scan (audit fix F2): a leading "Yes"/"Available" must not hide a later
    # "on request", "at additional cost" or "excluding ..." qualifier.
    lead_no = _starts_with_token(t, NO)
    lead_yes = _starts_with_token(t, YES)
    lead_opt = _starts_with_token(t, OPTIONAL)
    lead_pend = _starts_with_token(t, PENDING)
    if lead_pend or _contains_any(t, PENDING):
        return ParsedValue("bool", text, flag="pending")
    if lead_no:
        return ParsedValue("bool", text, flag="no")
    if lead_opt or _contains_any(t, OPTIONAL):
        if lead_opt or lead_yes:
            return ParsedValue("bool", text, flag="optional")
    if lead_yes:
        if _contains_any(t[len(lead_yes):], PARTIAL):
            return ParsedValue("bool", text, flag="partial")
        return ParsedValue("bool", text, flag="yes")
    return ParsedValue("text", text)


def _contains_any(t: str, phrases: list[str]) -> bool:
    return any(re.search(r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])", t) for p in phrases)


def _parse_gas_list(t: str) -> dict[str, int]:
    parts = [p.strip() for p in re.split(r"[,;/]| and ", t) if p.strip()]
    if not parts:
        return {}
    items: dict[str, int] = {}
    for p in parts:
        m = re.fullmatch(r"(?:(\d+)\s*x\s*)?([a-z0-9 ]+?)(?:\s*(?:x|×)\s*(\d+))?(?:\s*\(.*\))?", p)
        if not m:
            return {}
        name = m.group(2).strip()
        gas = GAS_ALIASES.get(name)
        if gas is None:
            return {}
        count = int(m.group(1) or m.group(3) or 1)
        items[gas] = items.get(gas, 0) + count
    return items


_PRETTY = {"l/min": "L/min", "lpm": "L/min", "litres per minute": "L/min", "liters per minute": "L/min",
           "ml": "mL", "millilitres": "mL", "milliliters": "mL", "l": "L", "litres": "L", "liters": "L",
           "kpa": "kPa", "mbar": "mbar", "hpa": "hPa", "cmh2o": "cmH2O", "cm h2o": "cmH2O", "mpa": "MPa",
           "minutes": "min", "mins": "min", "minute": "min", "hours": "h", "hour": "h", "hr": "h", "hrs": "h",
           "v": "V", "vac": "V", "volts": "V", "kv": "kV", "va": "VA", "kva": "kVA", "w": "W", "kw": "kW",
           "inches": "inch", "kg": "kg", "lb": "lb", "lbs": "lb", "months": "months", "years": "years",
           "db(a)": "dB(A)", "dba": "dB(A)", "db": "dB"}


def pretty_unit(unit: Optional[str]) -> str:
    """Display form of a unit as written in documents (e.g. 'l/min' -> 'L/min'). Display only."""
    if not unit or unit == "count":
        return ""
    return _PRETTY.get(unit.lower(), unit)
