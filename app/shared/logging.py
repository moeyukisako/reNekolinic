import json
import logging
from pathlib import Path
import sys
from datetime import datetime, timezone


LOG_DIR = Path(__file__).resolve().parents[2] / "logs"


class StructuredFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "type": getattr(record, "event_type", record.levelname.lower()),
            "time": datetime.now(timezone.utc).isoformat(),
            "file": f"{record.pathname}:{record.lineno}",
            "content": record.getMessage(),
            "level": record.levelname,
        }
        for key in ("request_id", "method", "path", "status_code", "duration_ms", "error_code"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


class DailyFileHandler(logging.Handler):
    """Append JSONL records to one UTF-8 file per calendar day."""

    def __init__(self, log_dir: Path) -> None:
        super().__init__(logging.INFO)
        self.log_dir = log_dir
        self._date: str | None = None
        self._stream = None

    def _ensure_stream(self) -> None:
        current_date = datetime.now().date().isoformat()
        if self._stream is not None and self._date == current_date:
            return
        if self._stream is not None:
            self._stream.close()
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._date = current_date
        self._stream = (self.log_dir / f"NekolinicLogs-{current_date}.log").open("a", encoding="utf-8")

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._ensure_stream()
            assert self._stream is not None
            self._stream.write(f"{self.format(record)}\n")
            self._stream.flush()
        except Exception:
            self.handleError(record)

    def close(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None
        super().close()


def configure_logging() -> None:
    formatter = StructuredFormatter()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    log_dir = Path(__file__).resolve().parents[2] / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handlers = [handler]
    file_handler = DailyFileHandler(log_dir)
    file_handler.setFormatter(formatter)
    handlers.append(file_handler)
    root = logging.getLogger()
    for old_handler in root.handlers:
        old_handler.close()
    root.handlers.clear()
    for configured_handler in handlers:
        root.addHandler(configured_handler)
    root.setLevel(logging.INFO)
    for logger_name in ("uvicorn.access", "uvicorn.error"):
        uvicorn_logger = logging.getLogger(logger_name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
