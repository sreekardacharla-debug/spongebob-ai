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

    snapshot_manager = ProjectSnapshot(str(project_root))
    snapshot_path = snapshot_manager.create()

    (project_root / "app.py").write_text("broken", encoding="utf-8")
    (git_dir / "config").write_text("changed", encoding="utf-8")
    (venv_dir / "marker").write_text("changed", encoding="utf-8")
    (modules_dir / "marker").write_text("changed", encoding="utf-8")
    (project_root / ".env").write_text("LOCAL_SECRET=changed", encoding="utf-8")

    snapshot_manager.restore(snapshot_path)

    assert (project_root / "app.py").read_text(encoding="utf-8") == "good"
    assert (git_dir / "config").read_text(encoding="utf-8") == "changed"
    assert (venv_dir / "marker").read_text(encoding="utf-8") == "changed"
    assert (modules_dir / "marker").read_text(encoding="utf-8") == "changed"
    assert (project_root / ".env").read_text(encoding="utf-8") == "LOCAL_SECRET=changed"


def test_snapshot_restore_blocks_outside_path(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    outside_path = tmp_path / "not-a-spongebob-snapshot"
    outside_path.mkdir()

    snapshot_manager = ProjectSnapshot(str(project_root))
    with pytest.raises(PermissionError):
        snapshot_manager.restore(str(outside_path))
