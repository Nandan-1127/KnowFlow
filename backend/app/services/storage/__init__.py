from pathlib import Path

from app.core.config import get_settings
from app.services.storage.base import InvalidStorageKey, Storage, StorageError, StorageNotFound
from app.services.storage.local import LocalStorage

__all__ = ["InvalidStorageKey", "LocalStorage", "Storage", "StorageError", "StorageNotFound", "get_storage"]


def get_storage() -> Storage:
    """FastAPI dependency. Reads settings on every call so tests can point it at a temp folder."""
    settings = get_settings()
    if settings.storage_backend != "local":
        raise RuntimeError(f"STORAGE_BACKEND={settings.storage_backend!r} is not implemented (only 'local')")
    return LocalStorage(Path(settings.storage_path))
