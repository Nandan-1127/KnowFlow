import re

import pytest

from app.services.storage import InvalidStorageKey, LocalStorage, StorageNotFound


def test_round_trip_and_idempotent_delete(tmp_path):
    storage = LocalStorage(tmp_path / "s")
    key = storage.save(b"hello")
    assert re.fullmatch(r"[0-9a-f]{32}", key)
    assert storage.exists(key)
    with storage.open(key) as handle:
        assert handle.read() == b"hello"
    assert storage.delete(key) is True
    assert not storage.exists(key)
    assert storage.delete(key) is False
    with pytest.raises(StorageNotFound):
        storage.open(key)


def test_only_the_generated_key_is_on_disk(tmp_path):
    storage = LocalStorage(tmp_path / "s")
    key = storage.save(b"x")
    assert [p.name for p in (tmp_path / "s").iterdir()] == [key]  # no .part leftovers, no other names


@pytest.mark.parametrize("bad", ["../x", "..", "/etc/passwd", "a/b", "a" * 32 + "/..", "", "A" * 32, "g" * 32,
                                 "0" * 31, "0" * 33, "0" * 32 + "\n", None])
def test_traversal_and_malformed_keys_are_rejected_everywhere(tmp_path, bad):
    storage = LocalStorage(tmp_path / "s")
    for operation in (storage.exists, storage.open, storage.delete):
        with pytest.raises(InvalidStorageKey):
            operation(bad)
