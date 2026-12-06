"""One OS IPv4 lookup in a killable child process. Only the selected address and category leave it."""

import json
import socket
import sys
from time import perf_counter


def lookup(name):
    start = perf_counter()
    try:
        rows = socket.getaddrinfo(name, 443, socket.AF_INET, socket.SOCK_STREAM)
        outcome, address = "resolved", rows[0][4][0]
    except socket.gaierror as exc:
        outcome = "name_not_found" if exc.errno in {socket.EAI_NONAME, getattr(socket, "EAI_NODATA", -999), 11001, 11004} else "resolver_failure"
        address = None
    return dict(outcome=outcome, address=address, elapsed_ms=round((perf_counter() - start) * 1000, 3))


if __name__ == "__main__":
    print(json.dumps(lookup(sys.argv[1])))
