"""Packaged stdio client entry. Fixed desktop archive; grant changes apply on each call."""
import asyncio
import sqlite3
from contextlib import closing
import sys

from desktop.features import DesktopShare, root


def main():
    if len(sys.argv) != 1:
        return 2
    reader = DesktopShare(root()/"History")
    try:
        with closing(reader.database()) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            if not db.execute("SELECT 1 FROM desktop_shares LIMIT 1").fetchone():
                return 2
    except (ValueError, OSError, sqlite3.Error):
        return 2
    from dashboard.network_mcp import serve
    asyncio.run(serve(reader))
    return 0


if __name__ == "__main__":
    sys.exit(main())
