import os
from pathlib import Path
from typing import BinaryIO

from app.services.storage.base import Storage, StorageNotFound, new_key, validate_key


class LocalStorage(Storage):
    """Flat directory of files named by their key. Writes are atomic (temp file, then rename)."""

    def __init__(self, root: Path):
        self._root = Path(root)

    def _path(self, key: str) -> Path:
        path = self._root.resolve() / validate_key(key)
        if path.parent != self._root.resolve():  # belt and braces on top of the key format check
            raise ValueError("path escapes the storage directory")
        return path

    def save(self, data: bytes) -> str:
        key = new_key()
        target = self._path(key)
        self._root.mkdir(parents=True, exist_ok=True)
        part = target.with_name(f"{key}.part")
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(part, target)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        return key

    def open(self, key: str) -> BinaryIO:
        try:
            return self._path(key).open("rb")
        except FileNotFoundError:
            raise StorageNotFound(key) from None

    def delete(self, key: str) -> bool:
        try:
            self._path(key).unlink()
        except FileNotFoundError:
            return False
        return True

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()
