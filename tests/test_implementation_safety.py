import hashlib

import pytest

from app.agent import implementation


def test_implementation_rejects_file_not_in_architecture_plan():
    data = {
        "operations": [{
            "action": "update_file",
            "path": "src/other.py",
            "content": "print('changed')\n",
        }]
    }
    with pytest.raises(PermissionError, match="not approved"):
        implementation._validate_operations(
            data,
            architecture_plan={
                "files_to_create": [],
                "files_to_modify": ["src/main.py"],
            },
        )


@pytest.mark.parametrize("path", ["../outside.py", ".env", "config/private.pem", ".aws/credentials"])
def test_implementation_rejects_unsafe_or_sensitive_paths(path):
    action = "create_file"
    data = {
        "operations": [{
            "action": action,
            "path": path,
            "content": "secret",
        }]
    }
    with pytest.raises((ValueError, PermissionError)):
        implementation._validate_operations(
            data,
            architecture_plan={
                "files_to_create": [path],
                "files_to_modify": [],
            },
        )


def test_implementation_accepts_exact_hash_guarded_replace():
    original = "def greet():\n    return 'hello'\n"
    digest = hashlib.sha256(original.encode("utf-8")).hexdigest()
    validated = implementation._validate_operations(
        {"operations": [{
            "action": "replace_text",
            "path": "src/app.py",
            "old_text": "return 'hello'",
            "new_text": "return 'welcome'",
            "expected_sha256": digest,
        }]},
        architecture_plan={
            "files_to_create": [],
            "files_to_modify": ["src/app.py"],
        },
    )
    assert validated[0]["action"] == "replace_text"
    assert validated[0]["expected_sha256"] == digest


def test_implementation_preflight_prevents_partial_write_on_stale_hash(tmp_path, monkeypatch):
    existing = tmp_path / "src.py"
    existing.write_text("print('current')\n", encoding="utf-8")
    (tmp_path / "src2.py").write_text("print('old')\n", encoding="utf-8")

    monkeypatch.setattr(
        implementation,
        "create_implementation_plan",
        lambda *args, **kwargs: {"operations": [
            {"action": "create_file", "path": "created.py", "content": "print('new')\n"},
            {
                "action": "update_file",
                "path": "src2.py",
                "content": "print('updated')\n",
                "expected_sha256": "0" * 64,
            },
        ]},
    )

    results, errors = implementation.execute_implementation(
        architecture_plan={},
        workspace=str(tmp_path),
        project_context={},
        environment_context={},
    )
    assert results == []
    assert errors and errors[0]["action"] == "preflight"
    assert not (tmp_path / "created.py").exists()


def test_implementation_executes_exact_replace_text(tmp_path, monkeypatch):
    path = tmp_path / "app.py"
    path.write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
    monkeypatch.setattr(
        implementation,
        "create_implementation_plan",
        lambda *args, **kwargs: {"operations": [{
            "action": "replace_text",
            "path": "app.py",
            "old_text": "return 'hello'",
            "new_text": "return 'welcome'",
            "expected_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }]},
    )

    results, errors = implementation.execute_implementation(
        architecture_plan={},
        workspace=str(tmp_path),
        project_context={},
        environment_context={},
    )
    assert errors == []
    assert results[0]["success"] is True
    assert "return 'welcome'" in path.read_text(encoding="utf-8")


def test_implementation_refuses_ambiguous_replace_text(tmp_path, monkeypatch):
    path = tmp_path / "app.py"
    path.write_text("value = 1\nvalue = 1\n", encoding="utf-8")
    monkeypatch.setattr(
        implementation,
        "create_implementation_plan",
        lambda *args, **kwargs: {"operations": [{
            "action": "replace_text",
            "path": "app.py",
            "old_text": "value = 1",
            "new_text": "value = 2",
            "expected_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }]},
    )

    results, errors = implementation.execute_implementation(
        architecture_plan={},
        workspace=str(tmp_path),
        project_context={},
        environment_context={},
    )
    assert results == []
    assert errors and "exactly once" in errors[0]["error"]
    assert path.read_text(encoding="utf-8") == "value = 1\nvalue = 1\n"
