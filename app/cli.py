from __future__ import annotations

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
        "validation_results": [],
        "validation_passed": False,
        "diagnosis": {},
        "fix_plan": {},
        "retry_count": 0,
    }


def _run_loop(graph, project_root: str) -> None:
    config = {"configurable": {"thread_id": "terminal-user-1"}}

    print("\nSpongeBob AI")
    print(f"Project workspace: {project_root}")
    print("Checkpoint database: ~/.spongebob-ai/checkpoints.sqlite")
    print("Type 'exit' to stop.\n")

    first_message = True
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

        result = graph.invoke(state, config)
        print(f"SpongeBob: {result.get('response', '')}\n")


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
