"""
bot/orders.py
=============

High-level order execution / business logic.

`OrderManager` sits between the CLI and the low-level `BinanceFuturesClient`.
It is responsible for:
    1. Validating raw user input (via `bot.validators`).
    2. Normalizing that input into a Binance-formatted REST payload.
    3. Calling the client to submit the order.
    4. Formatting the raw API response into a clean, consistent result
       dict that the CLI layer can render (e.g. as a Rich table).
    5. Logging every stage of the process: input, constructed payload,
       raw response, and any errors.
"""

from typing import Any, Dict, Optional

from bot.client import BinanceAPIError, BinanceFuturesClient, NetworkError
from bot.logging_config import get_logger
from bot.validators import ValidationError, validate_order_params

logger = get_logger(__name__)


class OrderExecutionError(Exception):
    """
    Raised by `OrderManager` when an order could not be placed, wrapping
    the underlying cause (ValidationError, BinanceAPIError, or NetworkError)
    with additional context.
    """


class OrderManager:
    """
    Orchestrates the full lifecycle of placing an order: validate,
    build payload, submit, format result.
    """

    def __init__(self, client: BinanceFuturesClient):
        self.client = client

    # ----------------------------------------------------------------
    # Payload construction
    # ----------------------------------------------------------------

    @staticmethod
    def _build_payload(validated: Dict[str, Any]) -> Dict[str, Any]:
        """
        Translate normalized/validated internal parameters into the
        exact field names Binance's /fapi/v1/order endpoint expects.

        Args:
            validated: Output of `validate_order_params()`.

        Returns:
            A dict ready to be passed to `client.new_order(**payload)`.
        """
        payload: Dict[str, Any] = {
            "symbol": validated["symbol"],
            "side": validated["side"],
            "type": validated["order_type"],
            "quantity": validated["quantity"],
        }

        if validated["price"] is not None:
            payload["price"] = validated["price"]

        if validated["stop_price"] is not None:
            payload["stopPrice"] = validated["stop_price"]

        if validated["time_in_force"] is not None:
            payload["timeInForce"] = validated["time_in_force"]

        return payload

    # ----------------------------------------------------------------
    # Result formatting
    # ----------------------------------------------------------------

    @staticmethod
    def _format_result(raw_response: Dict[str, Any]) -> Dict[str, Any]:
        """
        Normalize a raw Binance order response into a stable, simplified
        shape for display, regardless of order type.

        Args:
            raw_response: Raw JSON body returned by POST /fapi/v1/order.

        Returns:
            Dict with keys: symbol, side, type, quantity, price, status,
            order_id, executed_qty, avg_price.
        """
        avg_price = raw_response.get("avgPrice")
        try:
            avg_price = float(avg_price) if avg_price not in (None, "") else 0.0
        except (TypeError, ValueError):
            avg_price = 0.0

        return {
            "symbol": raw_response.get("symbol"),
            "side": raw_response.get("side"),
            "type": raw_response.get("type"),
            "quantity": raw_response.get("origQty"),
            "price": raw_response.get("price"),
            "stop_price": raw_response.get("stopPrice"),
            "status": raw_response.get("status"),
            "order_id": raw_response.get("orderId"),
            "executed_qty": raw_response.get("executedQty"),
            "avg_price": avg_price,
            "raw": raw_response,
        }

    # ----------------------------------------------------------------
    # Public API
    # ----------------------------------------------------------------

    def place_order(
        self,
        symbol: str,
        side: str,
        order_type: str,
        quantity,
        price=None,
        stop_price=None,
        time_in_force: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Validate and submit an order end-to-end.

        Args:
            symbol: Trading pair, e.g. "BTCUSDT".
            side: "BUY" or "SELL".
            order_type: "MARKET", "LIMIT", "STOP_MARKET", or "STOP_LIMIT".
            quantity: Order quantity.
            price: Required for LIMIT / STOP_LIMIT.
            stop_price: Required for STOP_MARKET / STOP_LIMIT.
            time_in_force: Optional override (defaults to GTC for LIMIT-type orders).

        Returns:
            Formatted result dict (see `_format_result`).

        Raises:
            OrderExecutionError: Wraps ValidationError, BinanceAPIError,
                or NetworkError with additional context. The original
                exception is available via `__cause__`.
        """
        logger.info(
            "Placing order request received: symbol=%s side=%s type=%s "
            "quantity=%s price=%s stop_price=%s",
            symbol,
            side,
            order_type,
            quantity,
            price,
            stop_price,
        )

        try:
            validated = validate_order_params(
                symbol=symbol,
                side=side,
                order_type=order_type,
                quantity=quantity,
                price=price,
                stop_price=stop_price,
                time_in_force=time_in_force,
            )
        except ValidationError as exc:
            logger.error("Order validation failed: %s", exc)
            raise OrderExecutionError(f"Validation error: {exc}") from exc

        payload = self._build_payload(validated)
        logger.info("Constructed order payload: %s", payload)

        try:
            raw_response = self.client.new_order(**payload)
        except BinanceAPIError as exc:
            logger.error(
                "Binance rejected the order: code=%s message=%s",
                exc.error_code,
                exc.message,
            )
            raise OrderExecutionError(
                f"Order rejected by Binance (code {exc.error_code}): {exc.message}"
            ) from exc
        except NetworkError as exc:
            logger.error("Network error while placing order: %s", exc)
            raise OrderExecutionError(f"Network error while placing order: {exc}") from exc

        logger.info("Order placed successfully. Raw response: %s", raw_response)

        formatted = self._format_result(raw_response)
        logger.info(
            "Order summary: order_id=%s status=%s executed_qty=%s avg_price=%s",
            formatted["order_id"],
            formatted["status"],
            formatted["executed_qty"],
            formatted["avg_price"],
        )
        return formatted

    def get_order_status(self, symbol: str, order_id: int) -> Dict[str, Any]:
        """
        Fetch and format the current status of an existing order.

        Args:
            symbol: Trading pair, e.g. "BTCUSDT".
            order_id: Binance-assigned order ID.

        Returns:
            Formatted result dict.

        Raises:
            OrderExecutionError: On API or network failure.
        """
        try:
            raw_response = self.client.get_order(symbol=symbol, order_id=order_id)
        except (BinanceAPIError, NetworkError) as exc:
            logger.error("Failed to fetch order status: %s", exc)
            raise OrderExecutionError(f"Failed to fetch order status: {exc}") from exc

        return self._format_result(raw_response)

    def cancel_order(self, symbol: str, order_id: int) -> Dict[str, Any]:
        """
        Cancel an active order.

        Args:
            symbol: Trading pair, e.g. "BTCUSDT".
            order_id: Binance-assigned order ID.

        Returns:
            Formatted result dict reflecting the cancellation.

        Raises:
            OrderExecutionError: On API or network failure.
        """
        try:
            raw_response = self.client.cancel_order(symbol=symbol, order_id=order_id)
        except (BinanceAPIError, NetworkError) as exc:
            logger.error("Failed to cancel order: %s", exc)
            raise OrderExecutionError(f"Failed to cancel order: {exc}") from exc

        logger.info("Order canceled: %s", raw_response)
        return self._format_result(raw_response)