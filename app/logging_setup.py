import logging
import logging.handlers
import os
import sys

from . import paths


def has_console() -> bool:
    """False under pythonw.exe (background launch). pythonw may still inherit
    a stdout handle from its parent, but nobody can see it and writes to it
    fail once that parent's window is gone - so never rely on it."""
    return (sys.stdout is not None
            and not os.environ.get("HELLRIDER_BACKGROUND")
            and not os.path.basename(sys.executable).lower().startswith("pythonw"))


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Rotating file log + console output (D58)."""
    paths.ensure_dirs()
    root = logging.getLogger()
    root.setLevel(level)
    # Idempotent: clear handlers if re-initialised (engine restart in-process).
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter(
        "%(asctime)s %(levelname)-7s %(name)-18s %(message)s", "%Y-%m-%d %H:%M:%S"
    )

    fh = logging.handlers.RotatingFileHandler(
        paths.LOG_FILE, maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    fh.setFormatter(fmt)
    root.addHandler(fh)

    # Under pythonw.exe (background launch) there is no console at all.
    if has_console():
        ch = logging.StreamHandler(sys.stdout)
        ch.setFormatter(fmt)
        root.addHandler(ch)

    # uvicorn is chatty on access logs; keep errors only in our log.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    _log_uncaught()
    return root


def _log_uncaught() -> None:
    """Route uncaught exceptions into the log. With no console (pythonw) they
    would otherwise vanish, and the app must never die silently (D58)."""
    import threading

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        logging.getLogger("uncaught").critical("uncaught exception",
                                               exc_info=(exc_type, exc, tb))

    def thook(args):
        if issubclass(args.exc_type, SystemExit):
            return
        logging.getLogger("uncaught").critical(
            "uncaught exception in thread %s", args.thread.name if args.thread else "?",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = hook
    threading.excepthook = thook


class RingLogHandler(logging.Handler):
    """Keeps the last N formatted log lines in memory for the diagnostics panel."""

    def __init__(self, capacity: int = 400):
        super().__init__()
        self.capacity = capacity
        self.lines: list[str] = []
        self.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%H:%M:%S")
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
        except Exception:
            return
        self.lines.append(line)
        if len(self.lines) > self.capacity:
            del self.lines[: len(self.lines) - self.capacity]

    def tail(self, n: int = 200) -> list[str]:
        return self.lines[-n:]


ring_log = RingLogHandler()


def attach_ring_log() -> None:
    logging.getLogger().addHandler(ring_log)
