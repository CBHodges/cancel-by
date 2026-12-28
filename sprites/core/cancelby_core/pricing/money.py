"""Money in integer cents: parse stated amounts with Decimal, convert billing periods, format consistently."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£"}
PERIODS = ("monthly", "annual", "quarterly", "one_time")
SUFFIX = {"monthly": "/mo", "annual": "/yr", "quarterly": "/qtr"}
STATED_WORDS = {"monthly": "per month", "annual": "per year", "quarterly": "per quarter", "one_time": "one-time"}
PER_YEAR = {"monthly": 12, "annual": 1, "quarterly": 4}


def to_cents(whole, fraction=""):
    """Exact cents from the digits of a stated amount ("1,250" and "5" -> 125000); raises ValueError."""
    digits = (whole or "").replace(",", "")
    if not digits.isdigit() or (fraction and (not fraction.isdigit() or len(fraction) > 2)):
        raise ValueError("not a plain amount")
    try:
        value = Decimal(f"{digits}.{fraction or '0'}")
    except InvalidOperation as exc:
        raise ValueError("not a plain amount") from exc
    return int((value * 100).to_integral_value(rounding=ROUND_HALF_UP))


def divide_cents(cents, divisor):
    """Cents divided by a whole number, rounded half-up to the cent (Decimal, never float)."""
    return int((Decimal(cents) / Decimal(divisor)).to_integral_value(rounding=ROUND_HALF_UP))


def equivalents(amount_cents, period):
    """{monthly_cents, annual_cents, one_time_cents} for a stated amount; None where it would be invented."""
    if period in PER_YEAR:
        annual = amount_cents * PER_YEAR[period]
        monthly = amount_cents if period == "monthly" else divide_cents(annual, 12)
        return {"monthly_cents": monthly, "annual_cents": annual, "one_time_cents": None}
    if period == "one_time":
        return {"monthly_cents": None, "annual_cents": None, "one_time_cents": amount_cents}
    return {"monthly_cents": None, "annual_cents": None, "one_time_cents": None}


def fmt(cents, currency="USD"):
    """'$2,880' for whole amounts and '$239.88' otherwise; codes without a symbol read 'CAD 12.50'."""
    if cents is None:
        return ""
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(int(cents)), 100)
    number = f"{whole:,}" if frac == 0 else f"{whole:,}.{frac:02d}"
    symbol = SYMBOLS.get(currency)
    return f"{sign}{symbol}{number}" if symbol else f"{sign}{currency} {number}"


def fmt_period(cents, currency, period):
    """Amount with its period suffix ('$240/mo', '$2,880/yr', '$450/qtr'); plain amount otherwise."""
    return fmt(cents, currency) + SUFFIX.get(period, "")
