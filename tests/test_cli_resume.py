from types import SimpleNamespace

from app.cli import _has_checkpointed_state


class ExistingGraph:
    def get_state(self, config):
        return SimpleNamespace(values={"decision_history": [{"decision": "frontend"}]})


class EmptyGraph:
    def get_state(self, config):
        return SimpleNamespace(values={})


def test_saved_conversation_thread_is_detected_for_resume():
    config = {"configurable": {"thread_id": "saved-thread"}}
    assert _has_checkpointed_state(ExistingGraph(), config) is True


def test_new_conversation_thread_is_detected_as_fresh():
    config = {"configurable": {"thread_id": "new-thread"}}
    assert _has_checkpointed_state(EmptyGraph(), config) is False
