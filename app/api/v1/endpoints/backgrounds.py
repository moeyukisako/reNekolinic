import re
from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile, status

from app.api.dependencies import require_permission
from app.domain.access import PERM_INVENTORY_READ, PERM_SYSTEM_CONFIG
from app.domain.exceptions import InvalidRequestError, ResourceNotFoundError
from app.shared.ids import uuid7

router = APIRouter(prefix="/backgrounds", tags=["backgrounds"])

BACKGROUND_DIRECTORY = Path(__file__).resolve().parents[4] / "frontend" / "public" / "backgrounds"
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"}
MAX_BACKGROUND_BYTES = 10 * 1024 * 1024


def _ensure_directory() -> Path:
    BACKGROUND_DIRECTORY.mkdir(parents=True, exist_ok=True)
    return BACKGROUND_DIRECTORY


def _safe_filename(filename: str | None) -> str:
    original = Path(filename or "background").name
    suffix = Path(original).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise InvalidRequestError("Only jpg, jpeg, png, webp, gif, and avif images are supported.")
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", Path(original).stem).strip("-") or "background"
    return f"{stem}-{uuid7().hex[:10]}{suffix}"


@router.get("")
def list_backgrounds(_operator=Depends(require_permission(PERM_INVENTORY_READ))) -> dict:
    directory = _ensure_directory()
    items = [
        {"name": path.name, "url": f"/backgrounds/{path.name}"}
        for path in sorted(directory.iterdir(), key=lambda item: item.name.lower())
        if path.is_file() and path.suffix.lower() in ALLOWED_EXTENSIONS
    ]
    return {"items": items}


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_background(
    file: UploadFile = File(...),
    _operator=Depends(require_permission(PERM_SYSTEM_CONFIG)),
) -> dict:
    content_type = (file.content_type or "").lower()
    if not content_type.startswith("image/"):
        raise InvalidRequestError("The uploaded file must be an image.")
    content = await file.read(MAX_BACKGROUND_BYTES + 1)
    if len(content) > MAX_BACKGROUND_BYTES:
        raise InvalidRequestError("Background images must be 10 MB or smaller.")
    directory = _ensure_directory()
    filename = _safe_filename(file.filename)
    target = directory / filename
    target.write_bytes(content)
    return {"name": filename, "url": f"/backgrounds/{filename}"}


@router.delete("/{filename}")
def delete_background(filename: str, _operator=Depends(require_permission(PERM_SYSTEM_CONFIG))) -> dict:
    directory = _ensure_directory()
    safe_name = Path(filename).name
    target = directory / safe_name
    if target.parent != directory or not target.is_file() or target.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ResourceNotFoundError("Background image does not exist.")
    target.unlink()
    return {"deleted": safe_name}
