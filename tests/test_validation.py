from pathlib import Path

from app.agent.validation import validate_execution, validate_html_file


def test_empty_html_file(tmp_path):
    path = tmp_path / "empty.html"
    path.write_text("", encoding="utf-8")
    valid, message = validate_html_file(path)
    assert valid is False
    assert message == "HTML file is empty."


def test_missing_doctype(tmp_path):
    path = tmp_path / "missing-doctype.html"
    path.write_text(
        "<html><head></head><body></body></html>",
        encoding="utf-8",
    )
    valid, message = validate_html_file(path)
    assert valid is False
    assert message == "Missing <!DOCTYPE html>."


def test_valid_html(tmp_path):
    path = tmp_path / "valid.html"
    path.write_text(
        """<!DOCTYPE html>
<html>
<head>
    <title>Test</title>
</head>
<body>
    <h1>Hello SpongeBob</h1>
</body>
</html>
""",
        encoding="utf-8",
    )
    valid, message = validate_html_file(path)
    assert valid is True
    assert message == "Basic HTML structure is valid."


def test_execution_error_causes_validation_failure(tmp_path):
    results, passed = validate_execution(
        str(tmp_path),
        execution_results=[{
            "action": "create_file",
            "path": "created.txt",
            "success": True,
        }],
        execution_errors=[{
            "action": "create_file",
            "path": "failed.txt",
            "success": False,
            "error": "permission denied",
        }],
    )
    assert passed is False
    assert any(
        item.get("path") == "failed.txt"
        and item.get("success") is False
        and item.get("stage") == "execution"
        for item in results
    )


def test_empty_execution_is_not_reported_as_success(tmp_path):
    results, passed = validate_execution(
        str(tmp_path),
        execution_results=[],
        execution_errors=[],
    )
    assert passed is False
    assert "No filesystem operations" in results[0]["error"]


def test_validation_rejects_path_outside_project(tmp_path):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    results, passed = validate_execution(
        str(tmp_path),
        execution_results=[{
            "action": "create_file",
            "path": "../outside.txt",
            "success": True,
        }],
    )
    assert passed is False
    assert results[0]["error"] == "Path is outside project workspace."
