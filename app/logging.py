import logging
from logging.handlers import RotatingFileHandler

from app.config import settings

FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
MAX_BYTES = 2_000_000
BACKUPS = 3

_configured = False


def setup_logging() -> None:
    global _configured
    if _configured:
        return
    _configured = True

    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    level = settings.log_level.upper()
    formatter = logging.Formatter(FORMAT)

    file_handler = RotatingFileHandler(
        settings.logs_dir / "app.log",
        maxBytes=MAX_BYTES,
        backupCount=BACKUPS,
        encoding="utf-8",
    )
    stream_handler = logging.StreamHandler()

    root = logging.getLogger()
    root.setLevel(level)
    for handler in (file_handler, stream_handler):
        handler.setLevel(level)
        handler.setFormatter(formatter)
        root.addHandler(handler)

    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
