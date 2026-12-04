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


def enable_trusted_host_terminal(monkeypatch):
    monkeypatch.setenv(TerminalTool.BACKEND_ENV, "host")
    monkeypatch.setenv(TerminalTool.HOST_ENABLE_ENV, "1")


def test_host_terminal_is_disabled_without_explicit_opt_in(tmp_path, monkeypatch):
    monkeypatch.setenv(TerminalTool.BACKEND_ENV, "host")
    monkeypatch.delenv(TerminalTool.HOST_ENABLE_ENV, raising=False)
    result = terminal_for(tmp_path).run("echo hello")
    assert result["success"] is False
    assert result["return_code"] is None
    assert TerminalTool.HOST_ENABLE_ENV in result["stderr"]


def test_terminal_defaults_to_vercel_sandbox(tmp_path, monkeypatch):
    from app.tools import terminal as terminal_module

    captured = {}

    class FakeRunner:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        def run(self, command, setup_command=None):
            captured["command"] = command
            captured["setup_command"] = setup_command
            return {"success": True, "return_code": 0, "backend": "vercel-sandbox"}

    monkeypatch.delenv(TerminalTool.BACKEND_ENV, raising=False)
    monkeypatch.setattr(terminal_module, "VercelSandboxRunner", FakeRunner)
    result = terminal_for(tmp_path).run(
        [sys.executable, "-c", "print('hello')"],
        setup_command=["python", "-m", "pip", "--version"],
    )
    assert result["success"] is True
    assert captured["command"] == [sys.executable, "-c", "print('hello')"]
    assert captured["setup_command"] == ["python", "-m", "pip", "--version"]


def test_host_terminal_runs_command_only_after_opt_in(tmp_path, monkeypatch):
    enable_trusted_host_terminal(monkeypatch)
    result = terminal_for(tmp_path).run(
        [sys.executable, "-c", "print('hello')"]
    )
    assert result["success"] is True
    assert result["return_code"] == 0
    assert "hello" in result["stdout"]


def test_host_terminal_returns_failure(tmp_path, monkeypatch):
    enable_trusted_host_terminal(monkeypatch)
    result = terminal_for(tmp_path).run(
        [sys.executable, "-c", "raise SystemExit(2)"]
    )
    assert result["success"] is False
    assert result["return_code"] == 2


def test_host_terminal_captures_stderr(tmp_path, monkeypatch):
    enable_trusted_host_terminal(monkeypatch)
    result = terminal_for(tmp_path).run(
        [sys.executable, "-c", "import sys; print('error-message', file=sys.stderr)"]
    )
    assert "error-message" in result["stderr"]


def test_host_terminal_uses_project_workspace(tmp_path, monkeypatch):
    enable_trusted_host_terminal(monkeypatch)
    result = terminal_for(tmp_path).run(
        [sys.executable, "-c", "import os; print(os.getcwd())"]
    )
    assert result["success"] is True
    assert str(tmp_path) in result["stdout"]


def test_host_terminal_timeout(tmp_path, monkeypatch):
    enable_trusted_host_terminal(monkeypatch)
    result = terminal_for(tmp_path).run(
        [sys.executable, "-c", "import time; time.sleep(2)"],
        timeout=1,
    )
    assert result["success"] is False
    assert result["return_code"] is None
    assert "timed out" in result["stderr"]


def test_host_terminal_does_not_interpret_shell_operators(tmp_path, monkeypatch):
    enable_trusted_host_terminal(monkeypatch)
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


def test_host_backend_rejects_setup_command(tmp_path, monkeypatch):
    monkeypatch.setenv(TerminalTool.BACKEND_ENV, "host")
    monkeypatch.setenv(TerminalTool.HOST_ENABLE_ENV, "1")
    result = terminal_for(tmp_path).run("echo check", setup_command="pip install x")
    assert result["success"] is False
    assert "only by the Vercel Sandbox" in result["stderr"]
