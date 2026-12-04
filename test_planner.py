from app.brain.planner import create_architecture_plan
from app.project.inspector import inspect_project
from app.project.environment import inspect_environment


def test_planner_functions_are_available():
    assert callable(create_architecture_plan)
    assert callable(inspect_project)
    assert callable(inspect_environment)


def test_project_inspection(tmp_path):
    (tmp_path / "requirements.txt").write_text("pytest\n", encoding="utf-8")
    (tmp_path / "main.py").write_text("print('hello')\n", encoding="utf-8")

    project_context = inspect_project(str(tmp_path))

    assert project_context is not None
    assert project_context["project_root"] == str(tmp_path.resolve())
    assert "main.py" in project_context["files"]


def test_environment_inspection():
    environment_context = inspect_environment()
    assert environment_context is not None
