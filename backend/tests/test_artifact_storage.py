import os
from types import SimpleNamespace

import pytest

from app.services import artifact_storage as storage


@pytest.fixture()
def artifacts(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "ARTIFACTS_DIR", tmp_path)
    monkeypatch.setattr(storage, "MAX_BYTES", 2 * storage.RUN_RESERVATION_BYTES + 10)
    monkeypatch.setattr(storage, "MIN_FREE_BYTES", 20)
    monkeypatch.setattr(storage.shutil, "disk_usage", lambda _: SimpleNamespace(free=1024**3))
    return tmp_path


def test_existing_and_interrupted_artifacts_count_toward_quota(artifacts):
    interrupted = artifacts / "interrupted"
    interrupted.mkdir()
    (interrupted / "stdout.log").write_bytes(b"partial output")
    assert storage.storage_usage()["used_bytes"] == len(b"partial output")
    with pytest.raises(storage.ArtifactStorageError, match="quota"):
        storage.require_capacity(pending_runs=1)
    storage.require_capacity()


def test_disk_reserve_is_preserved(artifacts, monkeypatch):
    monkeypatch.setattr(storage.shutil, "disk_usage", lambda _: SimpleNamespace(
        free=storage.RUN_RESERVATION_BYTES + 19,
    ))
    with pytest.raises(storage.ArtifactStorageError, match="free disk space"):
        storage.require_capacity()


def test_malformed_artifact_root_fails_closed(artifacts, monkeypatch):
    unexpected = artifacts / "file"
    unexpected.touch()
    monkeypatch.setattr(storage, "ARTIFACTS_DIR", unexpected)
    with pytest.raises(storage.ArtifactStorageError, match="unavailable"):
        storage.storage_usage()


@pytest.mark.skipif(os.name == "nt", reason="Windows symlink creation depends on workstation privileges")
def test_artifact_links_are_not_followed(artifacts, tmp_path):
    (artifacts / "link").symlink_to(artifacts.parent, target_is_directory=True)
    with pytest.raises(storage.ArtifactStorageError, match="filesystem link"):
        storage.storage_usage()
