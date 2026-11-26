import socket

from financas import cli


def test_port_in_use_detects_a_listener():
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        assert cli.port_in_use("127.0.0.1", port)
    assert not cli.port_in_use("127.0.0.1", port)
