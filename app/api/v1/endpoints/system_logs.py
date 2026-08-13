import json
import re
from pathlib import Path

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse

from app.api.dependencies import require_permission
from app.domain.access import PERM_LOG_READ
from app.domain.exceptions import ResourceNotFoundError
from app.shared.logging import LOG_DIR

router = APIRouter(prefix="/system/logs", tags=["system"])
LOG_FILE_PATTERN = re.compile(r"^NekolinicLogs-\d{4}-\d{2}-\d{2}\.log$")


def _log_files() -> list[Path]:
    if not LOG_DIR.exists():
        return []
    return sorted((path for path in LOG_DIR.glob("NekolinicLogs-*.log") if path.is_file()), key=lambda path: path.name, reverse=True)


@router.get("/files")
def list_system_log_files(
    _admin=Depends(require_permission(PERM_LOG_READ)),
) -> dict[str, object]:
    return {
        "items": [
            {
                "name": path.name,
                "date": path.stem.removeprefix("NekolinicLogs-"),
                "size_bytes": path.stat().st_size,
                "modified_at": path.stat().st_mtime,
            }
            for path in _log_files()
        ]
    }


@router.get("/files/{filename}")
def download_system_log(
    filename: str,
    _admin=Depends(require_permission(PERM_LOG_READ)),
) -> FileResponse:
    if not LOG_FILE_PATTERN.fullmatch(filename):
        raise ResourceNotFoundError("Log file does not exist.")
    path = LOG_DIR / filename
    if not path.is_file():
        raise ResourceNotFoundError("Log file does not exist.")
    return FileResponse(path, media_type="text/plain; charset=utf-8", filename=filename)


@router.get("")
def list_system_logs(
    level: str = Query(default="all", pattern="^(all|info|warn|err)$"),
    limit: int = Query(default=100, ge=1, le=500),
    _admin=Depends(require_permission(PERM_LOG_READ)),
) -> dict[str, object]:
    """Return recent structured application logs for administrators."""
    entries: list[dict[str, object]] = []
    for path in _log_files():
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
        for line in lines:
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                entries.append({"level": "INFO", "content": line, "file": path.name})
    if level != "all":
        expected_level = "WARNING" if level == "warn" else "ERROR" if level == "err" else "INFO"
        entries = [item for item in entries if item.get("level") == expected_level]
    entries.sort(key=lambda item: str(item.get("time", "")), reverse=True)
    return {"items": entries[:limit], "level": level}
