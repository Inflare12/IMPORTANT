from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


class JSONFormatter(logging.Formatter):
    """Structured JSON logging formatter."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None),
            "user_id": getattr(record, "user_id", None),
            "path": getattr(record, "path", None),
            "method": getattr(record, "method", None),
            "status_code": getattr(record, "status_code", None),
            "duration_ms": getattr(record, "duration_ms", None),
        }

        # Add exception info if present
        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_entry)


def setup_logging(
    level: str = "INFO",
    log_file: str | None = None,
    json_format: bool = True,
) -> logging.Logger:
    """Configure structured logging for the ROX server.

    Args:
        level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_file: Optional file path to write logs to
        json_format: Whether to use JSON format (True) or text format (False)

    Returns:
        Configured logger instance
    """
    log_level = getattr(logging, level.upper(), logging.INFO)
    logger = logging.getLogger("rox")
    logger.setLevel(log_level)

    # Remove existing handlers
    logger.handlers.clear()

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level)

    if json_format:
        console_handler.setFormatter(JSONFormatter())
    else:
        console_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
            )
        )

    logger.addHandler(console_handler)

    # File handler if specified
    if log_file:
        log_dir = os.path.dirname(log_file)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)

        file_handler = logging.FileHandler(log_file)
        file_handler.setLevel(log_level)

        if json_format:
            file_handler.setFormatter(JSONFormatter())
        else:
            file_handler.setFormatter(
                logging.Formatter(
                    "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
                )
            )

        logger.addHandler(file_handler)

    return logger


def get_logger(name: str = "rox") -> logging.Logger:
    """Get a logger instance."""
    return logging.getLogger(name)


class RequestLogger:
    """Helper class for logging HTTP requests with context."""

    def __init__(self, logger: logging.Logger):
        self.logger = logger

    def log_request(
        self,
        method: str,
        path: str,
        user_id: str | None = None,
        status_code: int | None = None,
        duration_ms: float | None = None,
        error: str | None = None,
    ) -> None:
        """Log an HTTP request with structured context."""
        request_id = uuid4().hex

        log_record = self.logger.makeRecord(
            self.logger.name,
            logging.INFO if not error else logging.ERROR,
            fn="",
            lno=0,
            msg=f"{method} {path}",
            args=(),
            exc_info=None,
        )

        log_record.request_id = request_id
        log_record.user_id = user_id
        log_record.path = path
        log_record.method = method
        log_record.status_code = status_code
        log_record.duration_ms = duration_ms

        if error:
            log_record.levelno = logging.ERROR
            log_record.levelname = "ERROR"
            log_record.msg = f"{method} {path} - {error}"

        self.logger.handle(log_record)
        return request_id
