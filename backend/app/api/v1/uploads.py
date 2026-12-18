import logging
import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.deps import get_current_user, get_db
from app.core.upload_limit import TOO_LARGE
from app.models import User
from app.repositories.uploads import UploadRepository
from app.schemas.upload import UploadOut
from app.services.storage import Storage, StorageNotFound, get_storage
from app.services.uploads import HEAD_BYTES, InvalidFileName, UnsupportedFile, check_upload

router = APIRouter(tags=["uploads"])
log = logging.getLogger("uvicorn.error")
READ_CHUNK = 64 * 1024


@router.post("/uploads", response_model=UploadOut, status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: Storage = Depends(get_storage),
):
    """Multipart field `file`. Stores the bytes under a generated key; the client's name is display-only."""
    settings = get_settings()
    data = bytearray()
    while chunk := await file.read(READ_CHUNK):  # size limit enforced while reading
        data += chunk
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(413, TOO_LARGE.format(mb=settings.max_upload_mb))
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The file is empty")
    try:
        checked = check_upload(file.filename, bytes(data[:HEAD_BYTES]), complete=len(data) <= HEAD_BYTES)
    except InvalidFileName as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(error)) from None
    except UnsupportedFile as error:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(error)) from None
    key = await run_in_threadpool(storage.save, bytes(data))
    try:
        row = await UploadRepository(db, user.id).add(
            storage_key=key, original_name=checked.name, size_bytes=len(data), content_type=checked.content_type)
        await db.commit()
    except BaseException:
        await run_in_threadpool(storage.delete, key)  # no row, so no orphan file
        raise
    return row


def _download_headers(row) -> dict[str, str]:
    ascii_name = "".join(c if c.isascii() and c not in '"%;' else "_" for c in row.original_name)
    return {
        "Content-Disposition": f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(row.original_name)}",
        "Content-Length": str(row.size_bytes),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }


@router.get("/files/{file_id}")
async def download_file(
    file_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: Storage = Depends(get_storage),
):
    """Only the uploader can read a file; anyone else (and any unknown id) gets 404."""
    not_found = HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    try:
        row = await UploadRepository(db, user.id).get(uuid.UUID(file_id))
    except ValueError:
        raise not_found from None
    if row is None:
        raise not_found
    try:
        handle = await run_in_threadpool(storage.open, row.storage_key)
    except StorageNotFound:
        log.warning("Upload %s has a row but no file on disk", row.id)
        raise not_found from None

    def stream():
        with handle:
            while block := handle.read(READ_CHUNK):
                yield block

    return StreamingResponse(stream(), media_type=row.content_type, headers=_download_headers(row))
