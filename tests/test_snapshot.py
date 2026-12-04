from pathlib import Path

import pytest

from app.project.snapshot import ProjectSnapshot


def test_snapshot_restore(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    index_file = project_root / "index.html"
    index_file.write_text("GOOD VERSION", encoding="utf-8")

    snapshot_manager = ProjectSnapshot(str(project_root))
    snapshot_path = snapshot_manager.create()

    index_file.write_text("BROKEN VERSION", encoding="utf-8")
    snapshot_manager.restore(snapshot_path)

    assert index_file.read_text(encoding="utf-8") == "GOOD VERSION"


def test_snapshot_restore_preserves_excluded_local_data(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "app.py").write_text("good", encoding="utf-8")

    git_dir = project_root / ".git"
    git_dir.mkdir()
    (git_dir / "config").write_text("local git config", encoding="utf-8")
    venv_dir = project_root / ".venv"
    venv_dir.mkdir()
    (venv_dir / "marker").write_text("venv", encoding="utf-8")
    modules_dir = project_root / "node_modules"
    modules_dir.mkdir()
    (modules_dir / "marker").write_text("modules", encoding="utf-8")
    (project_root / ".env").write_text("LOCAL_SECRET=keep", encoding="utf-8")
    (project_root / ".env.local").write_text("LOCAL_TOKEN=keep", encoding="utf-8")
    aws_dir = project_root / ".aws"
    aws_dir.mkdir()
    (aws_dir / "credentials").write_text("AWS_SECRET=keep", encoding="utf-8")
    nested = project_root / "config"
    nested.mkdir()
    (nested / "private.pem").write_text("PRIVATE_KEY=keep", encoding="utf-8")

    snapshot_manager = ProjectSnapshot(str(project_root))
    snapshot_path = snapshot_manager.create()

    (project_root / "app.py").write_text("broken", encoding="utf-8")
    (git_dir / "config").write_text("changed", encoding="utf-8")
    (venv_dir / "marker").write_text("changed", encoding="utf-8")
    (modules_dir / "marker").write_text("changed", encoding="utf-8")
    (project_root / ".env").write_text("LOCAL_SECRET=changed", encoding="utf-8")
    (project_root / ".env.local").write_text("LOCAL_TOKEN=changed", encoding="utf-8")
    (aws_dir / "credentials").write_text("AWS_SECRET=changed", encoding="utf-8")
    (nested / "private.pem").write_text("PRIVATE_KEY=changed", encoding="utf-8")

    snapshot_manager.restore(snapshot_path)

    assert (project_root / "app.py").read_text(encoding="utf-8") == "good"
    assert (git_dir / "config").read_text(encoding="utf-8") == "changed"
    assert (venv_dir / "marker").read_text(encoding="utf-8") == "changed"
    assert (modules_dir / "marker").read_text(encoding="utf-8") == "changed"
    assert (project_root / ".env").read_text(encoding="utf-8") == "LOCAL_SECRET=changed"
    assert (project_root / ".env.local").read_text(encoding="utf-8") == "LOCAL_TOKEN=changed"
    assert (aws_dir / "credentials").read_text(encoding="utf-8") == "AWS_SECRET=changed"
    assert (nested / "private.pem").read_text(encoding="utf-8") == "PRIVATE_KEY=changed"


def test_snapshot_restore_blocks_outside_path(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    outside_path = tmp_path / "not-a-spongebob-snapshot"
    outside_path.mkdir()

    snapshot_manager = ProjectSnapshot(str(project_root))
    with pytest.raises(PermissionError):
        snapshot_manager.restore(str(outside_path))



def test_snapshot_creation_excludes_environment_variants_and_credentials(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "main.py").write_text("print('ok')", encoding="utf-8")
    (project_root / ".env.local").write_text("TOKEN=secret", encoding="utf-8")
    (project_root / "private.pem").write_text("PRIVATE KEY", encoding="utf-8")
    (project_root / ".ssh").mkdir()
    (project_root / ".ssh" / "id_ed25519").write_text("PRIVATE KEY", encoding="utf-8")

    manager = ProjectSnapshot(str(project_root))
    snapshot = Path(manager.create())

    assert (snapshot / "main.py").exists()
    assert not (snapshot / ".env.local").exists()
    assert not (snapshot / "private.pem").exists()
    assert not (snapshot / ".ssh").exists()


def test_restore_does_not_resurrect_secrets_from_legacy_snapshot(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    (project_root / "main.py").write_text("good", encoding="utf-8")
    manager = ProjectSnapshot(str(project_root))
    snapshot = Path(manager.create())

    # Simulate a snapshot made by an older version that copied secrets.
    (snapshot / ".env.local").write_text("OLD_SECRET=do-not-restore", encoding="utf-8")
    (project_root / ".env.local").write_text("LOCAL_SECRET=delete-me", encoding="utf-8")
    (project_root / "main.py").write_text("broken", encoding="utf-8")
    (project_root / ".env.local").unlink()

    manager.restore(str(snapshot))

    assert (project_root / "main.py").read_text(encoding="utf-8") == "good"
    assert not (project_root / ".env.local").exists()
