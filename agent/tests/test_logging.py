"""Tests for agent logging."""

import logging
import io
import sys
from unittest.mock import patch

import pytest

from agent.core.logging import setup_logging, get_logger, SensitiveDataFilter


class TestSensitiveDataFilter:
    """Tests for sensitive data filtering."""

    def setup_method(self):
        """Set up filter for each test."""
        self.filter = SensitiveDataFilter()

    def test_redacts_authorization_header(self):
        """Test that Authorization header is redacted."""
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="", lineno=0,
            msg="Authorization: Bearer abc123token", args=(), exc_info=None
        )
        self.filter.filter(record)
        assert "***REDACTED***" in record.msg
        assert "abc123token" not in record.msg

    def test_redacts_token_in_json(self):
        """Test that token in JSON-like string is redacted."""
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="", lineno=0,
            msg='{"device_token": "secret123"}', args=(), exc_info=None
        )
        self.filter.filter(record)
        assert "***REDACTED***" in record.msg
        assert "secret123" not in record.msg

    def test_redacts_pairing_code(self):
        """Test that pairing code is redacted."""
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="", lineno=0,
            msg='pairing_code=ABC123XY', args=(), exc_info=None
        )
        self.filter.filter(record)
        assert "***REDACTED***" in record.msg
        assert "ABC123XY" not in record.msg

    def test_redacts_dict_args(self):
        """Test that sensitive dict args are redacted."""
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="", lineno=0,
            msg="Request data", args=({"device_token": "secret", "normal": "value"},), exc_info=None
        )
        self.filter.filter(record)
        # The filter replaces tuple with sanitized dict
        args = record.args
        assert isinstance(args, dict)
        assert args.get("device_token") == "***REDACTED***"
        assert args.get("normal") == "value"

    def test_allows_normal_logs(self):
        """Test that normal logs pass through unchanged."""
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname="", lineno=0,
            msg="Normal log message", args=(), exc_info=None
        )
        result = self.filter.filter(record)
        assert result is True
        assert record.msg == "Normal log message"


class TestSetupLogging:
    """Tests for logging setup."""

    def test_setup_logging_returns_logger(self):
        """Test that setup_logging returns a logger."""
        logger = setup_logging("INFO")
        assert isinstance(logger, logging.Logger)
        assert logger.name == "openguard_agent"

    def test_setup_logging_level(self):
        """Test that log level is set correctly."""
        logger = setup_logging("DEBUG")
        assert logger.level == logging.DEBUG

        logger = setup_logging("WARNING")
        assert logger.level == logging.WARNING

    def test_setup_logging_invalid_level(self):
        """Test that invalid level defaults to INFO."""
        logger = setup_logging("INVALID")
        assert logger.level == logging.INFO

    def test_get_logger_returns_child(self):
        """Test that get_logger returns child logger."""
        setup_logging("INFO")
        child = get_logger("test_module")
        assert child.name == "openguard_agent.test_module"

    def test_log_output_redacted(self):
        """Test that log output is redacted."""
        stream = io.StringIO()
        logger = setup_logging("INFO")

        # Remove existing handlers and add our stream handler
        logger.handlers.clear()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(logging.Formatter("%(message)s"))
        handler.addFilter(SensitiveDataFilter())
        logger.addHandler(handler)

        logger.info("Authorization: Bearer secret123")
        output = stream.getvalue()
        assert "***REDACTED***" in output
        assert "secret123" not in output