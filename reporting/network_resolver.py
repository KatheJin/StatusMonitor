"""One OS IPv4 lookup in a killable child process. Only the selected address and category leave it."""

import json
import os
import threading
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
    # Start the DNS deadline only after the embedded interpreter is ready.
    start = perf_counter()
    def deadline():
        print(json.dumps(dict(outcome="resolver_timeout", address=None,
                              elapsed_ms=round((perf_counter()-start)*1000, 3))), flush=True)
        os._exit(0)
    print("lookup-started", flush=True)
    timer = threading.Timer(8, deadline)
    timer.daemon = True
    timer.start()
    result = lookup(sys.argv[1])
    timer.cancel()
    timer.join()
    print(json.dumps(result), flush=True)
