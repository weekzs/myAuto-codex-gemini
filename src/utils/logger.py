"""
Enhanced logging utility with sensitive data filtering and log rotation.
"""

import logging
import sys
import re
from pathlib import Path
from datetime import datetime
from logging.handlers import RotatingFileHandler

_logger = None


class SensitiveDataFilter(logging.Filter):
    """
    Filter to remove sensitive data from log messages.

    Filters:
    - API keys (sk-*, Bearer tokens)
    - Passwords
    - Email addresses (optional)
    - Credit card numbers
    """

    # Patterns to filter
    PATTERNS = [
        # API Keys
        (r'sk-[a-zA-Z0-9]{32,}', 'sk-***'),
        (r'Bearer\s+[a-zA-Z0-9\-._~+/]+=*', 'Bearer ***'),

        # JSON fields with sensitive data
        (r'"api_key"\s*:\s*"[^"]*"', '"api_key": "***"'),
        (r'"apiKey"\s*:\s*"[^"]*"', '"apiKey": "***"'),
        (r'"password"\s*:\s*"[^"]*"', '"password": "***"'),
        (r'"token"\s*:\s*"[^"]*"', '"token": "***"'),
        (r'"secret"\s*:\s*"[^"]*"', '"secret": "***"'),

        # Authorization headers
        (r'Authorization:\s*[^\s]+', 'Authorization: ***'),

        # Credit card numbers (basic pattern)
        (r'\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b', '****-****-****-****'),
    ]

    def filter(self, record):
        """Filter sensitive data from log record."""
        if record.msg:
            message = str(record.msg)

            # Apply all patterns
            for pattern, replacement in self.PATTERNS:
                message = re.sub(pattern, replacement, message, flags=re.IGNORECASE)

            record.msg = message

        # Also filter args if present
        if record.args:
            filtered_args = []
            for arg in record.args if isinstance(record.args, tuple) else [record.args]:
                arg_str = str(arg)
                for pattern, replacement in self.PATTERNS:
                    arg_str = re.sub(pattern, replacement, arg_str, flags=re.IGNORECASE)
                filtered_args.append(arg_str)

            if filtered_args:
                record.args = tuple(filtered_args) if len(filtered_args) > 1 else filtered_args[0]

        return True


def setup_logger(log_dir: Path = None, level: int = logging.INFO) -> logging.Logger:
    """
    Setup and return the application logger with enhanced features.

    Args:
        log_dir: Directory for log files (optional)
        level: Logging level (default: INFO)

    Returns:
        logging.Logger: Configured logger instance
    """
    global _logger

    if _logger is not None:
        return _logger

    _logger = logging.getLogger("LingYiNotes")
    _logger.setLevel(logging.DEBUG)  # Capture all levels
    _logger.propagate = False

    # Remove existing handlers
    _logger.handlers.clear()

    # Create sensitive data filter
    sensitive_filter = SensitiveDataFilter()

    # Console handler
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(
        logging.Formatter(
            "%(asctime)s | %(levelname)-7s | %(message)s",
            datefmt="%H:%M:%S"
        )
    )
    console.addFilter(sensitive_filter)
    _logger.addHandler(console)

    # File handler with rotation
    if log_dir:
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / "app.log"

        # Rotating file handler: 10MB max, keep 5 backups
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=5,
            encoding="utf-8"
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S"
            )
        )
        file_handler.addFilter(sensitive_filter)
        _logger.addHandler(file_handler)

    return _logger


def get_logger() -> logging.Logger:
    """
    Get the application logger.

    Returns:
        logging.Logger: Application logger instance
    """
    global _logger
    if _logger is None:
        _logger = setup_logger()
    return _logger


def set_log_level(level: int):
    """
    Set logging level for console output.

    Args:
        level: Logging level (logging.DEBUG, INFO, WARNING, ERROR, CRITICAL)
    """
    logger = get_logger()
    for handler in logger.handlers:
        if isinstance(handler, logging.StreamHandler) and not isinstance(handler, RotatingFileHandler):
            handler.setLevel(level)
