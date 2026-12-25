"""Safe table computation: parsing, typing and the restricted query language."""

from __future__ import annotations

import pytest

pytest.importorskip("pandas", exc_type=ImportError)

from pydantic import ValidationError

from app.services.router.tables import (
    TableData,
    TableError,
    TableQuery,
    execute,
    frame_to_markdown,
    parse_markdown_table,
    table_from_chunk,
    to_frame,
    to_number,
)

SALES = TableData(
    caption="Table 1: Sales",
    header=["Region", "Quarter", "Revenue"],
    rows=[
        ["North", "Q1", "1,200"],
        ["South", "Q1", "$800"],
        ["North", "Q2", "1,500"],
        ["South", "Q2", "(100)"],
    ],
)


def test_to_number_handles_formatting() -> None:
    assert to_number("1,234.5") == 1234.5
    assert to_number("$12") == 12
    assert to_number("15%") == 15
    assert to_number("(300)") == -300
    assert to_number("North") is None
    assert to_number("") is None


def test_parse_markdown_table_with_caption() -> None:
    table = parse_markdown_table(
        "Table 2: Costs\n\n| Item | Cost |\n| --- | --- |\n| A | 5 |\n| B | 7 |"
    )
    assert table is not None
    assert table.caption == "Table 2: Costs"
    assert table.header == ["Item", "Cost"]
    assert table.rows == [["A", "5"], ["B", "7"]]
    assert parse_markdown_table("no table here") is None


def test_table_from_chunk_prefers_stored_json() -> None:
    meta = {"table": {"caption": "C", "rows": [["a", "b"], ["1", "2"]]}}
    table = table_from_chunk("| x |\n| --- |\n| 9 |", meta)
    assert table is not None and table.header == ["a", "b"] and table.rows == [["1", "2"]]
    fallback = table_from_chunk("| x |\n| --- |\n| 9 |", {})
    assert fallback is not None and fallback.header == ["x"]


def test_numeric_columns_are_detected() -> None:
    frame = to_frame(SALES)
    assert frame["Revenue"].tolist() == [1200, 800, 1500, -100]
    assert frame["Region"].tolist()[0] == "North"


def test_sum_with_filter_case_insensitive_column() -> None:
    query = TableQuery.model_validate(
        {
            "table": 1,
            "filters": [{"column": "region", "op": "==", "value": "north"}],
            "aggregate": {"op": "sum", "column": "revenue"},
        }
    )
    result = execute(to_frame(SALES), query)
    assert result.iloc[0, 0] == 2700


def test_group_by_and_sort() -> None:
    query = TableQuery.model_validate(
        {
            "table": 1,
            "group_by": ["Region"],
            "aggregate": {"op": "mean", "column": "Revenue"},
            "sort": {"column": "mean_Revenue", "descending": True},
        }
    )
    result = execute(to_frame(SALES), query)
    assert result["Region"].tolist() == ["North", "South"]
    assert result["mean_Revenue"].tolist() == [1350, 350]


def test_top_n_rows() -> None:
    query = TableQuery.model_validate(
        {
            "table": 1,
            "select": ["Region", "Revenue"],
            "sort": {"column": "Revenue", "descending": True},
            "limit": 1,
        }
    )
    result = execute(to_frame(SALES), query)
    assert result.to_dict("records") == [{"Region": "North", "Revenue": 1500}]
    assert "| Region | Revenue |" in frame_to_markdown(result)


def test_count_rows() -> None:
    query = TableQuery.model_validate({"table": 1, "aggregate": {"op": "count"}})
    assert execute(to_frame(SALES), query).iloc[0, 0] == 4


@pytest.mark.parametrize(
    "payload",
    [
        {"table": 1, "aggregate": {"op": "sum", "column": "Nope"}},  # unknown column
        {"table": 1, "aggregate": {"op": "sum", "column": "Region"}},  # text column
        {"table": 1, "filters": [{"column": "Region", "op": ">", "value": "A"}]},
        {"table": 1, "filters": [{"column": "Revenue", "op": ">", "value": "lots"}]},
    ],
)
def test_invalid_queries_raise_table_error(payload: dict[str, object]) -> None:
    with pytest.raises(TableError):
        execute(to_frame(SALES), TableQuery.model_validate(payload))


def test_query_language_rejects_anything_else() -> None:
    with pytest.raises(ValidationError):
        TableQuery.model_validate({"table": 1, "aggregate": {"op": "eval", "column": "x"}})
    with pytest.raises(ValidationError):
        TableQuery.model_validate(
            {"table": 1, "filters": [{"column": "a", "op": "__import__", "value": 1}]}
        )
    with pytest.raises(ValidationError):
        TableQuery.model_validate({"table": 1, "limit": 10_000})
