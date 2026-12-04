import ast
import json
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path


def validate_html_file(path: Path) -> tuple[bool, str]:
    """Perform basic structural validation on an HTML file."""
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return False, f"Unable to read HTML file: {exc}"

    if not content.strip():
        return False, "HTML file is empty."

    content_lower = content.lower()
    required = (
        ("<!doctype html>", "Missing <!DOCTYPE html>."),
        ("<html", "Missing <html> element."),
        ("<head", "Missing <head> element."),
        ("<body", "Missing <body> element."),
        ("</html>", "Missing closing </html> tag."),
    )
    for marker, message in required:
        if marker not in content_lower:
            return False, message

    return True, "Basic HTML structure is valid."



def validate_source_file(path: Path) -> tuple[bool, str | None]:
    """Run local, dependency-free syntax checks for common project formats."""
    suffix = path.suffix.lower()
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return False, f"Unable to read source file: {exc}"

    language = {".py": "PYTHON", ".json": "JSON", ".toml": "TOML", ".xml": "XML"}.get(
        suffix, suffix.lstrip(".").upper()
    )
    try:
        if suffix == ".py":
            ast.parse(content, filename=str(path))
        elif suffix == ".json":
            json.loads(content)
        elif suffix == ".toml":
            tomllib.loads(content)
        elif suffix == ".xml":
            ET.fromstring(content)
        else:
            return True, None
    except (SyntaxError, json.JSONDecodeError, tomllib.TOMLDecodeError, ET.ParseError) as exc:
        return False, f"Invalid {language} syntax: {exc}"
    return True, None

def validate_execution(
    project_root: str,
    execution_results: list[dict],
    execution_errors: list[dict] | None = None,
):
    """
    Validate every attempted operation.

    Execution errors are failures, not omitted work. A run with no
    successful operations and no errors is also rejected so an empty
    model plan cannot be reported as a successful implementation.
    """
    results = []
    validation_passed = True
    root = Path(project_root).resolve()
    execution_errors = execution_errors or []

    for error in execution_errors:
        results.append({
            "action": error.get("action"),
            "path": error.get("path"),
            "success": False,
            "error": error.get("error", "Filesystem operation failed."),
            "stage": "execution",
        })
        validation_passed = False

    if not execution_results and not execution_errors:
        return [{
            "success": False,
            "error": "No filesystem operations were executed.",
            "stage": "execution",
        }], False

    for operation in execution_results:
        action = operation.get("action")
        path = operation.get("path")

        if operation.get("success") is not True:
            results.append({
                "action": action,
                "path": path,
                "success": False,
                "error": operation.get("error", "Operation was not successful."),
                "stage": "execution",
            })
            validation_passed = False
            continue

        if not isinstance(path, str) or not path.strip():
            results.append({
                "action": action,
                "success": False,
                "error": "Operation has no valid path.",
                "stage": "validation",
            })
            validation_passed = False
            continue

        target = (root / path).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            results.append({
                "action": action,
                "path": path,
                "success": False,
                "error": "Path is outside project workspace.",
                "stage": "validation",
            })
            validation_passed = False
            continue

        if action in {"create_file", "update_file"}:
            valid = target.exists() and target.is_file()
            error = None if valid else "File is missing or not a regular file."
            if valid and target.suffix.lower() == ".html":
                valid, error = validate_html_file(target)
            elif valid:
                valid, error = validate_source_file(target)
        elif action == "create_directory":
            valid = target.exists() and target.is_dir()
            error = None if valid else "Directory does not exist."
        else:
            valid = False
            error = "Unsupported validation action."

        results.append({
            "action": action,
            "path": path,
            "success": valid,
            "error": error,
            "stage": "validation",
        })
        if not valid:
            validation_passed = False

    return results, validation_passed
