from types import SimpleNamespace

from app.cli import _initial_state, _stream_graph


class FakeStreamingGraph:
    def __init__(self):
        self.calls = []

    def stream(self, state, **kwargs):
        self.calls.append((state, kwargs))
        yield {"type": "updates", "data": {"understand": {"intent": "create_project"}}}
        yield {"type": "updates", "data": {"planner": {"goal": "Build app"}}}

    def get_state(self, config):
        return SimpleNamespace(values={
            "response": "Implementation completed.",
            "validation_passed": True,
        })


def test_stream_graph_reports_nodes_and_returns_checkpoint_state(tmp_path, capsys):
    graph = FakeStreamingGraph()
    state = _initial_state("Build an app", str(tmp_path))
    config = {"configurable": {"thread_id": "test-thread"}}

    result = _stream_graph(graph, state, config)

    assert result["response"] == "Implementation completed."
    assert graph.calls[0][1]["stream_mode"] == "updates"
    assert graph.calls[0][1]["version"] == "v2"
    output = capsys.readouterr().out
    assert "Understanding the request" in output
    assert "Mapping the repository and planning changes" in output
