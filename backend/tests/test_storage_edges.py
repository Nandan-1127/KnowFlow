"""Storage edge cases not covered by test_storage.py: lazy directory, failed write cleanup, error types, backend switch."""

import os
from types import SimpleNamespace

import pytest

import app.services.storage as storage_module
from app.services.storage import InvalidStorageKey, LocalStorage, StorageError, StorageNotFound, get_storage


def test_directory_is_created_on_first_save_not_before(tmp_path):
    root = tmp_path / "s"
    storage = LocalStorage(root)
    assert storage.exists("0" * 32) is False  # a well-formed key that was never saved
    assert storage.delete("0" * 32) is False
    assert not root.exists()  # reading never creates the directory
    storage.save(b"x")
    assert root.is_dir()


def test_same_bytes_get_different_keys_and_empty_file_round_trips(tmp_path):
    storage = LocalStorage(tmp_path / "s")
    first, second = storage.save(b""), storage.save(b"")
    assert first != second
    with storage.open(first) as handle:
        assert handle.read() == b""


def test_failed_write_leaves_no_partial_file_and_reraises(tmp_path, monkeypatch):
    root = tmp_path / "s"
    storage = LocalStorage(root)

    def boom(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        storage.save(b"data")
    assert list(root.iterdir()) == []  # the .part file was removed, nothing was published


def test_open_missing_key_is_storage_not_found(tmp_path):
    storage = LocalStorage(tmp_path / "s")
    storage.save(b"x")  # directory exists, this key does not
    with pytest.raises(StorageNotFound):
        storage.open("f" * 32)


def test_error_types_keep_their_builtin_parents():
    assert issubclass(InvalidStorageKey, ValueError) and issubclass(InvalidStorageKey, StorageError)
    assert issubclass(StorageNotFound, FileNotFoundError) and issubclass(StorageNotFound, StorageError)


def test_get_storage_local_uses_the_configured_path(tmp_path, monkeypatch):
    monkeypatch.setattr(storage_module, "get_settings",
                        lambda: SimpleNamespace(storage_backend="local", storage_path=tmp_path / "files"))
    storage = get_storage()
    assert isinstance(storage, LocalStorage)
    assert storage.exists(storage.save(b"x"))


def test_get_storage_rejects_an_unimplemented_backend(monkeypatch):
    monkeypatch.setattr(storage_module, "get_settings",
                        lambda: SimpleNamespace(storage_backend="s3", storage_path="unused"))
    with pytest.raises(RuntimeError, match="not implemented"):
        get_storage()
