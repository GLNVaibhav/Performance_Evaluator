"""Create or restore an offline snapshot of the local SQLite DB and artifacts."""

import argparse
import re
import shutil
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.storage.worker_lock import exclusive_worker  # noqa: E402


def copy_artifacts(source: Path, destination: Path) -> None:
    destination.mkdir()
    for path in source.rglob("*"):
        if path.resolve() != path:
            raise ValueError(f"Artifact tree contains a filesystem link at {path.relative_to(source)}")
        copy = destination / path.relative_to(source)
        if path.is_dir():
            copy.mkdir()
        elif path.is_file():
            shutil.copyfile(path, copy)
        else:
            raise ValueError("Unsupported artifact file type")


def copy_database(source: Path, destination: Path) -> None:
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as reader:
        with closing(sqlite3.connect(destination)) as writer:
            reader.backup(writer)
            if writer.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("SQLite snapshot failed integrity check")


def backup(database: Path, artifacts: Path, output: Path) -> None:
    if output.is_relative_to(artifacts) or not database.is_file() or not artifacts.is_dir():
        raise ValueError("Supply existing inputs and an output outside the artifact tree")
    with exclusive_worker(str(database)):
        output.mkdir()
        copy_database(database, output / "app.db")
        copy_artifacts(artifacts, output / "artifacts")


def restore(snapshot: Path, output: Path) -> None:
    if output.is_relative_to(snapshot):
        raise ValueError("Restore into a separate new directory")
    output.mkdir()
    copy_database(snapshot / "app.db", output / "app.db")
    copy_artifacts(snapshot / "artifacts", output / "artifacts")
    with closing(sqlite3.connect(output / "app.db")) as connection, connection:
        for (run_id,) in connection.execute("SELECT id FROM test_runs"):
            if not re.fullmatch(r"[a-f0-9]{32}", run_id):
                raise ValueError("Snapshot contains an invalid run identifier")
            connection.execute("UPDATE test_runs SET artifact_dir=? WHERE id=?",
                               (str(output / "artifacts" / run_id), run_id))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    save = commands.add_parser("backup")
    save.add_argument("database", type=Path)
    save.add_argument("artifacts", type=Path)
    save.add_argument("output", type=Path)
    load = commands.add_parser("restore")
    load.add_argument("snapshot", type=Path)
    load.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "backup":
        backup(args.database.resolve(), args.artifacts.resolve(), args.output.resolve())
    else:
        restore(args.snapshot.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
