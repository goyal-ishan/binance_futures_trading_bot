"""
cli.py
======

CLI entry point for the Simplified Binance Futures Testnet Trading Bot.

Built with Typer (Click under the hood) + Rich for a polished terminal
experience: colored output, a stylized order summary table, and
interactive prompts when arguments are omitted.

Examples:
    # Direct arguments
    python cli.py place-order --symbol BTCUSDT --side BUY --type MARKET --quantity 0.01

    python cli.py place-order --symbol BTCUSDT --side SELL --type LIMIT \\
        --quantity 0.01 --price 60000

    python cli.py place-order --symbol BTCUSDT --side BUY --type STOP_LIMIT \\
        --quantity 0.01 --price 65000 --stop-price 64900

    # Interactive mode (prompts for each field)
    python cli.py place-order --interactive

    # Check connectivity / account
    python cli.py test-connection
    python cli.py account-balance

    # Order management
    python cli.py order-status --symbol BTCUSDT --order-id 123456789
    python cli.py cancel-order --symbol BTCUSDT --order-id 123456789
"""

import os
import sys
from typing import Optional

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from bot.client import BinanceAPIError, BinanceFuturesClient, NetworkError
from bot.logging_config import get_logger, setup_logging
from bot.orders import OrderExecutionError, OrderManager
from bot.validators import VALID_ORDER_TYPES, VALID_SIDES

# --------------------------------------------------------------------------
# Bootstrap: env vars, logging, Typer/Rich app
# --------------------------------------------------------------------------

load_dotenv()  # Loads BINANCE_API_KEY / BINANCE_API_SECRET from a .env file if present.
setup_logging()
logger = get_logger(__name__)

app = typer.Typer(
    name="trading-bot",
    help="Simplified Binance Futures Testnet (USDT-M) Trading Bot CLI.",
    add_completion=False,
)
console = Console()

DEFAULT_BASE_URL = os.environ.get("BINANCE_BASE_URL", "https://testnet.binancefuture.com")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _get_client() -> BinanceFuturesClient:
    """
    Build a `BinanceFuturesClient` from environment variables, exiting
    with a clear error message if credentials are missing.
    """
    api_key = os.environ.get("BINANCE_API_KEY")
    api_secret = os.environ.get("BINANCE_API_SECRET")

    if not api_key or not api_secret:
        console.print(
            Panel(
                "[bold red]Missing API credentials.[/bold red]\n\n"
                "Set [cyan]BINANCE_API_KEY[/cyan] and [cyan]BINANCE_API_SECRET[/cyan] "
                "as environment variables, or place them in a [cyan].env[/cyan] file "
                "in the project root:\n\n"
                "  BINANCE_API_KEY=your_key_here\n"
                "  BINANCE_API_SECRET=your_secret_here",
                title="Configuration Error",
                border_style="red",
            )
        )
        raise typer.Exit(code=1)

    client = BinanceFuturesClient(
        api_key=api_key, api_secret=api_secret, base_url=DEFAULT_BASE_URL
    )

    try:
        client.sync_time()
    except (NetworkError, BinanceAPIError) as exc:
        console.print(f"[bold yellow]Warning:[/bold yellow] Could not sync server time: {exc}")
        logger.warning("Time sync failed, proceeding with local time: %s", exc)

    return client


def _print_order_table(result: dict, title: str = "Order Summary") -> None:
    """
    Render a formatted order result as a Rich table.

    Args:
        result: The formatted dict returned by `OrderManager.place_order()`
            (or `get_order_status` / `cancel_order`).
        title: Table title.
    """
    table = Table(title=title, show_header=True, header_style="bold cyan")
    table.add_column("Field", style="bold")
    table.add_column("Value")

    status_color = {
        "FILLED": "bold green",
        "NEW": "bold yellow",
        "PARTIALLY_FILLED": "bold yellow",
        "CANCELED": "bold red",
        "REJECTED": "bold red",
        "EXPIRED": "bold red",
    }.get(str(result.get("status")).upper(), "white")

    rows = [
        ("Symbol", result.get("symbol")),
        ("Side", result.get("side")),
        ("Type", result.get("type")),
        ("Quantity", result.get("quantity")),
        ("Price", result.get("price") or "-"),
        ("Stop Price", result.get("stop_price") or "-"),
        ("Status", f"[{status_color}]{result.get('status')}[/{status_color}]"),
        ("Order ID", result.get("order_id")),
        ("Executed Qty", result.get("executed_qty")),
        ("Avg Price", result.get("avg_price")),
    ]

    for field, value in rows:
        table.add_row(str(field), str(value))

    console.print(table)


def _handle_order_error(exc: OrderExecutionError) -> None:
    """Print a formatted error panel and exit non-zero."""
    console.print(
        Panel(f"[bold red]{exc}[/bold red]", title="Order Failed", border_style="red")
    )
    logger.error("Order execution failed: %s", exc)
    raise typer.Exit(code=1)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

@app.command("test-connection")
def test_connection():
    """Test connectivity to the Binance Futures Testnet API."""
    client = _get_client()
    try:
        client.test_connectivity()
        console.print("[bold green]✔ Successfully connected to Binance Futures Testnet.[/bold green]")
    except (NetworkError, BinanceAPIError) as exc:
        console.print(f"[bold red]✘ Connection failed:[/bold red] {exc}")
        raise typer.Exit(code=1)


@app.command("account-balance")
def account_balance():
    """Fetch and display USDT-M Futures account balances."""
    client = _get_client()
    try:
        result = client.get_account_balance()
    except (NetworkError, BinanceAPIError) as exc:
        console.print(f"[bold red]✘ Failed to fetch balance:[/bold red] {exc}")
        raise typer.Exit(code=1)

    table = Table(title="Futures Account Balance", header_style="bold cyan")
    table.add_column("Asset")
    table.add_column("Balance")
    table.add_column("Available Balance")

    for asset in result.get("balances", []):
        table.add_row(
            str(asset.get("asset")),
            str(asset.get("balance")),
            str(asset.get("availableBalance")),
        )

    console.print(table)


@app.command("place-order")
def place_order(
    symbol: Optional[str] = typer.Option(None, "--symbol", "-s", help="Trading pair, e.g. BTCUSDT"),
    side: Optional[str] = typer.Option(None, "--side", help="BUY or SELL"),
    type_: Optional[str] = typer.Option(
        None, "--type", "-t", help="MARKET, LIMIT, STOP_MARKET, or STOP_LIMIT"
    ),
    quantity: Optional[float] = typer.Option(None, "--quantity", "-q", help="Order quantity"),
    price: Optional[float] = typer.Option(None, "--price", "-p", help="Limit price (required for LIMIT/STOP_LIMIT)"),
    stop_price: Optional[float] = typer.Option(
        None, "--stop-price", help="Stop trigger price (required for STOP_MARKET/STOP_LIMIT)"
    ),
    time_in_force: Optional[str] = typer.Option(
        None, "--time-in-force", help="GTC, IOC, FOK, or GTX (default: GTC for LIMIT-type orders)"
    ),
    interactive: bool = typer.Option(
        False, "--interactive", "-i", help="Prompt interactively for each field"
    ),
):
    """
    Place a MARKET, LIMIT, STOP_MARKET, or STOP_LIMIT order on the
    Binance Futures Testnet.
    """
    if interactive or not symbol:
        symbol = typer.prompt("Symbol (e.g. BTCUSDT)", default=symbol or "BTCUSDT")
    if interactive or not side:
        side = typer.prompt(f"Side ({'/'.join(sorted(VALID_SIDES))})", default=side or "BUY")
    if interactive or not type_:
        type_ = typer.prompt(
            f"Order type ({'/'.join(sorted(VALID_ORDER_TYPES))})", default=type_ or "MARKET"
        )
    if interactive or quantity is None:
        quantity = typer.prompt("Quantity", default=str(quantity) if quantity else "0.01")

    normalized_type = str(type_).strip().upper().replace("-", "_")

    if normalized_type in {"LIMIT", "STOP_LIMIT"} and price is None:
        price = typer.prompt("Price")

    if normalized_type in {"STOP_MARKET", "STOP_LIMIT"} and stop_price is None:
        stop_price = typer.prompt("Stop price")

    console.print(
        Panel(
            f"Symbol: [bold]{symbol}[/bold]\n"
            f"Side: [bold]{side}[/bold]\n"
            f"Type: [bold]{normalized_type}[/bold]\n"
            f"Quantity: [bold]{quantity}[/bold]\n"
            f"Price: [bold]{price or '-'}[/bold]\n"
            f"Stop Price: [bold]{stop_price or '-'}[/bold]",
            title="Submitting Order",
            border_style="cyan",
        )
    )

    client = _get_client()
    manager = OrderManager(client)

    try:
        result = manager.place_order(
            symbol=symbol,
            side=side,
            order_type=normalized_type,
            quantity=quantity,
            price=price,
            stop_price=stop_price,
            time_in_force=time_in_force,
        )
    except OrderExecutionError as exc:
        _handle_order_error(exc)
        return

    console.print("[bold green]✔ Order placed successfully.[/bold green]")
    _print_order_table(result)


@app.command("order-status")
def order_status(
    symbol: str = typer.Option(..., "--symbol", "-s", help="Trading pair, e.g. BTCUSDT"),
    order_id: int = typer.Option(..., "--order-id", "-o", help="Binance order ID"),
):
    """Fetch and display the current status of an order."""
    client = _get_client()
    manager = OrderManager(client)

    try:
        result = manager.get_order_status(symbol=symbol, order_id=order_id)
    except OrderExecutionError as exc:
        _handle_order_error(exc)
        return

    _print_order_table(result, title="Order Status")


@app.command("cancel-order")
def cancel_order(
    symbol: str = typer.Option(..., "--symbol", "-s", help="Trading pair, e.g. BTCUSDT"),
    order_id: int = typer.Option(..., "--order-id", "-o", help="Binance order ID"),
):
    """Cancel an active order."""
    client = _get_client()
    manager = OrderManager(client)

    try:
        result = manager.cancel_order(symbol=symbol, order_id=order_id)
    except OrderExecutionError as exc:
        _handle_order_error(exc)
        return

    console.print("[bold green]✔ Order canceled.[/bold green]")
    _print_order_table(result, title="Cancellation Result")


if __name__ == "__main__":
    app()