# log_util.py
# Thin wrapper over the standard logging module. It used to be a homemade logger (2013: "too much
# magic"). The public functions keep their old behaviour: log() prints "[YYYY-MM-DD HH:MM:SS] message"
# to stdout and remembers the line; flush_log(path) appends the remembered lines to a file.

import logging
import sys

LOGGER_NAME = "km_wachter"
_STDOUT_HANDLER = "km_wachter.stdout"           # handlers are found by name, so re-importing this
_BUFFER_HANDLER = "km_wachter.buffer"           # module never adds a second copy of either
_FORMAT = "[%(asctime)s] %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

DEBUG = False


class _StdoutHandler(logging.StreamHandler):
    """Writes to whatever sys.stdout is at the moment of each call (so redirection works)."""

    def __init__(self) -> None:
        super().__init__(sys.stdout)

    @property
    def stream(self):
        return sys.stdout

    @stream.setter
    def stream(self, value) -> None:
        pass                                    # always follow sys.stdout


class _BufferHandler(logging.Handler):
    """Remembers formatted lines until flush_log() writes them out."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


def _configure() -> _BufferHandler:
    """Attach the stdout and buffer handlers to the package logger once; return the buffer."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False                    # the root logger must not print every line twice
    formatter = logging.Formatter(_FORMAT, _DATE_FORMAT)
    existing = {h.name: h for h in logger.handlers}
    for name, make in ((_STDOUT_HANDLER, _StdoutHandler), (_BUFFER_HANDLER, _BufferHandler)):
        if name not in existing:
            handler = make()
            handler.name = name
            handler.setFormatter(formatter)
            logger.addHandler(handler)
            existing[name] = handler
    return existing[_BUFFER_HANDLER]


_buffer = _configure()
LOG_LINES = _buffer.lines                       # same list object the buffer handler appends to


def get_logger(name: str | None = None) -> logging.Logger:
    """Return the shared logger, or a child of it, e.g. get_logger("fleet_report")."""
    return logging.getLogger(f"{LOGGER_NAME}.{name}" if name else LOGGER_NAME)


def log(message: str) -> None:
    """Print a timestamped line and remember it for flush_log()."""
    get_logger().info(message)


def debug(message: str) -> None:
    """Like log(), but only when the module-level DEBUG flag is True."""
    if DEBUG:
        log("DEBUG: " + message)


def flush_log(path: str) -> None:
    """Append the remembered lines to the file at path, then forget them."""
    with open(path, "a", encoding="utf-8") as f:
        f.writelines(line + "\n" for line in _buffer.lines)
    _buffer.lines.clear()
