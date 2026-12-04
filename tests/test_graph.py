from app.agent.graph import build_graph


def test_graph_builds():
    assert build_graph() is not None


def test_graph_contains_expected_nodes():
    nodes = build_graph().get_graph().nodes
    expected = {
        "understand",
        "requirements",
        "planner",
        "implementation",
        "review",
        "validation",
        "diagnosis",
        "fix_planner",
        "fix_executor",
        "restore_snapshot",
        "promote_snapshot",
        "general",
    }
    assert expected.issubset(nodes)


def test_graph_has_end_node():
    assert "__end__" in build_graph().get_graph().nodes


def test_successful_fix_routes_to_snapshot_promotion():
    from app.agent import graph as graph_module
    assert graph_module.route_after_validation(
        {"validation_passed": True, "retry_count": 1}
    ) == "promote"


def test_initial_success_does_not_require_snapshot_promotion():
    from app.agent import graph as graph_module
    assert graph_module.route_after_validation(
        {"validation_passed": True, "retry_count": 0}
    ) == "finish"


def test_requirements_node_restores_thread_scoped_decision_history(monkeypatch):
    from app.agent import graph as graph_module

    captured = {}

    def fake_analyze(**kwargs):
        history = kwargs["history"]
        captured["initial"] = history.all()
        history.add("backend", "FastAPI", source="user")
        return {
            "goal": "Build app",
            "user_facts": {},
            "delegated_decisions": [],
            "inferences": {},
            "unknowns": [],
            "blocking_unknowns": [],
            "action": "CONTINUE_PLANNING",
            "requirements_complete": True,
            "next_question": "",
            "requirements": {},
            "reasoning": "Enough information.",
        }

    monkeypatch.setattr(graph_module, "analyze_requirements", fake_analyze)
    state = {
        "user_input": "Build an app",
        "project_type": "web_application",
        "requirements": {},
        "user_facts": {},
        "delegated_decisions": [],
        "inferences": {},
        "unknowns": [],
        "blocking_unknowns": [],
        "decision_history": [{
            "decision": "frontend",
            "value": "React",
            "source": "user",
            "timestamp": "2026-01-01T00:00:00",
        }],
    }

    result = graph_module.requirements(state)

    assert captured["initial"][0]["decision"] == "frontend"
    assert [item["decision"] for item in result["decision_history"]] == [
        "frontend", "backend"
    ]


def test_requirements_history_is_not_shared_between_graph_threads(monkeypatch):
    from app.agent import graph as graph_module

    histories = []

    def fake_analyze(**kwargs):
        history = kwargs["history"]
        histories.append(history)
        history.add("backend", "FastAPI", source="user")
        return {
            "goal": "Build app",
            "user_facts": {},
            "delegated_decisions": [],
            "inferences": {},
            "unknowns": [],
            "blocking_unknowns": [],
            "action": "CONTINUE_PLANNING",
            "requirements_complete": True,
            "next_question": "",
            "requirements": {},
            "reasoning": "Enough information.",
        }

    monkeypatch.setattr(graph_module, "analyze_requirements", fake_analyze)
    base = {
        "user_input": "Build an app",
        "project_type": "web_application",
        "requirements": {},
        "user_facts": {},
        "delegated_decisions": [],
        "inferences": {},
        "unknowns": [],
        "blocking_unknowns": [],
    }
    first = graph_module.requirements({**base, "decision_history": []})
    second = graph_module.requirements({**base, "decision_history": [{
        "decision": "frontend",
        "value": "Vue",
        "source": "user",
        "timestamp": "2026-01-01T00:00:00",
    }]})

    assert histories[0] is not histories[1]
    assert [x["decision"] for x in first["decision_history"]] == ["backend"]
    assert [x["decision"] for x in second["decision_history"]] == ["frontend", "backend"]


def test_validation_node_passes_execution_errors(monkeypatch):
    from app.agent import graph as graph_module

    captured = {}

    def fake_validate(**kwargs):
        captured.update(kwargs)
        return ([{"success": False, "error": "failed operation"}], False)

    monkeypatch.setattr(graph_module, "validate_execution", fake_validate)

    result = graph_module.validation({
        "project_root": "/tmp/project",
        "execution_results": [],
        "execution_errors": [{
            "action": "create_file",
            "path": "missing.txt",
            "success": False,
            "error": "permission denied",
        }],
    })

    assert captured["execution_errors"][0]["path"] == "missing.txt"
    assert result["validation_passed"] is False


def test_validation_runs_configured_sandbox_check(monkeypatch):
    from app.agent import graph as graph_module

    captured = {}
    monkeypatch.setattr(
        graph_module,
        "validate_execution",
        lambda **kwargs: ([{"success": True}], True),
    )

    class FakeTerminal:
        def __init__(self, workspace):
            captured["workspace"] = workspace

        def run(self, command, timeout, setup_command=None):
            captured["command"] = command
            captured["timeout"] = timeout
            captured["setup_command"] = setup_command
            return {
                "success": True,
                "return_code": 0,
                "stdout": "all tests passed",
                "stderr": "",
                "backend": "vercel-sandbox",
                "files_changed": [],
                "sync_conflicts": [],
            }

    monkeypatch.setattr(graph_module, "TerminalTool", FakeTerminal)
    monkeypatch.setenv("SPONGEBOB_SANDBOX_CHECK_COMMAND", "python -m pytest -q")
    monkeypatch.setenv("SPONGEBOB_SANDBOX_SETUP_COMMAND", "python -m pip install -r requirements.txt")
    monkeypatch.setenv("SPONGEBOB_SANDBOX_TIMEOUT_SECONDS", "90")

    result = graph_module.validation({
        "project_root": "/tmp/project",
        "execution_results": [{"action": "create_file", "path": "main.py", "success": True}],
        "execution_errors": [],
    })

    assert captured == {
        "workspace": "/tmp/project",
        "command": "python -m pytest -q",
        "timeout": 90,
        "setup_command": "python -m pip install -r requirements.txt",
    }
    assert result["validation_passed"] is True
    assert result["validation_results"][-1]["stage"] == "sandbox_command"


def test_validation_fails_when_sandbox_check_fails(monkeypatch):
    from app.agent import graph as graph_module

    monkeypatch.setattr(
        graph_module,
        "validate_execution",
        lambda **kwargs: ([{"success": True}], True),
    )

    class FailedTerminal:
        def __init__(self, workspace):
            pass

        def run(self, command, timeout, setup_command=None):
            return {
                "success": False,
                "return_code": 1,
                "stderr": "test failure",
                "backend": "vercel-sandbox",
            }

    monkeypatch.setattr(graph_module, "TerminalTool", FailedTerminal)
    monkeypatch.setenv("SPONGEBOB_SANDBOX_CHECK_COMMAND", "python -m pytest -q")
    monkeypatch.delenv("SPONGEBOB_SANDBOX_SETUP_COMMAND", raising=False)

    result = graph_module.validation({
        "project_root": "/tmp/project",
        "execution_results": [{"action": "create_file", "path": "main.py", "success": True}],
        "execution_errors": [],
    })

    assert result["validation_passed"] is False
    assert result["validation_results"][-1]["success"] is False



def test_review_node_can_be_disabled(monkeypatch):
    from app.agent import graph as graph_module

    monkeypatch.setenv("SPONGEBOB_ENABLE_CODE_REVIEW", "0")
    result = graph_module.review({
        "user_input": "Build a small application",
        "architecture_plan": {},
        "project_root": "/tmp/project",
        "snapshot_path": "/tmp/snapshot",
        "execution_results": [],
        "execution_errors": [],
    })

    assert result["review_results"]["status"] == "skipped"
    assert result["review_results"]["approved"] is True


def test_review_node_calls_reviewer(monkeypatch):
    from app.agent import graph as graph_module

    captured = {}
    monkeypatch.setenv("SPONGEBOB_ENABLE_CODE_REVIEW", "1")

    def fake_review(**kwargs):
        captured.update(kwargs)
        return {
            "status": "completed",
            "approved": False,
            "severity": "high",
            "summary": "A security issue needs correction.",
            "issues": [{"file": "app.py", "severity": "high", "description": "Unsafe path", "suggestion": "Validate it"}],
        }

    monkeypatch.setattr(graph_module, "review_implementation", fake_review)
    result = graph_module.review({
        "user_input": "Build a small application",
        "architecture_plan": {"files_to_modify": ["app.py"]},
        "project_root": "/tmp/project",
        "snapshot_path": "/tmp/snapshot",
        "execution_results": [{"action": "update_file", "path": "app.py", "success": True}],
        "execution_errors": [],
    })

    assert captured["execution_results"][0]["path"] == "app.py"
    assert result["review_results"]["approved"] is False


def test_validation_fails_on_unapproved_independent_review(monkeypatch):
    from app.agent import graph as graph_module

    monkeypatch.setattr(
        graph_module,
        "validate_execution",
        lambda **kwargs: ([{"success": True}], True),
    )
    monkeypatch.delenv("SPONGEBOB_SANDBOX_CHECK_COMMAND", raising=False)

    result = graph_module.validation({
        "project_root": "/tmp/project",
        "execution_results": [{"action": "update_file", "path": "app.py", "success": True}],
        "execution_errors": [],
        "review_results": {
            "status": "completed",
            "approved": False,
            "severity": "critical",
            "summary": "Critical issue",
            "issues": [{"file": "app.py", "severity": "critical", "description": "Issue", "suggestion": "Fix"}],
            "reviewed_files": ["app.py"],
            "review_provider": "qwen",
        },
    })

    assert result["validation_passed"] is False
    assert result["validation_results"][-1]["stage"] == "independent_code_review"


def test_review_error_is_non_blocking_unless_required(monkeypatch):
    from app.agent import graph as graph_module

    monkeypatch.setattr(
        graph_module,
        "validate_execution",
        lambda **kwargs: ([{"success": True}], True),
    )
    monkeypatch.delenv("SPONGEBOB_SANDBOX_CHECK_COMMAND", raising=False)
    monkeypatch.setenv("SPONGEBOB_REQUIRE_CODE_REVIEW", "0")
    result = graph_module.validation({
        "project_root": "/tmp/project",
        "execution_results": [{"action": "update_file", "path": "app.py", "success": True}],
        "execution_errors": [],
        "review_results": {
            "status": "error",
            "summary": "review timed out",
            "issues": [],
        },
    })
    assert result["validation_passed"] is True

    monkeypatch.setenv("SPONGEBOB_REQUIRE_CODE_REVIEW", "1")
    required_result = graph_module.validation({
        "project_root": "/tmp/project",
        "execution_results": [{"action": "update_file", "path": "app.py", "success": True}],
        "execution_errors": [],
        "review_results": {
            "status": "error",
            "summary": "review timed out",
            "issues": [],
        },
    })
    assert required_result["validation_passed"] is False
