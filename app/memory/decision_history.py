from dataclasses import dataclass, asdict
from datetime import datetime


@dataclass(frozen=True)
class DecisionRecord:
    decision: str
    value: str
    source: str
    timestamp: str


class DecisionHistory:
    """
    Stores important decisions made during a SpongeBob session.
    """

    def __init__(self, records: list[dict] | None = None):
        self._records: list[DecisionRecord] = []
        for record in records or []:
            if not isinstance(record, dict):
                raise ValueError("Decision history entries must be objects.")
            decision = record.get("decision")
            value = record.get("value")
            source = record.get("source", "user")
            timestamp = record.get("timestamp") or datetime.now().isoformat()
            if not all(isinstance(item, str) and item for item in (
                decision, value, source, timestamp
            )):
                raise ValueError("Decision history entries contain invalid fields.")
            self._records.append(DecisionRecord(
                decision=decision,
                value=value,
                source=source,
                timestamp=timestamp,
            ))

    @classmethod
    def from_records(cls, records: list[dict] | None) -> "DecisionHistory":
        """Restore a decision history from JSON-serializable graph state."""
        return cls(records or [])

    def add(
        self,
        decision: str,
        value: str,
        source: str = "user",
    ) -> DecisionRecord:
        for record in reversed(self._records):
            if (
                record.decision == decision
                and record.value == value
                and record.source == source
            ):
                return record

        record = DecisionRecord(
            decision=decision,
            value=value,
            source=source,
            timestamp=datetime.now().isoformat(),
        )

        self._records.append(record)
        return record

    def all(self) -> list[dict]:
        return [
            asdict(record)
            for record in self._records
        ]

    def latest(self, decision: str) -> dict | None:
        for record in reversed(self._records):
            if record.decision == decision:
                return asdict(record)

        return None

    def clear(self) -> None:
        self._records.clear()
