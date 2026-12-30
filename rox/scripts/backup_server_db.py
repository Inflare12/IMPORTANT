from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def backup(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_suffix(destination.suffix + ".tmp")
    with sqlite3.connect(source) as src, sqlite3.connect(tmp) as dst:
        src.backup(dst)
        dst.execute("PRAGMA integrity_check")
        dst.commit()
    tmp.replace(destination)


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an online-consistent ROX SQLite backup.")
    parser.add_argument("source", type=Path)
    parser.add_argument("destination_dir", type=Path)
    args = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destination = args.destination_dir / f"server-{stamp}.db"
    backup(args.source, destination)
    print(destination)


if __name__ == "__main__":
    main()
