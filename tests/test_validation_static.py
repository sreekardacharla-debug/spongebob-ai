
from app.agent.validation import validate_execution, validate_source_file


def test_python_syntax_validation(tmp_path):
    valid = tmp_path / "valid.py"
    valid.write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
    assert validate_source_file(valid) == (True, None)

    invalid = tmp_path / "invalid.py"
    invalid.write_text("def greet(:\n    pass\n", encoding="utf-8")
    passed, message = validate_source_file(invalid)
    assert passed is False
    assert "Invalid PYTHON syntax" in message


def test_json_toml_and_xml_validation(tmp_path):
    valid_json = tmp_path / "package.json"
    valid_json.write_text('{"name": "demo"}', encoding="utf-8")
    assert validate_source_file(valid_json) == (True, None)

    invalid_json = tmp_path / "broken.json"
    invalid_json.write_text('{"name": }', encoding="utf-8")
    assert validate_source_file(invalid_json)[0] is False

    valid_toml = tmp_path / "pyproject.toml"
    valid_toml.write_text('[project]\nname = "demo"\n', encoding="utf-8")
    assert validate_source_file(valid_toml) == (True, None)

    invalid_xml = tmp_path / "pom.xml"
    invalid_xml.write_text("<project><groupId></project>", encoding="utf-8")
    assert validate_source_file(invalid_xml)[0] is False


def test_empty_python_init_file_is_valid(tmp_path):
    init_file = tmp_path / "__init__.py"
    init_file.write_text("", encoding="utf-8")
    results, passed = validate_execution(
        str(tmp_path),
        execution_results=[{
            "action": "create_file",
            "path": "__init__.py",
            "success": True,
        }],
    )
    assert passed is True
    assert results[0]["success"] is True
