"""Single-instance lock and the tiny control channel between CLI and daemon.

The daemon listens on ``127.0.0.1`` on a random port and writes the port plus a
random token to a private file in the runtime directory. Only a local process
that can read that file can send commands, and nothing is ever exposed to the
network.

Commands are deliberately trivial and carry no data: ``ping``, ``toggle``,
``show``, ``hide`` and ``quit``. Prompts, answers and screenshots never travel
over this channel (they never leave the daemon process at all).
"""

from __future__ import annotations

import hmac
import json
import os
import secrets
import socket
import socketserver
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping

from . import logging_setup, paths

IPC_HOST = "127.0.0.1"
IPC_VERSION = 1
MAX_MESSAGE_BYTES = 4096
COMMANDS = frozenset({"ping", "toggle", "show", "hide", "quit"})

Dispatch = Callable[[str], Mapping[str, object] | None]


class IPCError(RuntimeError):
    """The daemon is not running, or refused the command."""


@dataclass(frozen=True)
class Endpoint:
    port: int
    token: str
    pid: int = 0

    def to_dict(self) -> dict:
        return {"version": IPC_VERSION, "port": self.port, "token": self.token, "pid": self.pid}

    @classmethod
    def from_dict(cls, raw: object) -> Endpoint | None:
        if not isinstance(raw, dict):
            return None
        port = raw.get("port")
        token = raw.get("token")
        pid = raw.get("pid", 0)
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            return None
        if not isinstance(token, str) or not token:
            return None
        if isinstance(pid, bool) or not isinstance(pid, int) or pid < 0:
            pid = 0
        return cls(port=port, token=token, pid=pid)


def endpoint_file() -> Path:
    return paths.runtime_dir() / "endpoint.json"


def lock_file() -> Path:
    return paths.runtime_dir() / "instance.lock"


def write_endpoint(endpoint: Endpoint, path: Path | None = None) -> Path:
    """Atomically publish the endpoint with owner-only permissions."""
    target = Path(path) if path is not None else endpoint_file()
    paths.ensure_private_dir(target.parent)
    payload = json.dumps(endpoint.to_dict()) + "\n"
    fd, temp_name = tempfile.mkstemp(prefix=".endpoint-", suffix=".tmp", dir=target.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name == "posix":
            os.chmod(temp_path, 0o600)
        os.replace(temp_path, target)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
    return target


def read_endpoint(path: Path | None = None) -> Endpoint | None:
    target = Path(path) if path is not None else endpoint_file()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return Endpoint.from_dict(raw)


def remove_endpoint(path: Path | None = None, endpoint: Endpoint | None = None) -> None:
    """Remove the endpoint file, optionally only if it still is ``endpoint``."""
    target = Path(path) if path is not None else endpoint_file()
    if endpoint is not None:
        current = read_endpoint(target)
        if current is not None and (current.port, current.token) != (endpoint.port, endpoint.token):
            return
    try:
        target.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass


def send_command(
    command: str,
    *,
    endpoint: Endpoint | None = None,
    timeout: float = 2.0,
    path: Path | None = None,
) -> dict:
    """Send one command and return the daemon's result mapping."""
    if command not in COMMANDS:
        raise ValueError(f"unknown command {command!r}")
    resolved = endpoint if endpoint is not None else read_endpoint(path)
    if resolved is None:
        raise IPCError("paiv is not running")
    payload = json.dumps({"token": resolved.token, "command": command}).encode("utf-8") + b"\n"

    try:
        with socket.create_connection((IPC_HOST, resolved.port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(payload)
            try:
                sock.shutdown(socket.SHUT_WR)
            except OSError:
                pass
            with sock.makefile("rb") as handle:
                line = handle.readline(MAX_MESSAGE_BYTES + 1)
    except OSError as exc:
        raise IPCError("paiv is not running") from exc

    if not line:
        raise IPCError("paiv closed the connection without answering")
    if len(line) > MAX_MESSAGE_BYTES:
        raise IPCError("paiv sent an unreasonably large reply")
    try:
        reply = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise IPCError("paiv sent an invalid reply") from exc
    if not isinstance(reply, dict):
        raise IPCError("paiv sent an invalid reply")
    if not reply.get("ok"):
        message = reply.get("error")
        raise IPCError(str(message) if message else "paiv refused the command")
    result = reply.get("result")
    return result if isinstance(result, dict) else {}


def is_running(*, timeout: float = 0.5, path: Path | None = None) -> bool:
    try:
        send_command("ping", timeout=timeout, path=path)
    except IPCError:
        return False
    return True


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, address, handler, dispatch: Dispatch, token: str) -> None:
        self.dispatch = dispatch
        self.token = token
        super().__init__(address, handler)


class _Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            self.connection.settimeout(5.0)
        except OSError:
            return
        try:
            raw = self.rfile.readline(MAX_MESSAGE_BYTES + 1)
        except OSError:
            return
        if not raw:
            return
        if len(raw) > MAX_MESSAGE_BYTES or not raw.endswith(b"\n"):
            self._reply({"ok": False, "error": "message too long"})
            return
        try:
            request = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self._reply({"ok": False, "error": "invalid request"})
            return
        if not isinstance(request, dict):
            self._reply({"ok": False, "error": "invalid request"})
            return

        token = request.get("token")
        server = self.server
        if not isinstance(token, str) or not hmac.compare_digest(token, server.token):
            self._reply({"ok": False, "error": "unauthorized"})
            return

        command = request.get("command")
        if not isinstance(command, str) or command not in COMMANDS:
            self._reply({"ok": False, "error": "unknown command"})
            return
        try:
            result = server.dispatch(command)
        except Exception as exc:  # a handler bug must not kill the daemon
            logging_setup.log_error("ipc.command.error", exc)
            self._reply({"ok": False, "error": "command failed"})
            return
        self._reply({"ok": True, "result": result})

    def _reply(self, payload: dict) -> None:
        try:
            self.wfile.write(json.dumps(payload).encode("utf-8") + b"\n")
            self.wfile.flush()
        except OSError:
            pass


class IPCServer:
    """Threaded loopback server; ``dispatch`` runs on a worker thread."""

    def __init__(self, dispatch: Dispatch) -> None:
        self._dispatch = dispatch
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None
        self.endpoint: Endpoint | None = None

    def start(self) -> Endpoint:
        if self._server is not None:
            assert self.endpoint is not None
            return self.endpoint
        token = secrets.token_urlsafe(32)
        try:
            server = _Server((IPC_HOST, 0), _Handler, self._dispatch, token)
        except OSError as exc:
            raise IPCError(f"could not open the local control channel ({type(exc).__name__})") from exc
        thread = threading.Thread(target=server.serve_forever, name="paiv-ipc", daemon=True)
        thread.start()
        endpoint = Endpoint(port=int(server.server_address[1]), token=token, pid=os.getpid())
        try:
            write_endpoint(endpoint)
        except OSError:
            server.shutdown()
            server.server_close()
            raise
        self._server = server
        self._thread = thread
        self.endpoint = endpoint
        return endpoint

    def stop(self) -> None:
        server, self._server = self._server, None
        thread, self._thread = self._thread, None
        endpoint, self.endpoint = self.endpoint, None
        if server is not None:
            try:
                server.shutdown()
            except Exception:
                pass
            try:
                server.server_close()
            except Exception:
                pass
        if thread is not None:
            thread.join(timeout=2.0)
        if endpoint is not None:
            remove_endpoint(endpoint=endpoint)

    def __enter__(self) -> IPCServer:
        self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.stop()


class InstanceLock:
    """Advisory per-user lock so two daemons cannot race each other."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else lock_file()
        self._fd: int | None = None

    def acquire(self, timeout: float = 0.0) -> bool:
        if self._fd is not None:
            return True
        paths.ensure_private_dir(self.path.parent)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            try:
                _lock_fd(fd)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    os.close(fd)
                    return False
                time.sleep(0.05)
        self._fd = fd
        try:
            os.ftruncate(fd, 0)
            os.write(fd, str(os.getpid()).encode("ascii"))
            os.fsync(fd)
        except OSError:
            pass
        return True

    def release(self) -> None:
        fd, self._fd = self._fd, None
        if fd is None:
            return
        try:
            _unlock_fd(fd)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass


def _lock_fd(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        if os.fstat(fd).st_size == 0:
            os.write(fd, b"\0")
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock_fd(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_UN)
