from app.memory.decision_history import DecisionHistory


def test_add_decision():
    history = DecisionHistory()

    record = history.add(
        decision="database",
        value="MySQL",
    )

    assert record.decision == "database"
    assert record.value == "MySQL"
    assert record.source == "user"


def test_latest_returns_most_recent_decision():
    history = DecisionHistory()

    history.add("database", "MySQL")
    history.add("database", "PostgreSQL")

    latest = history.latest("database")

    assert latest["value"] == "PostgreSQL"


def test_all_returns_decisions():
    history = DecisionHistory()

    history.add("frontend", "React")
    history.add("backend", "Spring Boot")

    records = history.all()

    assert len(records) == 2
    assert records[0]["value"] == "React"
    assert records[1]["value"] == "Spring Boot"


def test_latest_returns_none_for_unknown_decision():
    history = DecisionHistory()

    assert history.latest("database") is None


def test_clear_removes_all_decisions():
    history = DecisionHistory()

    history.add("database", "MySQL")
    history.clear()

    assert history.all() == []


def test_identical_decision_is_not_duplicated():
    history = DecisionHistory()

    first = history.add("database", "MySQL")
    second = history.add("database", "MySQL")

    assert second == first
    assert len(history.all()) == 1


def test_changed_decision_is_preserved_as_new_record():
    history = DecisionHistory()

    history.add("database", "MySQL")
    history.add("database", "PostgreSQL")

    records = history.all()

    assert len(records) == 2
    assert records[0]["value"] == "MySQL"
    assert records[1]["value"] == "PostgreSQL"


def test_same_decision_and_value_with_different_source_is_preserved():
    history = DecisionHistory()

    history.add("database", "MySQL", source="user")
    history.add("database", "MySQL", source="inferred")

    assert len(history.all()) == 2


def test_history_restores_serialized_records():
    records = [{
        "decision": "frontend",
        "value": "React",
        "source": "user",
        "timestamp": "2026-01-01T00:00:00",
    }]
    restored = DecisionHistory.from_records(records)
    assert restored.all() == records


def test_history_restoration_rejects_malformed_records():
    import pytest

    with pytest.raises(ValueError, match="invalid fields"):
        DecisionHistory.from_records([{"decision": "frontend"}])


def test_separate_history_instances_do_not_share_records():
    first = DecisionHistory()
    second = DecisionHistory()
    first.add("frontend", "React")

    assert first.all()
    assert second.all() == []
