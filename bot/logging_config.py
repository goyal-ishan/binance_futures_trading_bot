"""
bot/logging_config.py
======================

Centralized logging configuration for the trading bot.

Provides a single `setup_logging()` function that configures a logger which
writes to BOTH:
    1. The console (stdout) with a concise, human-readable format.
    2. A rotating log file (`trading_bot.log`) with a detailed format that
       includes timestamps, log level, module name, and full message
       payloads (API requests, API responses, and errors).

Usage:
    from bot.logging_config import setup_logging, get_logger

    setup_logging()
    logger = get_logger(__name__)
    logger.info("Bot started")
"""

import logging
import logging.handlers
import os
import sys

# Default log file location (can be overridden via env var).
DEFAULT_LOG_FILE = os.environ.get("BOT_LOG_FILE", "trading_bot.log")

# Root logger name used across the whole package.
LOGGER_NAME = "trading_bot"

# Console output: short and readable.
CONSOLE_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(message)s"
CONSOLE_DATE_FORMAT = "%H:%M:%S"

# File output: verbose, includes module/function/line for debugging.
FILE_LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)s | "
    "%(module)s:%(funcName)s:%(lineno)d | %(message)s"
)
FILE_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_configured = False


def setup_logging(
    log_file: str = DEFAULT_LOG_FILE,
    console_level: int = logging.INFO,
    file_level: int = logging.DEBUG,
    max_bytes: int = 5 * 1024 * 1024,  # 5 MB per log file
    backup_count: int = 5,
) -> logging.Logger:
    """
    Configure the trading bot's root logger with dual handlers:
    a console (stream) handler and a rotating file handler.

    This function is idempotent -- calling it multiple times will not
    attach duplicate handlers.

    Args:
        log_file: Path to the log file. Defaults to 'trading_bot.log'.
        console_level: Minimum log level printed to stdout.
        file_level: Minimum log level written to the log file.
        max_bytes: Max size (bytes) of a single log file before rotation.
        backup_count: Number of rotated backup log files to keep.

    Returns:
        The configured root logger instance for the bot.
    """
    global _configured

    logger = logging.getLogger(LOGGER_NAME)

    if _configured:
        return logger

    logger.setLevel(logging.DEBUG)  # Capture everything; handlers filter.
    logger.propagate = False

    # ---- Console handler ----
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(console_level)
    console_handler.setFormatter(
        logging.Formatter(CONSOLE_LOG_FORMAT, datefmt=CONSOLE_DATE_FORMAT)
    )
    logger.addHandler(console_handler)

    # ---- Rotating file handler ----
    file_handler = logging.handlers.RotatingFileHandler(
        log_file, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8"
    )
    file_handler.setLevel(file_level)
    file_handler.setFormatter(
        logging.Formatter(FILE_LOG_FORMAT, datefmt=FILE_DATE_FORMAT)
    )
    logger.addHandler(file_handler)

    _configured = True
    logger.debug("Logging initialized. File: %s", os.path.abspath(log_file))
    return logger


def get_logger(name: str = LOGGER_NAME) -> logging.Logger:
    """
    Retrieve a child logger under the 'trading_bot' namespace.

    If `setup_logging()` has not yet been called, it is called here with
    default settings so that `get_logger()` always returns a usable,
    properly configured logger.

    Args:
        name: Typically `__name__` of the calling module.

    Returns:
        A `logging.Logger` instance.
    """
    if not _configured:
        setup_logging()

    if name == LOGGER_NAME or name.startswith(f"{LOGGER_NAME}."):
        return logging.getLogger(name)

    # Namespace external module loggers (e.g. 'bot.client') under
    # 'trading_bot.bot.client' so they inherit the configured handlers.
    return logging.getLogger(f"{LOGGER_NAME}.{name}")