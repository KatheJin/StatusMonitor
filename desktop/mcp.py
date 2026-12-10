"""Packaged stdio client entry. Fixed desktop archive; grant changes apply on each call."""
import asyncio
import sqlite3
import sys
from desktop.activity import active

from desktop.features import DesktopShare, root


def main():
    if len(sys.argv) != 1:
        return 2
    reader = DesktopShare(root()/"History")
    try:
        if not reader.grants():
            return 2
    except (ValueError, OSError, sqlite3.Error):
        return 2
    from dashboard.network_mcp import serve
    asyncio.run(serve(reader))
    return 0


if __name__ == "__main__":
    with active():
        sys.exit(main())
