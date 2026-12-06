"""Artifact admission for the single-worker local execution service."""

import os
import shutil
import stat
from pathlib import Path

from app.core.config import ARTIFACTS_DIR

MIB = 1024 * 1024
MAX_SCRIPT_BYTES = MIB
# Summary (8 MiB), stdout and stderr (1 MiB each), script (1 MiB),
# with one extra MiB for manifests and small writes between polls.
RUN_RESERVATION_BYTES = 12 * MIB
MAX_BYTES = int(os.environ.get("PERF_ARTIFACT_MAX_BYTES", str(1024 * MIB)))
MIN_FREE_BYTES = int(os.environ.get("PERF_ARTIFACT_MIN_FREE_BYTES", str(64 * MIB)))

if MAX_BYTES < RUN_RESERVATION_BYTES or MIN_FREE_BYTES < 0:
    raise ValueError("Invalid artifact storage limits")


class ArtifactStorageError(Exception):
    pass


def _stored_bytes(root: Path) -> int:
    root_stat = root.lstat()
    initial_reparse = getattr(root_stat, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    if not stat.S_ISDIR(root_stat.st_mode) or initial_reparse:
        raise ArtifactStorageError("Artifact storage directory is unavailable")
    total = 0
    directories = [root]
    while directories:
        with os.scandir(directories.pop()) as entries:
            for entry in entries:
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                if reparse or stat.S_ISLNK(info.st_mode):
                    raise ArtifactStorageError("Artifact storage contains an unsupported filesystem link")
                if stat.S_ISDIR(info.st_mode):
                    directories.append(Path(entry.path))
                elif stat.S_ISREG(info.st_mode):
                    total += info.st_size
                else:
                    raise ArtifactStorageError("Artifact storage contains an unsupported file type")
    return total


def storage_usage() -> dict[str, int]:
    try:
        used = _stored_bytes(ARTIFACTS_DIR)
        free = shutil.disk_usage(ARTIFACTS_DIR).free
    except OSError:
        raise ArtifactStorageError("Artifact storage is unavailable") from None
    return {
        "used_bytes": used,
        "max_bytes": MAX_BYTES,
        "filesystem_free_bytes": free,
        "min_free_bytes": MIN_FREE_BYTES,
        "run_reservation_bytes": RUN_RESERVATION_BYTES,
    }


def require_capacity(pending_runs: int = 0) -> None:
    usage = storage_usage()
    requested = (pending_runs + 1) * RUN_RESERVATION_BYTES
    if usage["used_bytes"] + requested > MAX_BYTES:
        raise ArtifactStorageError("Artifact storage quota would be exceeded")
    if usage["filesystem_free_bytes"] - requested < MIN_FREE_BYTES:
        raise ArtifactStorageError("Insufficient free disk space for execution artifacts")
