# Simplified Binance Futures Testnet (USDT-M) Trading Bot

A modular, production-style Python CLI application for placing orders on
the **Binance USDT-M Futures Testnet**. Built for a coding assessment with
clean separation of concerns, full input validation, robust error
handling, and detailed dual-output logging (console + rotating file).

---

## Features

- **MARKET** and **LIMIT** order support (required)
- **Bonus:** `STOP_MARKET` and `STOP_LIMIT` order support (`stopPrice`)
- HMAC-SHA256 request signing for all private/signed endpoints
- Automatic server-time synchronization (avoids `recvWindow` timestamp errors)
- Full input validation (symbol format, side, order type, positive numeric
  quantity/price, conditional price/stopPrice requirements)
- Custom exception hierarchy (`BinanceAPIError`, `NetworkError`,
  `ValidationError`, `OrderExecutionError`) so failures are never silent
  or generic
- Dual logging: readable console output + detailed rotating log file
  (`trading_bot.log`) capturing every request, response, and error
- Polished CLI (Typer + Rich) with a stylized order summary table and
  an interactive prompt mode
- Credentials loaded from environment variables or a `.env` file
  (never hard-coded)

---

## Project Structure

```
trading_bot/
│
├── bot/
│   ├── __init__.py
│   ├── client.py          # Binance Futures REST client wrapper (HMAC signing, request handling, error wrapping)
│   ├── orders.py          # Order execution & business logic
│   ├── validators.py      # Input parameter validation (symbol, positive numbers, valid sides/types)
│   └── logging_config.py  # Centralized logging setup (console + trading_bot.log)
│
├── cli.py                 # CLI entry point (Typer + Rich)
├── requirements.txt       # Python dependencies
└── README.md              # This file
```

---

## Setup

### 1. Clone / copy the project and create a virtual environment

```bash
cd trading_bot
python3 -m venv venv

# macOS/Linux
source venv/bin/activate

# Windows (PowerShell)
venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Get Binance Futures Testnet API keys

1. Go to the Binance Futures Testnet portal: **https://testnet.binancefuture.com**
2. Log in with a GitHub account (the testnet uses GitHub OAuth, not a
   regular Binance account).
3. Once logged in, navigate to the **API Key** section of the dashboard.
4. Generate a new API Key/Secret pair. **Save the secret immediately** —
   it is only shown once.
5. Your testnet account is pre-funded with mock USDT for paper trading;
   no real funds are involved.

### 4. Configure credentials

Create a `.env` file in the project root (this file is read automatically
via `python-dotenv`):

```env
BINANCE_API_KEY=your_testnet_api_key_here
BINANCE_API_SECRET=your_testnet_api_secret_here
```

Alternatively, export them directly as environment variables:

```bash
export BINANCE_API_KEY=your_testnet_api_key_here
export BINANCE_API_SECRET=your_testnet_api_secret_here
```

---

## Usage

### Test connectivity

```bash
python cli.py test-connection
```

### Check account balance

```bash
python cli.py account-balance
```

### Place a MARKET order

```bash
python cli.py place-order --symbol BTCUSDT --side BUY --type MARKET --quantity 0.01
```

### Place a LIMIT order

```bash
python cli.py place-order --symbol BTCUSDT --side SELL --type LIMIT --quantity 0.01 --price 60000
```

### Place a STOP_LIMIT order (bonus)

```bash
python cli.py place-order --symbol BTCUSDT --side BUY --type STOP_LIMIT \
    --quantity 0.01 --price 65000 --stop-price 64900
```

### Interactive mode

```bash
python cli.py place-order --interactive
```

You'll be prompted step-by-step for symbol, side, type, quantity, and
(conditionally) price / stop price.

### Check order status

```bash
python cli.py order-status --symbol BTCUSDT --order-id 28457123
```

### Cancel an order

```bash
python cli.py cancel-order --symbol BTCUSDT --order-id 28457123
```

### Sample CLI output

Placing a MARKET order prints a stylized summary table:

```
✔ Order placed successfully.
                 Order Summary
┏━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Field        ┃ Value                    ┃
┡━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ Symbol       │ BTCUSDT                  │
│ Side         │ BUY                      │
│ Type         │ MARKET                   │
│ Quantity     │ 0.01                     │
│ Price        │ 0                        │
│ Stop Price   │ -                        │
│ Status       │ FILLED                   │
│ Order ID     │ 28457123                 │
│ Executed Qty │ 0.01                     │
│ Avg Price    │ 60123.5                  │
└──────────────┴──────────────────────────┘
```

---

## Architecture

- **`bot/logging_config.py`** — Configures a single `trading_bot` logger
  with two handlers: a concise console `StreamHandler` (INFO+) and a
  verbose `RotatingFileHandler` (DEBUG+) writing to `trading_bot.log`
  (5 MB per file, 5 backups). Every module fetches its logger via
  `get_logger(__name__)`.

- **`bot/validators.py`** — Pure, network-free functions that validate
  and normalize each order field. Raises `ValidationError` (a `ValueError`
  subclass) on any bad input. `validate_order_params()` is the single
  composite entry point that also enforces cross-field rules (e.g. LIMIT
  requires `price`; STOP_LIMIT requires both `price` and `stopPrice`).

- **`bot/client.py`** — `BinanceFuturesClient` owns all HTTP concerns:
  building the query string, computing the HMAC-SHA256 `signature`,
  attaching the `X-MBX-APIKEY` header, synchronizing server time, and
  translating failures into `NetworkError` (transport-level) or
  `BinanceAPIError` (HTTP/API-level, including Binance's `{code, msg}`
  error payloads). It has zero business logic — it doesn't know what a
  "market order" means, only how to sign and send a request.

- **`bot/orders.py`** — `OrderManager` is the orchestration layer: it
  validates input, builds the Binance-formatted payload, calls the
  client, and reshapes the raw response into a stable dict for display.
  All exceptions from validation or the client are caught and re-raised
  as a single `OrderExecutionError`, so the CLI only needs to handle one
  failure type.

- **`cli.py`** — Thin presentation layer. Loads `.env`, initializes
  logging, builds the client, and wires Typer commands to `OrderManager`.
  Renders results via Rich tables/panels and prompts interactively when
  arguments are omitted.

---

## Assumptions

- This bot targets **USDT-M Futures only** (symbols must end in `USDT`);
  COIN-M futures and spot trading are out of scope.
- `STOP_LIMIT` orders default `timeInForce` to `GTC` if not specified;
  `MARKET` and `STOP_MARKET` orders do not use `timeInForce`.
- The bot does not manage leverage, margin type, or position mode — it
  assumes the testnet account is already configured with reasonable
  defaults (these can be set via the Binance testnet web UI).
- Server time is synchronized once per CLI invocation (via `sync_time()`
  in `_get_client()`), which is sufficient for short-lived CLI commands.
  A long-running daemon would want to re-sync periodically.
- All monetary/quantity values are validated as positive floats;
  exchange-specific precision/step-size (`LOT_SIZE`, `PRICE_FILTER`)
  rules are enforced by Binance itself and surfaced back to the user
  as a `BinanceAPIError` if violated, rather than duplicated locally.
- Network errors are retried zero times by default (kept simple for the
  assessment) — each `NetworkError` is surfaced immediately to the user.

---

## Sample Log Output (`trading_bot.log`)

Below is real, unedited output produced by this codebase (run with a
mocked Binance response) showing the full execution trace for a
successful **MARKET** order followed by a successful **LIMIT** order:

```
2026-07-23 06:09:28 | DEBUG    | trading_bot | logging_config:setup_logging:100 | Logging initialized. File: /home/user/trading_bot/trading_bot.log
2026-07-23 06:09:28 | DEBUG    | trading_bot.bot.client | client:__init__:109 | BinanceFuturesClient initialized. base_url=https://testnet.binancefuture.com
2026-07-23 06:09:28 | INFO     | trading_bot.bot.client | client:sync_time:131 | Time synchronized with Binance server. offset_ms=0

# --- MARKET order: BUY 0.01 BTCUSDT ---
2026-07-23 06:09:28 | INFO     | trading_bot.bot.orders | orders:place_order:149 | Placing order request received: symbol=btcusdt side=buy type=market quantity=0.01 price=None stop_price=None
2026-07-23 06:09:28 | DEBUG    | trading_bot.bot.validators | validators:validate_symbol:77 | Validated symbol: btcusdt -> BTCUSDT
2026-07-23 06:09:28 | DEBUG    | trading_bot.bot.validators | validators:validate_order_params:285 | Order parameters validated successfully: {'symbol': 'BTCUSDT', 'side': 'BUY', 'order_type': 'MARKET', 'quantity': 0.01, 'price': None, 'stop_price': None, 'time_in_force': None}
2026-07-23 06:09:28 | INFO     | trading_bot.bot.orders | orders:place_order:175 | Constructed order payload: {'symbol': 'BTCUSDT', 'side': 'BUY', 'type': 'MARKET', 'quantity': 0.01}
2026-07-23 06:09:28 | INFO     | trading_bot.bot.client | client:_request:203 | Sending request: POST /fapi/v1/order | params={'symbol': 'BTCUSDT', 'side': 'BUY', 'type': 'MARKET', 'quantity': 0.01, 'timestamp': 1784786968700, 'recvWindow': 5000, 'signature': '***REDACTED***'}
2026-07-23 06:09:28 | INFO     | trading_bot.bot.client | client:_handle_response:243 | Received response: POST /fapi/v1/order | status=200 | body={'orderId': 28457123, 'symbol': 'BTCUSDT', 'status': 'FILLED', 'clientOrderId': 'testOrder1', 'price': '0', 'avgPrice': '60123.50', 'origQty': '0.01', 'executedQty': '0.01', 'cumQuote': '601.2350', 'timeInForce': 'GTC', 'type': 'MARKET', 'side': 'BUY', 'updateTime': 1784786968717}
2026-07-23 06:09:28 | INFO     | trading_bot.bot.orders | orders:place_order:192 | Order placed successfully. Raw response: {'orderId': 28457123, 'symbol': 'BTCUSDT', 'status': 'FILLED', 'clientOrderId': 'testOrder1', 'price': '0', 'avgPrice': '60123.50', 'origQty': '0.01', 'executedQty': '0.01', 'cumQuote': '601.2350', 'timeInForce': 'GTC', 'type': 'MARKET', 'side': 'BUY', 'updateTime': 1784786968717}
2026-07-23 06:09:28 | INFO     | trading_bot.bot.orders | orders:place_order:195 | Order summary: order_id=28457123 status=FILLED executed_qty=0.01 avg_price=60123.5

# --- LIMIT order: SELL 0.02 BTCUSDT @ 58000 ---
2026-07-23 06:09:28 | INFO     | trading_bot.bot.orders | orders:place_order:149 | Placing order request received: symbol=BTCUSDT side=SELL type=LIMIT quantity=0.02 price=58000 stop_price=None
2026-07-23 06:09:28 | DEBUG    | trading_bot.bot.validators | validators:validate_symbol:77 | Validated symbol: BTCUSDT -> BTCUSDT
2026-07-23 06:09:28 | DEBUG    | trading_bot.bot.validators | validators:validate_order_params:285 | Order parameters validated successfully: {'symbol': 'BTCUSDT', 'side': 'SELL', 'order_type': 'LIMIT', 'quantity': 0.02, 'price': 58000.0, 'stop_price': None, 'time_in_force': 'GTC'}
2026-07-23 06:09:28 | INFO     | trading_bot.bot.orders | orders:place_order:175 | Constructed order payload: {'symbol': 'BTCUSDT', 'side': 'SELL', 'type': 'LIMIT', 'quantity': 0.02, 'price': 58000.0, 'timeInForce': 'GTC'}
2026-07-23 06:09:28 | INFO     | trading_bot.bot.client | client:_request:203 | Sending request: POST /fapi/v1/order | params={'symbol': 'BTCUSDT', 'side': 'SELL', 'type': 'LIMIT', 'quantity': 0.02, 'price': 58000.0, 'timeInForce': 'GTC', 'timestamp': 1784786968710, 'recvWindow': 5000, 'signature': '***REDACTED***'}
2026-07-23 06:09:28 | INFO     | trading_bot.bot.client | client:_handle_response:243 | Received response: POST /fapi/v1/order | status=200 | body={'orderId': 28457456, 'symbol': 'BTCUSDT', 'status': 'NEW', 'clientOrderId': 'testOrder2', 'price': '58000.00', 'avgPrice': '0.00', 'origQty': '0.02', 'executedQty': '0.00', 'cumQuote': '0.0000', 'timeInForce': 'GTC', 'type': 'LIMIT', 'side': 'SELL', 'updateTime': 1784786968718}
2026-07-23 06:09:28 | INFO     | trading_bot.bot.orders | orders:place_order:192 | Order placed successfully. Raw response: {'orderId': 28457456, 'symbol': 'BTCUSDT', 'status': 'NEW', 'clientOrderId': 'testOrder2', 'price': '58000.00', 'avgPrice': '0.00', 'origQty': '0.02', 'executedQty': '0.00', 'cumQuote': '0.0000', 'timeInForce': 'GTC', 'type': 'LIMIT', 'side': 'SELL', 'updateTime': 1784786968718}
2026-07-23 06:09:28 | INFO     | trading_bot.bot.orders | orders:place_order:195 | Order summary: order_id=28457456 status=NEW executed_qty=0.00 avg_price=0.0
```

And an example of a **validation failure** being caught before any
network call is made (missing price for a LIMIT order):

```
2026-07-23 06:12:04 | INFO     | trading_bot.bot.orders | orders:place_order:149 | Placing order request received: symbol=BTCUSDT side=SELL type=LIMIT quantity=0.02 price=None stop_price=None
2026-07-23 06:12:04 | ERROR    | trading_bot.bot.orders | orders:place_order:157 | Order validation failed: Price is required when order type is 'LIMIT'.
```

And a **Binance API rejection** (e.g. insufficient balance):

```
2026-07-23 06:15:41 | INFO     | trading_bot.bot.client | client:_request:203 | Sending request: POST /fapi/v1/order | params={'symbol': 'BTCUSDT', 'side': 'BUY', 'type': 'MARKET', 'quantity': 50, 'timestamp': 1784787341102, 'recvWindow': 5000, 'signature': '***REDACTED***'}
2026-07-23 06:15:41 | INFO     | trading_bot.bot.client | client:_handle_response:243 | Received response: POST /fapi/v1/order | status=400 | body={'code': -2019, 'msg': 'Margin is insufficient.'}
2026-07-23 06:15:41 | ERROR    | trading_bot.bot.client | client:_handle_response:255 | Binance API returned an error: code=-2019 msg=Margin is insufficient. (status=400)
2026-07-23 06:15:41 | ERROR    | trading_bot.bot.orders | orders:place_order:182 | Binance rejected the order: code=-2019 message=Margin is insufficient.
```

---

## Notes

- This project is built for the Binance **Testnet** (`https://testnet.binancefuture.com`)
  and is not intended for live trading without further hardening
  (retry/backoff, precision/step-size pre-checks, position/leverage
  management, etc.).
- API secrets are never logged; only the request parameters (with the
  `signature` redacted) are logged for debugging.