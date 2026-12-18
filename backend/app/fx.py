"""CURRENCY-1: live exchange rates for the optional "display currency" conversion.

A free, keyless FX API (Frankfurter) is called server-side and cached in memory for
24h per (base, target) pair. Any network/parse failure returns None -- callers must
then leave the value in its original currency, never guess a rate or crash.
"""

import time

import httpx

SUPPORTED = ["GBP", "USD", "EUR", "JPY"]

_CACHE_TTL_SECONDS = 24 * 60 * 60
_cache: dict[tuple[str, str], tuple[float, float]] = {}  # (base, target) -> (rate, fetched_at)


def get_rate(base: str, target: str) -> float | None:
    """1 unit of `base` in `target`, or None if unknown/unreachable. Cached 24h."""
    if base == target:
        return 1.0
    if base not in SUPPORTED or target not in SUPPORTED:
        return None
    key = (base, target)
    cached = _cache.get(key)
    now = time.time()
    if cached is not None and now - cached[1] < _CACHE_TTL_SECONDS:
        return cached[0]
    try:
        resp = httpx.get(
            "https://api.frankfurter.dev/v1/latest",
            params={"base": base, "symbols": target}, timeout=5.0,
        )
        if resp.status_code != 200:
            return None
        rate = resp.json().get("rates", {}).get(target)
        if not isinstance(rate, (int, float)):
            return None
    except Exception:
        return None
    _cache[key] = (float(rate), now)
    return float(rate)


def convert(value, currency: str | None, display_currency: str | None):
    """Convert a single numeric value. Returns (value, currency) -- unchanged on any
    missing input, same currency, or unavailable rate."""
    if (currency is None or display_currency is None or currency == display_currency
            or not isinstance(value, (int, float)) or isinstance(value, bool)):
        return value, currency
    rate = get_rate(currency, display_currency)
    if rate is None:
        return value, currency
    return value * rate, display_currency


def convert_series(values: list, currency: str | None, display_currency: str | None):
    """Convert a list of numeric values with one shared rate lookup."""
    if currency is None or display_currency is None or currency == display_currency:
        return values, currency
    rate = get_rate(currency, display_currency)
    if rate is None:
        return values, currency
    converted = [v * rate if isinstance(v, (int, float)) and not isinstance(v, bool) else v for v in values]
    return converted, display_currency
