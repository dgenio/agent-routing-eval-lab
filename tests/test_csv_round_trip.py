import csv
from dataclasses import fields
from pathlib import Path
from typing import get_type_hints

import pytest

from agent_routing_eval_lab.data.generate_synthetic_logs import generate_synthetic_logs, write_csv
from agent_routing_eval_lab.data.schemas import DecisionRecord
from agent_routing_eval_lab.evaluation.evaluator import load_logged_decisions

COERCED_FIELD_TYPES = {
    "success": bool,
    "cost": float,
    "latency_ms": int,
    "requires_approval": bool,
    "approval_granted": bool,
    "unsafe_action": bool,
    "propensity_score": float,
    "reward": float,
}
# The input schema treats human_rating as optional metadata ignored at evaluation.
# Keep its known CSV-string behavior explicit without exempting new typed fields.
PASSTHROUGH_METADATA_TYPES = {"human_rating": int}


def test_non_string_schema_fields_have_an_explicit_csv_contract() -> None:
    annotations = get_type_hints(DecisionRecord)
    non_string_fields = {
        field.name: annotations[field.name] for field in fields(DecisionRecord) if annotations[field.name] is not str
    }
    assert non_string_fields == COERCED_FIELD_TYPES | PASSTHROUGH_METADATA_TYPES


def test_generated_decisions_survive_csv_round_trip(tmp_path: Path) -> None:
    generated = generate_synthetic_logs(rows=50, seed=7)
    path = tmp_path / "decisions.csv"
    write_csv(path, generated)
    loaded = load_logged_decisions(path)

    original_by_id = {record.request_id: record.to_dict() for record in generated}
    loaded_by_id = {record["request_id"]: record for record in loaded}
    assert len(generated) == len(loaded) == len(original_by_id) == len(loaded_by_id) == 50
    assert loaded_by_id.keys() == original_by_id.keys()
    declared_source_types = COERCED_FIELD_TYPES | PASSTHROUGH_METADATA_TYPES
    for request_id, original in original_by_id.items():
        parsed = loaded_by_id[request_id]
        assert parsed.keys() == original.keys(), request_id
        for column, value in original.items():
            expected = str(value) if column in PASSTHROUGH_METADATA_TYPES else value
            assert type(value) is declared_source_types.get(column, str), (request_id, column)
            assert type(parsed[column]) is COERCED_FIELD_TYPES.get(column, str), (request_id, column)
            assert parsed[column] == expected, (request_id, column)


@pytest.mark.parametrize("optional_value", [None, ""])
def test_older_decisions_keep_missing_or_blank_optional_columns(tmp_path: Path, optional_value: str | None) -> None:
    row = generate_synthetic_logs(rows=1, seed=7)[0].to_dict()
    optional_columns = ("human_rating", "propensity_score", "reward")
    for column in optional_columns:
        if optional_value is None:
            row.pop(column)
        else:
            row[column] = optional_value

    path = tmp_path / "legacy-decisions.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(row))
        writer.writeheader()
        writer.writerow(row)

    (loaded,) = load_logged_decisions(path)
    assert loaded.keys() == row.keys()
    for column in optional_columns:
        if optional_value is None:
            assert column not in loaded
        else:
            assert loaded[column] == ""
