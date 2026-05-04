"""Centralized logging configuration for the calling agent.

Writes logs to:
  - console (stdout) for live monitoring
  - logs/<name>.log         all messages (INFO+) with rotation
  - logs/<name>-errors.log  only WARNING+ (quick triage of failures)

Use:
    from logging_config import setup_logging
    logger = setup_logging("tender247-agent")
"""

import logging
import logging.handlers
from pathlib import Path

LOG_FORMAT = "%(asctime)s | %(levelname)-7s | %(name)-30s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(
    name: str = "tender247-agent",
    log_dir: str | Path = "logs",
    level: int = logging.INFO,
) -> logging.Logger:
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)

    root = logging.getLogger()
    root.setLevel(level)

    # Drop any handlers configured by libraries before us so we don't double-log.
    for handler in list(root.handlers):
        root.removeHandler(handler)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    info_file = logging.handlers.RotatingFileHandler(
        log_path / f"{name}.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    info_file.setLevel(level)
    info_file.setFormatter(formatter)
    root.addHandler(info_file)

    error_file = logging.handlers.RotatingFileHandler(
        log_path / f"{name}-errors.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    error_file.setLevel(logging.WARNING)
    error_file.setFormatter(formatter)
    root.addHandler(error_file)

    # Quiet a few extremely chatty third-party loggers so the file is readable.
    for noisy in ("asyncio", "charset_normalizer", "urllib3", "httpcore", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    # OpenTelemetry exporters spam 429s when LiveKit Cloud's telemetry quota is
    # exceeded. The agent itself works fine — only telemetry export fails — so
    # mute these to keep the error log focused on real problems.
    for otel in (
        "opentelemetry",
        "opentelemetry.exporter.otlp.proto.http._log_exporter",
        "opentelemetry.exporter.otlp.proto.http.metric_exporter",
        "opentelemetry.exporter.otlp.proto.http.trace_exporter",
    ):
        logging.getLogger(otel).setLevel(logging.CRITICAL)

    # Adaptive interruption detector calls a LiveKit Cloud inference endpoint
    # that can time out (especially in the India region). The agent already
    # falls back to local VAD-based interruption when this happens, so the
    # error is purely cosmetic.
    logging.getLogger("livekit.agents.inference.interruption").setLevel(
        logging.CRITICAL
    )

    return logging.getLogger(name)
