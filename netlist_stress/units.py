"""SPICE numeric literals. M is milli; MEG is mega."""

import math
import re

_SCALES = {
    "": 1.0, "f": 1e-15, "p": 1e-12, "n": 1e-9, "u": 1e-6,
    "m": 1e-3, "k": 1e3, "meg": 1e6, "g": 1e9, "t": 1e12,
    "mil": 25.4e-6,
}
_LITERAL = re.compile(
    r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)(meg|mil|[fpnumkgt])?[a-z]*",
    re.IGNORECASE | re.ASCII,
)


def parse_value(value: str | int | float) -> float:
    """Parse a SPICE literal, ignoring ASCII letters after the optional scale."""
    if isinstance(value, bool):
        raise ValueError("expected a SPICE numeric value, got boolean")
    match = _LITERAL.fullmatch(str(value).strip())
    if not match:
        raise ValueError(f"unsupported SPICE value: {value!r}")
    result = float(match[1]) * _SCALES[(match[2] or "").lower()]
    if not math.isfinite(result):
        raise ValueError(f"SPICE value must be finite: {value!r}")
    return result


def format_value(value: float) -> str:
    """Keep simulation precision independent of report rounding."""
    if not math.isfinite(value):
        raise ValueError("SPICE value must be finite")
    return format(value, ".17g")
