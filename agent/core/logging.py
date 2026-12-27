"""Agent logging setup without sensitive data exposure."""

import logging
import sys
from typing import Any


class SensitiveDataFilter(logging.Filter):
    """Filter to remove sensitive data from log records."""

    SENSITIVE_KEYS = {
        "device_token",
        "device_token_hash",
        "authorization",
        "token",
        "secret",
        "password",
        "pairing_code",
        "code",
        "private_key",
        "signing_secret",
        "hmac",
        "signature",
    }

    def filter(self, record: logging.LogRecord) -> bool:
        """Filter sensitive data from log message and args."""
        if isinstance(record.msg, str):
            record.msg = self._sanitize_string(record.msg)

        if record.args:
            if isinstance(record.args, dict):
                record.args = self._sanitize_dict(record.args)
            elif isinstance(record.args, (list, tuple)):
                record.args = tuple(
                    self._sanitize_dict(arg) if isinstance(arg, dict) else
                    self._sanitize_string(arg) if isinstance(arg, str) else arg
                    for arg in record.args
                )

        return True

    def _sanitize_string(self, text: str) -> str:
        """Redact sensitive values from a string."""
        import re

        # Redact Authorization: Bearer <token>
        text = re.sub(
            r'(Authorization:\s*Bearer\s+)[A-Za-z0-9\-_=.]+',
            r'\1***REDACTED***',
            text,
            flags=re.IGNORECASE,
        )

        # Redact token=value patterns
        for key in self.SENSITIVE_KEYS:
            pattern = rf'({key}["\']?\s*[:=]\s*["\']?)[A-Za-z0-9\-_=.]+'
            text = re.sub(pattern, r'\1***REDACTED***', text, flags=re.IGNORECASE)

        return text

    def _sanitize_dict(self, data: dict) -> dict:
        """Redact sensitive values from a dictionary."""
        sanitized = {}
        for key, value in data.items():
            if any(sensitive in key.lower() for sensitive in self.SENSITIVE_KEYS):
                sanitized[key] = "***REDACTED***"
            elif isinstance(value, str):
                sanitized[key] = self._sanitize_string(value)
            elif isinstance(value, dict):
                sanitized[key] = self._sanitize_dict(value)
            else:
                sanitized[key] = value
        return sanitized


def setup_logging(level: str = "INFO") -> logging.Logger:
    """Set up agent logging with sensitive data filtering."""
    log_level = getattr(logging, level.upper(), logging.INFO)

    logger = logging.getLogger("openguard_agent")
    logger.setLevel(log_level)

    # Clear existing handlers
    logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream = sys.stdout if sys.stdout is not None else sys.stderr
    if stream is not None:
        handler: logging.Handler = logging.StreamHandler(stream)
    else:
        handler = logging.NullHandler()
    handler.setLevel(log_level)
    handler.setFormatter(formatter)

    # Add sensitive data filter
    handler.addFilter(SensitiveDataFilter())

    logger.addHandler(handler)

    # Prevent propagation to root logger
    logger.propagate = False

    return logger


def get_logger(name: str) -> logging.Logger:
    """Get a child logger for a specific module."""
    return logging.getLogger(f"openguard_agent.{name}")