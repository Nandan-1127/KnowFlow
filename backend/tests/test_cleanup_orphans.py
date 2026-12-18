"""scripts/cleanup_orphans.py removes only old uploads that no document uses (and old stray files)."""

import os
import time

from sqlalchemy import text

from scripts.cleanup_orphans import cleanup, format_report
from tests.test_ingestion_api import make_doc, wait_done
from tests.test_knowledge_api import new_kb, upload
from tests.test_workspaces_api import sign_up

HEX_A, HEX_B = "a" * 32, "b" * 32


def age(path, hours):
    stamp = time.time() - hours * 3600
    os.utime(path, (stamp, stamp))


async def keys(client):
    async with client.sessions() as s:
        return {str(r[0]): r[1] for r in (await s.execute(text("SELECT id, storage_key FROM uploads"))).all()}


async def backdate_uploads(client, hours):
    async with client.sessions() as s:
        await s.execute(text("UPDATE uploads SET created_date = now() - make_interval(hours => :h)"), {"h": hours})
        await s.commit()


async def test_cleanup_removes_only_old_unused_uploads(client, storage_dir):
    _, headers = await sign_up(client, "a@example.com")
    kb = (await new_kb(client, headers)).json()
    used_id, doc_id = await make_doc(client, headers, kb["id"], "used.txt", b"Retrieval notes. " * 40, "text/plain")
    await wait_done(client, headers, kb["id"], doc_id)
    orphan_id = (await upload(client, headers, "orphan.txt", b"nobody uses me", "text/plain")).json()["id"]
    await backdate_uploads(client, 48)  # both rows are old now
    fresh_id = (await upload(client, headers, "fresh.txt", b"just uploaded", "text/plain")).json()["id"]

    by_id = await keys(client)
    assert len(by_id) == 3
    for name in (HEX_A, HEX_B):  # stray files: old one goes, recent one stays; other names are never touched
        (storage_dir / name).write_bytes(b"x")
    age(storage_dir / HEX_A, 48)
    (storage_dir / "notes.txt").write_text("not ours")
    age(storage_dir / "notes.txt", 48)

    maker = client.sessions
    dry = await cleanup(maker, storage_dir, hours=24)  # dry run is the default
    assert dry.dry_run and [i for i, _ in dry.upload_rows] == [orphan_id] and dry.stray_files == [HEX_A]
    assert (dry.removed_rows, dry.removed_files) == (0, 0)
    assert len(await keys(client)) == 3 and (storage_dir / by_id[orphan_id]).exists() and (storage_dir / HEX_A).exists()
    assert "DRY RUN" in format_report(dry) and "Nothing was deleted" in format_report(dry)

    done = await cleanup(maker, storage_dir, hours=24, dry_run=False)
    assert (done.removed_rows, done.removed_files) == (1, 2)
    left = await keys(client)
    assert set(left) == {used_id, fresh_id}  # the row used by a document and the fresh row stay
    assert not (storage_dir / by_id[orphan_id]).exists() and not (storage_dir / HEX_A).exists()
    for kept in (by_id[used_id], by_id[fresh_id], HEX_B, "notes.txt"):
        assert (storage_dir / kept).exists()
    docs = (await client.get(f"/knowledge-bases/{kb['id']}/documents", headers=headers)).json()
    assert [d["status"] for d in docs] == ["ready"]  # the document and its chunks were not touched

    again = await cleanup(maker, storage_dir, hours=24, dry_run=False)  # second run finds nothing
    assert again.upload_rows == [] and again.stray_files == [] and again.removed_files == 0


async def test_age_limit_is_respected(client, storage_dir):
    _, headers = await sign_up(client, "a@example.com")
    await upload(client, headers, "orphan.txt", b"data", "text/plain")
    await backdate_uploads(client, 5)
    assert (await cleanup(client.sessions, storage_dir, hours=24)).upload_rows == []
    assert len((await cleanup(client.sessions, storage_dir, hours=2)).upload_rows) == 1
