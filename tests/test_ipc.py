from __future__ import annotations

import json
import os
import socket

import pytest

from paiv import ipc


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    target = tmp_path / "run"
    monkeypatch.setattr(ipc.paths, "runtime_dir", lambda: target)
    return target


def test_endpoint_round_trip(runtime):
    endpoint = ipc.Endpoint(port=4321, token="secret-token", pid=123)
    path = ipc.write_endpoint(endpoint)
    assert path == ipc.endpoint_file()
    assert path.parent == runtime
    assert ipc.read_endpoint() == endpoint
    assert os.stat(path).st_mode & 0o777 == 0o600


def test_malformed_endpoint_is_ignored(runtime):
    path = ipc.endpoint_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    assert ipc.read_endpoint() is None


@pytest.mark.parametrize(
    "raw",
    [
        {"port": "4321", "token": "x"},
        {"port": 0, "token": "x"},
        {"port": 70000, "token": "x"},
        {"port": 4321, "token": ""},
        {"port": 4321},
        [],
    ],
)
def test_invalid_endpoint_payloads_are_rejected(raw):
    assert ipc.Endpoint.from_dict(raw) is None


def test_server_dispatches_and_checks_the_token(runtime):
    seen: list[str] = []

    def dispatch(command: str):
        seen.append(command)
        return {"state": "ok"}

    with ipc.IPCServer(dispatch) as server:
        assert ipc.read_endpoint() is not None
        result = ipc.send_command("toggle")
        assert result == {"state": "ok"}
        assert seen == ["toggle"]
        assert ipc.is_running()

        endpoint = ipc.read_endpoint()
        assert endpoint is not None
        with pytest.raises(ipc.IPCError, match="unauthorized"):
            ipc.send_command("toggle", endpoint=ipc.Endpoint(endpoint.port, "wrong-token"))
        assert seen == ["toggle", "ping"]

    assert ipc.read_endpoint() is None


def test_unknown_command_is_rejected(runtime):
    with ipc.IPCServer(lambda command: {}):
        assert ipc.send_command("ping") == {}
        with pytest.raises(ValueError):
            ipc.send_command("bogus")


def test_oversized_message_is_rejected(runtime):
    with ipc.IPCServer(lambda command: {"ok": True}) as server:
        assert server.endpoint is not None
        with socket.create_connection(("127.0.0.1", server.endpoint.port), timeout=2.0) as sock:
            sock.sendall(b"x" * (ipc.MAX_MESSAGE_BYTES + 100) + b"\n")
            reply = json.loads(sock.makefile("rb").readline().decode("utf-8"))
        assert reply["ok"] is False
        assert "long" in reply["error"]


def test_send_command_without_daemon(runtime):
    with pytest.raises(ipc.IPCError, match="not running"):
        ipc.send_command("toggle")


def test_instance_lock_acquire_release(tmp_path):
    lock = ipc.InstanceLock(tmp_path / "instance.lock")
    assert lock.acquire(timeout=0.2)
    assert lock.path.exists()
    assert lock.path.read_text() == str(os.getpid())
    lock.release()

    again = ipc.InstanceLock(tmp_path / "instance.lock")
    assert again.acquire(timeout=0.2)
    again.release()


def test_remove_endpoint_only_matches(runtime):
    ours = ipc.Endpoint(port=1111, token="one", pid=1)
    other = ipc.Endpoint(port=2222, token="two", pid=2)
    ipc.write_endpoint(ours)
    ipc.remove_endpoint(endpoint=other)
    assert ipc.read_endpoint() == ours
    ipc.remove_endpoint(endpoint=ours)
    assert ipc.read_endpoint() is None
