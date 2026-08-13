"""Shared validation and naming for user-uploaded files.

Backgrounds, purchase attachments, and the clinic logo all accept a browser
upload, need the same extension/size checks, and must never let a caller-supplied
name escape its directory. The rules live here so a new upload endpoint does not
copy them again, and so tightening a rule tightens it everywhere.
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import UploadFile

from app.domain.exceptions import InvalidRequestError, ResourceNotFoundError
from app.shared.ids import uuid7

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"})
DOCUMENT_EXTENSIONS = frozenset({".pdf"})
MEGABYTE = 1024 * 1024


def readable_name(filename: str | None, fallback: str = "file") -> str:
    """Reduce an upload's own name to something safe to echo back to a client."""
    stem = Path(filename or "").name
    return stem or fallback


def unique_filename(filename: str | None, allowed: frozenset[str], fallback: str = "file") -> str:
    """Build a collision-free name that keeps a readable stem and a vetted suffix."""
    original = Path(filename or fallback).name
    suffix = Path(original).suffix.lower()
    if suffix not in allowed:
        raise InvalidRequestError(f"Supported file types are: {', '.join(sorted(allowed))}.")
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", Path(original).stem).strip("-") or fallback
    return f"{stem}-{uuid7().hex[:10]}{suffix}"


async def read_upload(file: UploadFile, allowed: frozenset[str], max_megabytes: int) -> bytes:
    """Read an upload fully, rejecting anything over the limit.

    Reads one byte past the limit so an oversized file is refused without
    buffering the whole thing. `Content-Length` is client-supplied, so the
    decision is made on bytes actually received.
    """
    limit = max_megabytes * MEGABYTE
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in allowed:
        raise InvalidRequestError(f"Supported file types are: {', '.join(sorted(allowed))}.")
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise InvalidRequestError(f"Uploads must be {max_megabytes} MB or smaller.")
    if not content:
        raise InvalidRequestError("The uploaded file is empty.")
    return content


def store_upload(directory: Path, filename: str, content: bytes) -> Path:
    """Write validated bytes into a directory that is created on demand."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / Path(filename).name
    target.write_bytes(content)
    return target


def resolve_stored_file(directory: Path, filename: str, allowed: frozenset[str]) -> Path:
    """Resolve a caller-supplied name to a real file inside `directory`.

    Strips any path segments before joining, then confirms the result is a direct
    child of the directory, so `../` and absolute paths cannot reach outside it.
    """
    target = directory / Path(filename).name
    if target.parent != directory or not target.is_file() or target.suffix.lower() not in allowed:
        raise ResourceNotFoundError("The requested file does not exist.")
    return target


def list_stored_files(directory: Path, allowed: frozenset[str]) -> list[Path]:
    """List the uploads in a directory, newest-name-last, ignoring foreign files."""
    if not directory.is_dir():
        return []
    return sorted(
        (path for path in directory.iterdir() if path.is_file() and path.suffix.lower() in allowed),
        key=lambda item: item.name.lower(),
    )
