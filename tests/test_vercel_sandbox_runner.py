from pathlib import Path
from types import SimpleNamespace

import pytest

from app.tools.vercel_sandbox_runner import VercelSandboxRunner, _safe_relative


class FakeNetworkPolicy:
    @staticmethod
    def deny_all():
        return "deny-all"

    @staticmethod
    def custom(allow):
        return {"allow": allow}


class FakeFilesystem:
    def __init__(self):
        self.files = {}
        self.directories = {"."}

    def mkdir(self, path, recursive=True):
        current = Path(path).as_posix()
        parts = current.split("/")
        for index in range(1, len(parts) + 1):
            self.directories.add("/".join(parts[:index]))

    def write_bytes(self, path, data):
        parent = Path(path).parent.as_posix()
        self.mkdir(parent)
        self.files[Path(path).as_posix()] = bytes(data)

    def listdir(self, path):
        prefix = "" if path == "." else path.rstrip("/") + "/"
        entries = {}
        for directory in self.directories:
            if directory == path or not directory.startswith(prefix):
                continue
            remainder = directory[len(prefix):]
            if remainder and "/" not in remainder:
                entries[remainder] = SimpleNamespace(path=remainder, kind="directory")
        for file_path in self.files:
            if not file_path.startswith(prefix):
                continue
            remainder = file_path[len(prefix):]
            if remainder and "/" not in remainder:
                entries[remainder] = SimpleNamespace(path=remainder, kind="file")
        return list(entries.values())

    def read_bytes(self, path):
        return self.files[path]


class FakeBox:
    def __init__(self, on_run=None):
        self.fs = FakeFilesystem()
        self.on_run = on_run
        self.commands = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def run_command(self, command, args, **kwargs):
        self.commands.append((command, args, kwargs))
        if self.on_run:
            self.on_run(self, command, args)
        return SimpleNamespace(returncode=0, stdout=b"tests passed\n", stderr=b"")


class FakeSandboxModule:
    def __init__(self, box):
        self.box = box
        self.options = None

    def create_sandbox(self, **kwargs):
        self.options = kwargs
        return self.box


def make_runner(workspace, box=None, domains=None):
    box = box or FakeBox()
    sandbox_module = FakeSandboxModule(box)
    runner = VercelSandboxRunner(
        str(workspace),
        timeout=20,
        allowed_domains=domains,
        sandbox_module=sandbox_module,
        network_policy_type=FakeNetworkPolicy,
    )
    return runner, sandbox_module, box


def test_sandbox_denies_network_by_default_and_filters_secrets(tmp_path):
    (tmp_path / "main.py").write_text("print('hello')\n", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=do-not-upload", encoding="utf-8")
    (tmp_path / ".env.production").write_text("SECRET=do-not-upload", encoding="utf-8")
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "config").write_text("private git data", encoding="utf-8")
    venv_dir = tmp_path / ".venv"
    venv_dir.mkdir()
    (venv_dir / "marker").write_text("local venv", encoding="utf-8")

    runner, sdk, box = make_runner(tmp_path)
    result = runner.run(["python", "main.py"])

    assert sdk.options["network_policy"] == "deny-all"
    assert sdk.options["persistent"] is False
    assert sdk.options["execution_time_limit"].total_seconds() == 20
    assert box.fs.files["workspace/main.py"] == b"print('hello')\n"
    assert not any(".env" in path or ".git" in path or ".venv" in path for path in box.fs.files)
    assert result["success"] is True
    assert result["backend"] == "vercel-sandbox"
    assert result["network"] == "deny-all"


def test_sandbox_supports_explicit_domain_allowlist(tmp_path):
    runner, sdk, _ = make_runner(tmp_path, domains=["pypi.org", "files.pythonhosted.org"])
    runner.run(["python", "--version"])
    assert sdk.options["network_policy"] == {
        "allow": {"pypi.org": (), "files.pythonhosted.org": ()}
    }


def test_sandbox_rejects_invalid_egress_domain(tmp_path):
    runner, _, _ = make_runner(tmp_path, domains=["https://evil.example/path"])
    with pytest.raises(ValueError):
        runner.run(["python", "--version"])


def test_sandbox_uploads_setup_and_runs_check_in_same_session(tmp_path):
    (tmp_path / "requirements.txt").write_text("pytest\n", encoding="utf-8")
    runner, _, box = make_runner(tmp_path)
    result = runner.run(
        ["python", "-m", "pytest", "-q"],
        setup_command=["python", "-m", "pip", "install", "-r", "requirements.txt"],
    )
    assert len(box.commands) == 2
    assert box.commands[0][0:2] == ("python", ["-m", "pip", "install", "-r", "requirements.txt"])
    assert box.commands[1][0:2] == ("python", ["-m", "pytest", "-q"])
    assert result["success"] is True
    assert result["setup_return_code"] == 0


def test_sandbox_syncs_new_and_changed_files_back(tmp_path):
    (tmp_path / "main.py").write_text("old\n", encoding="utf-8")

    def edit_project(box, command, args):
        box.fs.files["workspace/main.py"] = b"new\n"
        box.fs.write_bytes("workspace/generated/result.txt", b"created\n")

    box = FakeBox(on_run=edit_project)
    runner, _, _ = make_runner(tmp_path, box=box)
    result = runner.run(["python", "main.py"])

    assert (tmp_path / "main.py").read_text(encoding="utf-8") == "new\n"
    assert (tmp_path / "generated/result.txt").read_text(encoding="utf-8") == "created\n"
    assert set(result["files_changed"]) == {"main.py", "generated/result.txt"}


def test_sandbox_does_not_overwrite_concurrent_local_changes(tmp_path):
    target = tmp_path / "main.py"
    target.write_text("original\n", encoding="utf-8")

    def concurrent_edit(box, command, args):
        box.fs.files["workspace/main.py"] = b"sandbox change\n"
        target.write_text("user edit during execution\n", encoding="utf-8")

    box = FakeBox(on_run=concurrent_edit)
    runner, _, _ = make_runner(tmp_path, box=box)
    result = runner.run(["python", "main.py"])

    assert target.read_text(encoding="utf-8") == "user edit during execution\n"
    assert result["sync_conflicts"] == ["main.py"]


def test_sandbox_rejects_traversal_paths():
    with pytest.raises(ValueError):
        _safe_relative("../outside.txt")
    with pytest.raises(ValueError):
        _safe_relative("/etc/passwd")


def test_sandbox_setup_failure_skips_check_command(tmp_path):
    class SetupFailBox(FakeBox):
        def run_command(self, command, args, **kwargs):
            self.commands.append((command, args, kwargs))
            return SimpleNamespace(returncode=1, stdout=b"", stderr=b"dependency install failed")

    box = SetupFailBox()
    runner, _, _ = make_runner(tmp_path, box=box)
    result = runner.run(["pytest", "-q"], setup_command=["pip", "install", "x"])
    assert len(box.commands) == 1
    assert result["success"] is False
    assert result["setup_return_code"] == 1
    assert "dependency install failed" in result["setup_stderr"]
