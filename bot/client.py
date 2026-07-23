"""
bot/client.py
=============

Low-level REST client for the Binance USDT-M Futures Testnet API.

Responsibilities:
    - Build and sign requests (HMAC-SHA256) for private/signed endpoints.
    - Synchronize local time with Binance server time to avoid
      "timestamp for this request is outside of the recvWindow" errors.
    - Send HTTP requests via `requests`, with sane timeouts and error
      handling.
    - Translate transport-level failures into `NetworkError` and
      API-level failures (non-2xx / Binance error payloads) into
      `BinanceAPIError`.
    - Log every outgoing request and incoming response.

This module intentionally has NO business logic (no "what does a market
order mean") -- that lives in `bot/orders.py`. This module only knows how
to talk to the exchange.
"""

import hashlib
import hmac
import time
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import requests

from bot.logging_config import get_logger

logger = get_logger(__name__)

DEFAULT_BASE_URL = "https://testnet.binancefuture.com"
DEFAULT_RECV_WINDOW = 5000  # milliseconds
DEFAULT_TIMEOUT = 10  # seconds


class BinanceAPIError(Exception):
    """
    Raised when the Binance API returns an error response.

    Attributes:
        status_code: HTTP status code returned by the API.
        error_code: Binance-specific error code (e.g. -1121), if present.
        message: Human-readable error message from Binance (or our own).
    """

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        error_code: Optional[int] = None,
    ):
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        super().__init__(
            f"BinanceAPIError(status={status_code}, code={error_code}): {message}"
        )


class NetworkError(Exception):
    """
    Raised when a request to Binance fails at the transport level
    (connection error, timeout, DNS failure, etc.) -- i.e. we never
    got a proper HTTP response back.
    """


class BinanceFuturesClient:
    """
    A thin, signed REST client for the Binance USDT-M Futures Testnet.

    Example:
        client = BinanceFuturesClient(api_key="...", api_secret="...")
        client.test_connectivity()
        resp = client.new_order(symbol="BTCUSDT", side="BUY", type="MARKET", quantity=0.01)
    """

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        base_url: str = DEFAULT_BASE_URL,
        recv_window: int = DEFAULT_RECV_WINDOW,
        timeout: int = DEFAULT_TIMEOUT,
    ):
        if not api_key or not api_secret:
            raise ValueError(
                "API key and secret are required. Set BINANCE_API_KEY and "
                "BINANCE_API_SECRET (env vars or .env file)."
            )

        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = base_url.rstrip("/")
        self.recv_window = recv_window
        self.timeout = timeout

        self._session = requests.Session()
        self._session.headers.update({"X-MBX-APIKEY": self.api_key})

        # Difference (ms) between Binance server time and local time.
        # Positive means the server clock is ahead of ours.
        self._time_offset_ms = 0

        logger.debug("BinanceFuturesClient initialized. base_url=%s", self.base_url)

    # ----------------------------------------------------------------
    # Time synchronization
    # ----------------------------------------------------------------

    def sync_time(self) -> int:
        """
        Fetch the Binance server time and compute the offset from local
        time, storing it for use in signed requests.

        Returns:
            The computed offset in milliseconds.

        Raises:
            NetworkError: On connection failure.
            BinanceAPIError: On a non-2xx response.
        """
        response = self._request("GET", "/fapi/v1/time", signed=False)
        server_time = response["serverTime"]
        local_time = int(time.time() * 1000)
        self._time_offset_ms = server_time - local_time
        logger.info(
            "Time synchronized with Binance server. offset_ms=%d", self._time_offset_ms
        )
        return self._time_offset_ms

    def _timestamp(self) -> int:
        """Current timestamp in ms, adjusted by the known server offset."""
        return int(time.time() * 1000) + self._time_offset_ms

    # ----------------------------------------------------------------
    # Signing
    # ----------------------------------------------------------------

    def _sign(self, params: Dict[str, Any]) -> str:
        """
        Generate an HMAC-SHA256 signature for the given query parameters,
        as required by Binance's signed endpoints.

        Args:
            params: Ordered dict of query parameters (excluding 'signature').

        Returns:
            Hex-encoded HMAC-SHA256 signature string.
        """
        query_string = urlencode(params, doseq=True)
        signature = hmac.new(
            self.api_secret.encode("utf-8"),
            query_string.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return signature

    # ----------------------------------------------------------------
    # Core request handling
    # ----------------------------------------------------------------

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[Dict[str, Any]] = None,
        signed: bool = False,
    ) -> Dict[str, Any]:
        """
        Send an HTTP request to the Binance Futures API.

        Args:
            method: HTTP method ("GET", "POST", "DELETE", etc.).
            path: API path, e.g. "/fapi/v1/order".
            params: Query/body parameters.
            signed: Whether this endpoint requires a signature.

        Returns:
            Parsed JSON response body.

        Raises:
            NetworkError: On connection failure / timeout.
            BinanceAPIError: On a non-2xx response or Binance error payload.
        """
        url = f"{self.base_url}{path}"
        params = dict(params or {})

        if signed:
            params["timestamp"] = self._timestamp()
            params["recvWindow"] = self.recv_window
            params["signature"] = self._sign(params)

        logger.info("Sending request: %s %s | params=%s", method, path, self._redact(params))

        try:
            response = self._session.request(
                method=method,
                url=url,
                params=params if method == "GET" else None,
                data=params if method != "GET" else None,
                timeout=self.timeout,
            )
        except requests.exceptions.Timeout as exc:
            logger.error("Request timed out: %s %s | error=%s", method, path, exc)
            raise NetworkError(f"Request to {path} timed out after {self.timeout}s.") from exc
        except requests.exceptions.ConnectionError as exc:
            logger.error("Connection error: %s %s | error=%s", method, path, exc)
            raise NetworkError(f"Could not connect to Binance API: {exc}") from exc
        except requests.exceptions.RequestException as exc:
            logger.error("Request failed: %s %s | error=%s", method, path, exc)
            raise NetworkError(f"Request to {path} failed: {exc}") from exc

        return self._handle_response(response, method, path)

    def _handle_response(
        self, response: requests.Response, method: str, path: str
    ) -> Dict[str, Any]:
        """
        Parse and validate an HTTP response, raising `BinanceAPIError`
        for error statuses or Binance-formatted error payloads.

        Args:
            response: The raw `requests.Response` object.
            method: HTTP method used (for logging).
            path: API path used (for logging).

        Returns:
            Parsed JSON body on success.

        Raises:
            BinanceAPIError: If the response indicates an error.
        """
        try:
            body = response.json()
        except ValueError:
            body = {"raw_text": response.text}

        logger.info(
            "Received response: %s %s | status=%d | body=%s",
            method,
            path,
            response.status_code,
            body,
        )

        if response.ok and "code" not in body:
            return body

        # Binance error payloads look like: {"code": -2010, "msg": "..."}
        if isinstance(body, dict) and "code" in body and int(body.get("code", 0)) < 0:
            error_code = body.get("code")
            message = body.get("msg", "Unknown Binance API error.")
            logger.error(
                "Binance API returned an error: code=%s msg=%s (status=%d)",
                error_code,
                message,
                response.status_code,
            )
            raise BinanceAPIError(
                message=message, status_code=response.status_code, error_code=error_code
            )

        if not response.ok:
            message = body.get("msg") if isinstance(body, dict) else str(body)
            logger.error(
                "HTTP error from Binance API: status=%d body=%s",
                response.status_code,
                body,
            )
            raise BinanceAPIError(
                message=message or f"HTTP {response.status_code} error",
                status_code=response.status_code,
            )

        return body

    @staticmethod
    def _redact(params: Dict[str, Any]) -> Dict[str, Any]:
        """Return a copy of params with the signature redacted for logging."""
        redacted = dict(params)
        if "signature" in redacted:
            redacted["signature"] = "***REDACTED***"
        return redacted

    # ----------------------------------------------------------------
    # Public endpoints
    # ----------------------------------------------------------------

    def test_connectivity(self) -> Dict[str, Any]:
        """
        Ping the Binance Futures API to test connectivity.

        Returns:
            Empty dict on success (per Binance's /fapi/v1/ping contract).
        """
        return self._request("GET", "/fapi/v1/ping", signed=False)

    def get_server_time(self) -> Dict[str, Any]:
        """Fetch raw server time payload: {'serverTime': <ms>}."""
        return self._request("GET", "/fapi/v1/time", signed=False)

    def get_exchange_info(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        """
        Fetch exchange trading rules and symbol information.

        Args:
            symbol: Optional symbol to filter results, e.g. "BTCUSDT".

        Returns:
            Exchange info payload.
        """
        params = {"symbol": symbol} if symbol else None
        return self._request("GET", "/fapi/v1/exchangeInfo", params=params, signed=False)

    def get_account_balance(self) -> Dict[str, Any]:
        """
        Fetch futures account balance (signed endpoint).

        Returns:
            List of asset balances wrapped in a dict under 'balances' key.
        """
        result = self._request("GET", "/fapi/v2/balance", signed=True)
        return {"balances": result}

    # ----------------------------------------------------------------
    # Trading endpoints
    # ----------------------------------------------------------------

    def new_order(self, **order_params: Any) -> Dict[str, Any]:
        """
        Submit a new order to POST /fapi/v1/order (signed).

        Args:
            **order_params: Binance-formatted order parameters, e.g.
                symbol, side, type, quantity, price, timeInForce,
                stopPrice, etc. Keys with a `None` value are dropped.

        Returns:
            Binance order response payload (orderId, status, etc.).

        Raises:
            NetworkError: On connection failure.
            BinanceAPIError: If Binance rejects the order.
        """
        clean_params = {k: v for k, v in order_params.items() if v is not None}
        return self._request("POST", "/fapi/v1/order", params=clean_params, signed=True)

    def get_order(self, symbol: str, order_id: int) -> Dict[str, Any]:
        """
        Query the status of an existing order (signed).

        Args:
            symbol: Trading pair, e.g. "BTCUSDT".
            order_id: Binance-assigned order ID.

        Returns:
            Order status payload.
        """
        params = {"symbol": symbol, "orderId": order_id}
        return self._request("GET", "/fapi/v1/order", params=params, signed=True)

    def cancel_order(self, symbol: str, order_id: int) -> Dict[str, Any]:
        """
        Cancel an active order (signed).

        Args:
            symbol: Trading pair, e.g. "BTCUSDT".
            order_id: Binance-assigned order ID.

        Returns:
            Cancellation confirmation payload.
        """
        params = {"symbol": symbol, "orderId": order_id}
        return self._request("DELETE", "/fapi/v1/order", params=params, signed=True)