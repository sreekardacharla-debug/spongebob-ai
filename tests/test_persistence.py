from langgraph.checkpoint.sqlite import SqliteSaver

from app.agent.graph import build_graph


def test_graph_accepts_sqlite_checkpointer(tmp_path):
    database_path = tmp_path / "agent-checkpoints.sqlite"
    with SqliteSaver.from_conn_string(str(database_path)) as checkpointer:
        graph = build_graph(checkpointer=checkpointer)
        assert graph is not None
        assert "understand" in graph.get_graph().nodes
    assert database_path.exists()
