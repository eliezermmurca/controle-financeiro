import socket

from financas import cli


def test_port_in_use_detects_a_listener():
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        assert cli.port_in_use("127.0.0.1", port)
    assert not cli.port_in_use("127.0.0.1", port)


def test_first_start_loads_example_once(tmp_path):
    from financas.config import Paths
    from financas.db import connect
    from financas.services import data_admin

    paths = Paths(tmp_path / "f.db", tmp_path / "bk", tmp_path / "none.xlsx", tmp_path / "r")
    cli._load_example(paths)
    conn = connect(paths.db)
    entries = data_admin.counts(conn)["entries"]
    conn.close()
    cli._load_example(paths)  # not empty any more: nothing added
    conn = connect(paths.db)
    assert entries > 0 and data_admin.counts(conn)["entries"] == entries
    conn.close()
