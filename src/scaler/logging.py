"""Logging setup shared by every entry point of the scaler package."""

import logging
import os
import time

LOG_FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
LEVEL_ENV_VAR = "SCALER_LOG_LEVEL"
DEFAULT_LEVEL = "INFO"


def setup_logging(level: str | int | None = None) -> None:
    """Configure the root logger: UTC timestamps, one line per record, stderr.

    The level comes from the argument, else $SCALER_LOG_LEVEL, else INFO.
    Calling it again replaces the previous configuration.
    """
    if level is None:
        level = os.environ.get(LEVEL_ENV_VAR, DEFAULT_LEVEL)
    if isinstance(level, str):
        level = level.upper()
    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)
    formatter.converter = time.gmtime
    handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    logging.basicConfig(level=level, handlers=[handler], force=True)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
