"""Storage interface: save, open, delete, exists.

Keys are generated here (random uuid4 hex), never derived from anything the client sends.
Every implementation must call `validate_key` before touching a key it was handed.
"""

import re
import uuid
from abc import ABC, abstractmethod
from typing import BinaryIO

_KEY = re.compile(r"[0-9a-f]{32}")


class StorageError(Exception):
    pass


class InvalidStorageKey(StorageError, ValueError):
    """The key is not one this module could have generated (blocks path traversal)."""


class StorageNotFound(StorageError, FileNotFoundError):
    pass


def new_key() -> str:
    return uuid.uuid4().hex


def validate_key(key: str) -> str:
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise InvalidStorageKey("invalid storage key")
    return key


class Storage(ABC):
    @abstractmethod
    def save(self, data: bytes) -> str:
        """Store the bytes under a newly generated key and return the key."""

    @abstractmethod
    def open(self, key: str) -> BinaryIO:
        """Binary read handle; the caller closes it. Raises StorageNotFound."""

    @abstractmethod
    def delete(self, key: str) -> bool:
        """Remove the object. Returns False (no error) if it was already gone."""

    @abstractmethod
    def exists(self, key: str) -> bool: ...
