"""No test here may touch the network or read real credentials."""

import socket

import pytest

from app.providers import ssrf


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("tests must not open network connections")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(ssrf, "_resolve", lambda host: ["93.184.216.34"])
