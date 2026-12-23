"""Shapes field values the way the provider expects, using the rules in rules.py."""
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from .rules import FIELD_RULES


def _constant(value, arg, env):
    return arg[env]


def _date_format(value, arg, env):
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime(arg)
    except ValueError:
        return value


def _digits_only(value, arg, env):
    digits = re.sub(r"\D", "", value)
    return digits or value


def _to_paise(value, arg, env):
    try:
        return str(int((Decimal(value) * 100).to_integral_exact()))
    except (InvalidOperation, ValueError):
        return value


def _uppercase(value, arg, env):
    return value.upper()


APPLY = {
    "constant": _constant, "date_format": _date_format, "digits_only": _digits_only,
    "to_paise": _to_paise, "uppercase": _uppercase,
}


def normalise(payload, fields, env):
    """Drop empty optional values, then apply each field's rule. `fields` is the endpoint's field list."""
    out = {}
    for name in fields:
        rule = FIELD_RULES.get(name)
        value = payload.get(name)
        if rule and rule["rule"] == "constant":
            out[name] = rule["arg"][env]
        elif value not in (None, ""):
            out[name] = APPLY[rule["rule"]](str(value), rule["arg"], env) if rule else str(value)
    return out
