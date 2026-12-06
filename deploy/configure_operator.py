#!/usr/bin/env python3
"""Create a local Compose env file with a verifier; print the token once."""
import argparse
import hashlib
import secrets
import time
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".env"))
    parser.add_argument("--template", type=Path, default=Path(".env.example"))
    parser.add_argument("--hours", type=int, default=8)
    args = parser.parse_args()
    output = args.output.resolve()
    if args.hours < 1 or args.hours > 24 or output.exists():
        parser.error("hours must be 1..24 and output must not already exist")
    template = args.template.read_text(encoding="utf-8")
    if "REPLACE_WITH_GENERATED_SHA256" not in template or "REPLACE_WITH_UNIX_EXPIRY" not in template:
        parser.error("template does not contain the expected verifier placeholders")
    token = secrets.token_urlsafe(32)
    expiry = int(time.time()) + args.hours * 3600
    content = template.replace("REPLACE_WITH_GENERATED_SHA256", hashlib.sha256(token.encode("ascii")).hexdigest())
    content = content.replace("REPLACE_WITH_UNIX_EXPIRY", str(expiry))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content, encoding="utf-8")
    try:
        output.chmod(0o600)
    except OSError:
        pass
    print(token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
