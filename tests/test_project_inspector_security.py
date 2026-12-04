from pathlib import Path

from app.project.inspector import inspect_project


def test_inspector_excludes_environment_and_credential_files(tmp_path: Path):
    (tmp_path / "main.py").write_text("print('ok')", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=private", encoding="utf-8")
    (tmp_path / ".env.staging").write_text("TOKEN=private", encoding="utf-8")
    (tmp_path / "private.pem").write_text("private key", encoding="utf-8")
    (tmp_path / ".aws").mkdir()
    (tmp_path / ".aws" / "credentials").write_text("aws_secret_access_key=private", encoding="utf-8")
    result = inspect_project(str(tmp_path))

    assert result["files"] == ["main.py"]


def test_inspector_skips_symlinked_files_and_directories(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "main.py").write_text("print('safe')", encoding="utf-8")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secrets.py").write_text("SECRET = True", encoding="utf-8")
    try:
        (root / "external.py").symlink_to(outside / "secrets.py")
        (root / "linked-dir").symlink_to(outside, target_is_directory=True)
    except OSError:
        return

    result = inspect_project(str(root))
    assert result["files"] == ["main.py"]
