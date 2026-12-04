import os
import sys

from app.security.identity import Identity
from app.tools.terminal import TerminalTool


def owner_identity():
    return Identity(user_id="owner", principal="owner")


def terminal_for(tmp_path):
    return TerminalTool(
        str(tmp_path),
        identity=owner_identity(),
        project_id="portfolio",
    )


def enable_trusted_local_terminal(monkeypatch):
    monkeypatch.setenv(TerminalTool.ENABLE_ENV, "1")


def test_terminal_is_disabled_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv(TerminalTool.ENABLE_ENV, raising=False)
    result = terminal_for(tmp_path).run("echo hello")
    assert result["success"] is False
    assert result["return_code"] is None
    assert TerminalTool.ENABLE_ENV in result["stderr"]


def test_terminal_runs_command(tmp_path, monkeypatch):
    enable_trusted_local_terminal(monkeypatch)
    result = terminal_for(tmp_path).run(
        [sys.executable, "-c", "print('hello')"]
    )
    assert result["success"] is True
    assert result["return_code"] == 0
    assert "hello" in result["stdout"]


def test_terminal_returns_failure(tmp_path, monkeypatch):
    enable_trusted_local_terminal(monkeypatch)
    result = terminal_for(tmp_path).run(
        [sys.executable, "-c", "raise SystemExit(2)"]
    )
    assert result["success"] is False
    assert result["return_code"] == 2


def test_terminal_captures_stderr(tmp_path, monkeypatch):
    enable_trusted_local_terminal(monkeypatch)
    result = terminal_for(tmp_path).run(
        [sys.executable, "-c", "import sys; print('error-message', file=sys.stderr)"]
    )
    assert "error-message" in result["stderr"]


def test_terminal_uses_project_workspace(tmp_path, monkeypatch):
    enable_trusted_local_terminal(monkeypatch)
    result = terminal_for(tmp_path).run(
        [sys.executable, "-c", "import os; print(os.getcwd())"]
    )
    assert result["success"] is True
    assert str(tmp_path) in result["stdout"]


def test_terminal_timeout(tmp_path, monkeypatch):
    enable_trusted_local_terminal(monkeypatch)
    result = terminal_for(tmp_path).run(
        [sys.executable, "-c", "import time; time.sleep(2)"],
        timeout=1,
    )
    assert result["success"] is False
    assert result["return_code"] is None
    assert "timed out" in result["stderr"]


def test_terminal_does_not_interpret_shell_operators(tmp_path, monkeypatch):
    enable_trusted_local_terminal(monkeypatch)
    marker = tmp_path / "should-not-exist.txt"
    command = (
        f'{sys.executable} -c "print(\'safe\')" ; '
        f'echo compromised > {marker}'
    )
    result = terminal_for(tmp_path).run(command)
    assert result["success"] is True
    assert "safe" in result["stdout"]
    assert not marker.exists()


def test_terminal_uses_user_project_resource(tmp_path):
    terminal = terminal_for(tmp_path)
    assert terminal.resource == "user:owner:project:portfolio"
