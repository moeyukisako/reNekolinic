from pathlib import Path

from fastapi import APIRouter, Depends, File, UploadFile, status

from app.api.dependencies import require_permission
from app.domain.access import PERM_INVENTORY_READ, PERM_SYSTEM_CONFIG
from app.shared.uploads import IMAGE_EXTENSIONS, list_stored_files, read_upload, resolve_stored_file, store_upload, unique_filename

router = APIRouter(prefix="/backgrounds", tags=["backgrounds"])

BACKGROUND_DIRECTORY = Path(__file__).resolve().parents[4] / "frontend" / "public" / "backgrounds"
MAX_BACKGROUND_MEGABYTES = 10


@router.get("")
def list_backgrounds(_operator=Depends(require_permission(PERM_INVENTORY_READ))) -> dict:
    items = [{"name": path.name, "url": f"/backgrounds/{path.name}"} for path in list_stored_files(BACKGROUND_DIRECTORY, IMAGE_EXTENSIONS)]
    return {"items": items}


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_background(
    file: UploadFile = File(...),
    _operator=Depends(require_permission(PERM_SYSTEM_CONFIG)),
) -> dict:
    content = await read_upload(file, IMAGE_EXTENSIONS, MAX_BACKGROUND_MEGABYTES)
    filename = unique_filename(file.filename, IMAGE_EXTENSIONS, fallback="background")
    store_upload(BACKGROUND_DIRECTORY, filename, content)
    return {"name": filename, "url": f"/backgrounds/{filename}"}


@router.delete("/{filename}")
def delete_background(filename: str, _operator=Depends(require_permission(PERM_SYSTEM_CONFIG))) -> dict:
    target = resolve_stored_file(BACKGROUND_DIRECTORY, filename, IMAGE_EXTENSIONS)
    target.unlink()
    return {"deleted": target.name}
