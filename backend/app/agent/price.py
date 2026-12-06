"""Parse prices that the MCP providers serialise as localized strings, in Italian
("1.266,54 €", "1.040€") or English ("€1,040", "1,040.50") format."""

import re

_THOUSANDS = re.compile(r"[1-9]\d{0,2}([.,])\d{3}")


def parse_price(value) -> float | None:
    """Deterministic rules:
    - both "." and "," present: the last one is the decimal separator;
    - one separator repeated ("1.234.567"): thousands;
    - one separator once, followed by exactly 3 digits after a 1-3 digit integer
      part not starting with 0 ("1.040", "1,040"): thousands; otherwise decimal
      ("266,54", "8.5", "0,500")."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str):
        return None
    s = re.sub(r"[^0-9.,-]", "", value.strip())
    if not s or s in ("-", ".", ","):
        return None
    sign, digits = ("-", s[1:]) if s.startswith("-") else ("", s)
    if "." in digits and "," in digits:
        dec = "." if digits.rfind(".") > digits.rfind(",") else ","
        digits = digits.replace("," if dec == "." else ".", "").replace(dec, ".")
    elif "," in digits or "." in digits:
        sep = "," if "," in digits else "."
        if digits.count(sep) > 1 or _THOUSANDS.fullmatch(digits):
            digits = digits.replace(sep, "")
        else:
            digits = digits.replace(sep, ".")
    try:
        return float(sign + digits)
    except ValueError:
        return None
