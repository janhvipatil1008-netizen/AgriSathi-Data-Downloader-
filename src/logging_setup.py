from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar

import structlog

_run_id_var: ContextVar[str] = ContextVar("run_id", default="unset")


def new_run_id() -> str:
    run_id = str(uuid.uuid4())[:8]
    _run_id_var.set(run_id)
    return run_id


def get_run_id() -> str:
    return _run_id_var.get()


def configure_logging(level: str = "INFO") -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, level.upper(), logging.INFO)
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.BoundLogger:
    return structlog.get_logger(name)
