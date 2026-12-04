import pytest

from app.brain.planner import _validate_plan_paths


def test_plan_paths_must_modify_existing_files():
    result = {
        "files_to_create": [],
        "files_to_modify": ["src/missing.py"],
        "files_to_delete": [],
    }
    with pytest.raises(ValueError, match="not found in the repository"):
        _validate_plan_paths(result, {"files": ["src/main.py"]})


def test_plan_paths_reject_parent_traversal():
    result = {
        "files_to_create": ["../outside.py"],
        "files_to_modify": [],
        "files_to_delete": [],
    }
    with pytest.raises(ValueError, match="project-relative"):
        _validate_plan_paths(result, {"files": []})


def test_plan_paths_rejects_secret_files():
    result = {
        "files_to_create": [".env.production"],
        "files_to_modify": [],
        "files_to_delete": [],
    }
    with pytest.raises(PermissionError, match="Credential-like"):
        _validate_plan_paths(result, {"files": []})


def test_plan_paths_rejects_deletions_not_supported_by_engine():
    result = {
        "files_to_create": [],
        "files_to_modify": [],
        "files_to_delete": ["src/old.py"],
    }
    with pytest.raises(ValueError, match="File deletion is not supported"):
        _validate_plan_paths(result, {"files": ["src/old.py"]})


def test_plan_paths_accept_valid_create_and_update_allow_lists():
    result = {
        "files_to_create": ["src/new.py"],
        "files_to_modify": ["src/main.py"],
        "files_to_delete": [],
    }
    _validate_plan_paths(result, {"files": ["src/main.py"]})
