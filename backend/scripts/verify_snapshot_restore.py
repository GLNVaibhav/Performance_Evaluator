"""Restore a local snapshot into scratch space and verify DB/artifact hashes."""
import hashlib
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

from scripts.local_snapshot import restore


def main(snapshot: Path) -> int:
    with tempfile.TemporaryDirectory(prefix="perfeval-restore-check-") as name:
        root = Path(name) / "restored"
        restore(snapshot, root)
        with sqlite3.connect(root / "app.db") as db:
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
            rows = db.execute("SELECT id, state FROM test_runs").fetchall()
        if integrity != "ok":
            raise RuntimeError(f"restored SQLite integrity check failed: {integrity}")
        artifacts = 0
        for run_id, state in rows:
            directory = root / "artifacts" / run_id
            manifest_path = directory / "comparison-evidence.json"
            results, script = directory / "results.json", directory / "script.js"
            if not manifest_path.exists():
                if state == "COMPLETED":
                    raise RuntimeError(f"completed run {run_id} has no provenance manifest")
                continue
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if hashlib.sha256(results.read_bytes()).hexdigest() != manifest["summary_sha256"]:
                raise RuntimeError(f"run {run_id} raw k6 summary hash changed during restore")
            if hashlib.sha256(script.read_bytes()).hexdigest() != manifest["script_sha256"]:
                raise RuntimeError(f"run {run_id} k6 script hash changed during restore")
            if "gateway_accounting_sha256" in manifest:
                ledger = directory / "gateway-accounting.json"
                if hashlib.sha256(ledger.read_bytes()).hexdigest() != manifest["gateway_accounting_sha256"]:
                    raise RuntimeError(f"run {run_id} gateway accounting hash changed during restore")
            artifacts += 1
        if not rows or not artifacts:
            raise RuntimeError("restored snapshot has no run records with verified real-k6 artifacts")
        print(json.dumps({"database_integrity": integrity, "runs": len(rows),
                          "verified_real_k6_artifacts": artifacts}, sort_keys=True))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify_snapshot_restore.py SNAPSHOT_DIRECTORY")
    raise SystemExit(main(Path(sys.argv[1])))
