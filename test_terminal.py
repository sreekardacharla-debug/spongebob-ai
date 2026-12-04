from app.tools.terminal import TerminalTool


def test_host_terminal_is_disabled_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv(TerminalTool.BACKEND_ENV, "host")
    monkeypatch.delenv(TerminalTool.HOST_ENABLE_ENV, raising=False)
    terminal = TerminalTool(str(tmp_path))
    result = terminal.run("echo this-must-not-run")

    assert result["success"] is False
    assert result["return_code"] is None
    assert TerminalTool.HOST_ENABLE_ENV in result["stderr"]
