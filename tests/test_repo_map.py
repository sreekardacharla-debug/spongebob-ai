from pathlib import Path

from app.project.repo_map import build_repo_map


def test_repo_map_extracts_python_symbols_imports_and_hash(tmp_path: Path):
    source = "import json\n\nclass Agent:\n    pass\n\ndef build_graph():\n    return Agent()\n"
    (tmp_path / "graph.py").write_text(source, encoding="utf-8")

    result = build_repo_map(str(tmp_path))

    assert result["file_count"] == 1
    item = result["files"][0]
    assert item["path"] == "graph.py"
    assert "class Agent:3" in item["symbols"]
    assert "function build_graph:6" in item["symbols"]
    assert "json" in item["imports"]
    assert len(item["sha256"]) == 64


def test_repo_map_excludes_secrets_dependencies_and_symlinks(tmp_path: Path):
    (tmp_path / ".env").write_text("API_KEY=not-for-the-model", encoding="utf-8")
    (tmp_path / ".env.production").write_text("SECRET=not-for-the-model", encoding="utf-8")
    (tmp_path / "private.pem").write_text("secret-key", encoding="utf-8")
    node_modules = tmp_path / "node_modules"
    node_modules.mkdir()
    (node_modules / "library.js").write_text("export function secret() {}", encoding="utf-8")
    (tmp_path / "app.py").write_text("def app():\n    pass\n", encoding="utf-8")

    outside = tmp_path.parent / "outside_repo_map.py"
    outside.write_text("def outside():\n    pass\n", encoding="utf-8")
    try:
        (tmp_path / "external.py").symlink_to(outside)
    except OSError:
        pass

    result = build_repo_map(str(tmp_path))
    paths = {entry["path"] for entry in result["files"]}

    assert paths == {"app.py"}
    assert result["skipped"]["ignored"] >= 3


def test_repo_map_respects_file_limit(tmp_path: Path):
    for index in range(8):
        (tmp_path / f"module_{index}.py").write_text(
            f"def function_{index}():\n    return {index}\n",
            encoding="utf-8",
        )

    result = build_repo_map(str(tmp_path), max_files=3)
    assert result["file_count"] == 3
    assert result["limits"]["max_files"] == 3
