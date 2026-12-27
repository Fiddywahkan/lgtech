"""Private JSON-lines socket between the background service and the window or CLI."""
import contextlib
import json
import os
from pathlib import Path
import socket
import struct
import threading

from .controller import METHODS

MAX_LINE = 4 * 1024 * 1024


class ServiceUnavailable(ConnectionError):
    pass


def socket_path():
    base = os.environ.get("XDG_RUNTIME_DIR")
    if not base:
        raise ServiceUnavailable("LGTECH needs a desktop login session (XDG_RUNTIME_DIR is not set).")
    return Path(base) / "lgtech.sock"


class Server:
    """One thread per client. Only this user can connect."""

    def __init__(self, controller, path=None):
        self.controller, self.path = controller, Path(path or socket_path())
        if self._alive():
            raise RuntimeError("The LGTECH service is already running.")
        self.path.unlink(missing_ok=True)
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._socket.bind(str(self.path))
        self.path.chmod(0o600)
        self._socket.listen(8)
        threading.Thread(target=self._accept, name="lgtech-ipc", daemon=True).start()

    def _alive(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            try:
                probe.connect(str(self.path))
            except OSError:
                return False
            return True

    def close(self):
        with contextlib.suppress(OSError):
            self._socket.shutdown(socket.SHUT_RDWR)
        self._socket.close()
        self.path.unlink(missing_ok=True)

    def _accept(self):
        while True:
            try:
                client, _ = self._socket.accept()
            except OSError:
                return
            uid = struct.unpack("3i", client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))[1]
            if uid != os.getuid():
                client.close()
                continue
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client):
        with client, client.makefile("rwb") as stream, contextlib.suppress(OSError):
            while line := stream.readline(MAX_LINE):
                stream.write(json.dumps(self._answer(line)).encode() + b"\n")
                stream.flush()

    def _answer(self, line):
        try:
            request = json.loads(line)
            method, params = request["method"], request.get("params", {})
            if method not in METHODS or not isinstance(params, dict):
                raise ValueError("Unknown request.")
            return {"result": getattr(self.controller, method)(**params)}
        except OSError as exc:
            return {"error": f"Could not save: {exc.strerror or exc}"}
        except (ValueError, KeyError, TypeError, AttributeError, RuntimeError, RecursionError) as exc:
            return {"error": str(exc) or "Invalid request."}


class Client:
    """Same methods as Controller, over the socket. Reconnects when the service restarts."""

    def __init__(self, path=None, timeout=3):
        self._path, self._timeout = path, timeout
        self._stream = None

    def _connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self._timeout)
        try:
            sock.connect(str(self._path or socket_path()))
            self._stream = sock.makefile("rwb")
        finally:
            sock.close()    # the stream keeps its own reference

    def close(self):
        stream, self._stream = self._stream, None
        if stream is not None:
            with contextlib.suppress(OSError):
                stream.close()

    def call(self, method, **params):
        try:
            if self._stream is None:
                self._connect()
            self._stream.write(json.dumps({"method": method, "params": params}).encode() + b"\n")
            self._stream.flush()
            line = self._stream.readline()
            if not line:
                raise ConnectionError
        except ServiceUnavailable:
            raise
        except (OSError, ValueError) as exc:
            self.close()
            raise ServiceUnavailable("The LGTECH service is not running.") from exc
        reply = json.loads(line)
        if "error" in reply:
            raise ValueError(reply["error"])
        return reply["result"]

    def __getattr__(self, name):
        if name not in METHODS:
            raise AttributeError(name)
        return lambda **params: self.call(name, **params)
