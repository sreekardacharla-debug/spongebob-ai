from pathlib import Path

import pytest

from app.agent import reviewer


def test_reviewer_builds_diff_only_for_successful_changed_files(tmp_path):
    workspace = tmp_path / "workspace"
    snapshot = tmp_path / "snapshot"
    workspace.mkdir()
    snapshot.mkdir()
    (snapshot / "main.py").write_text("value = 1\n", encoding="utf-8")
    (workspace / "main.py").write_text("value = 2\n", encoding="utf-8")
    (workspace / "ignored.py").write_text("private unrelated source\n", encoding="utf-8")
    (workspace / ".env").write_text("TOKEN=secret\n", encoding="utf-8")

    paths, diffs, truncated = reviewer._build_diffs(
        str(workspace),
        str(snapshot),
        [
            {"action": "update_file", "path": "main.py", "success": True},
            {"action": "update_file", "path": "ignored.py", "success": False},
        ],
    )

    assert paths == ["main.py"]
    assert truncated is False
    assert len(diffs) == 1
    assert "-value = 1" in diffs[0]["diff"]
    assert "+value = 2" in diffs[0]["diff"]
    assert "private unrelated source" not in diffs[0]["diff"]
    assert "TOKEN=secret" not in diffs[0]["diff"]


@pytest.mark.parametrize("path", ["../outside.py", ".env", ".aws/credentials", "keys/private.pem"])
def test_reviewer_rejects_unsafe_or_sensitive_paths(path):
    with pytest.raises((ValueError, PermissionError)):
        reviewer._safe_path(path)


def test_review_implementation_returns_validated_review(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    snapshot = tmp_path / "snapshot"
    workspace.mkdir()
    snapshot.mkdir()
    (snapshot / "app.py").write_text("print('old')\n", encoding="utf-8")
    (workspace / "app.py").write_text("print('new')\n", encoding="utf-8")

    captured = {}

    def fake_generate(prompt):
        captured["prompt"] = prompt
        return (
            '{"approved": true, "severity": "low", '
            '"summary": "The patch meets the requirement.", '
            '"issues": [{"file": "app.py", "severity": "low", '
            '"description": "Consider a test for this path.", '
            '"suggestion": "Add a regression test."}]}'
        )

    monkeypatch.setattr(reviewer.model_service, "generate", fake_generate)
    result = reviewer.review_implementation(
        user_request="Change the output",
        architecture_plan={"files_to_modify": ["app.py"]},
        project_root=str(workspace),
        snapshot_path=str(snapshot),
        execution_results=[{
            "action": "update_file",
            "path": "app.py",
            "success": True,
        }],
    )

    assert result["status"] == "completed"
    assert result["approved"] is True
    assert result["issues"][0]["file"] == "app.py"
    assert "UNTRUSTED" in captured["prompt"].upper() or "untrusted data" in captured["prompt"].lower()
    assert "app.py" in captured["prompt"]


def test_review_implementation_rejects_issue_on_unchanged_file(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    snapshot = tmp_path / "snapshot"
    workspace.mkdir()
    snapshot.mkdir()
    (snapshot / "app.py").write_text("print('old')\n", encoding="utf-8")
    (workspace / "app.py").write_text("print('new')\n", encoding="utf-8")

    monkeypatch.setattr(
        reviewer.model_service,
        "generate",
        lambda prompt: (
            '{"approved": true, "severity": "low", "summary": "Review done", '
            '"issues": [{"file": "other.py", "severity": "low", '
            '"description": "Not changed", "suggestion": "Ignore"}]}'
        ),
    )

    with pytest.raises(ValueError, match="unchanged file"):
        reviewer.review_implementation(
            user_request="Change output",
            architecture_plan={},
            project_root=str(workspace),
            snapshot_path=str(snapshot),
            execution_results=[{
                "action": "update_file",
                "path": "app.py",
                "success": True,
            }],
        )


def test_review_skips_when_execution_has_errors(tmp_path, monkeypatch):
    monkeypatch.setattr(
        reviewer.model_service,
        "generate",
        lambda prompt: (_ for _ in ()).throw(AssertionError("model should not be called")),
    )
    result = reviewer.review_implementation(
        user_request="Change output",
        architecture_plan={},
        project_root=str(tmp_path),
        snapshot_path="",
        execution_results=[],
        execution_errors=[{"path": "app.py", "error": "write failed"}],
    )
    assert result["status"] == "skipped"



def test_reviewer_marks_review_coverage_truncated(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    snapshot = tmp_path / "snapshot"
    workspace.mkdir()
    snapshot.mkdir()
    for name in ("a.py", "b.py"):
        (workspace / name).write_text("print('new')\n", encoding="utf-8")

    monkeypatch.setattr(reviewer, "MAX_FILES", 1)
    paths, diffs, truncated = reviewer._build_diffs(
        str(workspace),
        str(snapshot),
        [
            {"action": "create_file", "path": "a.py", "success": True},
            {"action": "create_file", "path": "b.py", "success": True},
        ],
    )
    assert paths == ["a.py"]
    assert len(diffs) == 1
    assert truncated is True
