from financas import launcher


def test_dependencies_changed_compares_with_installed_copy(tmp_path, monkeypatch):
    req = tmp_path / "requirements.txt"
    req.write_text("flask==1\n")
    monkeypatch.setattr(launcher, "REQUIREMENTS", req)
    monkeypatch.setattr(launcher.sys, "prefix", str(tmp_path))
    assert launcher.dependencies_changed()  # never installed
    (tmp_path / "requirements.installed").write_text("flask==1\n")
    assert not launcher.dependencies_changed()
    req.write_text("flask==2\n")
    assert launcher.dependencies_changed()


def test_already_running_is_false_when_nothing_listens(monkeypatch):
    monkeypatch.setattr(launcher, "URL", "http://127.0.0.1:9")
    assert not launcher.already_running()
