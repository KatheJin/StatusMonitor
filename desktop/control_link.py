"""One in-memory connection per enablement. Destroying the handle destroys the link."""
from secrets import token_hex
from threading import Event, Thread

from desktop import control_pipe as pipe


class Endpoint:
    def __init__(self, manager):
        self.manager = manager
        self.thread = None

    def native(self, action, data):
        manager = self.manager
        if action == "controlEnable" and not manager.enabled:
            handle = pipe.listener()
            self.stop = Event()
            self.thread = Thread(target=self.run, args=(handle,), daemon=True)
            try:
                manager.native(action, data)
                self.thread.start()
            except Exception:
                pipe.close(handle)
                self.thread = None
                manager.native("controlDisable", {})
                raise
            return manager.view()
        result = manager.native(action, data)
        if action == "controlDisable" and self.thread:
            self.stop.set()
            self.thread.join(1)
            if self.thread.is_alive():
                raise TimeoutError
            self.thread = None
        return result

    def run(self, handle):
        try:
            pipe.listen(handle, self.stop, self.serve)
        finally:
            self.manager.native("controlDisable", {})

    def serve(self, handle, verify):
        manager = self.manager
        pair = manager.attach(verify())
        try:
            nonce = token_hex(24)
            pipe.send(handle, dict(nonce=nonce, pair=pair.label))
            seq = 1
            while manager.current(pair):
                request = pipe.receive(handle, verify, lambda: manager.current(pair), timeout=1200)
                if (set(request) != {"nonce", "seq", "name", "args"} or request["nonce"] != nonce
                        or type(request["seq"]) is not int or request["seq"] != seq):
                    raise ValueError
                verify()
                pipe.available(handle)
                result = manager.call(pair, request["name"], request["args"])
                pipe.send(handle, dict(seq=seq, result=result))
                seq += 1
                self.stop.wait(.04)
        finally:
            manager.detach(pair)
