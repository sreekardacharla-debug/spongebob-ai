from __future__ import annotations

import os
import uuid
from pathlib import Path

from dotenv import load_dotenv
from langgraph.checkpoint.sqlite import SqliteSaver

from app.core.startup import resolve_project_root


def _initial_state(user_input: str, project_root: str) -> dict:
    return {
        "user_input": user_input,
        "response": "",
        "intent": "",
        "project_type": "",
        "needs_requirements": False,
        "goal": "",
        "requirements": {},
        "user_facts": {},
        "delegated_decisions": [],
        "inferences": {},
        "unknowns": [],
        "blocking_unknowns": [],
        "requirements_complete": False,
        "next_question": "",
        "next_action": "",
        "reasoning": "",
        "decision_history": [],
        "project_root": project_root,
        "project_context": {},
        "environment_context": {},
        "architecture_plan": {},
        "snapshot_path": "",
        "execution_results": [],
        "execution_errors": [],
        "review_results": {},
        "validation_results": [],
        "validation_passed": False,
        "diagnosis": {},
        "fix_plan": {},
        "retry_count": 0,
    }


NODE_PROGRESS = {
    "understand": "Understanding the request",
    "requirements": "Checking requirements and constraints",
    "planner": "Mapping the repository and planning changes",
    "implementation": "Implementing approved file changes",
    "review": "Running independent code review",
    "validation": "Validating files and running configured checks",
    "diagnosis": "Diagnosing validation failures",
    "fix_planner": "Planning a focused repair",
    "fix_executor": "Applying the repair",
    "restore_snapshot": "Restoring the last-known-good snapshot",
    "promote_snapshot": "Saving a new last-known-good snapshot",
    "general": "Preparing a response",
}


def _stream_graph(graph, state: dict, config: dict) -> dict:
    """Stream graph node updates and return its latest checkpoint state."""
    for chunk in graph.stream(
        state,
        config=config,
        stream_mode="updates",
        version="v2",
    ):
        if chunk.get("type") != "updates":
            continue
        for node_name in chunk.get("data", {}):
            label = NODE_PROGRESS.get(node_name, node_name.replace("_", " ").capitalize())
            print(f"  • {label}...")

    snapshot = graph.get_state(config)
    return dict(snapshot.values) if snapshot and snapshot.values else {}


def _has_checkpointed_state(graph, config: dict) -> bool:
    """Check whether a thread already has saved graph state."""
    snapshot = graph.get_state(config)
    return bool(snapshot and snapshot.values)


def _run_loop(graph, project_root: str, thread_id: str | None = None) -> None:
    # A stable explicit id resumes a chosen thread; otherwise create a fresh
    # thread so separate CLI sessions never overwrite each other's history.
    thread_id = thread_id or os.getenv("SPONGEBOB_THREAD_ID") or str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    print("\nSpongeBob AI")
    print(f"Project workspace: {project_root}")
    print("Checkpoint database: ~/.spongebob-ai/checkpoints.sqlite")
    print(f"Conversation thread: {thread_id}")
    print("Type 'exit' to stop.\n")

    first_message = not _has_checkpointed_state(graph, config)
    if not first_message:
        print("Resuming saved conversation state.\\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() == "exit":
            print("Goodbye!")
            break

        state = (
            _initial_state(user_input, project_root)
            if first_message
            else {"user_input": user_input}
        )
        first_message = False

        print("SpongeBob is working:")
        try:
            result = _stream_graph(graph, state, config)
        except KeyboardInterrupt:
            print("\nRun interrupted. Completed graph steps remain checkpointed.")
            continue
        print(f"SpongeBob: {result.get('response', 'The run finished without a response.')}\n")


def main() -> None:
    load_dotenv(".env", override=False)
    load_dotenv(".env.local", override=False)

    # Import the graph only after dotenv loading: its specialist modules
    # construct their model routers during import.
    from app.agent.graph import build_graph

    project_root = resolve_project_root()
    data_dir = Path.home() / ".spongebob-ai"
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        data_dir.chmod(0o700)
    except OSError:
        # Windows ACLs are managed by the operating system.
        pass

    database_path = data_dir / "checkpoints.sqlite"
    with SqliteSaver.from_conn_string(str(database_path)) as checkpointer:
        graph = build_graph(checkpointer=checkpointer)
        _run_loop(graph, project_root)


if __name__ == "__main__":
    main()
