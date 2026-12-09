"""FRIDAY's app log, with redaction built into the writer: every line is cleaned by redact() as it is formatted,
so a name, email, card or key in an error message never reaches the log file."""
import logging
import os

from redact import redact


class LazyFileHandler(logging.FileHandler):
    """Opens the file (and makes its folder) on the first line written, so importing the server touches nothing."""

    def __init__(self, path):
        super().__init__(path, encoding="utf-8", delay=True)

    def _open(self):
        os.makedirs(os.path.dirname(self.baseFilename), exist_ok=True)
        return super()._open()


class RedactingFormatter(logging.Formatter):
    def format(self, record):
        return redact(super().format(record)).replace("\r", "")


def get_logger(path, name="friday"):
    """A logger that appends to `path` (made if missing). Calling it again for the same path adds nothing twice."""
    logger = logging.getLogger(f"{name}:{os.path.abspath(path)}")
    if not logger.handlers:
        handler = LazyFileHandler(path)
        handler.setFormatter(RedactingFormatter("%(asctime)sZ %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%S"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        logging.Formatter.converter = __import__("time").gmtime   # log times are UTC, like the metrics
    return logger
