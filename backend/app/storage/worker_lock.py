"""Hold an OS advisory lock for the lifetime of the SQLite API worker."""

import os
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def exclusive_worker(database_path: str):
    lock_path = Path(database_path).resolve().with_suffix(Path(database_path).suffix + ".worker-lock")
    with lock_path.open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Another worker owns this SQLite database") from None
        yield
