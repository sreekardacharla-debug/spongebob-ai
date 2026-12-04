import os

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

from app.agent.state import AgentState
from app.brain.understanding import understand_request
from app.brain.requirements import analyze_requirements
from app.memory.decision_history import DecisionHistory
from app.brain.planner import create_architecture_plan
from app.agent.implementation import execute_implementation
from app.agent.validation import validate_execution
from app.agent.diagnosis import diagnose_failure
from app.agent.fix import create_fix_plan
from app.agent.fix_executor import execute_fix_plan
from app.agent.reviewer import review_implementation
from app.project.inspector import inspect_project
from app.project.repo_map import build_repo_map
from app.project.environment import inspect_environment
from app.project.snapshot import ProjectSnapshot
from app.tools.terminal import TerminalTool

MAX_RETRIES = 2


def understand(state: AgentState):
    return understand_request(state["user_input"])


def route_request(state: AgentState):
    if state["intent"] == "general_question":
        return "general"
    return "requirements"


def requirements(state: AgentState):
    history = DecisionHistory.from_records(state.get("decision_history", []))
    result = analyze_requirements(
        user_input=state["user_input"],
        project_type=state["project_type"],
        current_requirements=state["requirements"],
        user_facts=state["user_facts"],
        delegated_decisions=state["delegated_decisions"],
        inferences=state["inferences"],
        unknowns=state["unknowns"],
        blocking_unknowns=state["blocking_unknowns"],
        history=history,
    )
    return {**result, "decision_history": history.all()}


def route_after_requirements(state: AgentState):
    return "planner" if state["requirements_complete"] else END


def planner(state: AgentState):
    project_context = inspect_project(state["project_root"])
    project_context["repo_map"] = build_repo_map(state["project_root"])
    environment_context = inspect_environment()
    architecture_plan = create_architecture_plan(
        goal=state["goal"],
        project_type=state["project_type"],
        requirements=state["requirements"],
        user_facts=state["user_facts"],
        delegated_decisions=state["delegated_decisions"],
        inferences=state["inferences"],
        project_context=project_context,
        environment_context=environment_context,
    )
    return {
        "project_context": project_context,
        "environment_context": environment_context,
        "architecture_plan": architecture_plan,
        "response": "Architecture plan created.",
    }


def implementation(state: AgentState):
    snapshot_path = ProjectSnapshot(state["project_root"]).create()
    execution_results, execution_errors = execute_implementation(
        architecture_plan=state["architecture_plan"],
        workspace=state["project_root"],
        project_context=state["project_context"],
        environment_context=state["environment_context"],
    )
    return {
        "execution_results": execution_results,
        "execution_errors": execution_errors,
        "snapshot_path": snapshot_path,
        "response": "Implementation completed.",
    }



def review(state: AgentState):
    enabled = os.environ.get("SPONGEBOB_ENABLE_CODE_REVIEW", "1").strip().lower()
    if enabled in {"0", "false", "no", "off"}:
        return {
            "review_results": {
                "status": "skipped",
                "approved": True,
                "severity": "none",
                "summary": "Independent code review is disabled by configuration.",
                "issues": [],
            }
        }

    try:
        result = review_implementation(
            user_request=state["user_input"],
            architecture_plan=state["architecture_plan"],
            project_root=state["project_root"],
            snapshot_path=state["snapshot_path"],
            execution_results=state["execution_results"],
            execution_errors=state["execution_errors"],
        )
    except Exception as exc:
        result = {
            "status": "error",
            "approved": None,
            "severity": "unknown",
            "summary": f"Independent code review could not complete: {str(exc)[:1000]}",
            "issues": [],
        }

    return {"review_results": result}

def validation(state: AgentState):
    validation_results, validation_passed = validate_execution(
        project_root=state["project_root"],
        execution_results=state["execution_results"],
        execution_errors=state["execution_errors"],
    )
    review_result = state.get("review_results") or {}
    require_review = os.environ.get("SPONGEBOB_REQUIRE_CODE_REVIEW", "0").strip().lower() in {
        "1", "true", "yes", "on",
    }
    if review_result.get("status") == "completed":
        review_passed = review_result.get("approved") is True
        validation_results.append({
            "stage": "independent_code_review",
            "success": review_passed,
            "severity": review_result.get("severity"),
            "summary": review_result.get("summary", ""),
            "issues": review_result.get("issues", []),
            "reviewed_files": review_result.get("reviewed_files", []),
            "review_provider": review_result.get("review_provider"),
        })
        validation_passed = validation_passed and review_passed
    elif review_result.get("status") == "error":
        validation_results.append({
            "stage": "independent_code_review",
            "success": not require_review,
            "severity": "unknown",
            "summary": review_result.get("summary", "Independent review failed."),
            "issues": [],
        })
        validation_passed = validation_passed and not require_review

    check_command = os.environ.get("SPONGEBOB_SANDBOX_CHECK_COMMAND", "").strip()
    if check_command:
        setup_command = os.environ.get("SPONGEBOB_SANDBOX_SETUP_COMMAND", "").strip() or None
        try:
            timeout = int(os.environ.get("SPONGEBOB_SANDBOX_TIMEOUT_SECONDS", "120"))
            check_result = TerminalTool(state["project_root"]).run(
                check_command,
                timeout=timeout,
                setup_command=setup_command,
            )
        except Exception as exc:
            check_result = {
                "success": False,
                "stderr": str(exc),
                "backend": "vercel-sandbox",
            }

        validation_results.append({
            "stage": "sandbox_command",
            "command": check_command,
            "success": check_result.get("success") is True,
            "return_code": check_result.get("return_code"),
            "stdout": check_result.get("stdout", ""),
            "stderr": check_result.get("stderr", ""),
            "setup_return_code": check_result.get("setup_return_code"),
            "setup_stderr": check_result.get("setup_stderr", ""),
            "backend": check_result.get("backend"),
            "files_changed": check_result.get("files_changed", []),
            "sync_conflicts": check_result.get("sync_conflicts", []),
        })
        validation_passed = validation_passed and check_result.get("success") is True

    response = (
        "Implementation completed and validation passed."
        if validation_passed
        else "Implementation completed, but validation failed."
    )
    return {
        "validation_results": validation_results,
        "validation_passed": validation_passed,
        "response": response,
    }


def promote_snapshot(state: AgentState):
    snapshot_path = ProjectSnapshot(state["project_root"]).create()
    return {
        "snapshot_path": snapshot_path,
        "response": "Automatic fix validated. New Last-Known-Good snapshot created.",
    }


def diagnosis(state: AgentState):
    diagnosis_result = diagnose_failure(
        architecture_plan=state["architecture_plan"],
        execution_results=state["execution_results"],
        execution_errors=state["execution_errors"],
        validation_results=state["validation_results"],
    )
    return {"diagnosis": diagnosis_result, "response": "Implementation failure diagnosed."}


def fix_planner(state: AgentState):
    fix_plan = create_fix_plan(
        architecture_plan=state["architecture_plan"],
        diagnosis=state["diagnosis"],
        project_context=state["project_context"],
    )
    return {"fix_plan": fix_plan, "response": "Fix plan created."}


def fix_executor(state: AgentState):
    fix_results, fix_errors = execute_fix_plan(
        fix_plan=state["fix_plan"],
        diagnosis=state["diagnosis"],
        workspace=state["project_root"],
    )
    return {
        "execution_results": fix_results,
        "execution_errors": fix_errors,
        "retry_count": state["retry_count"] + 1,
        "response": "Automatic fix executed.",
    }


def restore_snapshot(state: AgentState):
    ProjectSnapshot(state["project_root"]).restore(state["snapshot_path"])
    return {"response": "Automatic repair attempts exhausted. Last-Known-Good snapshot restored."}


def route_after_validation(state: AgentState):
    if state["validation_passed"]:
        return "promote" if state["retry_count"] > 0 else "finish"
    if state["retry_count"] >= MAX_RETRIES:
        return "restore"
    return "diagnosis"


def route_after_diagnosis(state: AgentState):
    if state["diagnosis"].get("can_auto_fix") is True and state["retry_count"] < MAX_RETRIES:
        return "fix_planner"
    return "restore"


def general(state: AgentState):
    return {"response": "This request does not require project implementation."}


def build_graph(checkpointer=None):
    graph = StateGraph(AgentState)
    for name, node in {
        "understand": understand,
        "requirements": requirements,
        "planner": planner,
        "implementation": implementation,
        "review": review,
        "validation": validation,
        "diagnosis": diagnosis,
        "fix_planner": fix_planner,
        "fix_executor": fix_executor,
        "restore_snapshot": restore_snapshot,
        "promote_snapshot": promote_snapshot,
        "general": general,
    }.items():
        graph.add_node(name, node)

    graph.add_edge(START, "understand")
    graph.add_conditional_edges("understand", route_request, {"requirements": "requirements", "general": "general"})
    graph.add_conditional_edges("requirements", route_after_requirements, {"planner": "planner", END: END})
    graph.add_edge("planner", "implementation")
    graph.add_edge("implementation", "review")
    graph.add_edge("review", "validation")
    graph.add_conditional_edges(
        "validation",
        route_after_validation,
        {"finish": END, "promote": "promote_snapshot", "diagnosis": "diagnosis", "restore": "restore_snapshot"},
    )
    graph.add_conditional_edges(
        "diagnosis",
        route_after_diagnosis,
        {"fix_planner": "fix_planner", "restore": "restore_snapshot"},
    )
    graph.add_edge("fix_planner", "fix_executor")
    graph.add_edge("fix_executor", "review")
    graph.add_edge("restore_snapshot", END)
    graph.add_edge("promote_snapshot", END)
    graph.add_edge("general", END)
    if checkpointer is None:
        checkpointer = MemorySaver()
    return graph.compile(checkpointer=checkpointer)
