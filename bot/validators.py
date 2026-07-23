"""
bot/validators.py
==================

Input parameter validation for order requests.

All validators raise `ValidationError` (defined in this module) on
failure, with a clear, user-facing message describing what went wrong.
Nothing here talks to the network -- these are pure, synchronous checks
that run before an order is ever sent to the Binance Futures API.
"""

import re
from typing import Optional

from bot.logging_config import get_logger

logger = get_logger(__name__)

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------

VALID_SIDES = {"BUY", "SELL"}

VALID_ORDER_TYPES = {"MARKET", "LIMIT", "STOP_MARKET", "STOP_LIMIT"}

# Order types that require an explicit `price`.
PRICE_REQUIRED_TYPES = {"LIMIT", "STOP_LIMIT"}

# Order types that require an explicit `stop_price`.
STOP_PRICE_REQUIRED_TYPES = {"STOP_MARKET", "STOP_LIMIT"}

# Symbol must be uppercase letters/digits ending in USDT (USDT-M futures).
SYMBOL_PATTERN = re.compile(r"^[A-Z0-9]{2,15}USDT$")

VALID_TIME_IN_FORCE = {"GTC", "IOC", "FOK", "GTX"}


class ValidationError(ValueError):
    """Raised when a supplied order parameter fails validation."""


# --------------------------------------------------------------------------
# Individual field validators
# --------------------------------------------------------------------------

def validate_symbol(symbol: str) -> str:
    """
    Validate a trading pair symbol.

    Rules:
        - Must be a non-empty string.
        - Must be uppercase alphanumeric.
        - Must end with 'USDT' (this bot targets USDT-M futures only).

    Args:
        symbol: Raw symbol string, e.g. "btcusdt" or "BTCUSDT".

    Returns:
        The normalized (uppercase, stripped) symbol.

    Raises:
        ValidationError: If the symbol is missing or malformed.
    """
    if not symbol or not isinstance(symbol, str):
        raise ValidationError("Symbol is required and must be a string.")

    normalized = symbol.strip().upper()

    if not SYMBOL_PATTERN.match(normalized):
        raise ValidationError(
            f"Invalid symbol '{symbol}'. Expected an uppercase alphanumeric "
            f"USDT-M futures pair ending in 'USDT' (e.g. 'BTCUSDT', 'ETHUSDT')."
        )

    logger.debug("Validated symbol: %s -> %s", symbol, normalized)
    return normalized


def validate_side(side: str) -> str:
    """
    Validate order side.

    Args:
        side: Raw side string, e.g. "buy" or "BUY".

    Returns:
        Normalized side ("BUY" or "SELL").

    Raises:
        ValidationError: If side is not BUY or SELL.
    """
    if not side or not isinstance(side, str):
        raise ValidationError("Side is required and must be a string.")

    normalized = side.strip().upper()

    if normalized not in VALID_SIDES:
        raise ValidationError(
            f"Invalid side '{side}'. Must be one of: {', '.join(sorted(VALID_SIDES))}."
        )

    return normalized


def validate_order_type(order_type: str) -> str:
    """
    Validate order type.

    Args:
        order_type: Raw order type string, e.g. "market", "LIMIT".

    Returns:
        Normalized order type.

    Raises:
        ValidationError: If order_type is not supported.
    """
    if not order_type or not isinstance(order_type, str):
        raise ValidationError("Order type is required and must be a string.")

    normalized = order_type.strip().upper().replace("-", "_")

    if normalized not in VALID_ORDER_TYPES:
        raise ValidationError(
            f"Invalid order type '{order_type}'. Must be one of: "
            f"{', '.join(sorted(VALID_ORDER_TYPES))}."
        )

    return normalized


def validate_positive_float(value, field_name: str) -> float:
    """
    Validate that a value is a positive (> 0) float.

    Args:
        value: Raw value (str, int, or float).
        field_name: Name of the field, used in error messages.

    Returns:
        The value coerced to float.

    Raises:
        ValidationError: If the value is missing, non-numeric, or <= 0.
    """
    if value is None or value == "":
        raise ValidationError(f"{field_name} is required.")

    try:
        parsed = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{field_name} must be a valid number, got '{value}'.")

    if parsed <= 0:
        raise ValidationError(f"{field_name} must be a positive number, got {parsed}.")

    return parsed


def validate_quantity(quantity) -> float:
    """Validate order quantity (must be a positive float)."""
    return validate_positive_float(quantity, "Quantity")


def validate_price(price) -> float:
    """Validate order price (must be a positive float)."""
    return validate_positive_float(price, "Price")


def validate_stop_price(stop_price) -> float:
    """Validate stop price (must be a positive float)."""
    return validate_positive_float(stop_price, "Stop price")


def validate_time_in_force(time_in_force: Optional[str]) -> str:
    """
    Validate the `timeInForce` field, defaulting to 'GTC' if not provided.

    Args:
        time_in_force: Raw value, or None.

    Returns:
        Normalized time-in-force string.

    Raises:
        ValidationError: If provided but not a recognized value.
    """
    if not time_in_force:
        return "GTC"

    normalized = time_in_force.strip().upper()
    if normalized not in VALID_TIME_IN_FORCE:
        raise ValidationError(
            f"Invalid timeInForce '{time_in_force}'. Must be one of: "
            f"{', '.join(sorted(VALID_TIME_IN_FORCE))}."
        )
    return normalized


# --------------------------------------------------------------------------
# Composite validator
# --------------------------------------------------------------------------

def validate_order_params(
    symbol: str,
    side: str,
    order_type: str,
    quantity,
    price=None,
    stop_price=None,
    time_in_force: Optional[str] = None,
) -> dict:
    """
    Run full validation on a complete set of order parameters.

    This is the single entry point `OrderManager` should call before
    constructing an API payload. It validates each field individually,
    then enforces cross-field rules:
        - LIMIT / STOP_LIMIT orders require `price`.
        - STOP_MARKET / STOP_LIMIT orders require `stop_price`.

    Args:
        symbol: Trading pair, e.g. "BTCUSDT".
        side: "BUY" or "SELL".
        order_type: "MARKET", "LIMIT", "STOP_MARKET", or "STOP_LIMIT".
        quantity: Order quantity.
        price: Limit price (required for LIMIT / STOP_LIMIT).
        stop_price: Stop trigger price (required for STOP_MARKET / STOP_LIMIT).
        time_in_force: Optional time-in-force override (defaults to GTC).

    Returns:
        A dict of normalized, validated parameters:
        {symbol, side, order_type, quantity, price, stop_price, time_in_force}

    Raises:
        ValidationError: On any invalid or missing required field.
    """
    normalized_symbol = validate_symbol(symbol)
    normalized_side = validate_side(side)
    normalized_type = validate_order_type(order_type)
    normalized_quantity = validate_quantity(quantity)

    normalized_price = None
    normalized_stop_price = None

    if normalized_type in PRICE_REQUIRED_TYPES:
        if price is None or price == "":
            raise ValidationError(
                f"Price is required when order type is '{normalized_type}'."
            )
        normalized_price = validate_price(price)
    elif price is not None and price != "":
        # Price supplied for MARKET/STOP_MARKET -- not used, but not fatal.
        logger.warning(
            "Price '%s' supplied for order type '%s' will be ignored.",
            price,
            normalized_type,
        )

    if normalized_type in STOP_PRICE_REQUIRED_TYPES:
        if stop_price is None or stop_price == "":
            raise ValidationError(
                f"Stop price is required when order type is '{normalized_type}'."
            )
        normalized_stop_price = validate_stop_price(stop_price)

    normalized_tif = (
        validate_time_in_force(time_in_force)
        if normalized_type in PRICE_REQUIRED_TYPES
        else None
    )

    result = {
        "symbol": normalized_symbol,
        "side": normalized_side,
        "order_type": normalized_type,
        "quantity": normalized_quantity,
        "price": normalized_price,
        "stop_price": normalized_stop_price,
        "time_in_force": normalized_tif,
    }

    logger.debug("Order parameters validated successfully: %s", result)
    return result