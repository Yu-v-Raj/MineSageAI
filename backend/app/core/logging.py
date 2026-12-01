"""Structured JSON logging with run/agent context."""

from __future__ import annotations

import contextvars
import json
import logging
import sys
from datetime import datetime, timezone

run_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("run_id", default=None)
agent_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("agent", default=None)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if (run_id := run_id_var.get()) is not None:
            payload["run_id"] = run_id
        if (agent := agent_var.get()) is not None:
            payload["agent"] = agent
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(debug: bool = False) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
