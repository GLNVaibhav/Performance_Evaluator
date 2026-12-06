import hashlib
import sqlite3

import pytest

from scripts.local_snapshot import backup, restore


def test_snapshot_and_restore_keep_raw_bytes_and_rebind_path(tmp_path):
    source = tmp_path / "app.db"
    artifacts = tmp_path / "artifacts"
    run_id = "a" * 32
    directory = artifacts / run_id
    directory.mkdir(parents=True)
    summary = directory / "results.json"
    summary.write_bytes(b'{"measured": true}\r\n')
    with sqlite3.connect(source) as db:
        db.execute("CREATE TABLE test_runs (id text primary key, artifact_dir text)")
        db.execute("INSERT INTO test_runs VALUES (?, ?)", (run_id, str(directory)))

    snapshot = tmp_path / "snapshot"
    restored = tmp_path / "restored"
    backup(source, artifacts, snapshot)
    restore(snapshot, restored)
    with sqlite3.connect(restored / "app.db") as db:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("SELECT artifact_dir FROM test_runs").fetchone() == (
            str(restored / "artifacts" / run_id),
        )
    copied = restored / "artifacts" / run_id / "results.json"
    assert hashlib.sha256(copied.read_bytes()).digest() == hashlib.sha256(summary.read_bytes()).digest()
    with pytest.raises(FileExistsError):
        restore(snapshot, restored)
